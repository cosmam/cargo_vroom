#!/usr/bin/env python3
"""Acquire locked Cargo dependencies and query the active metadata graph."""

import argparse
import json
from pathlib import Path
import subprocess


def acquire(args):
    manifest = args.manifest.resolve(strict=True)
    command = ["cargo", "metadata", "--format-version", "1", "--locked",
               "--manifest-path", manifest]
    for features in args.features:
        command.extend(["--features", features])
    for flag in ("no-default-features", "all-features", "offline", "frozen"):
        if getattr(args, flag.replace("-", "_")):
            command.append("--" + flag)
    return json.loads(subprocess.check_output(command, cwd=manifest.parent))


def select(packages, name):
    matches = [package for package in packages if package["name"] == name]
    if not matches:
        raise ValueError(f"Inactive or missing Cargo package: {name}")
    if len(matches) > 1:
        ids = ", ".join(sorted(package["id"] for package in matches))
        raise ValueError(f"Ambiguous Cargo package {name}: {ids}")
    return matches[0]


def cmake_library(package):
    marker = (package.get("metadata") or {}).get("vroom")
    return isinstance(marker, dict) and marker.get("cmake") is True


def library_paths(nodes, packages, names):
    by_id = {package["id"]: package for package in packages}
    roots = dict.fromkeys(select(packages, name)["id"] for name in names)
    visited, paths = set(), []

    def visit(package_id):
        if package_id in visited:
            return
        visited.add(package_id)
        for dependency in nodes[package_id]:
            visit(dependency)
        package = by_id[package_id]
        if package_id in roots or cmake_library(package):
            select(packages, package["name"])  # Diagnose ambiguous native names before CMake runs.
            paths.append(str(Path(package["manifest_path"]).parent))

    for package_id in roots:
        visit(package_id)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--manifest", type=Path, default=Path("Cargo.toml"))
    source.add_argument("--from-metadata", type=Path, help="query an existing acquisition result")
    parser.add_argument("--features", action="append", default=[])
    for flag in ("no-default-features", "all-features", "offline", "frozen"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--exclusive", nargs="+", default=[], metavar="PACKAGE")
    query = parser.add_mutually_exclusive_group()
    query.add_argument("--package", help="print the active package's root directory")
    query.add_argument("--libraries", nargs="+", help="return explicit and opt-in library paths in dependency order")
    args = parser.parse_args()
    try:
        metadata = json.loads(args.from_metadata.read_text()) if args.from_metadata else acquire(args)
        nodes = {node["id"]: node["dependencies"] for node in metadata["resolve"]["nodes"]}
        packages = [package for package in metadata["packages"] if package["id"] in nodes]
        active_variants = {package["name"] for package in packages}.intersection(args.exclusive)
        if len(active_variants) > 1:
            raise ValueError(f"Mutually exclusive Cargo packages are active: {', '.join(sorted(active_variants))}")
        if args.package:
            print(Path(select(packages, args.package)["manifest_path"]).parent)
        elif args.libraries:
            print(json.dumps(library_paths(nodes, packages, args.libraries)))
        else:
            print(json.dumps(metadata))
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Locked Cargo acquisition failed (exit {error.returncode})\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cargo acquisition failed: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
