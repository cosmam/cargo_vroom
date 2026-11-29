"""Build native distributions independently of Cargo and Nexus."""

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from urllib.request import urlopen

WORKLOAD = Path(__file__).resolve().parent / "workload"
GOOGLETEST = "1.16.0"
GOOGLETEST_SHA256 = "78c676fc63881529bf97bf9d45948d905a66833fbfa5318ea2cd7478cb98f399"
ROCKY = {
    8: "rockylinux/rockylinux@sha256:e8a49c5403b687db05d4d67333fa45808fbe74f36e683cec7abb1f7d0f2338c6",
    9: "rockylinux/rockylinux@sha256:53f4c6dcb34e1403bd93207351f0af9a593610faeb7165cb8a037346765199b0",
}
# The two versions belong to independent distribution components.
COMPONENTS = {"rules": ("2.3.0", "rules.conf"), "messages": ("4.1.0", "messages.txt")}


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORKLOAD / source, target)


class Producer:
    def __init__(self, directory):
        self.directory = directory

    def prepare(self, name, version):
        payload = self.directory / f"{name}-{version}"
        payload.mkdir()
        match name:
            case "units":
                copy("native/units.h", payload / "include/units.h")
                copy("native/units.cmake", payload / "CMakeLists.txt")
            case "static":
                copy("native/rates.h", payload / "include/rates.h")
                copy("native/rates.cmake", payload / "CMakeLists.txt")
                (payload / "lib").mkdir()
                obj = self.directory / f"rates-{version}.o"
                rate = 4 if version == "1.0.0" else 5
                run("g++", "-O2", f"-DRATE_PER_UNIT={rate}", "-c", WORKLOAD / "native/rates.cpp", "-o", obj)
                run("ar", "rcs", payload / "lib/libvroom_rates.a", obj)
            case "shared":
                copy("native/fees.cmake", payload / "CMakeLists.txt")
                copy("native/fees.h", payload / "include/fees.h")
                lib = payload / "lib"
                lib.mkdir()
                run("g++", "-O2", "-fPIC", "-shared", "-Wl,-soname,libvroom_fees.so.1",
                    WORKLOAD / "native/fees.cpp", "-o", lib / "libvroom_fees.so.1.0")
                (lib / "libvroom_fees.so.1").symlink_to("libvroom_fees.so.1.0")
                (lib / "libvroom_fees.so").symlink_to("libvroom_fees.so.1")
            case "cmake":
                copy("GeneratePolicy.cmake", payload / "cmake/GeneratePolicy.cmake")
            case "generator":
                self.generator(payload)
            case "googletest":
                url = f"https://codeload.github.com/google/googletest/tar.gz/refs/tags/v{GOOGLETEST}"
                archive = self.directory / "googletest.tar.gz"
                with urlopen(url, timeout=30) as response:
                    archive.write_bytes(response.read())
                assert hashlib.sha256(archive.read_bytes()).hexdigest() == GOOGLETEST_SHA256
                with tarfile.open(archive) as source:
                    source.extractall(self.directory / "upstream", filter="data")
                upstream = self.directory / "upstream" / f"googletest-{GOOGLETEST}"
                shutil.copytree(upstream, payload, dirs_exist_ok=True)
            case "gcovr":
                self.coverage(payload)
            case "coverage-theme":
                self.theme(payload)
            case "test-data":
                copy("resources/quotes.txt", payload / "share/quotes.txt")
            case "runtime":
                copy("resources/runtime.conf", payload / "share/runtime.conf")
            case "rhel8" | "rhel9":
                copy("native/platform.cmake", payload / "CMakeLists.txt")
                (payload / "lib").mkdir()
                obj = self.directory / f"{name}.o"
                run("gcc", "-O2", "-fPIC", f'-DVROOM_PLATFORM_NAME="{name}"',
                    "-c", WORKLOAD / "native/platform.c", "-o", obj)
                run("ar", "rcs", payload / "lib/libvroom_platform.a", obj)
            case "rules" | "messages":
                self.rpm(name, payload)
            case _:
                raise ValueError(f"Unknown payload: {name}")
        return payload

    def generator(self, payload):
        venv = self.directory / "generator-env"
        run("python3.12", "-m", "venv", venv)
        python = venv / "bin/python"
        install_wheels(python, WORKLOAD / "generator-requirements.txt")
        scratch = self.directory / "pyinstaller"
        scratch.mkdir()
        executable = payload / "bin/generate-policy"
        run(python, "-m", "PyInstaller", "--onefile", "--noupx", "--name", executable.name,
            "--distpath", executable.parent, "--workpath", scratch / "build",
            "--specpath", scratch, WORKLOAD / "generate_policy.py", cwd=scratch)
        listing = run(venv / "bin/pyi-archive_viewer", "--list", executable, capture_output=True).stdout
        assert "libpython3.12.so" in listing and "generate_policy" in listing
        licenses = payload / "licenses"
        shutil.copytree(next(venv.glob("lib/python*/site-packages/pyinstaller-*.dist-info/licenses")),
                        licenses / "PyInstaller")
        # The RPMs supply the notices for the interpreter and bundled libraries.
        sonames = {"libpython3.12.so.1.0"}
        sonames.update(re.findall(r"'(lib[^'/]+[.]so[.][^']+)'", listing))
        libraries = dict(re.findall(r"^\s*(\S+)\s+.*=>\s+(\S+)", run("ldconfig", "-p", capture_output=True).stdout,
                                    re.MULTILINE))
        owners = {run("rpm", "-qf", "--qf", "%{NAME}", libraries[name], capture_output=True).stdout
                  for name in sonames}
        for package in sorted(owners):
            notices = run("rpm", "-q", "--licensefiles", package, capture_output=True).stdout.splitlines()
            if not notices:
                raise RuntimeError(f"No system license notices for {package}")
            destination = licenses / package
            destination.mkdir()
            for notice in map(Path, notices):
                shutil.copyfile(notice, destination / notice.name)

    def coverage(self, payload):
        install_wheels("python3.12", WORKLOAD / "coverage-requirements.txt",
                       "--target", payload / "python")
        # The wheel entry points refer to the producer interpreter path.
        shutil.rmtree(payload / "python/bin", ignore_errors=True)

    def theme(self, payload):
        coverage = self.directory / "gcovr-8.4.0/python"
        if not coverage.exists():
            scratch = self.directory / "theme-upstream"
            self.coverage(scratch)
            coverage = scratch / "python"
        upstream = coverage / "gcovr/formats/html/default/base.html"
        banner = (WORKLOAD / "resources/coverage-banner.html").read_text()
        (payload / "templates").mkdir()
        text = upstream.read_text()
        marker = '{% endif %}>\n'
        assert marker in text
        (payload / "templates/base.html").write_text(text.replace(marker, marker + banner, 1))
        shutil.copyfile(next(coverage.glob("gcovr-*.dist-info/licenses/LICENSE*")), payload / "LICENSE.txt")

    def rpm(self, component, payload):
        version, filename = COMPONENTS[component]
        (payload / "SOURCES").mkdir(parents=True)
        copy(f"rpm/{filename}", payload / "SOURCES" / filename)
        run("rpmbuild", "-bb", "--define", f"_topdir {payload}",
            "--define", f"component_name vroom-demo-{component}",
            "--define", f"component_version {version}", "--define", f"component_file {filename}",
            WORKLOAD / "rpm/component.spec")
        artifact, = (payload / "RPMS").glob("*/*.rpm")
        verify_rpm(component, artifact)
        (payload / "rpms").mkdir()
        destination = payload / "rpms" / artifact.name
        artifact.rename(destination)
        for entry in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
            shutil.rmtree(payload / entry, ignore_errors=True)
        return destination


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def install_wheels(python, requirements, *args):
    run(python, "-m", "pip", "--disable-pip-version-check", "install", "--no-compile",
        "--only-binary=:all:", "--no-deps", "-r", requirements, *args)


