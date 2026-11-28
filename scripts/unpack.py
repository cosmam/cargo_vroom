#!/usr/bin/env python3
"""Extract an optional inner TAR into a new, owned directory."""

import argparse
from pathlib import Path
import shutil
import tarfile


def safe_member(member, destination):
    path = Path(member.name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Unsafe archive path: {member.name}")
    if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
        raise ValueError(f"Unsupported archive member: {member.name}")
    return tarfile.data_filter(member, destination)


def unpack(source, destination):
    destination.mkdir(mode=0o700)
    try:
        with tarfile.open(source, "r:", errorlevel=2) as archive:
            archive.extractall(destination, filter=safe_member)
        # A later archive member can change what an earlier link points to.
        root = destination.resolve()
        for path in root.rglob("*"):
            if path.is_symlink() and not path.resolve().is_relative_to(root):
                raise ValueError(f"Unsafe archive link: {path.relative_to(root)}")
    except BaseException:
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        unpack(args.archive, args.destination)
    except (OSError, ValueError, RuntimeError, tarfile.TarError) as error:
        parser.exit(1, f"Unpack failed: {error}\n")


if __name__ == "__main__":
    main()
