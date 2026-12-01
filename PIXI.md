# Pixi shipment quote demo

Pixi acquires the same prepared libraries, tools, test and runtime data, and
component RPMs as the [Conda demo](CONDA.md). CMake builds the shared C++
application and runs GoogleTest and gcovr. CPack creates the TGZ. The baseline
prints `quote=46`.

## Setup and walkthrough

Use x86-64 Linux or WSL with CMake/CTest/CPack 3.27 or later, GCC/G++ and matching
gcov, CPython 3.12 for the fixture and coverage, Git, GNU Make and binutils,
curl, tar, sha256sum, and Docker Engine with Compose for the local Nexus.
`bash pixi/bootstrap.sh` verifies the release archive's pinned SHA-256 and
installs Pixi 0.85.0 under `.pixi-demo/tools`. Pixi is BSD-3-Clause.
[Release and checksums](https://github.com/prefix-dev/pixi/releases/tag/v0.85.0) ·
[License](https://github.com/prefix-dev/pixi/blob/v0.85.0/LICENSE)

~~~bash
bash pixi/bootstrap.sh
docker compose up -d nexus
python3.12 conda/git_fixture.py
~~~

Wait for Nexus and keep the Git fixture running in that terminal. The
checked-in lock is for the existing read-only
`http://127.0.0.1:18081/repository/vroom-conda-frozen-v1` repository.
The consumer reads anonymously. The Conda publisher and its recorded
authentication tests describe the seed setup. If the hosted seed is absent,
recover the exact archives from the indexed mirror and check the recorded
hashes before restoring them with the existing publisher. Give rebuilt
archives a distinct seed and generate a separate native Pixi lock for its URL.
[Shared channel setup](CONDA.md#nexus-results-and-channel-handoff) ·
[15 archive digests](conda/channel/vroom-conda-frozen-v1.sha256)

In another terminal:

~~~bash
cmake -S pixi -B .pixi-demo/build
cmake --build .pixi-demo/build
.pixi-demo/build/vroom-quote

cmake -S pixi -B .pixi-demo/build -DBUILD_TESTING=ON -DENABLE_COVERAGE=ON
cmake --build .pixi-demo/build
ctest --test-dir .pixi-demo/build --output-on-failure
cmake --build .pixi-demo/build --target coverage

cmake --install .pixi-demo/build --prefix "$PWD/.pixi-demo/installed"
.pixi-demo/installed/bin/vroom-quote --installed
cpack --config .pixi-demo/build/CPackConfig.cmake -B .pixi-demo/dist
tar -tzf .pixi-demo/dist/vroom-demo.tar.gz
~~~

Open `.pixi-demo/build/coverage/index.html` for the shipment banner. The
installed executable prints `currency=credits` and loads the deployed
SONAME chain through `$ORIGIN/../lib`. The TGZ includes the genuine rules 2.3.0
and messages 4.1.0 noarch RPMs. The acceptance runner checks their hashes,
metadata and payloads and runs the extracted executable.

## Workspace, updates and source

One [manifest](pixi/pixi.toml) declares seven named environments, one
shared solve group and five singleton solves. One [native lock](pixi/pixi.lock) records every
environment's resolution. The lock has 14 package records for the baseline.
Each selected environment has its own prefix under `pixi/.pixi/envs`.
Pixi shares an isolated cache at `.pixi-demo/cache`. A full host workflow
uses five prefixes. A Rocky run uses six, including its selected variant.

| CMake entry point | Pixi environment |
| --- | --- |
| Configure | `default`, with the transitive units header |
| Configure with tests | `test` adds GoogleTest and test data and uses the same configured build targets |
| Coverage target | `coverage` adds the theme and its transitive gcovr dependency |
| Ordinary install | `install` provides runtime configuration |
| CPack | Runs install, then `package` adds the two RPMs |
| Rocky configure | `rhel8` or `rhel9` adds the platform library |

An extending test environment can contain the entire build closure and
the test dependencies with a shared solve group. Its independent prefix
still places seven package records and logical payload paths on disk.
The demo uses two add-on packages in `test`, with `default` and `test` in
the same `native` solve group. Both CMake targets use the one build prefix.
Other scopes are solved independently within the workspace lock.

~~~toml
[feature.coverage.dependencies]
vroom-demo-coverage-theme = "==1.0.0"
~~~

The lock places the theme and gcovr 8.4.0 in the `coverage` environment and
records their URLs, build strings, and SHA-256 digests.

CMake calls `pixi install --locked` for the selected scope, with the workspace
configuration, project-owned cache and an empty authentication file.
Setup needs no shell activation. To explicitly regenerate the lock or
test the compatible binary update, run the following from the checkout:

~~~bash
pixi="$PWD/.pixi-demo/tools/pixi"
export PIXI_CACHE_DIR="$PWD/.pixi-demo/lock-cache"
export PIXI_HOME="$PWD/.pixi-demo/pixi-home"
export RATTLER_AUTH_FILE="$PWD/.pixi-demo/anonymous.json"
printf '{}\n' > "$RATTLER_AUTH_FILE"
"$pixi" lock --no-config -m pixi/pixi.toml

cp pixi/pixi.toml .pixi-demo/baseline.toml
cp pixi/pixi.lock .pixi-demo/baseline.lock
sed -i '/^vroom-demo-static =/s/1\.0\.0/1.1.0/' pixi/pixi.toml
"$pixi" update --no-config -m pixi/pixi.toml -e default vroom-demo-static
cmake --build .pixi-demo/build
.pixi-demo/build/vroom-quote  # quote=53

cp .pixi-demo/baseline.toml pixi/pixi.toml
"$pixi" update --no-config -m pixi/pixi.toml -e default vroom-demo-static
cp .pixi-demo/baseline.lock pixi/pixi.lock
cmake --build .pixi-demo/build
.pixi-demo/build/vroom-quote  # quote=46
~~~

The targeted update changed the default static record. Pixi also dropped a
`channel: null` field on the direct Rocky 9 record during lock serialization.
The inspected package selections stayed the same in the other environments.
The saved lock restores the original bytes. The executable changed from
`46` to `53` and returned to `46` after restoration.

The build tracks the manifest and whole lock, selected platform and test
settings, and exact routes commit. An unrelated lock change can also trigger
reconfigure and relink. A package-only lock edit blocked CPack even when
the default package records matched the old ones. A post-link stamp prevents
install or CPack from using an executable left over after configure alone. For another prepared
library, keep its CMake target, declare its archive dependencies in the Conda
recipe, add one MatchSpec to the relevant feature, and refresh the workspace
lock explicitly.

The routes library uses CMake FetchContent and a separate full commit pin
(`VROOM_ROUTES_REVISION`). The fixture's source compiles against the same
`vroom_units` target as the packaged static library. The stable Pixi manifest
rejects a native Git package spec without the `pixi-build` preview. The preview
supports `git` and `rev` for a source package with a build backend such as
`pixi-build-cmake`. That workflow would have Pixi build and install a Conda
package. The existing CMake checkout compiles directly in the consumer
build. The baseline `pixi.lock` records only the Conda archives. Updating the pinned Git source changed `46` to `47`
and restoring the pin returned `46`. Both operations fetched zero Conda
archives. The preview
hybrid graph and exact source-lock behavior were unexecuted.
[Git source specifications](https://github.com/prefix-dev/pixi/blob/v0.85.0/docs/concepts/package_specifications.md#git-based-source-packages) ·
[Preview CMake backend example](https://github.com/prefix-dev/pixi/blob/v0.85.0/docs/build/cpp.md)

For offline use, first warm the required scopes. Set `PIXI_OFFLINE=true`
and reuse the existing routes checkout. For a fresh build directory pass
`-DFETCHCONTENT_SOURCE_DIR_VROOM_ROUTES=/absolute/path/to/vroom_routes-src`.
Configure checks its HEAD against the full pin.

## Platform and channel

Both platform targets use the real `linux-64` subdir. Native Pixi workspace
platform entries declare virtual glibc 2.28 and 2.34, and environment selection
chooses the relevant target. The aliases identify glibc floors for the same
Conda subdir. CMake defaults to `rhel8` on Rocky 8 and `rhel9`
on Rocky 9. `-DVROOM_PLATFORM=rhel8` selects the compatible lower build.
Other Linux hosts default to the workload's local platform label.

On Rocky 8, `--locked` and `--frozen` both rejected a Rocky 9 replay before
fetching its archive. Pixi reported the declaration `__glibc=2.34` and
locked requirement `__glibc >=2.34` against the detected 2.28 host.
An explicit native `--platform glibc234` override installed the archive on
Rocky 8. The CMake workflow relies on Pixi's automatic host validation.
Forcing the native platform or mocking glibc with `CONDA_OVERRIDE_GLIBC` is
outside the supported workflow.

Nexus Community Edition 3.95.6-01 serves both variant archives but omits
`rhel9_1` from repodata. The checked-in manifest uses Pixi's binary URL
specification with the exact SHA-256 for that one archive. Initial lock
generation downloads the 2,922-byte archive to read its metadata. This
retains its `__glibc >=2.34` dependency and the recorded archive bytes.
The standard Conda-index mirror exposes both build strings for ordinary
MatchSpec and unpinned solves. A shared solve group on the mirror selected
`rhel8_0` at 2.28 and `rhel9_1` at 2.34 for the two targets. The solver rejected
the Rocky 9 MatchSpec at 2.28. Locked replay rejected a swapped variant lock.
The mirror has its own channel URL and lock. Both label archives were built on Rocky 8. Their declared glibc
constraints exercise solver and host compatibility policy. Nexus 3.98.3
qualification is pending operator EULA acceptance in its isolated instance.
[Platform and host validation in Pixi 0.85.0](https://github.com/prefix-dev/pixi/blob/v0.85.0/docs/workspace/multi_platform_configuration.md)

## Acceptance

Run one campaign at a time. The runner verifies all 15 shared hashes, starts
the existing Git fixture and recording proxy on ports 18083 and 18082, and
temporarily stops and restarts the existing Nexus container for offline
checks. The mirror campaign serves the existing index on port 18084. Stop
the walkthrough Git fixture before running acceptance. Use
[Pass 4's pinned Rocky images](PASS4.md#observed-environment) for RPM validation
and the same containers for Rocky acceptance. See [Pass 2](PASS2.md#run-the-nexus-smoke-tests)
for the project-local CMake 3.27.9. The conflict fixture uses
Rattler-Build and conda-index from the [Conda bootstrap](CONDA.md#setup-and-walkthrough).

~~~bash
python3.12 pixi/verify.py --probes
python3.12 pixi/verify.py --cmake .pass2/cmake-3.27.9/bin/cmake
python3.12 pixi/verify.py --rocky 8
python3.12 pixi/verify.py --rocky 9

python3.12 conda/channel/publish.py --local --from-nexus
python3.12 pixi/verify.py --mirror --rocky 8
python3.12 pixi/verify.py --mirror --rocky 9
~~~

Each run prints its `.pixi-demo/accept-*/evidence.jsonl` path with exact
commands, versions, requests, timings and diagnostics.

### Test matrix

All six campaigns completed the native workflow, including offline replay.
Ubuntu 24.04.2 WSL used GCC and gcov 13.3.0, glibc 2.39, Python 3.12.3,
Git 2.43.0, Docker Engine 29.1.3 and Compose 2.40.3. The pinned Rocky images
used Python 3.12.16, GCC/gcov 8.5.0 and glibc 2.28 on Rocky 8.10, and
GCC/gcov 11.5.0 and glibc 2.34 on Rocky 9.7.

| Consumer | CMake | Channel | Evidence directory under `.pixi-demo` |
| --- | --- | --- | --- |
| Ubuntu WSL | 3.28.3 | Nexus CE 3.95.6-01 | `accept-d7ck6c7p` |
| Ubuntu WSL | 3.27.9 | Nexus CE 3.95.6-01 | `accept-ujcfehxc` |
| Rocky 8.10 | 3.27.9 | Nexus CE 3.95.6-01 | `accept-3itgbew7` |
| Rocky 9.7 | 3.27.9 | Nexus CE 3.95.6-01 | `accept-ef5eeddu` |
| Rocky 8.10 | 3.27.9 | Identical-byte mirror | `accept-vb_qu_l7` |
| Rocky 9.7 | 3.27.9 | Identical-byte mirror | `accept-fz3ndxfs` |

### Lock and fault results

- With an unchanged manifest and lock, both modes installed the selected
  environment without rewriting the lock. Both failed with a missing manifest
  or lock. An unsatisfiable messages constraint in the inactive package
  environment blocked unlocked installation and a targeted update. `--locked`
  rejected the stale workspace, while `--frozen` replayed the old default
  environment. Ordinary CMake uses locked installation to catch those edits.
- Cold locked and frozen installs sent repodata requests for virtual-package
  detector discovery. When the observer returned HTTP 503, Pixi fell back to
  built-in detection and installed the five exact build archives. A fresh
  solve under the same fault had no usable index.
- A selected static archive returning 404 failed the locked install. When
  the observer returned the same-length archive with one byte changed, Pixi
  reported a hash mismatch against the locked SHA-256. A cold unlocked
  default install with only the messages archive unavailable fetched its five
  build archives and the direct Rocky 9 archive needed for lock generation.
- With the messages archive returning 404, default configure, tests,
  coverage and ordinary install succeeded. CPack failed during acquisition
  and succeeded after recovery. The executable and CPack configuration
  kept their bytes and modification times.
- The four-package fixture resolved legacy with units 1.0.0 and current with
  units 2.0.0 in separate solve groups. A common group failed on the
  incompatible requirements. Adding an unsatisfiable inactive environment
  blocked a workspace update even with `-e legacy`. Frozen replay installed
  the legacy closure from the previous lock.
- When Nexus and Git were stopped, `PIXI_OFFLINE=true` recreated environments
  from the warm cache and completed a fresh CMake build, CTest, coverage,
  install and CPack with the existing pinned routes checkout. A fresh Git
  checkout with the daemon stopped failed at the clone step.

### Comparison baseline

The Pixi CMake project has 163 lines, with 33 more in its acquisition and
build-stamp templates. It reuses 56 lines of the existing native coverage,
install and packaging hooks. The bootstrap adds 18 lines. Fixture and
acceptance code are separate. The workflow needs Pixi and the usual native
toolchain. The existing Conda producer tools are used for mirror setup and the
isolated conflict test.

The verified bootstrap took 1.545 s on Ubuntu WSL, including a
33,092,502-byte download. The executable occupied 73,453,472 logical
bytes and 73,457,664 allocated bytes. The temporary archive was removed.

One Ubuntu WSL run with CMake 3.28.3, Nexus CE 3.95.6-01 and the loopback
observer produced the following timings. Archive bytes count successful
HTTP bodies, and index GETs include error and conditional responses.
The warm row creates a fresh prefix from the existing cache.

| Operation | Seconds | Archive GETs | Archive bytes | Index GETs |
| --- | ---: | ---: | ---: | ---: |
| Initial workspace lock | 6.295 | 1 | 2,922 | 4 |
| Cold default configure | 16.440 | 5 | 7,690,143 | 4 |
| Warm locked acquisition | 6.270 | 0 | 0 | 2 |
| First coverage target | 6.733 | 2 | 5,961,582 | 2 |
| Cold package-only acquisition | 0.676 | 2 | 7,116 | 0 |
| Offline coverage target | 1.965 | 0 | 0 | 0 |

Lock generation and cold configure each requested two sharded index paths
that returned 404 and two JSON bodies totaling 6,327 bytes. The warm prefix
and coverage rows received two HTTP 304s each. Initial lock generation
also requested `notices.json`, which returned 404. The cold configure issued
one Git upload-pack request and wrote 2,979 bytes of packet trace. Wire
bytes were unmeasured. These timings include complete commands and vary with
the loopback service. Rocky 8 and 9 hosted cold configure took 11.761 s and
12.087 s including Docker startup, with six archive GETs totaling 7,693,064
and 7,693,065 bytes respectively.

The cold default cache held 7,830,398 logical regular-file bytes and its
prefix held 7,810,476. The Git metadata occupied 30,107 and there was no
separate native archive staging. The cold package-only cache and prefix
occupied 21,154 and 16,629 bytes. All five active host prefixes held
30,787,952 logical bytes, alongside 30,743,598 in cache. Extending the build
in the test prefix used 11,936,000 logical bytes, compared with 4,126,352 for
the standalone test prefix. The extracted TGZ held 68,968 bytes.
Rattler stored extracted payloads and used hardlinks for the sampled
generator across prefixes. These logical per-path totals exclude symlinks
and can count the same physical payload more than once. Acceptance
compared hashes and modes across the native build and offline hooks.
