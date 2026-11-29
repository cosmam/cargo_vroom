# Pass 2 Cargo integration

Pass 2 adds reusable Python 3.12 and CMake 3.27 helpers. Cargo publishes and
resolves dependencies, CMake builds C++, and CPack creates the TGZ. The
[purpose and evidence from Pass 1](RESULTS.md) still apply.

## Publish

From a directory with ordinary Cargo registry configuration, run:

~~~bash
python3 scripts/publish.py ./distribution my-native-package 1.0.0 --registry vroom
~~~

The helper stages the distribution in a temporary directory and runs
`cargo publish --registry vroom --no-verify` against the staged manifest. It
generates a minimal manifest and an unbuildable Rust stub when needed. For
dependencies, metadata or custom inclusion rules, provide a standalone Cargo
manifest with `--manifest producer/Cargo.toml` or put `Cargo.toml` at the
distribution root. Its `package.name` and `package.version` must match the
arguments and `package.publish` must be exactly `["vroom"]` for this command.

~~~toml
[package]
name = "my-native-package"
version = "1.0.0"
edition = "2021"
description = "Prepared native library"
publish = ["vroom"]

[dependencies]
vroom-common = { version = "1", registry = "vroom" }
~~~

Cargo applies the manifest's normal inclusion rules. Keep registry setup and
credentials outside the distribution. The helper reserves `.cargo`, `.git` and
the root `Cargo.lock`. Set `registries.vroom.index` in ordinary Cargo config and
authenticate through the configured credential provider. With `cargo:token`,
use `cargo login --registry vroom` or supply `CARGO_REGISTRIES_VROOM_TOKEN` from
a secret store. Keep separate publishing and read credentials where available.
[Cargo registry configuration](https://doc.rust-lang.org/cargo/reference/registries.html)

Use `--tar` for a payload that needs its relative symlink layout preserved.
Cargo carries that payload as `payload.tar`. If the producer manifest has a
custom `include` list, include `payload.tar` and its Rust stub. Unpack to a new
directory owned by the build or installer:

~~~bash
python3 scripts/unpack.py "$PACKAGE_ROOT/payload.tar" "$BUILD_DIR/shared-layout"
~~~

The unpacker uses Python's TAR data filter and rejects paths that leave the
destination. It removes a partially extracted directory on failure. Treat the
Cargo-acquired package as read-only and use TARs from trusted producers.
[Cargo packaging](https://doc.rust-lang.org/cargo/commands/cargo-package.html) · [Python TAR filters](https://docs.python.org/3.12/library/tarfile.html#extraction-filters)

## Acquire and integrate

Run `cargo generate-lockfile` once after configuring the published registry
and Git source. Use standard Cargo commands such as
`cargo update -p vroom-common --precise 1.1.0` for an intentional lock change.
Keep the lockfile with the exact registry and Git identities used to create it.

A consumer can add a normal library to the build feature in its manifest.

~~~toml
[features]
build = ["dep:my-native-package"]

[dependencies]
my-native-package = { version = "1.1", registry = "vroom", optional = true }
~~~

Select `build` and use `cargo_make_available(my-native-package)` in CMake.

~~~bash
python3 scripts/download.py --manifest Cargo.toml --no-default-features \
  --features build,rhel9 > cargo-metadata.json
python3 scripts/download.py --from-metadata cargo-metadata.json --package vroom-native
python3 scripts/download.py --no-default-features --features coverage --package vroom-coverage
~~~

`download.py` emits Cargo metadata, including IDs, sources, versions and
dependencies. It operates in the manifest directory and passes through
`--features`, `--no-default-features`, `--all-features`, `--offline` and
`--frozen`. Name queries require a single active package ID. It always requests
locked resolution and uses Cargo's configured cache. [Cargo metadata](https://doc.rust-lang.org/cargo/commands/cargo-metadata.html)

~~~cmake
include(cmake/CargoDependencies.cmake)
cargo_resolve(NO_DEFAULT_FEATURES FEATURES build test rhel9
    EXCLUSIVE vroom-platform-rhel8 vroom-platform-rhel9)
cargo_make_available(vroom-source)
cargo_get_path(vroom-tool TOOL_ROOT)
~~~

Set `MANIFEST` if the consumer manifest is outside `CMAKE_SOURCE_DIR`.
`OUTPUT` can name a build-owned metadata file for additional scopes or script
mode. In a `cmake -P` script or an install/CPack hook, use `cargo_resolve` and
`cargo_get_path` to acquire files when the script runs.

Name the direct CMake libraries you need. A producer opts its library into
transitive integration by setting this table in its Cargo manifest.

~~~toml
[package.metadata.vroom]
cmake = true
~~~

The helper traverses the active graph from those roots, orders dependencies
before dependents, and adds each explicit or marked library once. Unmarked
tools and resources can be read via `cargo_get_path`. Explicit lists still
work for libraries without the marker. If a native package name refers to
multiple active IDs, the helper reports the candidates. [Cargo package metadata](https://doc.rust-lang.org/cargo/reference/manifest.html#the-metadata-table)

`cargo_make_available` uses `add_subdirectory(... EXCLUDE_FROM_ALL)` with a
separate binary directory. Call it from the common parent of the libraries.
Imported targets keep CMake's usual visibility rules. A producer can mark an
imported target `GLOBAL` when sibling subdirectories need it. To use an
existing FetchContent declaration, obtain its `SOURCE_DIR` with
`cargo_get_path`. With CMake 3.27, use an excluded `add_subdirectory` when
dependency install rules must stay out of the parent install. For a crate
published with `--tar`, put its `CMakeLists.txt` at the root of the inner TAR.
When the crate has no root `CMakeLists.txt`, the helper stages the inner TAR
under the build directory by checksum and adds it the same way.
[CMake 3.27 add_subdirectory](https://cmake.org/cmake/help/v3.27/command/add_subdirectory.html)

In project mode, `cargo_resolve` tracks the consumer manifest and Cargo's
workspace lockfile as configure dependencies and exposes `CARGO_INPUT_MANIFEST`,
`CARGO_INPUT_LOCK` and `CARGO_INPUT_IDENTITY`. Normal incremental builds
reconfigure when either file changes. For deferred work, save those values in a
configured script and pass them to `cargo_check_inputs` before acquiring or
staging files. The check compares both contents and fails with reconfigure and
rebuild instructions if an input changed or went missing. The smoke install
also verifies a stamp written when the executable was linked, so configure
alone cannot make an old binary current. CPack uses the same input guard as its
project config, before the preinstall target and staging. [CMake configure dependencies](https://cmake.org/cmake/help/v3.27/prop_dir/CMAKE_CONFIGURE_DEPENDS.html) · [CPack project config](https://cmake.org/cmake/help/v3.27/module/CPack.html#variable:CPACK_PROJECT_CONFIG_FILE)

## Run the Nexus smoke tests

Use WSL and the [Nexus setup in the README](README.md#pass-1-experiments).
The runners share localhost ports 18081–18083. Run them sequentially and use
a checkout with no inherited `.cargo/config` or `.cargo/config.toml` for the
fixture tests. CMake 3.27.9 can be installed in an ignored environment with
`uv`. The default system CMake stays in place:

~~~bash
UV_CACHE_DIR="$PWD/.pass2/uv-cache" uv venv .pass2/cmake-3.27.9
UV_CACHE_DIR="$PWD/.pass2/uv-cache" uv pip install \
  --python .pass2/cmake-3.27.9/bin/python cmake==3.27.9
python3 experiments/pass2.py
~~~

The runner creates a disposable Nexus hosted repository with write-once
versions, an independent localhost Git fixture, and a copy of the legacy
experimental consumer manifest. It generates the copy's lock once and reuses it
across cold caches. Each bootstrap selects a distinct registry URL, and crate
checksums depend on the published bytes. The generated lock stays with its
fixture. The runner leaves the checkout's manifest and lock untouched. See
[the demo walkthrough](DEMO.md#registry-and-lock-lifecycle) for the
demonstration's separate lock lifecycle.

For a manual walkthrough, run `python3 experiments/pass2.py --shell`. It keeps
the registry proxy and Git server running while the shell is open, starts in
the fixture consumer directory and sets up an isolated Cargo home. Run:

~~~bash
cmake -S smoke/pass2 -B build -DBUILD_TESTING=ON -DVROOM_PLATFORM=rhel9
cmake --build build
ctest --test-dir build --output-on-failure
cmake --install build --prefix "$PWD/install"
cpack --config build/CPackConfig.cmake -B build/packages
tar -tzf build/packages/vroom-pass2.tar.gz
~~~

Configure defaults to the build scope. Pass `-DBUILD_TESTING=ON` to add
the test scope. Ordinary installation fetches the shared library from
the install scope. CPack runs those same install rules, then fetches the
package scope in a pre-build script and copies its opaque artifact into
CPack's staging directory. Coverage resources can be fetched separately with
the command above.

## Results

The Pass 2 suite passed in Ubuntu WSL with Nexus Community 3.95.6-01, Cargo
1.99.1, Python 3.12.3, GCC 13.3.0, GNU ar 2.42, Git 2.43.0 and Docker Compose
2.40.3. It exercised system CMake/CTest/CPack 3.28.3 and project-local 3.27.9.

| Check | Observed result |
| --- | --- |
| Publishing and integrity | Ten baseline versions and one compatible update published to the write-once Nexus repository. The static library, tool and resources matched the producer bytes and executable bits. Installation and TGZ preserved the shared library's two relative symlinks. |
| Cold native builds | Both caches acquired the common and native dependencies and only their selected platform variant. The default build acquired no test, coverage or package archive. The 3.27.9 build also fetched the tool and passed both CTest tests. Both native programs printed `42`. The variants printed `48` for the RHEL 8 fixture and `49` for RHEL 9. |
| Transitive CMake libraries | The Git source root pulled in its marked native dependencies. The native and platform branches shared the compiled, transitive-only common library once. The active test tool shipped a CMakeLists.txt that would fail if run. Both native configurations passed. |
| Deferred acquisition | Package archive requests were absent during configure, build and ordinary install. With the archive returning 404, CPack failed. Restoring it let CPack package the same build. Install respected `DESTDIR`, and neither installation nor CPack staged the Git dependency's unwanted header. The TGZ contained the executable, shared library and opaque artifact. |
| Dependency updates | With both CMake versions, a manifest-only edit triggered ordinary incremental reconfiguration. Direct install and CPack rejected the edit, a missing lock, and a changed lock before any registry request or file staging. After `cargo update -p vroom-common --precise 1.2.0`, `cmake --build` acquired the new library and changed the executable output from `42` to `43`. Install and packaging then succeeded. Configure alone still left direct install blocked until a build. |
| Feature scopes and lock | A cold package-only query downloaded only the package archive; a cold coverage query downloaded only the coverage archive. An all-features query downloaded all eight archives. Offline and frozen reuse issued zero registry requests with Git stopped. The baseline lock stayed byte-for-byte identical. |
| Failure diagnostics | Missing/stale locks, an inactive package lookup, missing active archives, ambiguous package IDs, simultaneous platform variants and unsafe TAR paths/links all failed as expected. A cold build also failed when the inactive packaging index entry was unavailable. A cold coverage query needed the locked Git revision. |

The successful run wrote commands and output to
`.pass2/vroom-pass2-tcvbk_ub/commands.jsonl` and registry requests and lock
evidence to the neighboring `checks.jsonl`. Selective acquisition applies to
crate archives. A cold cache still needs the indexes for inactive dependencies
and the locked Git revision. The RHEL names identify synthetic variants
compiled on Ubuntu.

All five Cargo config preflight tests and all six Pass 1 experiment groups
passed in a disposable checkout, including the Nexus shutdown/offline smoke.
The Pass 1 runner now copies its manifest into the ignored run directory.
Run the regression directly from the WSL checkout:

~~~bash
python3 -m unittest discover -s experiments -v
python3 experiments/run.py
~~~

The replay wrote evidence under
`.pass2/pass1-regression-TkuxNe/.pass1/vroom-43c4zdg4/`.
The original checkout lock had the same SHA-256 before and after the replay.
