#!/usr/bin/env python3
"""Run the Pass 1 experiments with real Cargo and a disposable Nexus repository."""

import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import tomllib
from urllib.error import URLError

from cases import CASES
from fixtures import create_git, make_package, serve_git
from nexus import INDEX, compose, observe_registry, request, start, wait_for_nexus

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_MANIFEST = ROOT / "experiments/consumer/Cargo.toml"
BASE_PACKAGES = [
    ("common", "1.0.0"), ("common", "1.1.0"), ("common", "2.0.0"),
    ("native", "1.0.0"), ("shared", "1.0.0"), ("tool", "1.0.0"),
    ("coverage", "1.0.0"), ("package", "1.0.0"),
    ("platform-rhel8", "1.0.0"), ("platform-rhel9", "1.0.0"),
]
BASE_LOCK = {f"vroom-{name}@{version}" for name, version in BASE_PACKAGES
             if name != "common" or version == "1.1.0"} | {
    "vroom-consumer@0.1.0", "vroom-source@1.0.0",
}


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def package_ids(packages):
    return sorted(f'{pkg["name"]}@{pkg["version"]}' for pkg in packages)


def cargo_workdir(cwd):
    try:
        directory = Path(cwd).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise RuntimeError(f"Cannot resolve Cargo working directory {cwd}: {error}") from error
    for ancestor in (directory, *directory.parents):
        for filename in ("config", "config.toml"):
            config = ancestor / ".cargo" / filename
            try:
                config.lstat()
            except FileNotFoundError:
                continue
            except OSError as error:
                raise RuntimeError(f"Cannot inspect Cargo configuration {config}: {error}") from error
            raise RuntimeError(f"Unexpected Cargo configuration: {config}")
    return directory


def cargo_config(index):
    return f"""[registries.vroom]
index = "{index}"
credential-provider = "cargo:token"

[net]
retry = 0
"""


