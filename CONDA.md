# Conda shipment quote demo

Conda acquires the native libraries, generator, test and coverage assets,
runtime configuration, and component RPMs. CMake builds and tests the same
shipment quote application as Cargo. CPack assembles the TGZ. The user-facing
workflow builds the default quote 46, adds tests and coverage on demand, and
updates the quote to 53 by changing one locked library.

## Setup and walkthrough

Use x86-64 Ubuntu 24.04 under WSL or Linux, CMake/CTest/CPack 3.27 or later,
Python 3.12, Git, GCC/G++ with its matching gcov, GNU binutils, curl, Docker
Engine and Compose. The Rocky consumers use the Pass 4 images and Docker
host networking. Run one demo at a time. The dedicated services use
loopback ports 18081 (Nexus), 18082 (acceptance observer), and 18083 (Git).

The [bootstrap](conda/channel/bootstrap.sh) verifies the release SHA-256
digests and installs Miniforge 26.9.4-2 and Rattler-Build 0.81.0 under
`.conda-demo/tools`. The installed toolset contains Conda 26.9.4,
conda-lockfiles 0.2.2, conda-index 0.13.0 and the libmamba solver plugin
26.10.0. Miniforge installer code, Conda and Rattler-Build use BSD-3-Clause.
The bundled packages have their own license terms. The installer bundles its own conda-forge environment. The workload
uses only the specified loopback channel. The producer may fetch the public
sources, wheels and container layers listed in [PASS4.md](PASS4.md).
[Miniforge release](https://github.com/conda-forge/miniforge/releases/tag/26.9.4-2) ·
[Rattler-Build release](https://github.com/prefix-dev/rattler-build/releases/tag/v0.81.0) ·
[Miniforge licensing](https://github.com/conda-forge/miniforge/blob/26.9.4-2/LICENSE)

~~~bash
bash conda/channel/bootstrap.sh
docker compose up -d nexus
~~~

On a fresh Nexus volume, run
`python3 experiments/nexus.py --accept-eula` only if you have reviewed and
agree to the terms. An existing anonymous-read setup on the dedicated
instance is required for this path. If you changed the
Nexus admin password, supply `VROOM_NEXUS_PASSWORD` through your environment.
The publisher uses its admin authorization for repository setup, creates a
temporary repository-scoped publisher, and sends that credential only to
localhost. The consumer reads anonymously. [Nexus Community Edition EULA](https://www.sonatype.com/dnt/usage/community-edition-eula)

~~~bash
python3.12 conda/channel/publish.py
python3.12 conda/environment.py lock build
python3.12 conda/git_fixture.py
~~~

Use `--payloads PATH` on the publisher to reuse a complete Pass 4 producer
directory. Otherwise it invokes the same Rocky 8 producer on first seed.
The accepted Rocky container can be rebuilt from the pinned base and
[workload Dockerfile](demo/workload/Dockerfile). The seed and its locks identify exact bytes.
For new payloads, pass a new `--seed vroom-conda-frozen-NAME`, export to a
separate `--locks` directory with `--channel` set to the publisher's output,
and point CMake at it with `VROOM_CONDA_LOCKS` and `VROOM_CONDA_CHANNEL`. A changed RPM build timestamp alone can change a digest.

Keep the Git fixture running in that terminal. In a second terminal:

~~~bash
cmake -S conda -B .conda-demo/build
cmake --build .conda-demo/build
.conda-demo/build/vroom-quote

python3.12 conda/environment.py lock test
cmake -S conda -B .conda-demo/build -DBUILD_TESTING=ON -DENABLE_COVERAGE=ON
cmake --build .conda-demo/build
ctest --test-dir .conda-demo/build --output-on-failure
python3.12 conda/environment.py lock coverage
cmake --build .conda-demo/build --target coverage

python3.12 conda/environment.py lock install
cmake --install .conda-demo/build --prefix "$PWD/.conda-demo/installed"
.conda-demo/installed/bin/vroom-quote --installed
python3.12 conda/environment.py lock package
cpack --config .conda-demo/build/CPackConfig.cmake -B .conda-demo/dist
tar -tzf .conda-demo/dist/vroom-demo.tar.gz
~~~

For Rocky, generate the platform locks on Ubuntu with
`python3.12 conda/environment.py lock --variant-from-archive rhel8 rhel9`.
These locks identify exact `linux-64` archives and the Rocky campaign
replays them in fresh prefixes inside the corresponding containers.

The Ubuntu executable prints `quote=46 platform=host`. The installed command
adds `currency=credits`. On Rocky it prints `platform=rhel8` or `platform=rhel9`.
Open `.conda-demo/build/coverage/index.html` to see the shipment banner.
The TGZ includes rules 2.3.0 and messages 4.1.0 as separate noarch RPMs.

Export a deliberate compatible update, build it, check the output, and
restore the baseline:

~~~bash
python3.12 conda/environment.py lock --static-version 1.1.0 build
cmake --build .conda-demo/build
.conda-demo/build/vroom-quote
python3.12 conda/environment.py lock build
cmake --build .conda-demo/build
~~~

Use a copy of the prior lock to restore its exact file bytes. Conda exports
include a generation timestamp. An updated lock or a configure-only
refresh can leave the old executable in place. Install and CPack require
the executable to have been built with the configured active inputs.

## Scope and lock model

| When | Prefix created from a native Conda lock |
| --- | --- |
| Default configure | Build, plus one explicitly selected platform lock on Rocky |
| Configure with `BUILD_TESTING=ON` | Test-only GoogleTest and input data. It uses the same build prefix and targets. |
| Coverage target | The theme and its transitive gcovr payload |
| Ordinary install | Runtime configuration. The installed library comes from the configured build prefix. |
| CPack | Runs install, then acquires both RPMs into its staging tree. |

Six checked-in Conda environment specifications produce seven native
`conda-lock-v1` files per channel seed, including two possible platform
locks. A host build with all scopes uses five prefixes. A Rocky build uses
six. The common environment specification allows static versions in
the range [1, 2). Initial lock generation pins static 1.0.0 and its exact build.
Scoped prefixes share one dedicated package cache. Explicit lock export
uses temporary prefixes and a separate default lock cache, so exporting
a lock does not warm the ordinary build cache. Separate test and
packaging prefixes cannot replace the build environment. Old scope
prefixes remain available under the build tree until it is removed.

The helper runs conda create from the environment YAML and conda export
to explicitly generate each lock. Ordinary CMake operations use conda
create from that lock. Conda records package URLs, including build strings,
and MD5/SHA-256. The test also exercises `conda install --file` against a
separate prefix. Conda 26.9.4 includes a `defaults` label in lock metadata
and command output. Our configuration maps it to the same loopback URL,
uses channel overrides and an allowlist, and all exported artifact URLs
and observed workload requests used the selected channel. No external
conda-lock command is required. [Conda lock workflow](https://docs.conda.io/projects/conda/en/stable/user-guide/tasks/manage-environments.html)

Routes remains a separately compiled C++ Git library. Stable Conda
environment dependencies describe Conda package MatchSpecs, and the
pip subsection describes Python installation. A dry-run with a literal `git+git://` URL returned `InvalidMatchSpec`.
The C++ source revision is
owned by `VROOM_ROUTES_REVISION` in [the Conda CMake project](conda/CMakeLists.txt).
FetchContent acquires that full commit and CMake links the same vroom_units
target used by the static library. Conda's locks cover the packages only.
Reuse the existing checkout offline or point
`FETCHCONTENT_SOURCE_DIR_VROOM_ROUTES` at an existing checkout of the pinned
commit. CMake checks HEAD. Set `VROOM_CONDA_OFFLINE=1` for offline Conda
acquisition. A cold configure also needs the Git checkout.
[CEP 24 environment dependencies](https://conda.org/learn/ceps/cep-0024/)

## Nexus results and channel handoff

The shared channel is `http://127.0.0.1:18081/repository/vroom-conda-frozen-v1`.
It is a native Conda hosted repository with linux-64 and noarch subdirs.
The publisher and package versions are defined in
[conda/channel](conda/channel/) and are independent of the Conda consumer.

- Nexus Community Edition 3.95.6-01 accepted hosted repository creation.
  The documented PUT path with main stored the archive at the repository's
  root subdir path. The first upload succeeded under Disable redeploy.
  A subsequent authenticated upload returned HTTP 409 because Nexus tried
  to overwrite `channeldata.json`. The request still wrote an archive.
  The partial `vroom-conda-v1` probe is separate from the supported seed. Reproduce the probe with
  `python3.12 conda/channel/publish.py --write-once --seed vroom-conda-probe`.
  [Upload API](https://help.sonatype.com/en/conda-cli-usage.html) ·
  [Nexus 3.98 release notes, NEXUS-55077 and NEXUS-55364](https://help.sonatype.com/en/sonatype-nexus-repository-3-98-0-release-notes.html)
- The separate frozen seed uploads each missing identity once, verifies
  the served hashes and generated repodata, then switches the repository to
  Read-only. All 15 authorized PUTs returned 201. Anonymous PUT returned 401.
  An authenticated repeat PUT to the frozen seed returned 409 and the
  stored bytes were unchanged. The temporary publisher account was removed.
  Re-running the helper reuses the seed.
- Both platform builds are served byte-for-byte, but Nexus 3.95.6-01 puts
  only `rhel8_0` in repodata. Conda's `--variant-from-archive` switch creates
  the Rocky 9 environment from the exact .conda URL and exports its native
  lock. A standard local channel indexed with conda-index lists both builds.
  Use the local channel to evaluate registry-based variant solving. Both
  Rocky versions identify as linux-64. CMake reads `/etc/os-release` to choose the OS
  label and its explicit lock. Build strings carry labels, build number 1
  ranks `rhel9_1` over `rhel8_0`, and the Conda package metadata supplies separate
  `__glibc` constraints (2.34 and 2.28). The two label archives were both
  produced on Rocky 8, so the stricter requirement is a solver-policy test.
  Exact lock replay skips the solver and its virtual-package constraints.
  The CMake consumer checks the selected build and its glibc floor before
  acquiring a platform prefix. See [the Rocky replay checks](#platform-lock-replay).

Package names carry the vroom-demo- prefix. Header 1.0.0, utilities 1.0.0,
GoogleTest 1.16.0, test data 1.0.0, theme 1.0.0, runtime 1.0.0 and the
RPM payloads use `portable_0` in noarch. Static 1.0.0 and 1.1.0, shared
1.1.0, generator 1.0.0, and gcovr 8.4.0 use `rocky8_0` in linux-64. Platform
1.0.1 has `rhel8_0` and `rhel9_1` builds. Every package installs beneath
`share/vroom/PACKAGE_NAME` in the prefix. The recipes preserve producer
CMake files and native links and modes. For Pixi, reuse these archives,
this path layout and the channel bootstrap. The frozen Nexus seed remains
the qualified hosted channel. Its [15 published filenames and SHA-256 sums](conda/channel/vroom-conda-frozen-v1.sha256)
also identify the exact inputs for the local mirror and any future Nexus
comparison. Rebuilt archives belong to a different seed.

For a local channel, run the following in a second terminal.
The mirror indexes the exact archives from the hosted seed. If starting
without the Nexus service, omit `--from-nexus`, supply a separate `--seed`,
and build the channel from the shared producer.

~~~bash
python3.12 conda/channel/publish.py --local --from-nexus
python3.12 -m http.server 18084 --bind 127.0.0.1 --directory .conda-demo/vroom-conda-frozen-v1/packages
~~~

## Acceptance and comparison

Run one campaign at a time. The runner uses the existing seed and pinned
Rocky images, starts its own temporary Git fixture, generates fresh locks
against a recording proxy, and temporarily stops and restores Nexus during
offline replay. The local variant runs use the plain HTTP channel above.

~~~bash
python3.12 conda/acceptance.py
python3.12 conda/acceptance.py --cmake .pass2/cmake-3.27.9/bin/cmake
python3.12 conda/acceptance.py --rocky 8
python3.12 conda/acceptance.py --rocky 9
python3.12 conda/acceptance.py --local --channel http://127.0.0.1:18084 --rocky 8
python3.12 conda/acceptance.py --local --channel http://127.0.0.1:18084 --rocky 9
~~~

Each campaign prints its `.conda-demo/accept-*/evidence.jsonl` path. It records
commands, tools, exit status, HTTP request paths, status and bytes, and
timings. Install the project-local CMake 3.27.9 as described in
[Pass 2](PASS2.md#run-the-nexus-smoke-tests). Use the pinned Pass 4
Docker images, or build the missing image with the corresponding base
digest from [PASS4.md](PASS4.md).

### Observed behavior

Ubuntu 24.04.2 WSL used GCC and gcov 13.3.0, glibc 2.39, CPython 3.12.3,
Git 2.43.0, Docker Engine 29.1.3 and Compose 2.40.3. Both Ubuntu CMake
versions passed build, CTest, coverage, install and CPack. The pinned Rocky
images use CMake 3.27.9, Python 3.12.16, GCC/gcov 8.5 and glibc 2.28 on
Rocky 8.10, and GCC/gcov 11.5 and glibc 2.34 on Rocky 9.7. Both Rocky
campaigns passed the full workflow with locks exported on Ubuntu. The
local mirror also ran the full workflow on both Rocky images. On that
channel, the unpinned solver selected `rhel8_0` on glibc 2.28 and
`rhel9_1` on glibc 2.34. Explicit `rhel9_1` failed on Rocky 8,
and explicit `rhel8_0` succeeded on Rocky 9.

| Experiment | Result on Ubuntu with the frozen Nexus seed |
| --- | --- |
| Exact lock replay | Cold build acquired five archives, including one transitive header. Fresh warm prefixes used the same archive hashes and no HTTP requests. Native lock install fetched exactly the two RPM packages into a separate prefix. |
| Missing inactive archive | Unlocked and locked builds succeeded without requesting messages. Tests and ordinary install succeeded. CPack failed during the 404 and retried successfully with the same configure file and executable. |
| Repodata and active archive failures | Cold unlocked resolution failed under injected repodata HTTP 503. A cold locked replay requested zero indexes and succeeded. A 404 on the selected static library failed both paths. A same-length changed archive returned HTTP 200 and Conda rejected its SHA-256. |
| Dependency and update | A request for unavailable header 2 and an impossible package-scope constraint failed isolated solves. The independent build solve still worked. Static 1.1.0 changed the quote from 46 to 53. Restoring the old lock restored 46. Install and CPack rejected stale and configure-only builds. |
| Git | Both configure and the compiled result used the pinned routes checkout. A new source commit changed the quote from 46 to 47 with zero Conda requests. Restoring the pin restored 46. |
| Install and package | Both relative SONAME links survived installation and TGZ extraction. The executable loaded the bundled library via `$ORIGIN/../lib`. Producer header install rules stayed excluded. Both RPMs passed metadata and payload checks and matched their installed Conda copies by SHA-256. |
| Offline | With Nexus and the Git daemon stopped, a warm cache recreated a prefix, rebuilt in a fresh CMake directory using the existing pinned Git checkout, ran coverage, installed and packaged. The observer recorded zero HTTP requests. |

The seed reused `.pass4/demo-5g7bv8xi/producer`. Where compared to the
qualified Cargo payloads, both static archives, the 7,724,696-byte generator,
the 8,080-byte shared ELF, and the 6,580-byte rules and 6,620-byte messages
RPMs had identical hashes. A fresh producer run using
`python3.12 conda/channel/publish.py --local --seed vroom-conda-rebuild-v1`
built and indexed all 15 artifacts in a separate directory. The shared
ELF stayed byte-identical. The static 1.0.0 archive and rules RPM kept their
size and changed digest. The rebuilt generator grew by 1,160 bytes and
the messages RPM shrank by four bytes. Those bytes stayed in the local
rebuild seed. Conda installs the shared symlinks directly.
The archive wrappers and compression differ. The tested native CMake
integration in the original campaign used approximately 380 lines across
its CMake files and environment helper. The review added the platform check. The producer adapter, fixture and acceptance tooling
are separate. To migrate another prepared library, preserve its CMake target,
put the artifact and dependency requirements in a Conda recipe, add the
MatchSpec to the required scope, and export that scope's lock.

### Representative acquisition measurements

One x86-64 Ubuntu WSL run with CMake 3.28.3, the frozen seed and a loopback
Git fixture. Archive bytes count HTTP 200 bodies from the observer. A warm
row creates a fresh prefix from cache. Timings include the named operation.

| Command | Seconds | Archives | Archive bytes |
| --- | ---: | ---: | ---: |
| Cold default configure | 3.643 | 5 | 7,690,143 |
| Warm locked build acquisition | 0.614 | 0 | 0 |
| First coverage target after tests | 1.509 | 2 | 5,961,582 |
| Cold package-only acquisition | 0.798 | 2 | 7,116 |
| Offline coverage target | 0.509 | 0 | 0 |

The cold default cache contained 15,516,289 logical regular-file bytes.
The separate installed prefix contained 7,814,759, and the Git metadata
directory contained 30,107. There was no build-owned native archive staging.
The cold RPM-only cache and prefix contained 29,789 and 17,911 bytes,
respectively. The extracted TGZ held 68,968 bytes of regular files. These
sizes count hard-linked files at each location and exclude symlinks, so
adding cache and prefix totals would overstate disk use.

All five measured rows recorded zero index requests. Initial host-scope lock
exports ran separately in 19.710 s and downloaded 14,351,202 archive bytes.
They requested 22 index paths, including two HTTP 200 JSON bodies totaling
6,327 bytes. The other index responses were 12 unsupported compressed or
sharded paths returning 404 and eight conditional 304s. The default
configure also cloned the local Git fixture. Its Git traffic is excluded
from archive bytes. The tools are outside the workload cache and rows.
The Miniforge installer and Rattler-Build binary were 128,272,241 and
34,243,832 bytes. The extracted Miniforge installation occupied about
658 MB apparent size. Cargo's warm measurement performs metadata
resolution, while the Conda figure creates an environment, so these
timings describe the two workflows. Rocky 8 and 9 cold default configure
each fetched six archives, totaling 7,693,064 and 7,693,065 bytes in
3.281 s and 3.312 s respectively. Those times include Docker startup. [Cargo measurements](PASS4.md#representative-acquisition-measurements)

## Review corrections

### Nexus 3.98.3 preflight

The pinned [review Compose project](conda/channel/compose.nexus-3.98.yaml)
uses project name `cargo-vroom-conda-398`, loopback port 18085 and volume
`cargo-vroom-conda-398_nexus-data`. It uses a separate data directory from
the 3.95.6 project.

~~~bash
docker compose -f conda/channel/compose.nexus-3.98.yaml up -d nexus
docker compose -f conda/channel/compose.nexus-3.98.yaml ps
curl -fsS -D - -o /dev/null http://127.0.0.1:18085/service/rest/v1/status/writable
~~~

The writable status endpoint returned HTTP 200 with server header
`Nexus/3.98.3-01 (COMMUNITY)`. Authenticated GET
`/service/rest/v1/system/eula` returned HTTP 200 and `accepted: false`.
GET `/service/rest/v1/security/anonymous` returned HTTP 200 and
`enabled: false`. Fresh EULA acceptance requires the operator's decision.
The probe stopped at preflight. Hosted repository creation, successive
uploads, duplicate handling, indexing both platform builds, Rocky solves
and locked build/package replay on 3.98.3 remain unexecuted.

Sonatype lists NEXUS-55364 and NEXUS-55077 as fixed in 3.98.0. After
operator setup, the server comparison should use the recorded archives and
PUT to `/repository/<seed>/<subdir>/<filename>` on the isolated instance.
Use a distinct channel URL and locks for that experiment.
[Sonatype 3.98 release notes](https://help.sonatype.com/en/sonatype-nexus-repository-3-98-0-release-notes.html)

### Genuine dependency conflict

~~~bash
python3.12 conda/review_conflict.py
~~~

Rattler-Build 0.81.0 and conda-index 0.13.0 produced a disposable local
channel with four packages. Conda 26.9.4 with libmamba 26.10.0 solved the
legacy root with units 1.0.0 and the current root with units 2.0.0. A
combined solve returned `LibMambaUnsatisfiableError` with both constraints
and fetched zero archives. The separately scoped current root still solved
into a fresh prefix. The command prints the JSONL evidence path for the
native commands and observed requests.

### Platform lock replay

On Rocky 8 with glibc 2.28, a direct `conda create --format conda-lock-v1
--file rhel9.conda-lock.yml` succeeded despite the lock's `__glibc >=2.34`
entry. It downloaded one SHA-256-verified `rhel9_1` archive and made no
repodata requests. A C program linked against that archive printed
`rhel9`. Both synthetic labels were built on Rocky 8, so this run proves
that replay bypasses solver policy for this archive. It does not establish
compatibility of arbitrary Rocky 9 binaries.

With CMake, each selected platform lock must contain the matching
`vroom-demo-platform` 1.0.1 build and declared glibc floor from the
configured channel. The consumer uses Conda's YAML parser to inspect the
lock and checks the current glibc before acquisition. An explicit
`-DVROOM_PLATFORM=rhel8` works on Rocky 9 and prints `platform=rhel8`.
An explicit `rhel9` on Rocky 8 fails the glibc check. Substituting
the other build's lock under the expected filename fails on both Rocky
versions before any archive or index request. The `host` override
continues to select the source-built host label without a platform lock.

The review reran the full workflow on Ubuntu with CMake 3.28.3 and on
Rocky 8/9 with CMake 3.27.9 against the standard mirror on port 18084.
These runs covered locked creation, scope isolation and offline reuse.
The original 3.95.6 seed also passed a direct, cold locked Rocky 9 build
and CPack smoke with the new check. The explicit host override ran on
Rocky 9 and acquired no platform archive.

~~~bash
python3.12 conda/acceptance.py --local --channel http://127.0.0.1:18084
python3.12 conda/acceptance.py --local --channel http://127.0.0.1:18084 --rocky 8
python3.12 conda/acceptance.py --local --channel http://127.0.0.1:18084 --rocky 9
~~~

The comparison measurements above are from the original 3.95.6 campaign.
