"""Build disposable producer packages and the independent Git fixture."""

from contextlib import contextmanager
from pathlib import Path
import random
import shutil
import subprocess
import tarfile
import time

FILES = Path(__file__).resolve().parents[1] / "fixtures"
GIT_PORT = 18083
GIT_URL = f"git://127.0.0.1:{GIT_PORT}/vroom-source"
LIB = '{ version = "%s", registry = "vroom" }'


def copy(source, crate, destination):
    target = crate / destination
    target.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(FILES / source, target)
    return target


def manifest(crate, name, version, dependencies, include=None):
    publish = 'false' if include is None else '["vroom"]'
    text = f"""[package]
name = "{name}"
version = "{version}"
edition = "2021"
description = "Synthetic Cargo Vroom Pass 1 fixture"
license = "MIT"
publish = {publish}
"""
    if include is not None:
        text += "include = [" + ", ".join(f'"{path}"' for path in include) + "]\n"
    text += '\n[lib]\npath = "stub.rs"\n\n[dependencies]\n'
    text += "".join(f"{name} = {spec}\n" for name, spec in dependencies.items())
    (crate / "Cargo.toml").write_text(text)
    copy("unbuildable.rs", crate, "stub.rs")


def make_package(root, package, version, run, *, size=1):
    name = "vroom-" + package
    crate = root / f"{name}-{version}"
    crate.mkdir(parents=True)
    dependencies = {}
    match package:
        case "common":
            header = copy("common.h", crate, "include/common.h")
            header.write_text(f"// Fixture version {version}\n" + header.read_text())
        case "native" | "platform-rhel8" | "platform-rhel9":
            copy("native.h", crate, "include/native.h")
            copy("native.cmake", crate, "CMakeLists.txt")
            (crate / "lib").mkdir()
            obj = crate.parent / f"{crate.name}.o"
            offset = package[-1] if package.startswith("platform-") else "1"
            run("g++", "-std=c++17", "-O2", "-c", FILES / "native.cpp", "-I", FILES,
                f"-DVROOM_OFFSET={offset}", "-o", obj)
            run("ar", "rcs", crate / "lib/libvroom.a", obj)
            dependencies["vroom-common"] = LIB % ">=1.0, <2"
        case "shared":
            (crate / "lib").mkdir()
            library = crate / "lib/libvroom.so.1.0"
            run("g++", "-std=c++17", "-O2", "-fPIC", "-shared",
                "-Wl,-soname,libvroom.so.1", FILES / "shared.cpp", "-I", FILES, "-o", library)
            (crate / "lib/libvroom.so.1").symlink_to(library.name)
            (crate / "lib/libvroom.so").symlink_to("libvroom.so.1")
            with tarfile.open(crate / "shared-layout.tar", "w") as archive:
                archive.add(crate / "lib", arcname="lib")
            dependencies["vroom-common"] = LIB % "1.1"
        case "tool":
            copy("tool.sh", crate, "bin/vroom-tool").chmod(0o755)
            copy("tool.cmake", crate, "cmake/VroomTool.cmake")
        case "coverage":
            copy("coverage.html", crate, "share/coverage/html/index.html")
            (crate / "share/coverage/.included").write_text("Explicit hidden fixture\n")
            (crate / ".excluded").write_text("Outside manifest include list\n")
        case "package":
            artifact = crate / "share/package/component.bin"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(random.Random(size).randbytes(size * 1024 * 1024))
        case _:
            raise ValueError(package)

    include = ["stub.rs"] + sorted(
        path.relative_to(crate).as_posix() for path in crate.rglob("*")
        if path.is_file() and path.name != ".excluded"
    )
    manifest(crate, name, version, dependencies, include)
    return crate


def create_git(path, run):
    path.mkdir(parents=True)
    for name in ("CMakeLists.txt", "source.cpp", "source.h"):
        copy("git/" + name, path, name)
    manifest(path, "vroom-source", "1.0.0", {"vroom-native": LIB % "1"})
    run("git", "init", "-b", "main", cwd=path)
    first = commit(path, "Initial synthetic source", run)
    run("git", "tag", "v1", cwd=path)
    return first


def commit(path, message, run):
    run("git", "add", ".", cwd=path)
    run("git", "-c", "user.name=Vroom Fixtures", "-c", "user.email=vroom@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", message, cwd=path)
    return run("git", "rev-parse", "HEAD", cwd=path).stdout.strip()


@contextmanager
def serve_git(base, repository="vroom-source"):
    process = subprocess.Popen([
        "git", "daemon", "--listen=127.0.0.1", f"--port={GIT_PORT}",
        f"--base-path={base}", "--export-all", str(base),
    ], start_new_session=True)
    try:
        for _ in range(50):
            if process.poll() is not None:
                raise RuntimeError("Git fixture daemon exited")
            ready = subprocess.run(["git", "ls-remote", f"git://127.0.0.1:{GIT_PORT}/{repository}"], capture_output=True, timeout=5)
            if ready.returncode == 0:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Git fixture daemon did not start")
        yield
    finally:
        process.terminate()
        process.wait(timeout=5)
