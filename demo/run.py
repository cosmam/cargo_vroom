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

from produce import COMPONENTS, ROCKY, WORKLOAD

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from fixtures import commit, serve_git
from nexus import PROXY, observe_registry, request, start
from run import Campaign, cargo_config, cargo_workdir, sha

CONSUMER = "vroom-demo"
REPOSITORY = "vroom-cargo-demo-final"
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
    def __init__(self, directory, services, proxy, token, reader, cmake, consumer, major=None):
        super().__init__(directory, services, proxy, token, reader, index=REGISTRY_INDEX)
        self.consumer = consumer
        self.manifest = consumer / "Cargo.toml"
        self.lock = consumer / "Cargo.lock"
        self.git_path = self.git_base / GIT_REPO
        self.major = major
        self.images = set()
        self.cmake = Path("/usr/local/bin/cmake") if major else cmake
        self.ctest = self.cmake.with_name("ctest")
        self.cpack = self.cmake.with_name("cpack")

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

    def rocky_run(self, major, *args, cwd=None, env=None, network="none", **kwargs):
        image = f"cargo-vroom-pass4:rocky{major}"
        if major not in self.images:
            self.run("docker", "build", "--platform", "linux/amd64", "--build-arg", f"BASE={ROCKY[major]}",
                     "-t", image, "-f", WORKLOAD / "Dockerfile", WORKLOAD, timeout=900)
            self.run("docker", "image", "inspect", "--format", "{{.Id}} {{.Architecture}}", image)
            self.images.add(major)
        # Pass only the read credential and Cargo settings by name. Docker command logs
        # and image history therefore contain no credential value.
        forwarded = [flag for key in ("CARGO_HOME", "CARGO_TERM_COLOR", "CARGO_REGISTRIES_VROOM_TOKEN",
                                      "CARGO_NET_OFFLINE", "NO_PROXY", "DESTDIR")
                     if env and key in env for flag in ("--env", key)]
        return self.run(
            "docker", "run", "--rm", "--platform", "linux/amd64", "--network", network,
            "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp", *forwarded,
            "--volume", f"{self.directory}:{self.directory}", "--volume", f"{ROOT / 'demo'}:/demo:ro",
            "--workdir", cwd or self.directory, image, *args, env=env, **kwargs)

    def consumer_run(self, *args, **kwargs):
        if self.major:
            return self.rocky_run(self.major, *args, network="host", **kwargs)
        return self.run(*args, **kwargs)

    def produce(self, directory, packages):
        directory.mkdir()
        self.rocky_run(8, "python3.12", "/demo/produce.py", "prepare", directory,
                       *(f"{name}@{version}" for name, version in packages), network="bridge", timeout=600)

    def seed_registry(self, backend):
        missing = []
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
                else:
                    missing.append((name, version))
        if not missing:
            return
        producer = self.directory / "producer"
        self.produce(producer, missing)
        for name, version in missing:
            crate = PREFIX + name
            payload = producer / f"{name}-{version}"
            if name in {"units", "static"}:
                (payload / "Cargo.toml").write_text(
                    f'[package]\nname = "{crate}"\nversion = "{version}"\nedition = "2021"\n'
                    'publish = ["vroom"]\n\n[package.metadata.vroom]\ncmake = true\n'
                    + ('\n[dependencies]\nvroom-demo-units = { version = "1", registry = "vroom" }\n'
                       if name == "static" else ''))
            options = ["--tar"] if name == "shared" else []
            _, requests = self.command("publish " + crate + " " + version, self.publish_home, sys.executable,
                                       ROOT / "scripts/publish.py", payload, crate, version, "--registry", "vroom",
                                       *options, archives=None, token=self.token)
            assert any(req["kind"] == "publish" and req["status"] == 200 for req in requests), requests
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
        git = next((pkg for pkg in packages if pkg["name"] == GIT_REPO), None)
        if (not any(pkg["name"] == CONSUMER for pkg in packages)
                or any(pkg["source"] != REGISTRY_INDEX for pkg in packages if "checksum" in pkg)
                or not git or not git["source"].endswith("#" + self.initial_commit)):
            raise RuntimeError(
                "Cargo.lock belongs to a different demo seed or Git fixture. "
                "Keep it with its seed and initialize a new lock."
            )

    def command(self, label, home, *args, archives=(), error=None, token=None, stable=True, **environment):
        cwd = cargo_workdir(self.consumer)
        env = self.cargo_env(home, token)
        env.update(environment)
        lock_before = sha(self.lock_contents())
        offset = len(self.proxy.requests)
        started = time.monotonic()
        run = self.run if token else self.consumer_run
        result = run(*args, cwd=cwd, env=env, check=False)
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
        assert self.consumer_run(binary, *args, env=env).stdout.strip() == expected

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
        loaded = self.consumer_run("ldd", binary, env={}).stdout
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
        source = home / "registry/src" / archive.parent.name
        with tarfile.open(archive, "r:gz") as crate:
            for member in crate:
                if member.isfile():
                    cached = source / member.name
                    with crate.extractfile(member) as original:
                        assert cached.read_bytes() == original.read(), cached
                    assert cached.stat().st_mode & 0o111 == member.mode & 0o111, cached
    demo.log("checks.jsonl", {"home": home.name, "crate_bytes": sum(path.stat().st_size for path in archives),
                              "verified_crate_count": len(archives)})


