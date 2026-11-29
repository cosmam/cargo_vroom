#!/usr/bin/env bash
# Install pinned tools in the checkout without shell initialization.
set -euo pipefail
cd "$(dirname "$0")/../.."
test "$(uname -sm)" = "Linux x86_64"
mkdir -p .conda-demo/tools
cd .conda-demo/tools
download() {
    curl --fail --location --silent --show-error --retry 2 --output "$1" "$2"
    echo "$3  $1" | sha256sum -c
}
if [[ ! -x miniforge/bin/conda ]]; then
    installer=Miniforge3-26.9.4-2-Linux-x86_64.sh
    download "$installer" "https://github.com/conda-forge/miniforge/releases/download/26.9.4-2/$installer" \
        bbaf16b3897da24c4be50315934ba74848f617b4495982841d6a0a60e0edbbdf
    mkdir -p "$PWD/bootstrap-home"
    HOME="$PWD/bootstrap-home" XDG_CONFIG_HOME="$PWD/bootstrap-home" \
        XDG_CACHE_HOME="$PWD/bootstrap-home" bash "$installer" -b -p "$PWD/miniforge"
fi
if [[ ! -x rattler-build ]]; then
    download rattler-build \
        https://github.com/prefix-dev/rattler-build/releases/download/v0.81.0/rattler-build-x86_64-unknown-linux-musl \
        ac26cd297398a763ddaf473ea4adc01c1eb1993a864d2292a00cd1d94e6746dc
    chmod +x rattler-build
fi
test "$(miniforge/bin/conda --version)" = "conda 26.9.4"
test "$(./rattler-build --version)" = "rattler-build 0.81.0"
