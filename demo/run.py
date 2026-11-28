#!/usr/bin/env python3
"""Seed the localhost Cargo demo and run its acceptance checks or a developer shell."""

import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from urllib.error import HTTPError

from produce import COMPONENTS, Producer, WORKLOAD

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from fixtures import commit, serve_git
from nexus import PROXY, observe_registry, request, start
from run import Campaign, cargo_config, cargo_workdir, sha

CONSUMER = "vroom-demo"
REPOSITORY = "vroom-cargo-demo"
REGISTRY_PATH = f"/repository/{REPOSITORY}"
REGISTRY_INDEX = f"sparse+{PROXY}{REGISTRY_PATH}/"
GIT_REPO = "vroom-demo-source"
PREFIX = "vroom-demo-"
VERSIONS = {
    "units": ("1.0.0",), "static": ("1.0.0", "1.1.0"), "shared": ("1.1.0",),
    "generator": ("1.0.0",), "cmake": ("1.0.0",), "googletest": ("1.16.0",),
    "test-data": ("1.0.0",), "gcovr": ("8.4.0",), "coverage-theme": ("1.0.0",),
    "runtime": ("1.0.0",), "rules": ("2.3.0",), "messages": ("4.1.0",),
    "rhel8": ("1.0.1",), "rhel9": ("1.0.1",),
}
BUILD = {"units", "static", "shared", "generator", "cmake"}
TEST = {"googletest", "test-data"}
COVERAGE = {"gcovr", "coverage-theme"}


def check_cargo_home(home):
    if home.is_symlink():
        raise RuntimeError(f"Unexpected symlink for demo Cargo home: {home}")
    legacy = home / "config"
    try:
        legacy.lstat()
    except FileNotFoundError:
        pass
    except OSError as error:
        raise RuntimeError(f"Cannot inspect demo Cargo configuration: {legacy}") from error
    else:
        raise RuntimeError(f"Unexpected demo Cargo configuration: {legacy}")

    config = home / "config.toml"
    try:
        if not stat.S_ISREG(config.lstat().st_mode):
            raise RuntimeError(f"Expected a regular demo Cargo configuration: {config}")
        settings = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Cannot read demo Cargo configuration: {config}") from error
    if settings != tomllib.loads(cargo_config(REGISTRY_INDEX)):
        raise RuntimeError(f"Unexpected demo Cargo settings in {config}; expected {REGISTRY_INDEX}")


