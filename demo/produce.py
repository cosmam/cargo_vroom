"""Build native distributions independently of Cargo and Nexus."""

import hashlib
import os
from pathlib import Path
import re
import shutil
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
    def __init__(self, directory, run):
        self.directory = directory
        self.directory.mkdir()
        self.run = run
        self.images = set()

    def rocky(self, major, directory, *args, **kwargs):
        image = f"cargo-vroom-pass3:rocky{major}"
        if major not in self.images:
            self.run("docker", "build", "--build-arg", f"BASE={ROCKY[major]}", "-t", image,
                     "-f", WORKLOAD / "Dockerfile", WORKLOAD, timeout=600)
            self.images.add(major)
        return self.run("docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
                        "-e", "HOME=/tmp", "-v", f"{WORKLOAD}:/src:ro",
                        "-v", f"{directory}:/work", "-w", "/work", image, *args, **kwargs)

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
                self.run("g++", "-O2", f"-DRATE_PER_UNIT={rate}", "-c", WORKLOAD / "native/rates.cpp", "-o", obj)
                self.run("ar", "rcs", payload / "lib/libvroom_rates.a", obj)
            case "shared":
                copy("native/fees.cmake", payload / "CMakeLists.txt")
                copy("native/fees.h", payload / "include/fees.h")
                lib = payload / "lib"
                lib.mkdir()
                self.run("g++", "-O2", "-fPIC", "-shared", "-Wl,-soname,libvroom_fees.so.1",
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
                self.rocky(int(name[-1]), payload, "sh", "-ec", r"""
gcc --version | head -1
uname -m
gcc -O2 -fPIC "-DVROOM_PLATFORM_NAME=\"$1\"" -c /src/native/platform.c -o /tmp/platform.o
ar rcs lib/libvroom_platform.a /tmp/platform.o
gcc /src/native/platform-smoke.c lib/libvroom_platform.a -o /tmp/probe
/tmp/probe "$1"
""", "sh", name)
            case "rules" | "messages":
                self.rpm(name, payload)
            case _:
                raise ValueError(f"Unknown payload: {name}")
        return payload

    def uv(self, *args):
        env = dict(os.environ, UV_CACHE_DIR=str(self.directory.parent.parent / "uv-cache"),
                   UV_PYTHON_DOWNLOADS="never")
        self.run("uv", *args, env=env)

    def generator(self, payload):
        venv = self.directory / "generator-env"
        self.uv("venv", "--python", "python3.12", venv)
        python = venv / "bin/python"
        self.uv("pip", "sync", "--python", python, WORKLOAD / "generator-requirements.txt")
        scratch = self.directory / "pyinstaller"
        scratch.mkdir()
        executable = payload / "bin/generate-policy"
        self.run(python, "-m", "PyInstaller", "--onefile", "--noupx", "--name", executable.name,
                 "--distpath", executable.parent, "--workpath", scratch / "build",
                 "--specpath", scratch, WORKLOAD / "generate_policy.py", cwd=scratch)
        listing = self.run(venv / "bin/pyi-archive_viewer", "--list", executable).stdout
        assert "libpython3.12.so" in listing and "generate_policy" in listing
        licenses = payload / "licenses"
        shutil.copytree(next(venv.glob("lib/python*/site-packages/pyinstaller-*.dist-info/licenses")),
                        licenses / "PyInstaller")
        # Ubuntu provides the notices for the bundled CPython and its native libraries.
        names = {"libpython3.12.so.1.0"}
        names.update(re.findall(r"'(lib[^'/]+[.]so[.][^']+)'", listing))
        for name in sorted(names):
            owners = self.run("dpkg-query", "-S", f"*/{name}").stdout.splitlines()
            package = owners[0].partition(": ")[0].partition(":")[0]
            notice = Path("/usr/share/doc") / package / "copyright"
            shutil.copyfile(notice, licenses / package)

    def coverage(self, payload):
        self.uv("pip", "install", "--python", "python3.12", "--target", payload / "python",
                "-r", WORKLOAD / "coverage-requirements.txt")
        for path in (payload / "python").rglob("__pycache__"):
            shutil.rmtree(path)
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
        self.rocky(9, payload, "rpmbuild", "-bb", "--define", "_topdir /work",
                   "--define", f"component_name vroom-demo-{component}",
                   "--define", f"component_version {version}", "--define", f"component_file {filename}",
                   "/src/rpm/component.spec")
        artifact, = (payload / "RPMS").glob("*/*.rpm")
        self.verify_rpm(component, artifact)
        (payload / "rpms").mkdir()
        destination = payload / "rpms" / artifact.name
        artifact.rename(destination)
        for entry in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
            shutil.rmtree(payload / entry, ignore_errors=True)
        return destination

    def verify_rpm(self, component, artifact):
        version, filename = COMPONENTS[component]
        path = f"/work/{artifact.name}"
        member = f"/usr/share/vroom-demo/components/{filename}"
        query = self.rocky(9, artifact.parent, "rpm", "-qp", "--qf", "%{NAME} %{VERSION} %{RELEASE} %{ARCH}\n", path)
        assert query.stdout.strip() == f"vroom-demo-{component} {version} 1 noarch", query.stdout
        files = self.rocky(9, artifact.parent, "rpm", "-qplp", path)
        assert files.stdout.splitlines() == [member], files.stdout
        extracted = self.rocky(9, artifact.parent, "bash", "-o", "pipefail", "-c",
                               'rpm2cpio "$1" | cpio --quiet -i --to-stdout ".$2"', "bash", path, member)
        assert extracted.stdout == (WORKLOAD / "rpm" / filename).read_text()
