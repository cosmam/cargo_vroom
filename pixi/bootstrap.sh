#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
tools="$root/.pixi-demo/tools"
release=v0.85.0
asset=pixi-x86_64-unknown-linux-musl.tar.gz
digest=e3c34f16cb634d5f20ffd4aa60a2844b3cacbdb16b0566c2dfe1d89619f13cab

mkdir -p "$tools"
stage=$(mktemp -d "$tools/bootstrap.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
curl --fail --location --silent --show-error --retry 3 \
    "https://github.com/prefix-dev/pixi/releases/download/$release/$asset" -o "$stage/$asset"
printf '%s  %s\n' "$digest" "$stage/$asset" | sha256sum --check
tar -xzf "$stage/$asset" -C "$stage" pixi
"$stage/pixi" --version
mv -f -- "$stage/pixi" "$tools/pixi"