class Demo(Campaign):
    def __init__(self, directory, services, proxy, token, reader, cmake, consumer):
        super().__init__(directory, services, proxy, token, reader, index=REGISTRY_INDEX)
        self.consumer = consumer
        self.manifest = self.consumer / "Cargo.toml"
        self.lock = self.consumer / "Cargo.lock"
        self.git_path = self.git_base / GIT_REPO
        self.producer = Producer(directory / "producer", self.run)
        self.cmake = cmake
        self.ctest = cmake.with_name("ctest")
        self.cpack = cmake.with_name("cpack")

    def cargo_env(self, home, token=None):
        check_cargo_home(home)
        return super().cargo_env(home, token)

    def git_up(self):
        self.git_server.enter_context(serve_git(self.git_base, GIT_REPO))

    def seed_git(self):
        shutil.copytree(WORKLOAD / "git", self.git_path)
        (self.git_path / "Cargo.toml").write_text(
            '[package]\nname = "vroom-demo-source"\nversion = "1.0.0"\nedition = "2021"\n'
            'publish = false\n\n[lib]\npath = "stub.rs"\n\n[dependencies]\n'
            'vroom-demo-units = { version = "1", registry = "vroom" }\n')
        shutil.copyfile(ROOT / "fixtures/unbuildable.rs", self.git_path / "stub.rs")
        self.run("git", "init", "--template=", "--object-format=sha1", "-b", "main", cwd=self.git_path)
        self.run("git", "config", "core.autocrlf", "false", cwd=self.git_path)
        self.run("git", "config", "core.filemode", "false", cwd=self.git_path)

        def git_run(*args, **kwargs):
            env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                       GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
            return self.run(*args, env=env, **kwargs)

        self.initial_commit = commit(self.git_path, "Shipment routes", git_run)
        self.git_up()

    def seed_registry(self, backend):
        for name, versions in VERSIONS.items():
            crate = PREFIX + name
            try:
                with request(f"{backend}/vr/oo/{crate}", token=self.token) as response:
                    present = {entry["vers"]: entry for entry in map(json.loads, response)}
            except HTTPError as error:
                if error.code != 404:
                    raise
                present = {}
            for version in versions:
                if version in present:
                    assert not present[version]["yanked"], present[version]
                    continue
                payload = self.producer.prepare(name, version)
                options = []
                if name in {"units", "static"}:
                    producer_manifest = payload / "Cargo.toml"
                    producer_manifest.write_text(
                        f'[package]\nname = "{crate}"\nversion = "{version}"\nedition = "2021"\n'
                        'publish = ["vroom"]\n\n[package.metadata.vroom]\ncmake = true\n'
                        + ('\n[dependencies]\nvroom-demo-units = { version = "1", registry = "vroom" }\n'
                           if name == "static" else ''))
                if name == "shared":
                    options.append("--tar")
                self.command("publish " + crate + " " + version, self.publish_home, sys.executable,
                             ROOT / "scripts/publish.py", payload, crate, version, "--registry", "vroom",
                             *options, archives=None, token=self.token)
                print(f"Published {crate} {version}", flush=True)

    def initialize_lock(self, home):
        if not self.lock.exists():
            # Resolve once against this immutable seed, then choose the documented baseline.
            try:
                self.command("initialize lock", home, "cargo", "generate-lockfile", stable=False)
                self.update(home, "1.0.0")
            except BaseException:
                self.lock.unlink(missing_ok=True)
                raise
        packages = self.locked_packages()
        assert any(pkg["name"] == "vroom-demo" for pkg in packages), (
            "Cargo.lock belongs to a different consumer. Move it aside before initializing the demo lock."
        )
        git = next(pkg for pkg in packages if pkg["name"] == GIT_REPO)
        assert git["source"].endswith("#" + self.initial_commit), git

    def command(self, label, home, *args, archives=(), error=None, token=None, stable=True, **environment):
        cwd = cargo_workdir(self.consumer)
        env = self.cargo_env(home, token)
        env.update(environment)
        lock_before = sha(self.lock_contents())
        offset = len(self.proxy.requests)
        started = time.monotonic()
        result = self.run(*args, cwd=cwd, env=env, check=False)
        self.proxy.finish_requests()
        requests = self.proxy.requests[offset:]
        lock_after = sha(self.lock_contents())
        elapsed = round(time.monotonic() - started, 3)
        self.log("checks.jsonl", {"label": label, "home": home.name, "exit": result.returncode,
                                 "seconds": elapsed, "lock_before": lock_before, "lock_after": lock_after,
                                 "requests": requests})
        output = result.stdout + result.stderr
        assert (result.returncode == 0 if error is None else result.returncode and error in output), (
            label, result.returncode, output
        )
        if archives is not None:
            actual = {req["package"].removeprefix(PREFIX) for req in requests if req["kind"] == "archive"}
            assert actual == set(archives), (label, actual, archives, requests)
        if stable:
            assert lock_after == lock_before, label
        return result, requests

    def metadata(self, label, home, features, **kwargs):
        result, requests = self.command(label, home, "cargo", "metadata", "--format-version", "1",
                                        "--locked", "--no-default-features", "--features", features, **kwargs)
        return (json.loads(result.stdout) if result.returncode == 0 else None), requests

    def update(self, home, version):
        self.command("update static to " + version, home, "cargo", "update",
                     "-p", PREFIX + "static", "--precise", version, stable=False)

    def configure(self, label, home, build, *options, **kwargs):
        self.command(label, home, self.cmake, "-S", self.consumer, "-B", build, "-G", "Unix Makefiles", *options, **kwargs)

    def build(self, home, build, **kwargs):
        self.command("build " + build.name, home, self.cmake, "--build", build, "--parallel", "4", **kwargs)

    def execute(self, binary, expected, *args):
        env = {key: value for key, value in os.environ.items()
               if key not in {"LD_LIBRARY_PATH", "LD_PRELOAD"}}
        assert self.run(binary, *args, env=env).stdout.strip() == expected

    def install(self, home, build, destination, **kwargs):
        self.command("install " + build.name, home, self.cmake, "--install", build, "--prefix", destination, **kwargs)

    def pack(self, home, build, destination, **kwargs):
        return self.command("CPack " + build.name, home, self.cpack, "--config", build / "CPackConfig.cmake",
                            "-B", destination, **kwargs)

    def validate_install(self, root, expected):
        assert (root / "lib/libvroom_fees.so").readlink() == Path("libvroom_fees.so.1")
        assert (root / "lib/libvroom_fees.so.1").readlink() == Path("libvroom_fees.so.1.0")
        assert (root / "lib/libvroom_fees.so.1.0").is_file()
        assert not (root / "include").exists(), "Dependency install rules leaked"
        binary = root / "bin/vroom-quote"
        loaded = self.run("ldd", binary, env={}).stdout
        assert any("libvroom_fees.so.1 => " in line and str(root / "bin/../lib") in line
                   for line in loaded.splitlines()), loaded
        self.execute(binary, expected + " currency=credits", "--installed")

    def validate_graph(self, metadata):
        packages = {pkg["name"]: pkg for pkg in metadata["packages"]}
        assert set(packages) == {CONSUMER, GIT_REPO} | {PREFIX + name for name in BUILD}
        graph = {node["id"]: node["dependencies"] for node in metadata["resolve"]["nodes"]}
        units = packages[PREFIX + "units"]["id"]
        for name in (GIT_REPO, PREFIX + "static"):
            assert graph[packages[name]["id"]] == [units]
        assert packages[PREFIX + "shared"]["version"] in VERSIONS["shared"]
        assert packages[GIT_REPO]["source"].endswith("#" + self.initial_commit)


