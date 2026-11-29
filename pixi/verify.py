"""Exercise Pixi and the native workflow against the immutable Conda seed."""

import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".pixi-demo"
PIXI = STATE / "tools/pixi"
SOURCE = ROOT / "pixi"
MIRROR = ROOT / ".conda-demo/vroom-conda-frozen-v1/packages"
RPM_IMAGE = "cargo-vroom-pass4:rocky8"

sys.path.insert(0, str(ROOT / "conda"))
from acceptance import BASE, BUILD, COVERAGE, PACKAGE, TEST, VROOM, fingerprint, regular_bytes
from channel.publish import compose, wait_for_nexus
from environment import CHANNEL
from git_fixture import REPOSITORY, seed_routes, serve_git
from observe import observe
from probes import conflict, local_channel, lock_checks, package_name, platform_checks, updates

SCOPES = {"default": BUILD, "test": TEST, "coverage": COVERAGE, "install": {"runtime"},
          "package": PACKAGE, "rhel8": {"platform"}, "rhel9": {"platform"}}
HASHES = {name: digest for digest, name in
          (line.split() for line in (ROOT / "conda/channel/vroom-conda-frozen-v1.sha256").read_text().splitlines())}


def check_installed_payloads(workspace):
    for metadata in workspace.glob(".pixi/envs/*/conda-meta/vroom-demo-*.json"):
        record = json.loads(metadata.read_text())
        prefix = metadata.parent.parent
        for entry in record["paths_data"]["paths"]:
            if entry["path_type"] != "softlink" and "sha256" in entry:
                path = prefix / entry["_path"]
                assert fingerprint(path) == entry["sha256"], path


def cache_payloads(cache):
    return {str(p.relative_to(cache)): (p.lstat().st_mode, str(p.readlink()) if p.is_symlink()
            else fingerprint(p) if p.is_file() else None)
            for p in cache.glob("pkgs/*/share/vroom/**/*")}