def coverage(demo, home, build, **kwargs):
    demo.command("coverage target", home, demo.cmake, "--build", build, "--target", "coverage", **kwargs)
    assert 'id="vroom-coverage"' in (build / "coverage/index.html").read_text()
    summary = json.loads((build / "coverage/summary.json").read_text())
    assert summary["line_covered"] == summary["line_total"] > 0, summary


def cache_snapshot(home):
    return {path: (sha(path.read_bytes()), path.stat().st_mode, path.stat().st_mtime_ns)
            for folder in (home / "registry/src", home / "git/checkouts")
            for path in folder.rglob("*") if path.is_file() and path.name != ".cargo-ok"}


def inspect_payloads(demo, home, build):
    acquired = home / "registry/src"
    static, = acquired.glob("*/vroom-demo-static-*/lib/*.a")
    generator, = acquired.glob("*/vroom-demo-generator-*/bin/generate-policy")
    shared, = build.glob("_cargo/*/payload/*/lib/libvroom_fees.so.1.0")
    python, = acquired.glob("*/vroom-demo-gcovr-*/python")
    extensions = sorted(python.rglob("*.so"))
    assert any("lxml" in item.parts for item in extensions)
    demo.consumer_run("readelf", "-h", "-sW", static)
    for payload in (generator, shared, *extensions, build / "vroom-quote"):
        demo.consumer_run("readelf", "-dW", "-VW", payload)
        linked = demo.consumer_run("ldd", payload).stdout
        assert "not found" not in linked, (payload, linked)


def regular_bytes(paths):
    return sum(path.stat().st_size for path in paths if path.is_file() and not path.is_symlink())