class Campaign:
    root = ROOT

    def __init__(self, directory, services, proxy, token, reader, *, index=INDEX):
        self.directory = directory
        self.consumer = directory / "consumer"
        self.manifest = self.consumer / "Cargo.toml"
        self.lock = self.consumer / "Cargo.lock"
        self.proxy = proxy
        self.token = token
        self.reader = reader
        self.index = index
        self.git_base = directory / "git"
        self.git_path = self.git_base / "vroom-source"
        self.git_server = ExitStack()
        services.callback(self.git_server.close)
        self.publish_home = self.home("publisher")
        self.packages = {}

    def lock_contents(self):
        return self.lock.read_bytes() if self.lock.exists() else None

    def restore_lock(self, content):
        if content is None:
            self.lock.unlink(missing_ok=True)
        else:
            self.lock.write_bytes(content)

    def locked_packages(self):
        if not self.lock.exists():
            return []
        return tomllib.loads(self.lock.read_text())["package"]

    def package_versions(self, name):
        return {pkg["version"] for pkg in self.locked_packages() if pkg["name"] == name}

    def log(self, filename, data):
        with (self.directory / filename).open("a") as output:
            output.write(json.dumps(data, sort_keys=True) + "\n")

    def run(self, *args, cwd=ROOT, env=None, check=True, timeout=180):
        args = [str(arg) for arg in args]
        result = subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                                text=True, timeout=timeout)
        for secret in (self.token, self.reader, os.environ.get("VROOM_NEXUS_PASSWORD")):
            if secret:
                result.stdout = result.stdout.replace(secret, "<redacted>")
                result.stderr = result.stderr.replace(secret, "<redacted>")
        self.log("commands.jsonl", {"cwd": str(cwd), "command": shlex.join(args),
                                    "exit": result.returncode, "stdout": result.stdout,
                                    "stderr": result.stderr})
        if check and result.returncode:
            raise RuntimeError(f"{shlex.join(args)} exited {result.returncode}\n{result.stderr}")
        return result

    def home(self, name):
        home = self.directory / "cargo" / name
        home.mkdir(parents=True)
        (home / "config.toml").write_text(cargo_config(self.index))
        return home

    def cargo_env(self, home, token=None):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("CARGO_") and key != "VROOM_NEXUS_PASSWORD"}
        env.update(CARGO_HOME=str(home), CARGO_TERM_COLOR="never", NO_PROXY="127.0.0.1")
        if token or self.reader:
            env["CARGO_REGISTRIES_VROOM_TOKEN"] = token or self.reader
        return env

    def cargo(self, home, *args, cwd=ROOT, token=None, check=False):
        cwd = cargo_workdir(cwd)
        result = self.run("cargo", *args, cwd=cwd, env=self.cargo_env(home, token), check=check)
        self.proxy.finish_requests()
        return result

    def git_up(self):
        self.git_server.enter_context(serve_git(self.git_base))

    def git_down(self):
        self.git_server.close()

    def publish(self, name, version, *, size=1, reject_reader=False):
        crate = make_package(self.directory / "producer", name, version, self.run, size=size)
        args = ("publish", "--registry", "vroom", "--no-verify")
        start = len(self.proxy.requests)
        if reject_reader:
            assert self.reader, "Nexus did not advertise authenticated Cargo reads"
            rejected = self.cargo(self.publish_home, *args, cwd=crate, token=self.reader)
            rejected_requests = self.proxy.requests[start:]
            self.log("publishes.jsonl", {"package": "vroom-" + name, "version": version,
                                         "exit": rejected.returncode, "requests": rejected_requests,
                                         "reader_token": True})
            assert rejected.returncode and any(req["kind"] == "publish" and
                                               req["status"] in {401, 403}
                                               for req in rejected_requests), rejected.stderr
            start = len(self.proxy.requests)
        result = self.cargo(self.publish_home, *args, cwd=crate, token=self.token)
        requests = self.proxy.requests[start:]
        self.log("publishes.jsonl", {"package": "vroom-" + name, "version": version,
                                     "exit": result.returncode, "requests": requests})
        assert result.returncode == 0, result.stderr
        assert any(req["kind"] == "publish" and req["status"] == 200
                   for req in requests), requests
        self.packages[(name, version)] = crate

    def measure(self, label, home, *args, expect=None):
        before = sha(self.lock_contents())
        request_count = len(self.proxy.requests)
        result = self.cargo(home, *args, cwd=self.consumer)
        metadata = None
        if result.returncode == 0 and args[0] == "metadata":
            metadata = json.loads(result.stdout)
        packages = metadata["packages"] if metadata else []
        requests = self.proxy.requests[request_count:]
        lock_packages = self.locked_packages()
        evidence = {
            "case": label, "home": home.name, "command": shlex.join(["cargo", *args]),
            "exit": result.returncode, "stderr": result.stderr,
            "lock_before": before, "lock_after": sha(self.lock_contents()),
            "locked": package_ids(lock_packages),
            "lock_packages": lock_packages,
            "graph": package_ids(packages) if metadata else (
                result.stdout.strip() if args[0] == "tree" else None),
            "edges": {node["id"]: node["dependencies"]
                      for node in metadata["resolve"]["nodes"]} if metadata else None,
            "requests": requests,
            "archives": sorted(path.stem for path in home.glob("registry/cache/*/*.crate")),
            "extracted": sorted(path.parent.name for path in home.glob("registry/src/*/*/Cargo.toml")),
            "git_checkouts": sorted(str(path.parent.relative_to(home))
                                    for path in home.glob("git/checkouts/*/*/Cargo.toml")),
        }
        self.log("measurements.jsonl", evidence)
        print(f"{label}: exit {result.returncode}, "
              f"{sum(req['kind'] == 'index' for req in requests)} index requests, "
              f"cache {', '.join(evidence['archives']) or '(empty)'}", flush=True)
        if expect is not None:
            assert (result.returncode == 0) == expect, (label, result.stderr)
        if "--locked" in args or "--frozen" in args:
            assert evidence["lock_before"] == evidence["lock_after"], label
        return evidence, {pkg["name"]: Path(pkg["manifest_path"]).parent for pkg in packages}

    def baseline(self):
        for name, version in BASE_PACKAGES:
            self.publish(name, version, reject_reader=(name, version) == BASE_PACKAGES[0])
        self.initial_commit = create_git(self.git_path, self.run)
        self.git_up()
        self.lock.unlink(missing_ok=True)
        evidence, _ = self.measure("generate-lockfile", self.home("baseline"),
                                   "generate-lockfile", expect=True)
        assert set(evidence["locked"]) == BASE_LOCK, evidence
        assert evidence["archives"] == evidence["extracted"] == [], evidence
        git_pkg = next(pkg for pkg in self.locked_packages() if pkg["name"] == "vroom-source")
        assert git_pkg["source"].endswith("#" + self.initial_commit), git_pkg

    @contextmanager
    def with_manifest(self, old, new):
        original = self.manifest.read_text()
        original_lock = self.lock_contents()
        assert old in original, old
        self.manifest.write_text(original.replace(old, new, 1))
        try:
            yield
        finally:
            self.manifest.write_text(original)
            self.restore_lock(original_lock)

    @contextmanager
    def nexus_down(self):
        compose("stop", "nexus")
        try:
            try:
                with request("/service/rest/v1/status/writable"):
                    raise AssertionError("Nexus still responds after Compose stop")
            except URLError as error:
                if hasattr(error, "code"):
                    raise
            yield
        finally:
            compose("up", "-d", "nexus")
            wait_for_nexus()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments", nargs="*", metavar="EXPERIMENT",
                        help="default: all. Choices: " + ", ".join(CASES))
    args = parser.parse_args()
    names = args.experiments or list(CASES)
    if invalid := set(names) - CASES.keys():
        parser.error("unknown experiment: " + ", ".join(sorted(invalid)))
    work = ROOT / ".pass1"
    try:
        cargo_workdir(ROOT)
        work.mkdir(mode=0o700, exist_ok=True)
        cargo_workdir(work)
    except RuntimeError as error:
        parser.exit(1, f"Setup blocked: {error}\n")
    os.chdir(ROOT)

    # Serialize experiments using the fixed localhost ports.
    with (work / "run.lock").open("w") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return execute(work, dict.fromkeys(names))