class Campaign:
    def __init__(self, args, directory, channel, observer):
        self.args = args
        self.directory = directory
        self.channel = channel
        self.observer = observer
        self.cache = directory / "cache"
        self.build = directory / "build"
        self.cmake = Path("/usr/local/bin/cmake") if args.rocky else args.cmake
        self.trace = directory / "git-packets.log"
        self.platform = f"rhel{args.rocky}" if args.rocky else "host"
        self.workspace = self.copy_workspace("workspace", locked=False)

    def record(self, **data):
        with (self.directory / "evidence.jsonl").open("a") as log:
            log.write(json.dumps(data) + "\n")

    def copy_workspace(self, label, *, locked=True):
        workspace = self.directory / label
        workspace.mkdir()
        source = self.workspace if locked else SOURCE
        manifest = (source / "pixi.toml").read_text()
        if not locked:
            manifest = manifest.replace(CHANNEL, self.channel)
            if self.args.mirror:
                direct = next(line for line in manifest.splitlines() if "sha256 = " in line)
                manifest = manifest.replace(direct, 'vroom-demo-platform = { version = "==1.0.1", build = "rhel9_1" }')
        (workspace / "pixi.toml").write_text(manifest)
        if locked:
            shutil.copyfile(source / "pixi.lock", workspace / "pixi.lock")
        return workspace

    def run(self, label, *cmd, downloads=None, indexes=None, failure=None, cache=None,
            offline=False, host=False, image=None):
        cache = cache or self.cache
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PIXI_", "CONDA_OVERRIDE_"))
               and k not in ("LD_LIBRARY_PATH", "LD_PRELOAD")}
        env.update(PIXI_CACHE_DIR=str(cache), PIXI_HOME=str(cache / "home"),
                   RATTLER_AUTH_FILE=str(cache / "anonymous.json"),
                   PIXI_OFFLINE=str(offline).lower(), GIT_TRACE_PACKET=str(self.trace))
        if (self.args.rocky and not host) or image:
            cmd = ("docker", "run", "--rm", "--network", "host", "--user", f"{os.getuid()}:{os.getgid()}",
                   "--env", "HOME=/tmp", "--env", "PIXI_OFFLINE", "--env", "PIXI_CACHE_DIR",
                   "--env", "PIXI_HOME", "--env", "RATTLER_AUTH_FILE", "--env", "GIT_TRACE_PACKET",
                   "--volume", f"{ROOT}:{ROOT}:ro", "--volume", f"{self.directory}:{self.directory}",
                   "--workdir", ROOT, image or f"cargo-vroom-pass4:rocky{self.args.rocky}", *cmd)
        offset = len(self.observer.events)
        git_before = self.trace.stat().st_size if self.trace.exists() else 0
        start = time.monotonic()
        result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=240)
        elapsed = round(time.monotonic() - start, 3)
        events = self.observer.events[offset:]
        archives = [e for e in events if e["kind"] == "archive" and e["status"] == 200]
        git_bytes = (self.trace.stat().st_size if self.trace.exists() else 0) - git_before
        self.record(label=label, command=list(map(str, cmd)), seconds=elapsed, exit=result.returncode,
                    requests=events, git_trace_bytes=git_bytes, output=result.stdout + result.stderr)
        output = result.stdout + result.stderr
        assert bool(result.returncode) == bool(failure), (label, output)
        if isinstance(failure, str):
            diagnostic = re.sub(r"-\n[ \t│]*", "-", output)
            assert failure.lower() in diagnostic.lower(), (label, output)
        if downloads is not None:
            assert sorted(package_name(e["path"]) for e in archives) == sorted(downloads), (label, events)
        if offline:
            assert not events, (label, events)
        if indexes is not None:
            assert any(e["kind"] == "index" for e in events) == indexes, (label, events)
        print(f"{label}: {elapsed:.3f}s, {len(archives)} archives, "
              f"{sum(e['bytes'] for e in archives)} bytes", flush=True)
        return result.stdout

    def pixi(self, label, command, *args, workspace=None, **checks):
        return self.run(label, PIXI, command, "--no-config", "-m",
                        (workspace or self.workspace) / "pixi.toml", *args, **checks)

    def acquire(self, label, scope="default", *args, **checks):
        return self.pixi(label, "install", "-e", scope, *args, **checks)

    def configure(self, label, *args, build=None, workspace=None, cache=None, **checks):
        return self.run(label, self.cmake, "-S", SOURCE, "-B", build or self.build,
                        f"-DVROOM_PIXI_WORKSPACE={workspace or self.workspace}",
                        f"-DVROOM_PIXI_CACHE={cache or self.cache}", *args, cache=cache, **checks)

    def build_app(self, build=None, **checks):
        self.run("build application", self.cmake, "--build", build or self.build, "--parallel", "4",
                 downloads=[], **checks)

    def check_app(self, path, quote=46, *, installed=False, platform=None):
        suffix = ("--installed",) if installed else ()
        result = f"quote={quote} platform={platform or self.platform}" + (" currency=credits" if installed else "")
        assert self.run("run " + path.parent.name, path, *suffix).strip() == result

    def ctest(self, build=None):
        out = self.run("CTest", self.cmake.with_name("ctest"), "--test-dir", build or self.build,
                       "--output-on-failure", downloads=[])
        assert "Quote.MatchesPublishedExamples" in out and "100% tests passed" in out

    def coverage(self, label, build=None, **checks):
        build = build or self.build
        self.run(label, self.cmake, "--build", build, "--target", "coverage", **checks)
        assert 'id="vroom-coverage"' in (build / "coverage/index.html").read_text()
        assert json.loads((build / "coverage/summary.json").read_text())["line_percent"] == 100.0

    def install(self, name, build=None, **checks):
        prefix = self.directory / name
        self.run("install " + name, self.cmake, "--install", build or self.build, "--prefix", prefix, **checks)
        if not checks.get("failure"):
            self.check_install(prefix)

    def check_install(self, prefix):
        lib = prefix / "lib"
        assert (lib / "libvroom_fees.so").readlink() == Path("libvroom_fees.so.1")
        assert (lib / "libvroom_fees.so.1").readlink() == Path("libvroom_fees.so.1.0")
        assert not (prefix / "include").exists()
        app = prefix / "bin/vroom-quote"
        assert "$ORIGIN/../lib" in self.run("installed RUNPATH", "readelf", "-d", app)
        assert f"{prefix}/bin/../lib/libvroom_fees.so.1" in self.run("installed library", "ldd", app)
        self.check_app(app, installed=True)

    def pack(self, name, build=None, **checks):
        prefix = self.directory / name
        self.run("CPack " + name, self.cmake.with_name("cpack"), "--config",
                 (build or self.build) / "CPackConfig.cmake", "-B", prefix, **checks)
        return prefix / "vroom-demo.tar.gz"

    def records(self, scope, *, workspace=None, platform=None):
        platform = platform or ("glibc234" if scope == "rhel9" else "glibc228")
        return {r["name"].removeprefix(VROOM): r for r in json.loads(self.pixi(
            "inspect " + scope, "list", "-e", scope, "--platform", platform, "--json", host=True,
            workspace=workspace, downloads=[]))}

    def verify_lock(self):
        native = {}
        for scope, names in SCOPES.items():
            records = self.records(scope)
            assert set(records) == names
            for record in records.values():
                route = record["url"].removeprefix(self.channel + "/")
                assert record["sha256"] == HASHES[route], record
                assert record["file_name"] == Path(route).name
            native[scope] = records
        assert not native["default"]["units"]["is_explicit"]
        assert not native["coverage"]["gcovr"]["is_explicit"]
        assert native["default"]["static"]["version"] == "1.0.0"
        for version, build in ((8, "rhel8_0"), (9, "rhel9_1")):
            assert native[f"rhel{version}"]["platform"]["build"] == build
        return native

    def storage(self, label, workspace, cache):
        prefixes = workspace / ".pixi/envs"
        self.record(label=label, cache=regular_bytes(cache), prefixes=regular_bytes(prefixes),
                    prefix_count=len(list(prefixes.glob("*/conda-meta"))),
                    git=regular_bytes(self.build / "_deps/vroom_routes-src/.git"), staging=0)


