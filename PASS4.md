# Pass 4 Cargo qualification

## Changes

- CMake integrates the shared crate by name through `cargo_make_available`.
  That helper stages symlink-preserving inner TARs by checksum in the build
  directory and uses the same excluded subdirectory path as other native
  libraries. The application consumes the imported target. It does not
  open-code the crate layout.
- A single Rocky 8 producer invocation prepares the common payloads and the
  two small platform-label archives. The full target builds supersede the
  variant-only smoke executable. The native producer CLI can prepare and
  inspect the fixture distributions independently of Cargo and Nexus.
- Install and CPack share one generated per-configuration executable check.
  The manifest/lock identities, build stamp, early CPack check and deferred
  scope hooks remain. Each protects a distinct boundary. Unbuildable Rust stubs and the existing CMake/CPack entry points remain.
- Nexus startup uses the hosted API directly. The Swagger document added
  no evidence beyond real repository creation and intermittently failed
  after restart. EULA, online/write-once and authentication checks remain.
- The final write-once seed is separate from the Ubuntu-produced Pass 3
  seed. One locked graph and one copy of the common native payloads serve
  all qualified environments, using Cargo features for the two platform
  archives.

The reusable integration is 365 lines including comments and whitespace
across `scripts/{publish,download,unpack}.py` and
`cmake/CargoDependencies.cmake`. The demo's own CMakeLists and hooks add 170
lines for its particular build, coverage, install and packaging. The fixture
producer, acceptance driver and earlier experiment suites are separate
tooling. Their registry setup, failure injection and evidence collection are
specific to the demonstration.

## Observed environment

All runs used x86-64 Ubuntu 24.04.2 under WSL or x86-64 Rocky containers
under Docker Engine 29.1.3 and Compose 2.40.3. Nexus Community Edition
3.95.6-01 used `sonatype/nexus3:3.95.6-alpine` at digest
`sha256:f91b078cc1338007091ddc2338276554bd0c0f6aea877c92d7c1ceebf0541ae1`.
Cargo 1.99.1 (`5f94df478`) and rustc 1.99.1 (`58cf8f9c3`) ran on all
three systems.

| Tool | Ubuntu 24.04.2 WSL | Rocky Linux 8.10 | Rocky Linux 9.7 |
| --- | --- | --- | --- |
| CMake, CTest, CPack | 3.28.3 and 3.27.9 | 3.27.9 | 3.27.9 |
| G++ and gcov | 13.3.0-6ubuntu2~24.04.1 | 8.5.0-31.el8_10 | 11.5.0-17.el9_9 |
| libstdc++ package | 14.2.0-4ubuntu2~24.04.1 | 8.5.0-31.el8_10 | 11.5.0-17.el9_9 |
| glibc package | 2.39-0ubuntu8.12 | 2.28-251.el8_10.2 | 2.34-290.el9_9 |
| CPython package | 3.12.3-1ubuntu0.17 | 3.12.16-2.el8_10 | 3.12.16-2.el9_9 |
| Git | 2.43.0 | 2.43.7 | 2.52.0 |
| binutils | 2.42-4ubuntu2.8 | 2.30-128.el8_10 | 2.35.2-72.el9 |
| RPM inspection | Rocky 8 container | 4.14.3-34.el8_10 | 4.16.1.3-43.el9_9 |

| Container | Base image digest (`rockylinux/rockylinux`) | Built image ID |
| --- | --- | --- |
| Rocky 8.10 | `sha256:e8a49c5403b687db05d4d67333fa45808fbe74f36e683cec7abb1f7d0f2338c6` | `sha256:a4cfcee917dc674cbbef1ad6cd32fb73be5d6f3f9ed0b3c10f75d1bd862a8650` |
| Rocky 9.7 | `sha256:53f4c6dcb34e1403bd93207351f0af9a593610faeb7165cb8a037346765199b0` | `sha256:3880c94aacc6b78d17ca1e57ac4439098d233b7b5bc2e33526fc306f05eff061` |

The base images and Cargo, rustc and CMake archives are pinned. Rocky DNF
mirrors supply the system packages at build time, so a later image rebuild
can pick up updated RPM releases. Qualification covers these Rocky images.
Red Hat Enterprise Linux installations, other architectures and other Python
majors remain untested.

## Runtime and toolchain

Cargo 1.99.1 asks `rustc` for host information during metadata acquisition.
The first Rocky image attempt included Cargo alone and failed at
`rustc -vV`. The pinned image now includes matching rustc 1.99.1. No Rust
target is compiled. The first GCC 8 build also exposed unresolved
`std::filesystem` symbols. The executable links the standard
`stdc++fs` archive for GNU compilers older than 9.

