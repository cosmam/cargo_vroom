"""Seed and serve the exact synthetic routes Git repository used by Cargo."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Event

from environment import ROOT, STATE

sys.path.insert(0, str(ROOT / "experiments"))
from fixtures import GIT_PORT, commit, serve_git

REPOSITORY = "vroom-demo-source"


def seed_routes(directory):
    repo = directory / REPOSITORY
    if repo.exists():
        return repo
    shutil.copytree(ROOT / "demo/workload/git", repo)
    # Preserve the reference commit, including Cargo's inert manifest and stub.
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "vroom-demo-source"\nversion = "1.0.0"\nedition = "2021"\n'
        'publish = false\n\n[lib]\npath = "stub.rs"\n\n[dependencies]\n'
        'vroom-demo-units = { version = "1", registry = "vroom" }\n')
    shutil.copyfile(ROOT / "fixtures/unbuildable.rs", repo / "stub.rs")

    def run(*args, **kwargs):
        env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                   GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run(args, check=True, text=True, capture_output=True, env=env, **kwargs)

    run("git", "init", "--template=", "--object-format=sha1", "-b", "main", cwd=repo)
    run("git", "config", "core.autocrlf", "false", cwd=repo)
    run("git", "config", "core.filemode", "false", cwd=repo)
    commit(repo, "Shipment routes", run)
    return repo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=STATE / "git")
    args = parser.parse_args()
    repo = seed_routes(args.directory.resolve())
    with serve_git(repo.parent, REPOSITORY):
        print(f"Serving git://127.0.0.1:{GIT_PORT}/{REPOSITORY}; Ctrl-C stops the fixture.", flush=True)
        try:
            Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