def workflow(c):
    selected = BUILD | ({"platform"} if c.args.rocky else set())
    c.observer.fault = lambda kind, path: 404 if package_name(path) == "messages" else None
    c.configure("cold default configure", downloads=selected)
    c.storage("cold default storage", c.workspace, c.cache)
    initial = cache_payloads(c.cache)
    assert initial
    c.build_app()
    assert cache_payloads(c.cache) == initial
    c.check_app(c.build / "vroom-quote")
    warm = c.copy_workspace("warm")
    c.acquire("warm locked acquisition", "default", "--locked", workspace=warm, downloads=[])
    prefix = c.workspace / ".pixi/envs/default/share/vroom"
    same = warm / ".pixi/envs/default/share/vroom"
    relative = "vroom-demo-generator/bin/generate-policy"
    assert (prefix / relative).stat().st_ino == (same / relative).stat().st_ino
    assert os.access(prefix / relative, os.X_OK)
    assert (prefix / "vroom-demo-shared/lib/libvroom_fees.so").readlink() == Path("libvroom_fees.so.1")
    c.configure("test configure", "-DBUILD_TESTING=ON", "-DENABLE_COVERAGE=ON", downloads=TEST)
    c.build_app()
    c.ctest()
    c.coverage("first coverage target", downloads=COVERAGE)
    c.install("installed", downloads={"runtime"})
    assert not (c.workspace / ".pixi/envs/package").exists()
    binary = c.build / "vroom-quote"
    config = c.build / "CPackConfig.cmake"
    previous = [(f.stat().st_mtime_ns, fingerprint(f)) for f in (binary, config)]
    c.pack("dist", failure="404")
    assert any(e["fault"] == 404 and package_name(e["path"]) == "messages" for e in c.observer.events)
    c.observer.fault = None
    archive = c.pack("dist")
    assert [(f.stat().st_mtime_ns, fingerprint(f)) for f in (binary, config)] == previous

    rpm_workspace = c.copy_workspace("rpm")
    rpm_cache = c.directory / "rpm-cache"
    c.acquire("cold package-only acquisition", "package", "--locked", workspace=rpm_workspace,
              cache=rpm_cache, downloads=PACKAGE)
    c.storage("cold package-only storage", rpm_workspace, rpm_cache)
    with tarfile.open(archive) as tgz:
        tgz.extractall(c.directory / "extract", filter="data")
    extracted = c.directory / "extract/vroom-demo"
    c.check_install(extracted)
    for name in sorted(PACKAGE):
        source, = (rpm_workspace / f".pixi/envs/package/share/vroom/{VROOM}{name}/rpms").glob("*.rpm")
        rpm = extracted / "components" / source.name
        assert fingerprint(rpm) == fingerprint(source)
        c.run("verify RPM " + name, "python3.12", ROOT / "demo/produce.py", "verify-rpm", name, rpm,
              image=RPM_IMAGE)
    c.record(label="TGZ staging", bytes=regular_bytes(extracted))
    cache_after = cache_payloads(c.cache)
    assert all(cache_after[path] == before for path, before in initial.items())
    check_installed_payloads(c.workspace)
    c.storage("all active scope storage", c.workspace, c.cache)