def rpm_paths(home):
    return {name: next(home.glob(f"registry/src/*/{PREFIX}{name}-{version}/rpms/*.rpm"))
            for name, (version, _) in COMPONENTS.items()}


def snapshot(build):
    return {name: (sha((build / name).read_bytes()), (build / name).stat().st_mtime_ns)
            for name in ("CMakeCache.txt", "cargo-metadata.json", "CMakeFiles/Makefile.cmake",
                         "vroom-quote", "vroom-quote.cargo-inputs", "quote-test")}


def verify_checksums(demo, home):
    locked = {f'{pkg["name"]}-{pkg["version"]}': pkg["checksum"]
              for pkg in demo.locked_packages() if "checksum" in pkg}
    archives = list(home.glob("registry/cache/*/*.crate"))
    assert archives
    for archive in archives:
        assert sha(archive.read_bytes()) == locked[archive.stem], archive
    demo.log("checks.jsonl", {"home": home.name, "crate_bytes": sum(path.stat().st_size for path in archives),
                              "verified_crate_count": len(archives)})


def acceptance(demo):
    directory = demo.directory
    default = directory / "build"
    tested = directory / "build-test"
    default_home = demo.home("default")
    test_home = demo.home("test")
    base = "quote=46 platform="
    baseline = demo.lock_contents()

    with demo.proxy.block("archive", PREFIX + "messages"):
        demo.configure("cold default configure", default_home, default, archives=BUILD)
        demo.build(default_home, default)
        demo.execute(default / "vroom-quote", base + "host")
        metadata, _ = demo.metadata("locked build graph", default_home, "build")
        demo.validate_graph(metadata)
        demo.command("cargo tree", default_home, "cargo", "tree", "--locked")

        demo.configure("cold test configure", test_home, tested, "-DBUILD_TESTING=ON",
                       "-DENABLE_COVERAGE=ON", "-DVROOM_PLATFORM=rhel8", archives=BUILD | TEST | {"rhel8"})
        demo.build(test_home, tested)
        demo.execute(tested / "vroom-quote", base + "rhel8")
        output, _ = demo.command("CTest", test_home, demo.ctest, "--test-dir", tested, "--output-on-failure")
        assert "Quote.MatchesPublishedExamples" in output.stdout

        install_tree = directory / "installed"
        demo.install(default_home, default, install_tree, archives={"runtime"})
        demo.validate_install(install_tree, base + "host")
        staged = directory / "destdir"
        demo.install(default_home, default, "/opt/vroom-demo", DESTDIR=str(staged))
        demo.validate_install(staged / "opt/vroom-demo", base + "host")

        test_install = directory / "test-install"
        demo.install(test_home, tested, test_install, archives={"runtime"})
        demo.validate_install(test_install, base + "rhel8")
        before = snapshot(tested)
        packages = directory / "packages"
        _, requests = demo.pack(test_home, tested, packages, archives=None, error=PREFIX + "messages")
        assert {req["package"] for req in requests if req["kind"] == "archive"} <= {
            PREFIX + name for name in COMPONENTS
        }, requests
        assert any(req["package"] == PREFIX + "messages" and req["injected"] for req in requests), requests
        assert not list(packages.glob("*.tar.gz"))
        assert snapshot(tested) == before

    missing = {name for name, (version, _) in COMPONENTS.items()
               if not list(test_home.glob(f"registry/cache/*/{PREFIX}{name}-{version}.crate"))}
    assert "messages" in missing
    demo.pack(test_home, tested, packages, archives=missing)
    assert snapshot(tested) == before
    cold_pack = demo.home("cold-cpack")
    demo.pack(cold_pack, tested, directory / "cold-packages", archives={"runtime", *COMPONENTS})
    assert snapshot(tested) == before
    extracted = directory / "distribution"
    with tarfile.open(packages / "vroom-demo.tar.gz") as tar:
        tar.extractall(extracted, filter="data")
    tree, = extracted.iterdir()
    demo.validate_install(tree, base + "rhel8")
    rpms = rpm_paths(test_home)
    assert {path.name for path in (tree / "components").iterdir()} == {rpm.name for rpm in rpms.values()}
    for name, rpm in rpms.items():
        packaged = tree / "components" / rpm.name
        assert sha(packaged.read_bytes()) == sha(rpm.read_bytes())
        demo.producer.verify_rpm(name, packaged)

    demo.command("coverage target", test_home, demo.cmake, "--build", tested, "--target", "coverage",
                 archives=COVERAGE)
    report = tested / "coverage/index.html"
    summary = json.loads((tested / "coverage/summary.json").read_text())
    assert 'id="vroom-coverage"' in report.read_text()
    assert summary["line_covered"] == summary["line_total"] > 0, summary

    package_home = demo.home("package-only")
    meta, requests = demo.metadata("cold package-only metadata", package_home, "package", archives=COMPONENTS)
    assert {p["name"] for p in meta["packages"]} == {CONSUMER, *(PREFIX + name for name in COMPONENTS)}
    assert {r["package"] for r in requests if r["kind"] == "index"} == {PREFIX + name for name in VERSIONS}
    assert any(package_home.glob("git/checkouts/*/*/Cargo.toml")), "Cold package scope needs Git"
    verify_checksums(demo, package_home)

    with demo.proxy.block("index", PREFIX + "messages"):
        _, requests = demo.metadata("cold build with inactive index outage", demo.home("index-outage"),
                                    "build", archives=None, error=PREFIX + "messages")
        assert any(r["kind"] == "index" and r["injected"] for r in requests), requests

    demo.git_down()
    try:
        demo.metadata("cold package-only with Git stopped", demo.home("git-outage"), "package",
                      archives=None, error=f":18083/{GIT_REPO}")
        verify_checksums(demo, test_home)
        with demo.nexus_down():
            offline = {"CARGO_NET_OFFLINE": "true"}
            _, requests = demo.metadata("offline package", test_home, "package", **offline)
            assert not requests
            offline_build = directory / "offline"
            demo.configure("offline cold build directory", test_home, offline_build, "-DVROOM_PLATFORM=rhel8",
                           **offline)
            demo.build(test_home, offline_build, **offline)
            demo.execute(offline_build / "vroom-quote", base + "rhel8")
            demo.install(test_home, offline_build, directory / "offline-install", **offline)
            _, requests = demo.pack(test_home, offline_build, directory / "offline-packages", **offline)
            assert not requests
    finally:
        demo.git_up()

    restarted = demo.home("restart-cold")
    all_features = "build,test,coverage,install,package,rhel8,rhel9"
    demo.metadata("cold locked graph after service restart", restarted, all_features, archives=VERSIONS)
    verify_checksums(demo, restarted)
    other = directory / "build-rhel9"
    # RHEL 9 selection also gets its own cold cache to distinguish the two archive sets.
    other_home = demo.home("rhel9")
    demo.configure("cold RHEL 9 configure", other_home, other, "-DVROOM_PLATFORM=rhel9", archives=BUILD | {"rhel9"})
    demo.build(other_home, other)
    demo.execute(other / "vroom-quote", base + "rhel9")
    demo.configure("reject simultaneous platform selection", other_home, other, "-DVROOM_PLATFORM=rhel8;rhel9",
                   error="Choose one VROOM_PLATFORM")
    demo.command("reject both Cargo variants", restarted, sys.executable, ROOT / "scripts/download.py",
                 "--features", "rhel8,rhel9", "--exclusive", PREFIX + "rhel8", PREFIX + "rhel9",
                 error="Mutually exclusive")

    demo.update(default_home, "1.1.0")
    assert demo.package_versions(PREFIX + "static") == {"1.1.0"}
    assert demo.lock_contents() != baseline
    stale = "changed since configuration"
    demo.install(default_home, default, directory / "stale", error=stale)
    demo.pack(default_home, default, directory / "stale-packages", error=stale)
    demo.build(default_home, default, archives={"static"})
    demo.execute(default / "vroom-quote", "quote=53 platform=host")

    demo.lock.write_bytes(baseline)
    demo.configure("configure restored baseline without linking", default_home, default)
    stale = "not built with the configured Cargo inputs"
    demo.install(default_home, default, directory / "stale", error=stale)
    demo.pack(default_home, default, directory / "stale-packages", error=stale)
    assert not (directory / "stale").exists()
    demo.build(default_home, default)
    demo.validate_install(install_tree, base + "host")
    demo.execute(default / "vroom-quote", base + "host")
    assert demo.lock_contents() == baseline

    # Rebuilding a matching semantic version is insufficient to restore the locked seed.
    rebuilt = demo.producer.rpm("rules", directory / "rebuilt")
    original = rpms["rules"]
    assert sha(rebuilt.read_bytes()) != sha(original.read_bytes())
    demo.log("checks.jsonl", {"label": "same-version RPM rebuild", "published_rpm": sha(original.read_bytes()),
                              "rebuilt_rpm": sha(rebuilt.read_bytes())})
    demo.log("checks.jsonl", {"lock": sha(baseline),
                              "default_cache_bytes_after_update": sum(path.stat().st_size for path in default_home.rglob("*")
                                                            if path.is_file()),
                              "staged_shared_bytes": sum(path.stat().st_size for path in default.glob("shared/**/*")
                                                         if path.is_file() and not path.is_symlink())})
    print("Pass 3 acceptance passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", action="store_true", help="open a shell at the top-level consumer")
    parser.add_argument("--initialize-lock", action="store_true",
                        help="explicitly generate the top-level lock for this Nexus seed if missing")
    parser.add_argument("--cmake", type=Path, default=Path(shutil.which("cmake") or "cmake"))
    args = parser.parse_args()
    if args.initialize_lock and not args.shell:
        parser.error("--initialize-lock is for the developer shell")
    cmake = args.cmake.absolute()
    os.chdir(ROOT)
    try:
        cargo_workdir(ROOT)
        work = ROOT / ".pass3"
        work.mkdir(mode=0o700, exist_ok=True)
        work = cargo_workdir(work)
    except RuntimeError as error:
        parser.exit(1, f"Setup blocked: {error}\n")

    with (work / "run.lock").open("w") as guard, ExitStack() as services:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        directory = Path(tempfile.mkdtemp(prefix="demo-", dir=work))
        print(f"Evidence directory: {os.path.relpath(directory, ROOT)}", flush=True)
        consumer = ROOT if args.shell else directory / "consumer"
        if not args.shell:
            consumer.mkdir()
            for name in ("Cargo.toml", "CMakeLists.txt", "cmake", "demo", "fixtures", "scripts"):
                source = ROOT / name
                if source.is_dir():
                    shutil.copytree(source, consumer / name, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    shutil.copy2(source, consumer / name)
        home = work / "cargo"
        try:
            consumer = cargo_workdir(consumer)
            if args.shell and (home.exists() or home.is_symlink()):
                check_cargo_home(home)
        except RuntimeError as error:
            parser.exit(1, f"Setup blocked: {error}\n")

        reader_user = f"{REPOSITORY}-reader-{secrets.token_hex(6)}"
        version, backend, token, reader = start(REPOSITORY, reuse=True, reader_user=reader_user)
        if reader:
            def remove_reader():
                with request(f"/service/rest/v1/security/users/{reader_user}", method="DELETE", token=token):
                    pass

            services.callback(remove_reader)
        proxy = services.enter_context(observe_registry(backend, REGISTRY_PATH))
        demo = Demo(directory, services, proxy, token, reader, cmake, consumer)
        demo.log("commands.jsonl", {"nexus": version, "registry": REGISTRY_INDEX, "backend": backend})
        for command in (("cargo", "-V"), ("python3.12", "-V"), ("git", "--version"), ("g++", "--version"),
                        ("uv", "--version"), ("gcov", "--version"), (cmake, "--version"),
                        ("cat", "/etc/os-release"), ("ldd", "--version"), ("docker", "compose", "version")):
            demo.run(*command)
        demo.seed_git()
        demo.seed_registry(backend)
        if args.shell:
            if not home.exists():
                demo.home("developer").rename(home)
            if not demo.lock.exists() and not args.initialize_lock:
                parser.error("Cargo.lock is missing. Start the shell with --initialize-lock for this Nexus seed.")
            demo.initialize_lock(home)
            print("Cargo registry and Git fixture are ready while this shell is open.", flush=True)
            return subprocess.call([os.environ.get("SHELL", "/bin/bash"), "-i"],
                                   cwd=cargo_workdir(consumer), env=demo.cargo_env(home))
        demo.initialize_lock(demo.home("lock"))
        acceptance(demo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
