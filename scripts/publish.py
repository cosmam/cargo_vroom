#!/usr/bin/env python3
"""Publish a prepared distribution with Cargo, without compiling Rust."""

import argparse
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import tomllib


def stage(distribution, destination, name, version, registry, template, inner_tar):
    package_manifest = distribution / "Cargo.toml"
    if package_manifest.exists():
        if template is not None and template != package_manifest:
            raise ValueError("Use either the distribution's Cargo.toml or --manifest")
        template = package_manifest
    if template is None:
        manifest = f"""[package]
name = "{name}"
version = "{version}"
edition = "2021"
publish = ["{registry}"]
include = ["**/*"]

[lib]
path = "vroom-stub.rs"
"""
    else:
        manifest = template.read_text()
    config = tomllib.loads(manifest)
    package = config.get("package", {})
    if (package.get("name"), package.get("version"), package.get("publish")) != (
        name, version, [registry]
    ):
        raise ValueError(f'The producer manifest must declare {name} {version} and publish = ["{registry}"]')

    # Inspect before copying so Cargo config cannot be taken from the payload.
    entries = sorted(distribution.rglob("*"))
    for item in entries:
        relative = item.relative_to(distribution)
        if {".git", ".cargo"} & set(relative.parts) or relative == Path("Cargo.lock"):
            raise ValueError(f"Reserved distribution entry: {relative}")
        mode = item.lstat().st_mode
        if stat.S_ISLNK(mode):
            if (not inner_tar or item == package_manifest or Path(item.readlink()).is_absolute()
                    or not item.resolve(strict=True).is_relative_to(distribution)):
                raise ValueError(f"Unsupported symlink: {relative} (use --tar for internal relative links)")
        elif not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise ValueError(f"Unsupported distribution entry: {relative}")

    if inner_tar:
        with tarfile.open(destination / "payload.tar", "w") as archive:
            for item in entries:
                if item != package_manifest and item != template:
                    archive.add(item, arcname=item.relative_to(distribution), recursive=False)
    else:
        for item in entries:
            if item == package_manifest or item == template:
                continue
            target = destination / item.relative_to(distribution)
            if item.is_dir():
                target.mkdir()
            else:
                shutil.copy2(item, target)

    (destination / "Cargo.toml").write_text(manifest)
    stub = Path(config.get("lib", {}).get("path", "src/lib.rs"))
    if stub.is_absolute() or ".." in stub.parts or stub == Path("Cargo.toml"):
        raise ValueError(f"Invalid library entry point: {stub}")
    if not (destination / stub).exists():
        (destination / stub).parent.mkdir(parents=True, exist_ok=True)
        (destination / stub).write_text('compile_error!("Native distribution, do not compile with Cargo");\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution", type=Path)
    parser.add_argument("name")
    parser.add_argument("version")
    parser.add_argument("--registry", required=True, help="configured alternate Cargo registry")
    parser.add_argument("--manifest", type=Path, help="standalone producer Cargo.toml")
    parser.add_argument("--tar", action="store_true", help="store the payload in an inner TAR")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w-]+", args.registry, re.ASCII) or args.registry.lower() == "crates-io":
        parser.error("--registry must name an alternate registry")
    if not re.fullmatch(r"[\w-]+", args.name, re.ASCII) or not re.fullmatch(
        r"[0-9A-Za-z.+-]+", args.version
    ):
        parser.error("invalid package name or version")
    try:
        distribution = args.distribution.resolve(strict=True)
        if not distribution.is_dir():
            raise ValueError(f"Expected a distribution directory: {distribution}")
        template = args.manifest.resolve(strict=True) if args.manifest else None
        with TemporaryDirectory(prefix="vroom-publish-") as scratch:
            destination = Path(scratch)
            if destination.resolve().is_relative_to(distribution):
                raise ValueError("The temporary directory must be outside the distribution")
            stage(distribution, destination, args.name, args.version, args.registry, template, args.tar)
            # Cargo discovers its normal configuration from the caller's working directory.
            return subprocess.call(["cargo", "publish", "--manifest-path", destination / "Cargo.toml",
                                    "--registry", args.registry, "--no-verify"])
    except (OSError, ValueError, RuntimeError, tarfile.TarError) as error:
        parser.exit(1, f"Publish failed: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