def offline_workflow(c):
    source = c.build / "_deps/vroom_routes-src"
    build = c.directory / "offline-build"
    workspace = c.copy_workspace("offline")
    if c.args.probes:
        c.configure("cold Git checkout with service stopped", build=c.directory / "no-git",
                    workspace=c.copy_workspace("no-git-workspace"), offline=True, downloads=[], failure="clone")
    cached = cache_payloads(c.cache)
    c.acquire("offline locked recreation", "default", "--locked", workspace=workspace,
              offline=True, downloads=[])
    c.configure("offline configure with pinned routes checkout", "-DBUILD_TESTING=ON", "-DENABLE_COVERAGE=ON",
                f"-DFETCHCONTENT_SOURCE_DIR_VROOM_ROUTES={source}", build=build, workspace=workspace,
                offline=True, downloads=[])
    c.build_app(build, offline=True)
    c.check_app(build / "vroom-quote")
    c.ctest(build)
    c.coverage("offline coverage target", build, offline=True, downloads=[])
    c.install("offline-install", build, offline=True, downloads=[])
    c.pack("offline-dist", build, offline=True, downloads=[])
    assert cache_payloads(c.cache) == cached


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cmake", type=Path, default=Path(shutil.which("cmake")))
    parser.add_argument("--rocky", type=int, choices=(8, 9))
    parser.add_argument("--mirror", action="store_true", help="use the already indexed, identical-byte mirror")
    parser.add_argument("--probes", action="store_true", help="also run lock, fault, update and conflict probes")
    args = parser.parse_args()
    args.cmake = args.cmake.resolve()
    STATE.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="accept-", dir=STATE))
    print(f"Evidence: {directory / 'evidence.jsonl'}", flush=True)
    repo = seed_routes(directory / "git")
    channel = "http://127.0.0.1:18084" if args.mirror else CHANNEL
    with observe(channel) as (url, observer):
        c = Campaign(args, directory, url, observer)
        with local_channel(MIRROR, 18084) if args.mirror else nullcontext():
            for route, digest in HASHES.items():
                if args.mirror:
                    actual = fingerprint(MIRROR / route)
                else:
                    with urlopen(f"{CHANNEL}/{route}", timeout=30) as response:
                        actual = hashlib.sha256(response.read()).hexdigest()
                assert actual == digest, route
            c.record(label="all shared archive digests verified", channel=channel, archives=HASHES,
                     server="conda-index mirror" if args.mirror else wait_for_nexus(),
                     pixi_bytes=PIXI.stat().st_size)
            for command in ((c.cmake, "--version"), (PIXI, "--version"), ("python3.12", "--version"),
                            ("c++", "--version"), ("gcov", "--version"), ("git", "--version"),
                            ("getconf", "GNU_LIBC_VERSION")):
                c.run("tool version", *command)
            c.pixi("initial workspace lock", "lock", indexes=True, host=True, cache=directory / "lock-cache")
            lock = c.workspace / "pixi.lock"
            baseline = lock.read_bytes()
            if not args.mirror:
                reference = (SOURCE / "pixi.lock").read_text().replace(CHANNEL, url)
                assert baseline == reference.encode(), "The generated lock differs from the hosted reference"
            records = c.verify_lock()
            with serve_git(repo.parent, REPOSITORY):
                workflow(c)
                if args.rocky:
                    platform_checks(c)
                if args.probes:
                    lock_checks(c)
                    updates(c, repo, records)
            assert lock.read_bytes() == baseline
        if not args.mirror:
            compose("stop", "nexus")
        try:
            offline_workflow(c)
            assert lock.read_bytes() == baseline
        finally:
            if not args.mirror:
                compose("up", "-d", "nexus")
                wait_for_nexus()
    if args.probes:
        conflict(c)
    print("Pixi acceptance passed.", flush=True)


if __name__ == "__main__":
    main()
