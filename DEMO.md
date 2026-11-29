# Native shipment quote demo

Cargo acquires the dependencies. CMake builds the quote executable and
GoogleTest suite. CPack assembles the executable, runtime configuration,
shared library and two component RPMs in one TGZ.

## Setup

Use an x86-64 Ubuntu 24.04 checkout in WSL or on Linux with a local Docker
Engine and Compose, stable Cargo and rustc, Python 3.12, Git, GCC/G++ with
matching gcov, GNU binutils and CMake/CTest/CPack 3.27 or later.
The first run fetches pinned Rocky images, Linux tool archives, GoogleTest
source and Python wheels from public repositories. Native payloads and RPMs
are produced inside Rocky 8. The Rocky consumers use host networking on
the local Linux Docker Engine so Cargo sees the same loopback registry and
Git URLs as Ubuntu. This arrangement assumes the Docker daemon shares the
checkout host's network namespace. [Docker host networking](https://docs.docker.com/engine/network/drivers/host/)

Run one demo or experiment at a time, with ports 18081–18083 available. Keep
the checkout and its ancestors clear of `.cargo/config` and
`.cargo/config.toml`. The runner generates isolated configuration and
validates an existing demo Cargo home before giving Cargo the local read
credential. If you changed the admin password, set `VROOM_NEXUS_PASSWORD`
in your environment. [Cargo configuration hierarchy](https://doc.rust-lang.org/cargo/reference/config.html#hierarchical-structure)

~~~bash
docker compose up -d nexus
~~~

On a fresh volume, review the EULA and run
`python3 experiments/nexus.py --accept-eula` if you agree. Skip that command
when the local instance already has a recorded choice.
[Sonatype Community Edition EULA](https://www.sonatype.com/dnt/usage/community-edition-eula)

## Walkthrough

From a fresh checkout, open the developer shell and explicitly initialize its
one lockfile. The shell keeps the localhost proxy and Git fixture available
and uses `.pass4/cargo` as its Cargo home.

~~~bash
python3 demo/run.py --shell --initialize-lock
~~~

Inside that shell, build and exercise the workload.

~~~bash
cargo tree --locked
cmake -S . -B build
cmake --build build
./build/vroom-quote

cmake -S . -B build-test -DBUILD_TESTING=ON -DENABLE_COVERAGE=ON
cmake --build build-test
ctest --test-dir build-test --output-on-failure
cmake --build build-test --target coverage

cmake --install build --prefix "$PWD/install"
./install/bin/vroom-quote --installed
cpack --config build/CPackConfig.cmake -B build/packages
tar -tzf build/packages/vroom-demo.tar.gz
~~~

Ubuntu prints `quote=46 platform=host`. The installed executable appends
`currency=credits` and loads the packaged fees library via its relative
RPATH. The HTML report is at `build-test/coverage/index.html` and includes
the custom shipment banner. The TGZ includes
`components/vroom-demo-rules-2.3.0-1.noarch.rpm` and
`components/vroom-demo-messages-4.1.0-1.noarch.rpm`.

CMake selects `rhel8` or `rhel9` from `/etc/os-release`, with `host` as
the Ubuntu fallback. You can override that selection with a single
`-DVROOM_PLATFORM=rhel8` or `-DVROOM_PLATFORM=rhel9` on configure. Configure
a separate build directory for each platform or build type.

A scoped update changes the quote. Restore the baseline after you try it.

~~~bash
cargo update -p vroom-demo-static --precise 1.1.0
cmake --build build
./build/vroom-quote   # quote=53 platform=host
cargo update -p vroom-demo-static --precise 1.0.0
cmake --build build
~~~

Rebuild the intended installation target after changing the manifest or lock.
Direct install and CPack reject stale inputs, including an executable left
behind by a configure-only run.

Exit the shell to stop the local proxy and Git daemon. Use
`python3 demo/run.py --shell` to reopen it with the existing lock and cache.
Run `docker compose down` when finished. It retains the Nexus volume and its
seed.

## Acceptance and platform qualification

Run these one at a time with the same dedicated Nexus volume. Each campaign
creates a fresh consumer tree and isolated Cargo homes, explicitly generates
a baseline lock for that copy and leaves the checkout's manifest and lock
alone. Install the project-local CMake 3.27.9 as described in [Pass 2](PASS2.md#run-the-nexus-smoke-tests).

~~~bash
python3 demo/run.py
python3 demo/run.py --cmake .pass2/cmake-3.27.9/bin/cmake
python3 demo/run.py --rocky 8
python3 demo/run.py --rocky 9
~~~

The Rocky commands automatically build the pinned x86-64 images, use CMake
3.27.9, then run the same acceptance checks as Ubuntu. The runner records the
exact commands, tool versions, archive requests, checksums and timings in
`.pass4/demo-*/{commands,checks}.jsonl`. It queries and extracts both RPMs
in a container for inspection. See [Pass 4 results](PASS4.md).

## Registry and lock lifecycle

Pass 4 uses the separate write-once registry seed
`sparse+http://127.0.0.1:18082/repository/vroom-cargo-demo-final/`. The prior
Pass 3 registry and caches remain separate because ABI-qualified artifacts
may have different bytes at the same package versions. The Git fixture
uses a stable commit at `git://127.0.0.1:18083/vroom-demo-source`. Cargo
uses a temporary read credential and resolves both sources. The host publishes
missing versions through the same localhost proxy.

A lockfile identifies exact published bytes. Keep the Nexus volume and
checkout lock together. If using a pre-Pass 4 lock or replacing the seed,
save the old lock and Cargo home separately, then explicitly initialize a
lock for the new seed with a fresh Cargo home. Workflows use locked acquisition and do not regenerate it. Publish
future changes at new versions within a seed. An independently rebuilt crate
can have a different checksum even if its filename, version and payload
match. See the [lock and artifact evidence](PASS4.md).

## Migrate a native library from Maven

Keep the prepared libraries, headers, tools and CMake targets. Replace the
Maven dependency declaration with a direct dependency and its allowed
version range in the consumer's `Cargo.toml`. Declare each library's own
dependencies in its producer manifest.
Use an exact Cargo requirement such as `"=1.1.0"` when policy calls for a hard
pin. Use `cargo update -p NAME --precise VERSION` to update a lock within the
declared range.

The producer adds `[package.metadata.vroom]` with `cmake = true` for native
libraries that should integrate transitively. Publish a prepared directory
with `python3 scripts/publish.py ./distribution NAME VERSION --registry vroom`
using an authorized publisher in the configured alternate registry. Use
`--tar` for symlink-sensitive layouts. Provide a CMakeLists.txt that exports
targets with their own paths and usage requirements. In the consumer,
`cargo_resolve` selects Cargo features and `cargo_make_available(NAME)` adds
the direct library and any marked dependencies once, with dependency install
rules excluded. Existing FetchContent callers can use the resolved path.
See the [producer manifest and CMake examples](PASS2.md).

| Scope | Consumer action |
| --- | --- |
| Build | Configure CMake with defaults. The active feature downloads only the build graph and applicable platform archive. |
| Test | Configure with `-DBUILD_TESTING=ON`. It adds GoogleTest and test cases. Run CTest after building. |
| Coverage | Configure tests with `-DENABLE_COVERAGE=ON`. The `coverage` build target gets gcovr and its theme and uses the selected GCC's gcov. |
| Install | `cmake --install` acquires the runtime configuration. |
| Package | CPack runs ordinary install, then acquires the two RPMs before it writes the TGZ. |

Cold Cargo resolution still needs sparse index entries for inactive dependencies
and may need their locked Git checkout. A missing inactive archive can remain
isolated until its scope is selected. Cargo can resolve multiple incompatible
versions of a name, but active ambiguous native target names are rejected.
Platform selection is deliberate CMake policy mapped to mutually exclusive
Cargo features. Cargo itself accepts both features. Relative symlinks use an
inner TAR because ordinary Cargo packaging flattens them. The generator
bundles a CPython runtime. The coverage payload requires external x86-64
CPython 3.12, compatible native wheel ABIs and the build compiler's gcov.
See [Pass 4 results](PASS4.md) for measured platform coverage and remaining
tradeoffs.
## Initial Pass 3 results

The full campaign passed on x86-64 Ubuntu 24.04.2 WSL with CMake, CTest and
CPack 3.28.3 and 3.27.9. The environment used Cargo 1.99.1, Nexus Community
3.95.6-01, Docker 29.1.3 with Compose 2.40.3, GCC and gcov 13.3.0, glibc 2.39,
Python 3.12.3, Git 2.43.0, uv 0.11.23, PyInstaller 6.16.0, GoogleTest 1.16.0
and gcovr 8.4. Rocky Linux 9 supplied RPM 4.16.1.3.

| Check | Observed result |
| --- | --- |
| Cold configure | Default acquired five build archives. The test configure added GoogleTest, the quote inputs and the one selected RHEL variant. No Rust target was compiled. |
| Tests and coverage | CTest passed the GoogleTest quote cases. The coverage target fetched exactly gcovr and the template crate, reported both instrumented quote-source lines covered, and rendered the custom banner. |
| Installation | Normal install fetched only runtime configuration. The installed executable loaded its shared library from the install tree and read the configured currency. The SONAME links survived normal install, `DESTDIR` staging and the TGZ. Dependency install rules stayed excluded. |
| Packaging | A messages RPM archive outage left configure, build, test and install working. CPack failed during the outage and succeeded after recovery with unchanged configure files and binaries. The verified RPM payloads matched the copies inside the TGZ byte for byte. CPack with a cold Cargo home downloaded the runtime archive during install and only the two RPM archives during packaging. |
| Lock and offline use | Cold package-only metadata downloaded two archives, requested 14 index entries and populated the Git checkout. An unavailable inactive index entry or Git daemon blocked cold resolution. With both services stopped, a warm cache supported offline configure into a new build directory, build, install and CPack. After restart a fresh cache acquired all 14 locked archives and matched their SHA-256 checksums. |
| Update and variants | The deliberate static library update changed the quote from 46 to 53 on an ordinary incremental build. Direct install and CPack rejected old inputs both before and after configure-only refresh. Both runs restored the same lock hash and Git commit. The Ubuntu builds acquired exactly one requested RHEL variant, and simultaneous selection was rejected. |

The 3.28.3 run measured 2.69 s and 7,392,149 archive bytes for the cold
default configure, 0.84 s and 6,626,546 bytes for the first coverage target,
and 0.15 s and 4,513 bytes for cold package-only metadata. These measurements
used a seeded localhost Nexus and separate cold Cargo homes as applicable.
The staged shared library and header contained 15,152 regular-file bytes.
The full tested lock SHA-256 was
`13fa18461ccd0e612ba6238d95b4925a6b6a71c375b69a810882cc4452b5216a`
and the Git commit was `5f7d8becb022630f005074d30ad028a62ac43fe1`.

An independent bootstrap into a separate hosted repository produced different
crate checksums for unchanged static, shared and RPM package versions. For
example, the Cargo archive for `vroom-demo-rules 2.3.0` changed from
`c676f961ff007…` to `603adc606195…`. Rebuilding the rules RPM again preserved
its metadata and payload and changed its file digest. These results support
the seed-specific lock workflow above.

The variant archives were compiled and linked into native smoke executables
in pinned Rocky Linux 8 and 9 images. The probes ran on x86-64 with GCC 8.5.0
and glibc 2.28 for RHEL 8 and GCC 11.5.0 and glibc 2.34 for RHEL 9. The full
application and Ubuntu-produced static and shared libraries, the bundled
generator, and the gcovr runtime still need RHEL ABI qualification.

The two Pass 3 runs wrote evidence to `.pass3/demo-e04yjxdu/` and
`.pass3/demo-cqrf8t2q/`. All six Pass 1 experiment groups, the Pass 2 suite,
and the five configuration preflight tests passed. The regression evidence
is in `.pass1/vroom-70k4ntpy/` and `.pass2/vroom-pass2-sjg6gpsd/`.

The developer-shell walkthrough also passed in a clean consumer tree with a
Release build, direct install, CPack and a second shell session reusing the
same lock and Cargo cache.

## Review correction results

Both Pass 3 acceptance commands passed again on Ubuntu 24.04 WSL
with CMake, CTest and CPack 3.28.3 and 3.27.9. The runner published shared
crate 1.1.0 into the existing write-once seed and verified the locked active
graph selected it. Both campaign builds loaded the deployed SONAME from the
install and extracted TGZ trees, preserved both relative symlinks, and kept
the producer's header install rule out of the parent package. Scope selection,
RPM outage recovery, the incremental static-library update and offline reuse
all passed. The resulting baseline lock SHA-256 was
`6b3a2db3b9c6837c6f99cb2ac2fb9d867fe36fdf4a5d86e1dac5f8e10a41b2b0`
in both runs. The evidence is in `.pass3/demo-4ipl1_l5/` and
`.pass3/demo-zx62i9rr/`.

Run the configuration and earlier-pass regressions with the same local setup.

~~~bash
python3 -m unittest discover -s demo -v
python3 -m unittest discover -s experiments -v
python3 experiments/run.py
python3 experiments/pass2.py
git diff --check
~~~

The six demo preflight tests used disposable directories and mocked subprocess
and service calls. They verified the clean configuration and refusal before
startup or publishing when the work directory, actual consumer or generated
Cargo home supplied a conflicting configuration.

A developer-shell rehearsal started with the existing seed, the 1.0.0 lock
and its populated Cargo home. Release configure rejected the stale lock.
The documented `cargo update` changed only the shared-library entry. Build,
install and CPack then passed. A second shell reused the same seed and
cache for offline install and verified the migrated lock hash and symlinks.
See `.pass3/review-walkthrough.log` for the transcript.

All five earlier preflight tests, all six Pass 1 experiment groups and the
Pass 2 suite passed. The regression evidence is in
`.pass1/vroom-5tojzjve/` and `.pass2/vroom-pass2-e3cgipqc/`.
