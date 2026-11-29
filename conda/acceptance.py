"""Exercise the Conda shipment demo and record actual channel requests."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from environment import CHANNEL, CONDA, ROOT, STATE, lock_path
from git_fixture import REPOSITORY, commit, seed_routes, serve_git
from observe import observe
from channel.publish import compose, wait_for_nexus

BASE = "5f7d8becb022630f005074d30ad028a62ac43fe1"
BUILD = {"cmake", "generator", "shared", "static", "units"}
TEST = {"googletest", "test-data"}
COVERAGE = {"coverage-theme", "gcovr"}
PACKAGE = {"messages", "rules"}
VROOM = "vroom-demo-"
RPM_IMAGE = "cargo-vroom-pass4:rocky8"
SPECS = ROOT / "conda/environments"


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def regular_bytes(path):
    return sum(p.stat().st_size for p in path.rglob("*") if not p.is_symlink() and p.is_file())


class Campaign:
    def __init__(self, args, directory, channel, observer):
        self.args = args
        self.directory = directory
        self.channel = channel
        self.observer = observer
        self.locks = directory / "locks"
        self.cache = directory / "cache"
        self.platform = f"rhel{args.rocky}" if args.rocky else "host"
        self.cmake = Path("/usr/local/bin/cmake") if args.rocky else args.cmake
        self.ctest = self.cmake.with_name("ctest")
        self.cpack = self.cmake.with_name("cpack")
        self.quote = f"quote=46 platform={self.platform}"
        self.build = directory / "build"
        self.env = {k: v for k, v in os.environ.items() if k not in
                    ("LD_LIBRARY_PATH", "LD_PRELOAD", "VROOM_CONDA_OFFLINE")}

    def record(self, item):
        with (self.directory / "evidence.jsonl").open("a") as log:
            log.write(json.dumps(item) + "\n")

    def run(self, label, *command, archives=None, indexes=None, failure=None, offline=False, image=None, host=False):
        env = dict(self.env)
        if offline:
            env["VROOM_CONDA_OFFLINE"] = "1"
        if (self.args.rocky and not host) or image:
            container = image or f"cargo-vroom-pass4:rocky{self.args.rocky}"
            command = ("docker", "run", "--rm", "--network", "host", "--user",
                       f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
                       "--env", "VROOM_CONDA_OFFLINE", "--volume", f"{ROOT}:{ROOT}:ro",
                       "--volume", f"{self.directory}:{self.directory}", "--workdir", ROOT,
                       container, *command)
        offset = len(self.observer.events)
        start = time.monotonic()
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
        elapsed = time.monotonic() - start
        events = self.observer.events[offset:]
        args = list(map(str, command))
        output = result.stdout + result.stderr
        self.record(dict(label=label, command=args, seconds=round(elapsed, 3),
                         exit=result.returncode, requests=events, output=output))
        assert bool(result.returncode) == bool(failure), (label, output)
        if isinstance(failure, str):
            assert failure.lower() in output.lower(), (label, output)
        downloads = [entry for entry in events if entry["kind"] == "archive" and entry["status"] == 200]
        if archives is not None:
            names = {Path(entry["path"]).name.removeprefix(VROOM).rsplit("-", 2)[0]
                     for entry in downloads}
            assert names == set(archives), (label, names, archives, events)
        if indexes is not None:
            assert any(e["kind"] == "index" for e in events) == indexes, (label, events)
        print(f"{label}: {elapsed:.3f}s, {len(downloads)} archive GETs, "
              f"{sum(e['bytes'] for e in downloads)} bytes", flush=True)
        return output

    def conda(self, label, *command, cache=None, **expect):
        return self.run(label, "python3.12", ROOT / "conda/environment.py",
                        "--cache", cache or self.cache, "--channel", self.channel,
                        *command, **expect)

    def configure(self, label, build=None, *options, **expect):
        return self.run(label, self.cmake, "-S", ROOT / "conda", "-B", build or self.build,
                        f"-DVROOM_CONDA_LOCKS={self.locks}", f"-DVROOM_CONDA_CACHE={self.cache}",
                        f"-DVROOM_CONDA_CHANNEL={self.channel}", *options, **expect)

    def build_app(self, build=None):
        self.run("build " + (build or self.build).name, self.cmake, "--build",
                 build or self.build, "--parallel", "4", archives=[], indexes=False)

    def install(self, destination, build=None, **expect):
        self.run("install", self.cmake, "--install", build or self.build, "--prefix", destination, **expect)

    def pack(self, destination, build=None, **expect):
        self.run("CPack", self.cpack, "--config", (build or self.build) / "CPackConfig.cmake",
                 "-B", destination, **expect)

    def check_execution(self, binary, quote=None, installed=False):
        output = self.run("run " + binary.parent.name, binary, *(["--installed"] if installed else []))
        assert output.strip() == (quote or self.quote) + (" currency=credits" if installed else ""), output

    def check_install(self, install):
        library = install / "lib"
        assert (library / "libvroom_fees.so").readlink() == Path("libvroom_fees.so.1")
        assert (library / "libvroom_fees.so.1").readlink() == Path("libvroom_fees.so.1.0")
        assert not (install / "include").exists()
        binary = install / "bin/vroom-quote"
        assert "$ORIGIN/../lib" in self.run("installed RUNPATH", "readelf", "-d", binary)
        loaded = self.run("installed library location", "ldd", binary)
        assert f"{install}/bin/../lib/libvroom_fees.so.1" in loaded, loaded
        self.check_execution(binary, installed=True)

    def scope(self, label, scope, target, *flags, **options):
        return self.conda(label, "acquire", lock_path(self.locks, scope), target, *flags, **options)

    def locked_records(self, scope):
        command = ("from conda.common.serialize import yaml; import json,sys;"
                   "print(json.dumps(yaml.loads(open(sys.argv[1]).read())))")
        output = self.run("inspect native lock " + scope, CONDA.with_name("python"),
                          "-c", command, lock_path(self.locks, scope))
        doc = json.loads(output)
        assert doc["version"] == 1 and doc["metadata"]["platforms"] == ["linux-64"]
        for record in doc["package"]:
            assert record["url"].startswith(self.channel + "/")
            assert not ("@" in record["url"] or "?" in record["url"])
            assert len(record["hash"]["sha256"]) == 64 and len(record["hash"]["md5"]) == 32
        return {record["name"].removeprefix(VROOM): record for record in doc["package"]}

    def match_downloads(self, records, prefix):
        payloads = prefix / "share/vroom"
        for name, record in records.items():
            filename = Path(record["url"]).name
            archive = self.cache / "pkgs" / filename
            assert fingerprint(archive) == record["hash"]["sha256"], name
            data, = (prefix / "conda-meta").glob(filename.removesuffix(".conda") + ".json")
            installed = json.loads(data.read_text())
            for entry in installed["paths_data"]["paths"]:
                path = prefix / entry["_path"]
                if entry["path_type"] != "softlink":
                    assert fingerprint(path) == entry["sha256"], path
        assert os.access(payloads / "vroom-demo-generator/bin/generate-policy", os.X_OK)
        library = payloads / "vroom-demo-shared/lib"
        assert (library / "libvroom_fees.so").readlink() == Path("libvroom_fees.so.1")
        assert (library / "libvroom_fees.so.1").readlink() == Path("libvroom_fees.so.1.0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default=CHANNEL)
    parser.add_argument("--cmake", type=Path, default=Path(shutil.which("cmake")))
    parser.add_argument("--rocky", choices=(8, 9), type=int)
    parser.add_argument("--local", action="store_true", help="use the supplied local channel, including solver variants")
    args = parser.parse_args()
    args.cmake = args.cmake.resolve()
    directory = Path(tempfile.mkdtemp(prefix="accept-", dir=STATE))
    print(f"Evidence: {directory / 'evidence.jsonl'}", flush=True)
    main_campaign(args, directory)


def native(campaign, label, cache, *args, **expect):
    command = ("import sys; from pathlib import Path;"
               "sys.path.insert(0, 'conda'); from environment import conda;"
               "conda(Path(sys.argv[1]), sys.argv[2], *sys.argv[3:])")
    return campaign.run(label, "python3.12", "-c", command, cache, campaign.channel, *args, **expect)


def unlocked(campaign, label, spec, *pins, **expect):
    staging = Path(tempfile.mkdtemp(prefix="unlocked-", dir=campaign.directory))
    output = native(campaign, label, staging / "cache", "create", "--yes", "--quiet",
                    "--prefix", staging / "env", "--no-default-packages", "--override-channels",
                    "--channel", campaign.channel, "--format", "environment-yaml",
                    "--file", spec, *pins, **expect)
    return output, staging / "env"


def variant_check(campaign):
    if not campaign.args.rocky:
        return
    platform = campaign.platform
    glibc = campaign.run("virtual package host glibc", "getconf", "GNU_LIBC_VERSION").strip()
    assert glibc == ("glibc 2.28" if platform == "rhel8" else "glibc 2.34"), glibc
    spec = SPECS / "platform.yml"
    if campaign.args.local or platform == "rhel8":
        _, prefix = unlocked(campaign, "solve unpinned platform on real glibc", spec,
                              archives={"platform"}, indexes=True)
        selected, = (prefix / "conda-meta").glob(VROOM + "platform-*.json")
        expected = "rhel9_1" if platform == "rhel9" else "rhel8_0"
        assert selected.stem.endswith(expected), selected
    if campaign.args.local and platform == "rhel8":
        unlocked(campaign, "glibc 2.28 rejects explicit rhel9 build", spec,
                 VROOM + "platform=1.0.1=rhel9_1", archives=[], indexes=True, failure="glibc")
    if campaign.args.local and platform == "rhel9":
        _, prefix = unlocked(campaign, "glibc 2.34 accepts the explicit lower build", spec,
                              VROOM + "platform=1.0.1=rhel8_0", archives={"platform"}, indexes=True)
        assert list((prefix / "conda-meta").glob("*rhel8_0.json"))


def platform_lock_checks(campaign):
    if not campaign.args.rocky:
        return
    directory = campaign.directory
    platform = campaign.platform
    other = "rhel9" if platform == "rhel8" else "rhel8"
    alternate = lock_path(campaign.locks, other)
    wrong_locks = directory / "wrong-locks"
    shutil.copytree(campaign.locks, wrong_locks)
    shutil.copyfile(alternate, lock_path(wrong_locks, platform))
    campaign.configure("reject lock with wrong platform build", directory / "wrong-platform",
                       f"-DVROOM_CONDA_LOCKS={wrong_locks}", archives=[], indexes=False,
                       failure=f"{platform} lock must select")

    if platform == "rhel8":
        # Invoke native Conda directly to observe the behavior without the CMake guard.
        prefix = directory / "raw-rhel9"
        cache = directory / "raw-rhel9-cache"
        native(campaign, "raw rhel9 lock replay on glibc 2.28", cache,
               "create", "--yes", "--quiet", "--prefix", prefix, "--no-default-packages",
               "--override-channels", "--channel", campaign.channel,
               "--format", "conda-lock-v1", "--file", alternate,
               archives={"platform"}, indexes=False)
        record = campaign.locked_records("rhel9")["platform"]
        assert record["dependencies"]["__glibc"] == ">=2.34"
        filename = Path(record["url"]).name
        assert fingerprint(cache / "pkgs" / filename) == record["hash"]["sha256"]
        assert (prefix / "conda-meta" / filename.replace(".conda", ".json")).is_file()
        source = directory / "platform-label.c"
        source.write_text("#include <stdio.h>\n"
                          "extern const char *vroom_platform(void);\n"
                          "int main(void) { puts(vroom_platform()); }\n")
        binary = directory / "platform-label"
        campaign.run("link raw rhel9 label on Rocky 8", "cc", source,
                     prefix / "share/vroom/vroom-demo-platform/lib/libvroom_platform.a", "-o", binary)
        assert campaign.run("run raw rhel9 label on Rocky 8", binary).strip() == "rhel9"
        campaign.configure("reject incompatible explicit platform", directory / "wrong-glibc",
                           "-DVROOM_PLATFORM=rhel9", archives=[], indexes=False,
                           failure="rhel9_1 requires glibc 2.34 or newer")
    else:
        override = directory / "explicit-rhel8"
        campaign.configure("allow compatible explicit platform", override,
                           "-DVROOM_PLATFORM=rhel8", archives={"platform"}, indexes=False)
        campaign.build_app(override)
        campaign.check_execution(override / "vroom-quote", "quote=46 platform=rhel8")


def fault_checks(campaign):
    observer = campaign.observer
    build_spec = SPECS / "build.yml"
    baseline = VROOM + "static=1.0.0=rocky8_0"
    observer.fault = lambda kind, path: 404 if path.startswith("noarch/vroom-demo-messages-") else None
    _, prefix = unlocked(campaign, "unlocked build with inactive RPM unavailable", build_spec,
                          baseline, archives=BUILD, indexes=True)
    assert len(list((prefix / "conda-meta").glob(VROOM + "units-*.json"))) == 1
    observer.fault = None

    observer.fault = lambda kind, path: 503 if kind == "index" else None
    unlocked(campaign, "unlocked build with unavailable repodata", build_spec,
             baseline, indexes=True, archives=[], failure=True)
    campaign.scope("locked build with unavailable repodata", "build",
                   campaign.directory / "no-index-envs", cache=campaign.directory / "no-index-cache",
                   indexes=False, archives=BUILD)
    observer.fault = lambda kind, path: 404 if path.startswith("linux-64/vroom-demo-static-") else None
    unlocked(campaign, "unlocked build with active archive unavailable", build_spec,
             baseline, indexes=True, failure="404")
    campaign.scope("locked build with active archive unavailable", "build", campaign.directory / "bad-envs",
                   cache=campaign.directory / "bad-cache", indexes=False, failure="404")
    observer.fault = lambda kind, path: "corrupt" if path.startswith("linux-64/vroom-demo-static-") else None
    campaign.scope("locked build rejects changed archive bytes", "build", campaign.directory / "changed-envs",
                   cache=campaign.directory / "changed-cache", indexes=False, failure="ChecksumMismatchError")
    observer.fault = None

    unlocked(campaign, "unavailable transitive header version", build_spec, baseline,
             VROOM + "units=2", archives=[], indexes=True, failure="PackagesNotFoundInChannelsError")
    unlocked(campaign, "unsatisfiable inactive scope in isolation", SPECS / "package.yml",
             VROOM + "messages=99", archives=[], indexes=True, failure="PackagesNotFoundInChannelsError")
    unlocked(campaign, "independent unlocked build remains solvable", build_spec,
             baseline, archives=BUILD, indexes=True)


def workflow(campaign):
    observer = campaign.observer
    directory = campaign.directory
    build = campaign.build
    observer.fault = lambda kind, path: 404 if path.startswith("noarch/vroom-demo-messages-") else None
    desired = BUILD | ({"platform"} if campaign.args.rocky else set())
    campaign.configure("cold default configure with inactive archive unavailable", build,
                       archives=desired, indexes=False)
    assert not list((build / "conda-envs").glob("test-*"))
    campaign.build_app()
    campaign.check_execution(build / "vroom-quote")
    records = campaign.locked_records("build")
    assert set(records) == BUILD and records["static"]["version"] == "1.0.0"
    assert records["static"]["dependencies"][VROOM + "units"] == ">=1,<2"
    installed, = (build / "conda-envs").glob("build-*")
    campaign.match_downloads(records, installed)
    campaign.record(dict(label="cold default storage", cache=regular_bytes(campaign.cache),
                         prefixes=regular_bytes(build / "conda-envs"),
                         git=regular_bytes(build / "_deps/vroom_routes-src/.git"),
                         staging=0))
    campaign.scope("warm locked acquisition into a fresh prefix", "build", directory / "warm-envs",
                   archives=[], indexes=False)
    campaign.configure("test configure", build, "-DBUILD_TESTING=ON", "-DENABLE_COVERAGE=ON",
                       archives=TEST, indexes=False)
    campaign.build_app()
    campaign.run("CTest", campaign.ctest, "--test-dir", build, "--output-on-failure")
    campaign.install(directory / "installed", archives={"runtime"}, indexes=False)
    campaign.check_install(directory / "installed")
    code_before = fingerprint(build / "vroom-quote")
    config_before = fingerprint(build / "CPackConfig.cmake")

    campaign.pack(directory / "packages", failure="404", indexes=False)
    assert any(event["fault"] == 404 and "messages-" in event["path"]
               for event in observer.events)
    observer.fault = None
    campaign.pack(directory / "packages", indexes=False)
    assert fingerprint(build / "vroom-quote") == code_before
    assert fingerprint(build / "CPackConfig.cmake") == config_before
    if not campaign.args.rocky:
        prefix = directory / "native-install"
        cache = directory / "native-install-cache"
        native(campaign, "empty prefix for native lock install", cache, "create", "--yes", "--quiet",
               "--prefix", prefix, "--offline", "--no-default-packages",
               "--override-channels", "--channel", campaign.channel, archives=[], indexes=False)
        native(campaign, "native install from lock", cache, "install", "--yes", "--quiet",
               "--prefix", prefix, "--override-channels", "--channel", campaign.channel,
               "--format", "conda-lock-v1", "--file", lock_path(campaign.locks, "package"),
               archives=PACKAGE, indexes=False)
    campaign.scope("cold package-only acquisition", "package", directory / "cold-package-envs",
                   cache=directory / "cold-package-cache", archives=PACKAGE, indexes=False)
    campaign.record(dict(label="cold package-only storage", cache=regular_bytes(directory / "cold-package-cache"),
                         prefixes=regular_bytes(directory / "cold-package-envs")))
    extracted = directory / "extracted"
    with tarfile.open(directory / "packages/vroom-demo.tar.gz") as archive:
        archive.extractall(extracted, filter="data")
    extracted /= "vroom-demo"
    campaign.check_install(extracted)
    for component in PACKAGE:
        rpm, = (extracted / "components").glob(f"{VROOM}{component}-*.rpm")
        original, = (build / "conda-envs").glob(f"package-*/share/vroom/{VROOM}{component}/rpms/*.rpm")
        assert fingerprint(rpm) == fingerprint(original)
        campaign.run("RPM metadata and payload " + component, "python3.12", ROOT / "demo/produce.py",
                     "verify-rpm", component, rpm, image=RPM_IMAGE)
    campaign.record(dict(label="TGZ staging", bytes=regular_bytes(extracted)))
    campaign.run("first coverage target", campaign.cmake, "--build", build, "--target", "coverage",
                 archives=COVERAGE, indexes=False)
    coverage = build / "coverage"
    assert 'id="vroom-coverage"' in (coverage / "index.html").read_text()
    assert json.loads((coverage / "summary.json").read_text())["line_percent"] == 100.0
    if campaign.args.rocky:
        records = campaign.locked_records(campaign.platform)
        build_string = "rhel8_0" if campaign.platform == "rhel8" else "rhel9_1"
        assert records["platform"]["url"].endswith(f"-{build_string}.conda")
    return code_before


def updates(campaign, repo):
    build = campaign.build
    lock = lock_path(campaign.locks, "build")
    baseline = lock.read_bytes()
    campaign.conda("deliberate compatible update", "lock", "--locks", campaign.locks,
                   "--static-version", "1.1.0", "build", cache=campaign.directory / "update-cache")
    assert campaign.locked_records("build")["static"]["version"] == "1.1.0"
    campaign.install(campaign.directory / "stale", failure="Conda lock changed")
    campaign.pack(campaign.directory / "stale", failure="Conda lock changed")
    campaign.configure("configure only after update", build)
    campaign.install(campaign.directory / "stale", failure="not built with")
    campaign.pack(campaign.directory / "stale", failure="not built with")
    campaign.build_app()
    campaign.check_execution(build / "vroom-quote", campaign.quote.replace("46", "53"))
    lock.write_bytes(baseline)
    campaign.build_app()
    campaign.check_execution(build / "vroom-quote")

    if not campaign.args.rocky:
        routes = repo / "routes.cpp"
        routes.write_text(routes.read_text().replace("? 2 : 5", "? 3 : 6"))
        revision = commit(repo, "Change synthetic route fee",
                          lambda *args, **kwargs: subprocess.run(
                              args, check=True, text=True, capture_output=True, **kwargs))
        campaign.configure("configure pinned Git revision update", build, f"-DVROOM_ROUTES_REVISION={revision}",
                           archives=[], indexes=False)
        campaign.build_app()
        campaign.check_execution(build / "vroom-quote", campaign.quote.replace("46", "47"))
        campaign.configure("restore pinned Git revision", build, f"-DVROOM_ROUTES_REVISION={BASE}",
                           archives=[], indexes=False)
        campaign.build_app()
        campaign.check_execution(build / "vroom-quote")


def main_campaign(args, directory):
    repo = seed_routes(directory / "git")
    with observe(args.channel) as (channel, observer):
        campaign = Campaign(args, directory, channel, observer)
        scopes = ["build", "test", "coverage", "install", "package"]
        if args.rocky:
            scopes.extend(("rhel8", "rhel9"))
        seed_cache = directory / "lock-cache"
        campaign.run("CMake version", campaign.cmake, "--version")
        for command in (("python3.12", "--version"), ("c++", "--version"), ("gcov", "--version"),
                        ("git", "--version"), (CONDA, "--version"), ("getconf", "GNU_LIBC_VERSION")):
            campaign.run("tool version", *command)
        campaign.conda("explicit lock exports", "lock", "--locks", campaign.locks,
                       *([] if args.local else ["--variant-from-archive"]), *scopes,
                       cache=seed_cache, host=True)
        with serve_git(repo.parent, REPOSITORY):
            workflow(campaign)
            variant_check(campaign)
            platform_lock_checks(campaign)
            if not args.rocky:
                fault_checks(campaign)
            updates(campaign, repo)
        try:
            if not args.local:
                compose("stop", "nexus")
            campaign.scope("offline locked recreation into a fresh prefix", "build", directory / "offline-prefix",
                           "--offline", archives=[], indexes=False)
            campaign.run("offline coverage target", campaign.cmake, "--build", campaign.build, "--target", "coverage",
                         offline=True, archives=[], indexes=False)
            offline_build = directory / "offline-build"
            source = campaign.build / "_deps/vroom_routes-src"
            campaign.configure("offline new configure with existing pinned Git source", offline_build,
                               f"-DFETCHCONTENT_SOURCE_DIR_VROOM_ROUTES={source}",
                               offline=True, archives=[], indexes=False)
            campaign.build_app(offline_build)
            campaign.check_execution(offline_build / "vroom-quote")
            campaign.install(directory / "offline-install", offline=True, archives=[], indexes=False)
            campaign.pack(directory / "offline-tgz", offline=True, archives=[], indexes=False)
        finally:
            if not args.local:
                compose("up", "-d", "nexus")
                wait_for_nexus()
    print("Conda acceptance passed.", flush=True)


if __name__ == "__main__":
    main()