def acceptance(demo):
    directory = demo.directory
    default = directory / "build"
    tested = directory / "build-test"
    default_home = demo.home("default")
    test_home = demo.home("test")
    native = f"rhel{demo.major}" if demo.major else "host"
    default_archives = BUILD | ({native} if demo.major else set())
    variant = native if demo.major else "rhel8"
    test_options = ["-DBUILD_TESTING=ON", "-DENABLE_COVERAGE=ON"]
    if not demo.major:
        test_options.append(f"-DVROOM_PLATFORM={variant}")
    base = "quote=46 platform="
    baseline = demo.lock_contents()

    with demo.proxy.block("archive", PREFIX + "messages"):
        demo.configure("cold default configure", default_home, default, archives=default_archives)
        demo.log("checks.jsonl", {"label": "cold default sizes",
                                  "cache_bytes": regular_bytes(default_home.rglob("*")),
                                  "staged_shared_bytes": regular_bytes(default.glob("_cargo/*/payload/**/*"))})
        demo.build(default_home, default)
        demo.execute(default / "vroom-quote", base + native)
        metadata, _ = demo.metadata("locked build graph", default_home, "build")
        demo.validate_graph(metadata)
        demo.command("cargo tree", default_home, "cargo", "tree", "--locked")

        demo.configure("cold test configure", test_home, tested, *test_options,
                       archives=BUILD | TEST | {variant})
        demo.build(test_home, tested)
        demo.execute(tested / "vroom-quote", base + variant)
        output, _ = demo.command("CTest", test_home, demo.ctest, "--test-dir", tested, "--output-on-failure")
        assert "Quote.MatchesPublishedExamples" in output.stdout

        install_tree = directory / "installed"
        demo.install(default_home, default, install_tree, archives={"runtime"})
        demo.validate_install(install_tree, base + native)
        staged = directory / "destdir"
        demo.install(default_home, default, "/opt/vroom-demo", DESTDIR=str(staged))
        demo.validate_install(staged / "opt/vroom-demo", base + native)

        test_install = directory / "test-install"
        demo.install(test_home, tested, test_install, archives={"runtime"})
        demo.validate_install(test_install, base + variant)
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
    demo.validate_install(tree, base + variant)
    rpms = rpm_paths(test_home)
    assert {path.name for path in (tree / "components").iterdir()} == {rpm.name for rpm in rpms.values()}
    for name, rpm in rpms.items():
        packaged = tree / "components" / rpm.name
        assert sha(packaged.read_bytes()) == sha(rpm.read_bytes())
        demo.rocky_run(demo.major or 8, "python3.12", "/demo/produce.py", "verify-rpm", name, packaged)

    coverage(demo, test_home, tested, archives=COVERAGE)
    inspect_payloads(demo, test_home, tested)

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

    cached_before = cache_snapshot(test_home)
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
            demo.configure("offline cold build directory", test_home, offline_build, *test_options, **offline)
            demo.build(test_home, offline_build, **offline)
            coverage(demo, test_home, offline_build, **offline)
            demo.execute(offline_build / "vroom-quote", base + variant)
            demo.install(test_home, offline_build, directory / "offline-install", **offline)
            _, requests = demo.pack(test_home, offline_build, directory / "offline-packages", **offline)
            assert not requests
    finally:
        demo.git_up()

    assert cache_snapshot(test_home) == cached_before, "Warm replay modified acquired dependency files"

    restarted = demo.home("restart-cold")
    all_features = "build,test,coverage,install,package,rhel8,rhel9"
    demo.metadata("cold locked graph after service restart", restarted, all_features, archives=VERSIONS)
    verify_checksums(demo, restarted)
    other_variant = "rhel8" if variant == "rhel9" else "rhel9"
    other = directory / f"build-{other_variant}"
    other_home = demo.home(other_variant)
    demo.configure(f"cold {other_variant} configure", other_home, other, f"-DVROOM_PLATFORM={other_variant}",
                   archives=BUILD | {other_variant})
    demo.build(other_home, other)
    demo.execute(other / "vroom-quote", base + other_variant)
    demo.configure("reject unknown platform", other_home, other, "-DVROOM_PLATFORM=unknown",
                   error="Choose one VROOM_PLATFORM")
    demo.configure("reject simultaneous platform selection", other_home, other, "-DVROOM_PLATFORM=rhel8;rhel9",
                   error="Choose one VROOM_PLATFORM")
    demo.command("reject both Cargo variants", restarted, "python3.12", demo.consumer / "scripts/download.py",
                 "--features", "rhel8,rhel9", "--exclusive", PREFIX + "rhel8", PREFIX + "rhel9",
                 error="Mutually exclusive")

    demo.update(default_home, "1.1.0")
    assert demo.package_versions(PREFIX + "static") == {"1.1.0"}
    assert demo.lock_contents() != baseline
    stale = "changed since configuration"
    demo.install(default_home, default, directory / "stale", error=stale)
    demo.pack(default_home, default, directory / "stale-packages", error=stale)
    demo.build(default_home, default, archives={"static"})
    demo.execute(default / "vroom-quote", f"quote=53 platform={native}")

    demo.lock.write_bytes(baseline)
    demo.configure("configure restored baseline without linking", default_home, default)
    stale = "not built with the configured Cargo inputs"
    demo.install(default_home, default, directory / "stale", error=stale)
    demo.pack(default_home, default, directory / "stale-packages", error=stale)
    assert not (directory / "stale").exists()
    demo.build(default_home, default)
    demo.validate_install(install_tree, base + native)
    demo.execute(default / "vroom-quote", base + native)
    assert demo.lock_contents() == baseline

    # Rebuilding a matching semantic version is insufficient to restore the locked seed.
    demo.produce(directory / "rebuilt", [("rules", COMPONENTS["rules"][0])])
    rebuilt, = (directory / "rebuilt").glob("rules-*/rpms/*.rpm")
    original = rpms["rules"]
    assert sha(rebuilt.read_bytes()) != sha(original.read_bytes())
    demo.log("checks.jsonl", {"label": "same-version RPM rebuild", "published_rpm": sha(original.read_bytes()),
                              "rebuilt_rpm": sha(rebuilt.read_bytes())})
    demo.log("checks.jsonl", {"lock": sha(baseline), "git_commit": demo.initial_commit})
    print(f"Pass 4 acceptance passed ({native}, {demo.cmake})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", action="store_true", help="open a shell at the top-level consumer")
    parser.add_argument("--initialize-lock", action="store_true",
                        help="explicitly generate the top-level lock for this Nexus seed if missing")
    tools = parser.add_mutually_exclusive_group()
    tools.add_argument("--rocky", type=int, choices=ROCKY, help="test inside the pinned Rocky Linux image")
    tools.add_argument("--cmake", type=Path, default=Path(shutil.which("cmake") or "cmake"))
    args = parser.parse_args()
    if args.initialize_lock and not args.shell:
        parser.error("--initialize-lock is for the developer shell")
    if args.shell and args.rocky:
        parser.error("--rocky runs the acceptance campaign")
    cmake = args.cmake.absolute()
    os.chdir(ROOT)
    try:
        cargo_workdir(ROOT)
        work = ROOT / ".pass4"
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

        if args.shell and not args.initialize_lock and not (consumer / "Cargo.lock").exists():
            parser.error("Cargo.lock is missing. Use --shell --initialize-lock for this Nexus seed.")

        reader_user = f"{REPOSITORY}-reader-{secrets.token_hex(6)}"
        version, backend, token, reader = start(REPOSITORY, reuse=True, reader_user=reader_user)
        if reader:
            def remove_reader():
                with request(f"/service/rest/v1/security/users/{reader_user}", method="DELETE", token=token):
                    pass

            services.callback(remove_reader)
        proxy = services.enter_context(observe_registry(backend, REGISTRY_PATH))
        demo = Demo(directory, services, proxy, token, reader, cmake, consumer, args.rocky)
        demo.log("commands.jsonl", {"nexus": version, "registry": REGISTRY_INDEX, "backend": backend})
        demo.run("docker", "version", "--format", "{{.Client.Version}} {{.Server.Version}}")
        demo.run("docker", "compose", "version")
        for command in (("uname", "-m"), ("cargo", "-V"), ("rustc", "-vV"), ("python3.12", "-VV"), ("git", "--version"),
                        ("g++", "--version"), ("gcov", "--version"), (demo.cmake, "--version"),
                        (demo.ctest, "--version"), (demo.cpack, "--version"),
                        ("cat", "/etc/os-release"), ("ldd", "--version"), ("readelf", "--version")):
            demo.consumer_run(*command)
        if demo.major:
            demo.consumer_run("rpm", "-q", "rocky-release", "glibc", "gcc", "libstdc++", "python3.12",
                              "python3.12-libs", "python3.12-pip", "rpm", "binutils", "git")
        else:
            demo.run("dpkg-query", "-W", "libc6", "libstdc++6", "python3.12", "binutils")
        demo.seed_git()
        demo.seed_registry(backend)
        if args.shell:
            if not home.exists():
                demo.home("developer").rename(home)
            try:
                demo.initialize_lock(home)
            except RuntimeError as error:
                parser.exit(1, f"Setup blocked: {error}\n")
            print("Cargo registry and Git fixture are ready while this shell is open.", flush=True)
            return subprocess.call(["/bin/bash", "--noprofile", "--norc", "-i"],
                                   cwd=cargo_workdir(consumer), env=demo.cargo_env(home))
        demo.initialize_lock(demo.home("lock"))
        acceptance(demo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