def execute(work, names):
    directory = Path(tempfile.mkdtemp(prefix="vroom-", dir=work))
    print(f"Evidence directory: {directory.relative_to(ROOT)}", flush=True)
    try:
        version, backend, token, reader = start(directory.name)
    except RuntimeError as error:
        print(f"Setup blocked: {error}", flush=True)
        return 1
    with ExitStack() as services:
        proxy = services.enter_context(observe_registry(backend))
        campaign = Campaign(directory, services, proxy, token, reader)
        (campaign.consumer / "fixtures").mkdir(parents=True)
        shutil.copy2(FIXTURE_MANIFEST, campaign.manifest)
        shutil.copy2(ROOT / "fixtures/unbuildable.rs", campaign.consumer / "fixtures")
        campaign.log("commands.jsonl", {"nexus": version, "registry": INDEX, "backend": backend})
        campaign.cargo(campaign.publish_home, "--version", check=True)
        for command in (("rustc", "--version"), ("python3", "--version"),
                        ("docker", "version", "--format", "{{.Client.Version}} {{.Server.Version}}"),
                        ("docker", "compose", "version"), ("git", "--version"),
                        ("cmake", "--version"), ("g++", "--version"), ("ar", "--version"),
                        ("cat", "/etc/os-release")):
            campaign.run(*command)
        campaign.baseline()
        baseline = campaign.lock_contents()
        failures = []
        for name in names:
            try:
                CASES[name](campaign)
                print(f"{name}: completed", flush=True)
            except (AssertionError, RuntimeError) as error:
                failures.append(name)
                print(f"{name}: {type(error).__name__}: {error}", flush=True)
            finally:
                campaign.restore_lock(baseline)
        if failures:
            print("Experiments needing review: " + ", ".join(failures), flush=True)
        return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