The Rocky 8 produced PyInstaller 6.16.0 executable carries CPython 3.12.16
and its native libraries, including `libssl.so.1.1` and
`libcrypto.so.1.1`. `pyi-archive_viewer --list` found the generator
and `libpython3.12.so.1.0` inside the Cargo-acquired ELF. `readelf -VW`
reported GLIBC_2.14 as the highest version required by the bootloader and
GLIBC_2.28 for the extracted interpreter. The build ran the actual
generator to produce its C++ input on each platform.

gcovr 8.4 runs under the consumer's external x86-64 CPython 3.12 with
lxml 6.2.0 and MarkupSafe 3.0.4 wheels selected on Rocky 8. The lxml ELF
extensions require at most GLIBC_2.25, and the MarkupSafe speedups require
GLIBC_2.14. The runner checks
the acquired static archive, shared library, bundled generator,
native Python extensions and application with `readelf`, then uses
`ldd` on the ELF payloads to check resolution. The coverage target runs
the gcov selected by the active GCC. The runtime remains specific to
the tested CPython and Linux ABI.

## Qualification commands

Follow the [demo setup](DEMO.md#setup) and run the following serially.
The two Ubuntu commands use the system CMake 3.28.3 and the project-local
3.27.9 documented in [Pass 2](PASS2.md#run-the-nexus-smoke-tests).

~~~bash
python3 -m unittest discover -s demo -v
python3 -m unittest discover -s experiments -v
python3 demo/run.py --rocky 8
python3 demo/run.py --rocky 9
python3 demo/run.py
python3 demo/run.py --cmake .pass2/cmake-3.27.9/bin/cmake
python3 experiments/run.py
python3 experiments/pass2.py
git diff --check
~~~

## Acceptance observations

| Full acceptance run | Result | Evidence directory |
| --- | --- | --- |
| Rocky 8.10, CMake 3.27.9 | Passed | `.pass4/demo-ldidm1xy/` |
| Rocky 9.7, CMake 3.27.9 | Passed | `.pass4/demo-0rk0unz5/` |
| Ubuntu 24.04.2 WSL, CMake 3.28.3 | Passed | `.pass4/demo-ie7kglv3/` |
| Ubuntu 24.04.2 WSL, CMake 3.27.9 | Passed | `.pass4/demo-tv4rh659/` |

The original bootstrap evidence is in `.pass4/demo-5g7bv8xi/`.
Its publish operations succeeded before the first Rocky consumer exposed
the missing rustc prerequisite. The follow-up GCC 8 link failure is in
`.pass4/demo-3d5va2r8/`. The four passing runs used the same seeded artifacts.

The first Pass 4 bootstrap created the new final repository and published
15 crate versions through the authenticated Nexus API. Each consumer started
with an empty Cargo home and used the loopback sparse registry and Git source
from inside its own environment. Both Rocky runs selected their own platform
feature automatically and built against the common Rocky 8 artifacts.

- CTest ran the GoogleTest quote cases. gcovr reported both instrumented quote
  source lines covered and rendered the separate theme. Offline replay
  rebuilt the program in a new build directory and generated real coverage
  with Nexus and Git both stopped.
- The installed and TGZ-extracted executables reported the expected quote and
  currency, loaded their deployed SONAME, and preserved both symlinks. Dependency
  install rules stayed excluded. RPM queries and cpio inspection confirmed
  both component versions, architectures and payloads. The RPMs matched the
  locked Cargo payloads byte for byte.
- An injected messages RPM archive 404 left cold configure, build, test and
  ordinary install working. CPack failed during the outage and recovered on
  the same build without changing its inputs or executable. Cold inactive
  index and Git outages failed during resolution as expected.
- A precise Cargo update changed the quote from 46 to 53 on an incremental
  build. Direct install and CPack rejected stale and configure-only builds.
  The baseline lock was restored. Invalid and simultaneous platform selection
  failed. Pass 2 also exercises missing locks and manifest-only edits.
- After Nexus and Git restarted, a fresh Cargo home acquired all 14 locked
  archives. Each compressed crate hash matched the lock and extracted file
  bytes and executable modes matched the archive. A warm offline replay
  issued no registry requests and left cached dependency files unchanged.

The 11 Cargo configuration preflight cases passed. All six Pass 1 groups
passed in `.pass1/vroom-ebv4pztw/`. Pass 2 passed with both
CMake versions in `.pass2/vroom-pass2-o_wjesm6/`. Its first attempt and an
initial walkthrough hit a Nexus HTTP 500 in the read-only Swagger endpoint
after restart. Nexus logged a `ConcurrentModificationException`. The
affected commands passed with the unused request removed. The genuine hosted
API and publish/read checks still ran.

The [documented walkthrough](DEMO.md#walkthrough) also passed in a separate
checkout with an empty Cargo home and no lock. It built the default and test
trees, ran CTest and coverage, installed and packaged, moved the quote from
46 to 53, then restored 46. A second developer shell reused the existing
lock and cache to package and run coverage offline. The lock checksum stayed
the same across sessions. Compose teardown retained the volume. Evidence
is in `.pass4/walkthrough-EobS6q/{first,reopen}.log`.

The baseline lock SHA-256 was
`2161314efd37fe327cdfd018f2e4c73ef69030b0fb0e9b4e711f8c82b60b1cba`.
The Git revision was `5f7d8becb022630f005074d30ad028a62ac43fe1`.
A separate rebuild of the same rules RPM retained its package metadata and
payload while changing the RPM digest. Keep the lock with its immutable
seed even when another seed uses the same version strings.

## Comparison baseline for issue #8

Cargo owns version selection, registry authentication, exact locking,
archive checksums, cache reuse and Git acquisition. Normal consumers keep
`Cargo.toml`, one seed-specific `Cargo.lock`, alternate-registry configuration
and their CMake project. Native integration adds marker-aware graph traversal,
duplicate native name and platform checks, build-owned TAR staging and CMake
hooks for deferred scopes. `cargo publish --registry vroom --no-verify`,
`cargo generate-lockfile`, `cargo metadata --locked` with feature selection
and `cargo update -p ... --precise ...` remain the principal Cargo operations.
CMake and CPack own all compilation, test, install and packaging work.

The default acquire selects the build libraries and generator. Test, coverage,
install and package each acquire their own additional archives. An unavailable
component archive leaves ordinary build, test and installation usable while
the complete locked graph remains resolvable. A cold inactive index or Git
outage can still stop resolution. Cargo features are additive and cannot
enforce native ABI/target compatibility. The integration checks for multiple
active names and simultaneous platform features. Symlink-sensitive crates use
an extra TAR because ordinary Cargo packaging flattens symlinks. The tested
artifact size range is documented in [Pass 1](RESULTS.md#native-integrity-and-artifact-size).

### Representative acquisition measurements

These are single local runs against the seeded Nexus and local Git fixture.
The timing records are in `.pass4/demo-cfzqp8q5/` on Ubuntu, and
`.pass4/demo-_65f8ouq/` and `.pass4/demo-qow83f__/` on Rocky.
The cold rows use separate empty Cargo homes. Timing is wall-clock for the
whole command, including CMake detection or the coverage work where
applicable. Byte counts are HTTP 200 crate bodies counted by the proxy.
Index and Git traffic are outside those byte counts.

| Ubuntu WSL with CMake 3.28.3 | Seconds | Crate archives | Crate bytes |
| --- | ---: | ---: | ---: |
| Cold default configure | 5.212 | 5 | 7,651,907 |
| Warm locked build metadata | 0.040 | 0 | 0 |
| First coverage target after tests | 0.728 | 2 | 6,626,510 |
| Cold package-only metadata | 0.164 | 2 | 4,505 |
| Offline coverage target | 0.625 | 0 | 0 |

Immediately after cold default configure, the Ubuntu Cargo home contained
15,554,592 regular-file bytes, including downloaded crates, registry
extraction, index data and Git cache. The separate build-owned shared
library staging contained 8,470 regular-file bytes. On Rocky 8 and 9, cold
default configure fetched six archives including the selected platform
library. It took 1.358 s and 1.305 s with 7,653,315 and 7,653,314 crate
bytes respectively. Their timers include Docker process startup. Offline
reruns issued no registry requests.

## Shared workload handoff

The [workload](demo/workload) and [producer CLI](demo/produce.py) remain
package-manager independent. Run `python3.12 demo/produce.py --help` for
`prepare DIRECTORY NAME@VERSION ...` and `verify-rpm`. Use the Rocky 8 image
defined in [the Dockerfile](demo/workload/Dockerfile) to reproduce the
qualified binaries. Construction requires the public producer inputs and
wheel requirements. Console output is `quote=46 platform=host`,
`quote=46 platform=rhel8` or `quote=46 platform=rhel9`, with
`currency=credits` on installed runs. Static 1.1.0 changes the quote to 53.
The separate coverage theme renders the shipment banner, and the TGZ contains
both noarch RPMs with their original bytes.

The final seed published one or two versions per `vroom-demo-` crate. It
contains units 1.0.0,
static 1.0.0 and 1.1.0, shared 1.1.0, generator 1.0.0, cmake 1.0.0,
googletest 1.16.0, test-data 1.0.0, gcovr 8.4.0, coverage-theme 1.0.0,
runtime 1.0.0, rules 2.3.0, messages 4.1.0, and rhel8/rhel9 1.0.1.
Git source is `vroom-demo-source` 1.0.0. See the
[registry and lock lifecycle](DEMO.md#registry-and-lock-lifecycle).
