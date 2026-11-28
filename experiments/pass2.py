#!/usr/bin/env python3
"""Exercise the reusable helpers with real Cargo, Nexus, CMake and CPack."""

import argparse
from contextlib import ExitStack
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from fixtures import create_git, make_package
from nexus import PROXY, observe_registry, start
from run import BASE_PACKAGES, FIXTURE_MANIFEST, ROOT, Campaign, cargo_workdir, sha

PUBLISH, DOWNLOAD, UNPACK = (ROOT / "scripts" / f"{name}.py"
                             for name in ("publish", "download", "unpack"))


class Smoke:
    def __init__(self, campaign, consumer):
        self.campaign = campaign
        self.directory = campaign.directory
        self.consumer = cargo_workdir(consumer)
        self.manifest = self.consumer / "Cargo.toml"
        self.lock = self.consumer / "Cargo.lock"
        self.proxy = campaign.proxy
        self.run = campaign.run

    def command(self, home, *args, archives=(), error=None, token=None, **environment):
        env = self.campaign.cargo_env(home, token)
        env.update(environment)
        start_at = len(self.proxy.requests)
        result = self.run(*args, cwd=self.consumer, env=env, check=False)
        self.proxy.finish_requests()
        requests = self.proxy.requests[start_at:]
        self.campaign.log("checks.jsonl", {"command": list(map(str, args)), "home": home.name,
                                           "exit": result.returncode, "requests": requests})
        output = result.stdout + result.stderr
        if error is None:
            assert result.returncode == 0, output
        else:
            assert result.returncode != 0 and error in output, output
        if archives is not None:
            requested = {req["package"].removeprefix("vroom-") for req in requests
                         if req["kind"] == "archive"}
            assert requested == set(archives), requests
        return result

    def publish(self, name, version):
        crate = make_package(self.directory / "producer", name, version, self.run)
        payload, options = crate, []
        manifest = crate / "Cargo.toml"
        if name == "tool":
            manifest.unlink()
            (crate / "stub.rs").unlink()
            (crate / ".tool-marker").write_text("Unlisted hidden file in prepared payload\n")
            (crate / "CMakeLists.txt").write_text('message(FATAL_ERROR "Tool CMakeLists must stay inert")\n')
        elif name == "shared":
            payload = crate / "distribution"
            shutil.copytree(crate / "lib", payload / "lib", symlinks=True)
            manifest.write_text("\n".join(
                'include = ["stub.rs", "payload.tar"]' if line.startswith("include = ") else line
                for line in manifest.read_text().splitlines()
            ) + "\n")
            options = ["--manifest", manifest, "--tar"]
        elif name == "common":
            # Pass 2 builds a real transitive library. Keep the Pass 1 fixtures separate.
            (crate / "CMakeLists.txt").write_text("add_library(vroom_common STATIC common.cpp)\n")
            adjustment = int(version == "1.2.0")
            (crate / "common.cpp").write_text(f"int vroom_adjustment() {{ return {adjustment}; }}\n")
            manifest.write_text(manifest.read_text().replace(
                'include = [', 'include = ["CMakeLists.txt", "common.cpp", '
            ))
        elif name == "native" or name.startswith("platform-"):
            cmake = crate / "CMakeLists.txt"
            target = "vroom_native" if name == "native" else "vroom_variant"
            cmake.write_text(cmake.read_text().replace("vroom_native", target) +
                             'if(NOT TARGET vroom_common)\n'
                             '    message(FATAL_ERROR "vroom_common must be integrated first")\n'
                             'endif()\n'
                             f'target_link_libraries({target} INTERFACE vroom_common)\n')
        if name in {"common", "native"}:
            with manifest.open("a") as f:
                f.write("\n[package.metadata.vroom]\ncmake = true\n")

        before = self.snapshot(payload)
        request_start = len(self.proxy.requests)
        self.command(self.campaign.publish_home, sys.executable, PUBLISH, payload,
                     f"vroom-{name}", version, "--registry", "vroom", *options,
                     token=self.campaign.token)
        assert self.snapshot(payload) == before
        request = self.proxy.requests[request_start:]
        assert any(item["kind"] == "publish" and item["status"] == 200 for item in request), request
        self.campaign.packages[(name, version)] = crate

    @staticmethod
    def snapshot(root):
        return {path.relative_to(root): (path.readlink() if path.is_symlink()
                                       else (sha(path.read_bytes()), path.stat().st_mode))
                for path in root.rglob("*") if path.is_file() or path.is_symlink()}

    def download(self, home, *args, **kwargs):
        return self.command(home, sys.executable, DOWNLOAD, *args, **kwargs)

    def path(self, home, metadata, name):
        result = self.download(home, "--from-metadata", metadata, "--package", name)
        return Path(result.stdout.strip())

    def locked(self):
        assert self.lock.read_bytes() == self.baseline, "Cargo.lock changed during locked acquisition"

    def bootstrap(self):
        for name, version in BASE_PACKAGES:
            self.publish(name, version)

        def git_run(*args, **kwargs):
            env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                       GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
            return self.run(*args, env=env, **kwargs)

        self.revision = create_git(self.campaign.git_path, git_run)
        self.campaign.git_up()
        self.manifest_home = self.campaign.home("lock")
        self.command(self.manifest_home, "cargo", "generate-lockfile")
        self.baseline = self.lock.read_bytes()
        self.campaign.log("checks.jsonl", {"lock_sha256": sha(self.baseline), "git": self.revision})

    def native(self, cmake, platform, testing):
        cpack, ctest = (cmake.with_name(name) for name in ("cpack", "ctest"))
        home = self.campaign.home(f"native-{platform}")
        build = self.directory / f"build-{platform}"
        for program in (cmake, cpack, ctest):
            self.command(home, program, "--version")
        expected = ("common", "native", "platform-" + platform) + (("tool",) if testing else ())
        options = ("-DBUILD_TESTING=ON",) if testing else ()
        with self.proxy.block("archive", "vroom-package"):
            self.command(home, cmake, "-S", self.consumer / "smoke/pass2", "-B", build,
                         f"-DVROOM_PLATFORM={platform}", *options, archives=expected)
            self.command(home, cmake, "--build", build)
            executable = build / "vroom-smoke"
            assert self.command(home, executable).stdout.strip() == "42"
            assert self.command(home, build / "vroom-variant").stdout.strip() == (
                "48" if platform == "rhel8" else "49"
            )
            if testing:
                self.command(home, ctest, "--test-dir", build, "--output-on-failure")
            self.check_graph(home, build / "cargo-metadata.json", platform, testing)
            destdir = self.directory / f"dest-{platform}"
            self.command(home, cmake, "--install", build, "--prefix", "/opt/vroom",
                         DESTDIR=str(destdir), archives=("shared",))
            installed = destdir / "opt/vroom"
            assert self.command(home, installed / "bin/vroom-smoke").stdout.strip() == "42"
            assert not (installed / "include").exists()
            assert not (installed / "share/package").exists()
            shared = installed / "lib"
            self.check_shared(shared)

            build_outputs = (executable, build / "CMakeCache.txt", build / "cargo-metadata.json")
            times = [path.stat().st_mtime_ns for path in build_outputs]
            config = build / "CPackConfig.cmake"
            self.command(home, cpack, "--config", config, "-B", build / "packages",
                         archives=("package",), error="failed to download")
        self.command(home, cpack, "--config", config, "-B", build / "packages",
                     archives=("package",))
        assert times == [path.stat().st_mtime_ns for path in build_outputs]
        with tarfile.open(build / "packages/vroom-pass2.tar.gz") as archive:
            names = {member.name.rstrip("/") for member in archive}
            binary = next(name for name in names if name.endswith("/bin/vroom-smoke"))
            prefix = binary.removesuffix("bin/vroom-smoke")
            assert archive.getmember(binary).mode & 0o111
            assert archive.extractfile(binary).read() == executable.read_bytes()
            assert archive.getmember(prefix + "lib/libvroom.so").linkname == "libvroom.so.1"
            assert archive.getmember(prefix + "lib/libvroom.so.1").linkname == "libvroom.so.1.0"
            assert archive.extractfile(prefix + "lib/libvroom.so.1.0").read() == (
                shared / "libvroom.so.1.0"
            ).read_bytes()
            artifact = "share/package/component.bin"
            assert archive.extractfile(prefix + artifact).read() == (
                self.campaign.packages[("package", "1.0.0")] / artifact
            ).read_bytes()
            assert not any("/include/" in name for name in names), sorted(names)
        self.locked()
        print(f"{cmake}: {platform} build, install and CPack passed", flush=True)
        return home

    def check_graph(self, home, metadata_path, platform, testing):
        metadata = json.loads(metadata_path.read_text())
        packages = {item["name"]: item for item in metadata["packages"]}
        native, source, common, variant = (
            packages[f"vroom-{name}"] for name in ("native", "source", "common", "platform-" + platform)
        )
        dependencies = {node["id"]: node["dependencies"] for node in metadata["resolve"]["nodes"]}
        assert native["id"] in dependencies[source["id"]]
        assert native["id"] in dependencies[metadata["resolve"]["root"]]
        assert common["id"] not in dependencies[metadata["resolve"]["root"]]
        assert common["id"] in dependencies[native["id"]]
        assert common["id"] in dependencies[variant["id"]]
        assert common["metadata"]["vroom"]["cmake"] is True
        if testing:
            tool = packages["vroom-tool"]
            assert tool["id"] in dependencies[metadata["resolve"]["root"]]
            # Exercise an unmarked tool on a reachable edge as well as in the real test scope.
            dependencies[native["id"]].append(tool["id"])
            metadata_path = self.directory / "unmarked-tool-edge.json"
            metadata_path.write_text(json.dumps(metadata))
        result = self.download(home, "--from-metadata", metadata_path, "--libraries",
                               "vroom-source", "vroom-platform-" + platform)
        assert json.loads(result.stdout) == [
            str(Path(package["manifest_path"]).parent) for package in (common, native, source, variant)
        ]
        assert native["source"].startswith("sparse+") and common["version"] == "1.1.0"
        assert source["source"].endswith("#" + self.revision)
        names = ["native", "tool"] if testing else ["native"]
        for name in names:
            acquired = self.path(home, metadata_path, f"vroom-{name}")
            built = self.campaign.packages[(name, "1.0.0")]
            for path in built.rglob("*"):
                if path.is_file() and path.name not in {"Cargo.toml", "stub.rs"}:
                    extracted = acquired / path.relative_to(built)
                    assert extracted.read_bytes() == path.read_bytes()
                    assert extracted.stat().st_mode & 0o111 == path.stat().st_mode & 0o111

    def check_shared(self, library):
        assert (library / "libvroom.so").readlink() == Path("libvroom.so.1")
        assert (library / "libvroom.so.1").readlink() == Path("libvroom.so.1.0")
        assert (library / "libvroom.so").read_bytes() == (
            self.campaign.packages[("shared", "1.0.0")] / "lib/libvroom.so.1.0"
        ).read_bytes()

    def scopes(self, warm):
        result = self.download(self.campaign.home("package"), "--no-default-features",
                               "--features", "package", archives=("package",))
        assert {item["name"] for item in json.loads(result.stdout)["packages"]} == {
            "vroom-consumer", "vroom-package"
        }
        home = self.campaign.home("coverage")
        result = self.download(home, "--no-default-features", "--features", "coverage",
                               "--package", "vroom-coverage", archives=("coverage",))
        coverage = Path(result.stdout.strip())
        built = self.campaign.packages[("coverage", "1.0.0")]
        for path in ("share/coverage/html/index.html", "share/coverage/.included"):
            assert (coverage / path).read_bytes() == (built / path).read_bytes()
        assert not (coverage / ".excluded").exists()
        self.download(home, "--no-default-features", "--features", "coverage",
                      "--package", "vroom-tool", error="Inactive or missing Cargo package")

        with self.proxy.block("archive", "vroom-native"):
            self.download(self.campaign.home("missing-native"), archives=None, error="failed to download")
        with self.proxy.block("index", "vroom-package"):
            self.download(self.campaign.home("index-outage"), error="no matching package")
        self.download(self.campaign.home("all-features"), "--all-features",
                      archives=("common", "coverage", "native", "package",
                                "platform-rhel8", "platform-rhel9", "shared", "tool"))
        self.campaign.git_down()
        try:
            self.download(self.campaign.home("git-outage"), "--no-default-features",
                          "--features", "coverage", error="failed to get `vroom-source`")
            start_at = len(self.proxy.requests)
            self.download(warm, "--offline", "--features", "build")
            self.download(warm, "--frozen")
            self.download(warm, "--frozen", "--features", "test", error="attempting to make an HTTP request")
            assert len(self.proxy.requests) == start_at
        finally:
            self.campaign.git_up()
        self.locked()
        print("Cold scopes, archive/index/Git failures and offline reuse passed", flush=True)

    def rejected_inputs(self, cmake):
        cmake_test = self.directory / "variants.cmake"
        cmake_test.write_text(
            f'cmake_minimum_required(VERSION 3.27)\n'
            f'include("{self.consumer}/cmake/CargoDependencies.cmake")\n'
            f'cargo_resolve(MANIFEST "{self.manifest}" NO_DEFAULT_FEATURES FEATURES rhel8 rhel9 '
            f'EXCLUSIVE vroom-platform-rhel8 vroom-platform-rhel9 OUTPUT "{self.directory}/rejected.json")\n'
        )
        self.command(self.campaign.home("variants"), cmake, "-P", cmake_test,
                     archives=("common", "platform-rhel8", "platform-rhel9"),
                     error="Mutually exclusive Cargo packages are active")
        assert not (self.directory / "rejected.json").exists()
        home = self.campaign.home("ambiguous")
        manifest = self.manifest.read_text()
        try:
            self.lock.unlink()
            self.download(home, error="lock file")
            assert not self.lock.exists()
            self.lock.write_bytes(self.baseline)
            self.manifest.write_text(
                manifest + 'vroom-common = { version = "=2.0.0", registry = "vroom" }\n'
            )
            self.download(home, error="lock file")
            self.locked()
            self.command(home, "cargo", "generate-lockfile")
            result = self.download(home, "--package", "vroom-common",
                                   archives=("common", "native"), error="Ambiguous Cargo package")
            assert all(f"vroom-common@{version}" in result.stderr for version in ("1.1.0", "2.0.0"))
            self.download(home, "--libraries", "vroom-source", error="Ambiguous Cargo package vroom-common")
        finally:
            self.manifest.write_text(manifest)
            self.lock.write_bytes(self.baseline)
        print("Missing/stale locks, ambiguous IDs and incompatible variants were rejected", flush=True)

    def changed_inputs(self, cmake, platform, home):
        build = self.directory / f"build-{platform}"
        metadata = build / "cargo-metadata.json"
        manifest = self.manifest.read_bytes()
        cpack = cmake.with_name("cpack")
        install = self.directory / f"stale-install-{platform}"
        packages = self.directory / f"stale-packages-{platform}"

        def reject(message):
            start_at = len(self.proxy.requests)
            self.command(home, cmake, "--install", build, "--prefix", install, error=message)
            self.command(home, cpack, "--config", build / "CPackConfig.cmake", "-B", packages,
                         error=message)
            assert len(self.proxy.requests) == start_at
            assert not install.exists()
            assert not packages.exists() or not list(packages.rglob("*"))

        changed = "Cargo.toml or Cargo.lock changed since configuration"
        try:
            self.lock.unlink()
            reject("Missing Cargo input")
            self.lock.write_bytes(self.baseline)

            self.manifest.write_bytes(manifest + b"\n# Manifest-only review test\n")
            self.locked()
            reject(changed)
            before = metadata.stat().st_mtime_ns
            self.command(home, cmake, "--build", build)
            assert metadata.stat().st_mtime_ns > before
            assert self.command(home, build / "vroom-smoke").stdout.strip() == "42"
            self.manifest.write_bytes(manifest)
            self.command(home, cmake, "--build", build)

            self.command(home, "cargo", "update", "-p", "vroom-common", "--precise", "1.2.0")
            updated_lock = self.lock.read_bytes()
            assert updated_lock != self.baseline and self.manifest.read_bytes() == manifest
            reject(changed)
            self.command(home, cmake, "--build", build, archives=("common",))
            common = self.path(home, metadata, "vroom-common")
            assert "Fixture version 1.2.0" in (common / "include/common.h").read_text()
            assert self.command(home, build / "vroom-smoke").stdout.strip() == "43"
            if (build / "CTestTestfile.cmake").exists():
                self.command(home, cmake.with_name("ctest"), "--test-dir", build, "--output-on-failure")
            self.command(home, cmake, "--install", build, "--prefix", install)
            self.command(home, cpack, "--config", build / "CPackConfig.cmake", "-B", packages)
            assert self.command(home, install / "bin/vroom-smoke").stdout.strip() == "43"
            assert (packages / "vroom-pass2.tar.gz").is_file()
            assert self.lock.read_bytes() == updated_lock

            # Reconfiguring alone cannot make an already-linked executable current.
            self.manifest.write_bytes(manifest + b"\n# Configure without building\n")
            self.command(home, cmake, "-S", self.consumer / "smoke/pass2", "-B", build)
            fresh = self.directory / f"unbuilt-install-{platform}"
            self.command(home, cmake, "--install", build, "--prefix", fresh,
                         error="The executable was not built with the configured Cargo inputs")
            assert not fresh.exists()
        finally:
            self.manifest.write_bytes(manifest)
            self.lock.write_bytes(self.baseline)
        print(f"{cmake}: deferred checks and incremental rebuild with vroom-common 1.2.0 passed", flush=True)

    def rejected_archives(self):
        for name, link in (("../escaped", None), ("/absolute", None), ("link", "../escaped")):
            archive_path = self.directory / "unsafe.tar"
            with tarfile.open(archive_path, "w") as archive:
                member = tarfile.TarInfo(name)
                if link is not None:
                    member.type, member.linkname = tarfile.SYMTYPE, link
                archive.addfile(member, io.BytesIO())
            destination = self.directory / "unsafe"
            self.command(self.manifest_home, sys.executable, UNPACK, archive_path, destination,
                         error="Unpack failed")
            assert not destination.exists()
            assert not (self.directory / "escaped").exists()
        print("Unsafe TAR paths and symlinks were rejected and staging was cleaned", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cmake-327", type=Path, default=ROOT / ".pass2/cmake-3.27.9/bin/cmake")
    parser.add_argument("--shell", action="store_true", help="bootstrap and open a shell in the fixture")
    args = parser.parse_args()
    os.chdir(ROOT)
    work = ROOT / ".pass2"
    cargo_workdir(ROOT)
    work.mkdir(mode=0o700, exist_ok=True)
    cargo_workdir(work)
    with (work / "run.lock").open("w") as guard, ExitStack() as services:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        directory = Path(tempfile.mkdtemp(prefix="vroom-pass2-", dir=work))
        consumer = directory / "consumer"
        consumer.mkdir()
        for name in ("cmake", "scripts", "smoke"):
            shutil.copytree(ROOT / name, consumer / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(FIXTURE_MANIFEST, consumer)
        (consumer / "fixtures").mkdir()
        shutil.copy2(ROOT / "fixtures/unbuildable.rs", consumer / "fixtures")
        cargo_workdir(consumer)
        print(f"Evidence directory: {directory.relative_to(ROOT)}", flush=True)
        version, backend, token, reader = start(directory.name)
        proxy = services.enter_context(observe_registry(backend, backend))
        index = "sparse+" + PROXY + backend + "/"
        campaign = Campaign(directory, services, proxy, token, reader, index=index)
        campaign.log("commands.jsonl", {"nexus": version, "registry": index})
        smoke = Smoke(campaign, consumer)
        smoke.bootstrap()
        if args.shell:
            home = campaign.home("manual")
            return subprocess.call(["/bin/bash", "--noprofile", "--norc"], cwd=consumer,
                                   env=campaign.cargo_env(home))
        cmake327, current_cmake = args.cmake_327.resolve(), Path(shutil.which("cmake"))
        assert smoke.command(smoke.manifest_home, cmake327, "--version").stdout.startswith(
            "cmake version 3.27."
        )
        for command in (("cargo", "--version"), (sys.executable, "--version"), ("g++", "--version"),
                        ("ar", "--version"), ("docker", "compose", "version"), ("git", "--version")):
            smoke.command(smoke.manifest_home, *command)
        warm = smoke.native(current_cmake, "rhel9", False)
        testing = smoke.native(cmake327, "rhel8", True)
        smoke.scopes(warm)
        smoke.rejected_inputs(cmake327)
        smoke.rejected_archives()
        smoke.publish("common", "1.2.0")
        smoke.changed_inputs(current_cmake, "rhel9", warm)
        smoke.changed_inputs(cmake327, "rhel8", testing)
        smoke.locked()
        print(f"Pass 2 passed. Lock SHA-256: {sha(smoke.baseline)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
