"""Export and acquire native Conda locks in isolated demo environments."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".conda-demo"
CONDA = STATE / "tools/miniforge/bin/conda"
CHANNEL = "http://127.0.0.1:18081/repository/vroom-conda-frozen-v1"
SCOPES = ("build", "test", "coverage", "install", "package", "rhel8", "rhel9")
VARIANTS = {"rhel8": ("rhel8_0", (2, 28)), "rhel9": ("rhel9_1", (2, 34))}
PLATFORM_PACKAGE = "vroom-demo-platform"
PLATFORM_VERSION = "1.0.1"
LOCK_TO_JSON = ("import json,sys; from conda.common.serialize import yaml;"
                "print(json.dumps(yaml.loads(sys.stdin.read())))")


def lock_path(locks, scope):
    return locks / f"{scope}.conda-lock.yml"


def isolated_env(cache, channel):
    parsed = urlsplit(channel)
    if (parsed.scheme, parsed.hostname) != ("http", "127.0.0.1") or (
            parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("Use a credential-free loopback HTTP channel")
    home = cache / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {key: val for key, val in os.environ.items()
           if not key.upper().startswith(("CONDA_", "_CONDA_", "_CE_", "XDG_", "PYTHON"))
           and key.upper() not in ("CONDARC", "MAMBARC", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
           and not key.lower().endswith("_proxy")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home), XDG_CACHE_HOME=str(home),
               XDG_DATA_HOME=str(home), CONDARC=os.devnull, PYTHONNOUSERSITE="1",
               CONDA_PKGS_DIRS=str(cache / "pkgs"), CONDA_ENVS_PATH=str(cache / "envs"),
               CONDA_SOLVER="libmamba", CONDA_CHANNELS=channel, CONDA_DEFAULT_CHANNELS=channel,
               CONDA_ALLOWLIST_CHANNELS=channel, CONDA_DISALLOWED_PACKAGES="",
               CONDA_CREATE_DEFAULT_PACKAGES="", CONDA_NUMBER_CHANNEL_NOTICES="0",
               CONDA_NOTIFY_OUTDATED_CONDA="false",
               CONDA_AUTO_UPDATE_CONDA="false", CONDA_REPORT_ERRORS="false",
               CONDA_REMOTE_MAX_RETRIES="0", CONDA_REMOTE_CONNECT_TIMEOUT_SECS="5",
               CONDA_REMOTE_READ_TIMEOUT_SECS="30", CONDA_PATH_CONFLICT="prevent")
    return env


def conda(cache, channel, *args, **kwargs):
    return subprocess.run([CONDA, *args], env=isolated_env(cache, channel), check=True, **kwargs)


def solve(cache, channel, prefix, spec, *pins):
    conda(cache, channel, "create", "--yes", "--quiet", "--prefix", prefix,
          "--no-default-packages", "--override-channels", "--channel", channel,
          "--format", "environment-yaml", "--file", spec, *pins)


def initialize(cache, channel, locks, scope, static_version, variant_from_archive=False):
    if scope == "build":
        pins = [f"vroom-demo-static={static_version}=rocky8_0"]
    elif scope in VARIANTS:
        pins = [f"{PLATFORM_PACKAGE}={PLATFORM_VERSION}={VARIANTS[scope][0]}"]
    else:
        pins = []
    spec = Path(__file__).with_name("environments") / (
        "platform.yml" if scope in VARIANTS else f"{scope}.yml")
    locks.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="export-", dir=locks) as scratch:
        staging = Path(scratch)
        prefix = staging / "env"
        if scope == "rhel9" and variant_from_archive:
            archive = platform_archive(channel, VARIANTS[scope][0])
            conda(cache, channel, "create", "--yes", "--quiet", "--prefix", prefix,
                  "--no-default-packages", "--override-channels", "--channel", channel, archive)
        else:
            solve(cache, channel, prefix, spec, *pins)
        exported = staging / "conda-lock.yml"
        conda(cache, channel, "export", "--prefix", prefix, "--override-channels",
              "--channel", channel, "--file", exported)
        exported.replace(lock_path(locks, scope))


@contextmanager
def serialize(cache):
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "acquire.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def platform_archive(channel, build):
    return f"{channel.rstrip('/')}/linux-64/{PLATFORM_PACKAGE}-{PLATFORM_VERSION}-{build}.conda"


def check_platform_lock(cache, channel, contents, scope):
    # Exact lock replay skips virtual package resolution. This checks the two
    # known label builds and their declared glibc floors before acquiring them.
    build, minimum = VARIANTS[scope]
    parsed = subprocess.run([CONDA.with_name("python"), "-c", LOCK_TO_JSON],
                            env=isolated_env(cache, channel), input=contents.decode(),
                            text=True, capture_output=True, check=True)
    document = json.loads(parsed.stdout)
    records = document["package"]
    floor = ".".join(map(str, minimum))
    if (document["version"] != 1 or document["metadata"]["platforms"] != ["linux-64"]
            or len(records) != 1):
        raise ValueError(f"{scope} lock must contain exactly one linux-64 platform record")
    record = records[0]
    if (record["url"] != platform_archive(channel, build) or record["name"] != PLATFORM_PACKAGE
            or record["version"] != PLATFORM_VERSION or record["manager"] != "conda"
            or record["platform"] != "linux-64" or record.get("optional", False)
            or record.get("category", "main") != "main"
            or record["dependencies"].get("__glibc") != f">={floor}"):
        raise ValueError(f"{scope} lock must select {PLATFORM_PACKAGE} {PLATFORM_VERSION} {build} "
                         f"with __glibc >={floor} from the configured channel")
    libc = os.confstr("CS_GNU_LIBC_VERSION")
    if not libc or not libc.startswith("glibc ") or tuple(map(int, libc.split()[1].split("."))) < minimum:
        raise ValueError(f"{build} requires glibc {floor} or newer, found {libc or 'unknown libc'}")


def acquire(cache, channel, lock, prefixes, offline=False, platform=None):
    contents = lock.read_bytes()
    if platform:
        check_platform_lock(cache, channel, contents, platform)
    identity = hashlib.sha256(contents).hexdigest()
    prefix = prefixes / f"{lock.name.split('.')[0]}-{identity[:24]}"
    marker = prefix / ".vroom-conda-lock"
    with serialize(cache):
        if marker.is_file() and marker.read_text() == identity:
            return prefix
        if prefix.exists():
            shutil.rmtree(prefix)
        try:
            flags = ("--offline",) if offline else ()
            conda(cache, channel, "create", "--yes", "--quiet", "--prefix", prefix,
                  "--no-default-packages", "--override-channels", "--channel", channel,
                  "--format", "conda-lock-v1", "--file", lock, *flags, stdout=sys.stderr)
            if hashlib.sha256(lock.read_bytes()).hexdigest() != identity:
                raise RuntimeError(f"Lock changed during acquisition: {lock}")
            marker.write_text(identity)
        except BaseException:
            if prefix.exists():
                shutil.rmtree(prefix)
            raise
    return prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="override the isolated lock or acquisition cache")
    parser.add_argument("--channel", default=CHANNEL)
    commands = parser.add_subparsers(dest="action", required=True)
    export = commands.add_parser("lock", help="solve and export a lock explicitly")
    export.add_argument("--locks", default=STATE / "locks", type=Path)
    export.add_argument("--static-version", choices=("1.0.0", "1.1.0"), default="1.0.0")
    export.add_argument("--variant-from-archive", action="store_true",
                        help="use the exact rhel9 archive omitted by Nexus 3.95.6 repodata")
    export.add_argument("scopes", nargs="+", choices=SCOPES)
    install = commands.add_parser("acquire", help="recreate one scope from its lock")
    install.add_argument("lock", type=Path)
    install.add_argument("prefixes", type=Path)
    install.add_argument("--offline", action="store_true")
    install.add_argument("--platform", choices=VARIANTS, help="validate the expected platform build and host glibc")
    args = parser.parse_args()
    if args.action == "lock":
        cache = (args.cache or STATE / "lock-cache").resolve()
        with serialize(cache):
            for scope in args.scopes:
                initialize(cache, args.channel, args.locks.resolve(), scope,
                           args.static_version, args.variant_from_archive)
    else:
        cache = (args.cache or STATE / "cache").resolve()
        print(acquire(cache, args.channel, args.lock.resolve(), args.prefixes.resolve(), args.offline, args.platform))


if __name__ == "__main__":
    main()
