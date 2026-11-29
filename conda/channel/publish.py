"""Build and publish shared native payloads as an immutable Conda channel."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import tomllib
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".conda-demo"
DEFAULT_SEED = "vroom-conda-frozen-v1"
IMAGE = "cargo-vroom-pass4:rocky8"
REPO_API = "/service/rest/v1/repositories/conda/hosted"
PREFIX = "vroom-demo-"
RECIPES = tomllib.loads(Path(__file__).with_name("packages.toml").read_text())

sys.path[:0] = [str(ROOT / "demo"), str(ROOT / "experiments")]
from produce import ROCKY, WORKLOAD
from nexus import NEXUS, admin_token, basic_token, compose, eula, wait_for_nexus


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


def call(path, *, method="GET", token=None, data=None):
    headers = {"Authorization": token} if token else {}
    if isinstance(data, dict):
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    elif data is not None:
        headers["Content-Type"] = "application/octet-stream"
    with HTTP.open(Request(NEXUS + path, data, headers, method=method), timeout=60) as response:
        return response.status, response.read()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def repository_settings(seed, policy):
    return {"name": seed, "online": True, "storage": {
        "blobStoreName": "default", "strictContentTypeValidation": True, "writePolicy": policy,
    }}


def create_repository(seed, admin, policy):
    try:
        _, body = call(f"{REPO_API}/{seed}", token=admin)
    except HTTPError as error:
        if error.code != 404:
            raise
        call(REPO_API, method="POST", token=admin, data=repository_settings(seed, policy))
        _, body = call(f"{REPO_API}/{seed}", token=admin)
    repo = json.loads(body)
    actual = repo["storage"]["writePolicy"]
    acceptable = {"ALLOW", "DENY"} if policy == "ALLOW" else {"ALLOW_ONCE"}
    if (repo["format"], repo["type"], repo["online"]) != ("conda", "hosted", True) or actual not in acceptable:
        raise ValueError(f"Unexpected Nexus repository configuration: {seed} ({actual})")
    return actual


@contextmanager
def publisher(seed, admin):
    """Give a temporary publisher access only to this repository."""
    role = seed + "-publisher"
    roles = "/service/rest/v1/security/roles"
    users = "/service/rest/v1/security/users"
    privileges = [f"nx-repository-view-conda-{seed}-{verb}" for verb in ("read", "browse", "add", "edit")]
    try:
        call(roles, method="POST", token=admin, data={
            "id": role, "name": role, "description": "Local synthetic Conda publisher",
            "privileges": privileges, "roles": [],
        })
    except HTTPError as error:
        if error.code not in (400, 409):
            raise
        existing = json.loads(call(f"{roles}/{role}", token=admin)[1])
        if set(existing["privileges"]) != set(privileges) or existing["roles"]:
            raise ValueError(f"Unexpected privileges for {role}") from error
    user = role + "-" + secrets.token_hex(4)
    password = secrets.token_urlsafe(24)
    call(users, method="POST", token=admin, data={
        "userId": user, "firstName": "Fixture", "lastName": "Publisher",
        "emailAddress": "publisher@example.invalid", "password": password,
        "status": "active", "roles": [role],
    })
    try:
        yield basic_token(user, password)
    finally:
        call(f"/service/rest/v1/security/users/{user}", method="DELETE", token=admin)


def plan():
    for source, settings in RECIPES.items():
        name = PREFIX + settings.get("name", source)
        noarch = settings.get("noarch", False)
        subdir = "noarch" if noarch else "linux-64"
        build = settings.get("build", "portable_0" if noarch else "rocky8_0")
        for version in settings["versions"]:
            filename = f"{name}-{version}-{build}.conda"
            yield (subdir, filename), (source, version, name, build, settings)


def produce(directory, packages):
    directory.mkdir(parents=True, exist_ok=True)
    if subprocess.run(["docker", "image", "inspect", IMAGE], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["docker", "build", "--platform", "linux/amd64", "--build-arg",
                        f"BASE={ROCKY[8]}", "-t", IMAGE, "-f", WORKLOAD / "Dockerfile",
                        WORKLOAD], check=True)
    subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64",
                    "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
                    "--volume", f"{ROOT / 'demo'}:/demo:ro",
                    "--volume", f"{directory}:{directory}", IMAGE,
                    "python3.12", "/demo/produce.py", "prepare", directory,
                    *(f"{source}@{version}" for source, version in packages)], check=True)


def recipe(payload, name, version, build, subdir, settings):
    # JSON is YAML. Keep the producer's ELF files, modes and relative symlinks.
    result = {
        "package": {"name": name, "version": version},
        "source": {"path": str(payload), "use_gitignore": False, "target_directory": "payload"},
        "build": {
            "string": build, "number": settings.get("number", 0),
            "script": [
                f'target="$PREFIX/share/vroom/{name}"',
                'mkdir -p "$target"',
                'cp -a payload/. "$target"',
                'rm -f "$target/Cargo.toml" "$target/stub.rs"',
            ],
            "dynamic_linking": {"binary_relocation": False},
        },
        "requirements": {"run": settings.get("requires", [])},
        "about": {"summary": "Prepared native shipment quote demonstration payload"},
    }
    if subdir == "noarch":
        result["build"]["noarch"] = "generic"
    return result


def build_missing(directory, payloads, builder, missing):
    output = directory / "packages"
    missing = {key: value for key, value in missing.items() if not (output.joinpath(*key)).is_file()}
    producer = directory / "producer"
    for source, version, *_ in missing.values():
        if payloads is not None and not (payloads / f"{source}-{version}").is_dir():
            raise ValueError(f"Qualified payload is missing: {payloads / f'{source}-{version}'}")
    if payloads is None:
        producer.mkdir(parents=True, exist_ok=True)
        unprepared = [(s, v) for s, v, *_ in missing.values() if not (producer / f"{s}-{v}").is_dir()]
        if unprepared:
            with tempfile.TemporaryDirectory(prefix="producer-", dir=directory) as scratch:
                staging = Path(scratch)
                produce(staging, unprepared)
                for source, version in unprepared:
                    name = f"{source}-{version}"
                    (staging / name).replace(producer / name)
        payloads = producer
    for (subdir, filename), (source, version, name, build, settings) in missing.items():
        native_recipe = directory / "recipes" / filename.removesuffix(".conda") / "recipe.yaml"
        native_recipe.parent.mkdir(parents=True, exist_ok=True)
        native_recipe.write_text(json.dumps(
            recipe(payloads / f"{source}-{version}", name, version, build, subdir, settings),
            indent=2) + "\n")
        cache = directory / "builder-cache"
        subprocess.run([builder, "build", "-r", native_recipe, "--no-config",
                        "--test", "skip", "--package-format", "conda", "--output-dir", output],
                       check=True, env=dict(os.environ, RATTLER_CACHE_DIR=str(cache),
                                            XDG_CACHE_HOME=str(cache)), stdout=sys.stderr)


def upload(path, read_path, archive, token):
    data = archive.read_bytes()
    try:
        call(path, method="PUT", data=data)
    except HTTPError as error:
        if error.code not in (401, 403):
            raise
        denied = error.code
    else:
        raise RuntimeError("Anonymous Conda publishing unexpectedly succeeded")
    status, _ = call(path, method="PUT", token=token, data=data)
    if digest(call(read_path)[1]) != digest(data):
        raise RuntimeError(f"Uploaded bytes differ: {archive.name}")
    print(f"{archive.name} PUT {status}, anonymous PUT {denied}, SHA-256 {digest(data)}",
          file=sys.stderr, flush=True)


def seed_channel(seed, payloads, builder, *, write_once=False):
    if not re.fullmatch(r"vroom-conda-[a-z0-9-]+", seed):
        raise ValueError("Use a dedicated vroom-conda-* seed name")
    if not write_once and not seed.startswith("vroom-conda-frozen-"):
        raise ValueError("Use a dedicated vroom-conda-frozen-* snapshot name")
    compose("up", "-d", "nexus")
    server = wait_for_nexus()
    admin = admin_token()
    if not eula(admin)["accepted"]:
        raise RuntimeError("Review the Nexus Community Edition EULA. See CONDA.md.")
    anonymous = json.loads(call("/service/rest/v1/security/anonymous", token=admin)[1])
    if not anonymous["enabled"]:
        raise RuntimeError("This demo requires an existing anonymous read setup on the dedicated Nexus.")

    policy = create_repository(seed, admin, "ALLOW_ONCE" if write_once else "ALLOW")
    path = f"/repository/{seed}"
    directory = STATE / seed
    missing = {}
    for (subdir, filename), settings in plan():
        try:
            call(f"{path}/{subdir}/{filename}")
        except HTTPError as error:
            if error.code != 404:
                raise
            missing[subdir, filename] = settings
    if missing:
        if policy == "DENY":
            raise RuntimeError(f"Incomplete frozen seed {seed}; initialize a new seed")
        build_missing(directory, payloads, builder, missing)
        with publisher(seed, admin) as token:
            for subdir, filename in missing:
                upload(f"{path}/main/{subdir}/{filename}", f"{path}/{subdir}/{filename}",
                       directory / "packages" / subdir / filename, token)

    for subdir in ("linux-64", "noarch"):
        expected = {filename for folder, filename in dict(plan()) if folder == subdir}
        _, raw = call(f"{path}/{subdir}/repodata.json")
        indexed = json.loads(raw)["packages.conda"]
        omitted = expected - set(indexed)
        known_omission = {"vroom-demo-platform-1.0.1-rhel9_1.conda"}
        if (not write_once and server.startswith("Nexus/3.95.6-01")
                and omitted == known_omission and not set(indexed) - expected):
            print("Nexus omitted rhel9_1 from linux-64 repodata; verifying its served archive "
                  "against the local copy when available. See CONDA.md.", file=sys.stderr)
        elif omitted or set(indexed) - expected:
            raise RuntimeError(f"Unexpected {subdir} repodata: {expected ^ set(indexed)}")
        for filename in expected:
            downloaded = digest(call(f"{path}/{subdir}/{filename}")[1])
            archive = directory / "packages" / subdir / filename
            if ((filename in indexed and downloaded != indexed[filename]["sha256"])
                    or (archive.is_file() and downloaded != digest(archive.read_bytes()))):
                raise RuntimeError(f"Served archive differs: {filename}")
    if policy == "ALLOW":
        call(f"{REPO_API}/{seed}", method="PUT", token=admin,
             data=repository_settings(seed, "DENY"))
        if create_repository(seed, admin, "ALLOW") != "DENY":
            raise RuntimeError(f"Could not freeze {seed}")
    print(f"{server}: verified native hosted repodata and archives", file=sys.stderr)
    return NEXUS + path


def index_local(seed, payloads, builder, *, mirror):
    directory = STATE / seed
    channel = directory / "packages"
    if mirror:
        for subdir, filename in dict(plan()):
            _, downloaded = call(f"/repository/{seed}/{subdir}/{filename}")
            archive = channel / subdir / filename
            if archive.is_file():
                if digest(archive.read_bytes()) != digest(downloaded):
                    raise RuntimeError(f"Local archive differs from {seed}: {filename}")
            else:
                archive.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=archive.parent, delete=False) as output:
                    output.write(downloaded)
                Path(output.name).replace(archive)
    else:
        build_missing(directory, payloads, builder, dict(plan()))
    subprocess.run([STATE / "tools/miniforge/bin/python", "-m", "conda_index", channel], check=True)
    return channel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--payloads", type=Path, help="reuse qualified Pass 4 producer directories")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write-once", action="store_true", help="test Nexus Disable redeploy directly")
    mode.add_argument("--local", action="store_true", help="build and index a standard local channel")
    parser.add_argument("--from-nexus", action="store_true", help="index the exact hosted archives locally")
    parser.add_argument("--builder", type=Path, default=STATE / "tools/rattler-build")
    args = parser.parse_args()
    payloads = args.payloads.resolve() if args.payloads else None
    if args.from_nexus and (not args.local or payloads):
        parser.error("--from-nexus requires --local and uses hosted payloads")
    if not re.fullmatch(r"vroom-conda-[a-z0-9-]+", args.seed):
        parser.error("Use a dedicated vroom-conda-* seed name")
    directory = STATE / args.seed
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.local:
            print(index_local(args.seed, payloads, args.builder.resolve(), mirror=args.from_nexus))
        else:
            print(seed_channel(args.seed, payloads, args.builder.resolve(), write_once=args.write_once))


if __name__ == "__main__":
    main()
