"""Qualify an incompatible dependency solve with four disposable Conda packages."""

from argparse import Namespace
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
from threading import Thread

from acceptance import Campaign, unlocked
from channel.publish import build_missing
from environment import CONDA, STATE
from observe import observe

UNITS = "vroom-demo-conflict-units"
LEGACY = "vroom-demo-conflict-legacy"
CURRENT = "vroom-demo-conflict-current"


def build_channel(directory):
    packages = {
        (UNITS, "1.0.0"): [],
        (UNITS, "2.0.0"): [],
        (LEGACY, "1.0.0"): [f"{UNITS} >=1,<2"],
        (CURRENT, "1.0.0"): [f"{UNITS} >=2,<3"],
    }
    payloads = directory / "payloads"
    plan = {}
    for (name, version), dependencies in packages.items():
        payload = payloads / f"{name}-{version}"
        payload.mkdir(parents=True)
        (payload / "fixture.txt").write_text(f"{name} {version}\n")
        build = "portable_0"
        plan["noarch", f"{name}-{version}-{build}.conda"] = (
            name, version, name, build, {"requires": dependencies})
    builder = STATE / "tools/rattler-build"
    build_missing(directory, payloads, builder, plan)
    channel = directory / "packages"
    subprocess.run([CONDA.with_name("python"), "-m", "conda_index", channel], check=True)
    return channel


def qualify(campaign):
    def spec(label, *packages):
        path = campaign.directory / f"{label}.yml"
        path.write_text("channels: [nodefaults]\ndependencies:\n"
                        + "".join(f"  - {name}\n" for name in packages))
        return path

    def check_scope(label, root, version):
        _, prefix = unlocked(campaign, label, spec(label, root), indexes=True,
                              archives={name.removeprefix("vroom-demo-") for name in (UNITS, root)})
        metadata = prefix / "conda-meta"
        record, = metadata.glob(f"{UNITS}-*.json")
        assert record.name == f"{UNITS}-{version}-portable_0.json", record

    check_scope("legacy picks units 1", LEGACY, "1.0.0")
    check_scope("current picks units 2", CURRENT, "2.0.0")
    output, _ = unlocked(campaign, "combined roots are incompatible",
                         spec("combined", LEGACY, CURRENT), indexes=True,
                         archives=[], failure="LibMambaUnsatisfiableError")
    assert "PackagesNotFound" not in output and UNITS in output
    check_scope("separate scope stays solvable", CURRENT, "2.0.0")


def main():
    directory = Path(tempfile.mkdtemp(prefix="review-conflict-", dir=STATE))
    print(f"Evidence: {directory / 'evidence.jsonl'}", flush=True)
    channel = build_channel(directory)
    handler = partial(SimpleHTTPRequestHandler, directory=channel)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with observe(f"http://127.0.0.1:{server.server_port}") as (url, observer):
                qualify(Campaign(Namespace(rocky=None, cmake=Path("cmake")),
                                 directory, url, observer))
        finally:
            server.shutdown()
            thread.join()
    print("Conda conflict qualification passed.", flush=True)


if __name__ == "__main__":
    main()