def verify_rpm(component, artifact):
    version, filename = COMPONENTS[component]
    member = f"/usr/share/vroom-demo/components/{filename}"
    query = run("rpm", "-qp", "--qf", "%{NAME} %{VERSION} %{RELEASE} %{ARCH}\\n", artifact, capture_output=True)
    print(query.stdout, end="")
    assert query.stdout.strip() == f"vroom-demo-{component} {version} 1 noarch", query.stdout
    files = run("rpm", "-qplp", artifact, capture_output=True)
    assert files.stdout.splitlines() == [member], files.stdout
    extracted = run("bash", "-o", "pipefail", "-ec",
                    'rpm2cpio "$1" | cpio --quiet -i --to-stdout "$2"', "bash", artifact, "." + member,
                    capture_output=True)
    assert extracted.stdout == (WORKLOAD / "rpm" / filename).read_text(), extracted.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="prepare package distributions without Cargo")
    prepare.add_argument("directory", type=Path)
    prepare.add_argument("packages", nargs="+", metavar="NAME@VERSION")
    verify = commands.add_parser("verify-rpm", help="check RPM metadata and payload without installing")
    verify.add_argument("component", choices=COMPONENTS)
    verify.add_argument("artifact", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        producer = Producer(args.directory.resolve())
        for package in args.packages:
            name, version = package.split("@", 1)
            producer.prepare(name, version)
    else:
        verify_rpm(args.component, args.artifact)


if __name__ == "__main__":
    main()
