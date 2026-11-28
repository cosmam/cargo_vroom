# Pass 1 results

The WSL fixture checks ran. Nexus stopped the full campaign at onboarding because
the Community Edition EULA has yet to be accepted for this instance.

## Environment

| Tool | Version observed |
| --- | --- |
| WSL distribution | Ubuntu 24.04.2 LTS |
| Cargo | 1.99.1 (5f94df478 2026-08-27) |
| rustc | 1.99.1 (58cf8f9c3 2026-10-13), version query only |
| Nexus | 3.95.6-01, Community Edition, `sonatype/nexus3:3.95.6-alpine` |
| Docker client and server | 29.1.3 |
| Docker Compose | 2.40.3+ds1-0ubuntu1~24.04.1 |
| Python | 3.12.3 |
| CMake | 3.28.3 |
| G++ | 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1) |
| GNU ar | 2.42 |
| Git | 2.43.0 |

## Nexus setup

- `docker compose config --quiet` passed. `docker compose up -d nexus` bound
  Nexus to `127.0.0.1:18081`. `GET /service/rest/v1/status/writable` returned 200.
- The running instance's `GET /service/rest/swagger.json` advertised
  `POST /v1/repositories/cargo/hosted`. The authenticated call created the test
  repository, and the hosted repository REST read confirmed format `cargo`.
- Anonymous and authenticated reads of the repository's `config.json` both
  returned HTTP 403 with a message requiring EULA acceptance. The full runner
  exits at this gate before publication. [Sonatype's Community Edition onboarding](https://help.sonatype.com/en/ce-onboarding.html)
- A standalone proxy check forwarded the real 403 and recorded independently
  injected index and archive 404 responses on their intended routes. Cargo's
  reaction to these injected responses remains unmeasured.

## Native and Cargo fixture checks

- `cargo metadata --format-version 1 --no-deps --offline` parsed the consumer
  manifest, including all seven optional scopes and `build` as the default.
- `g++ -std=c++17 -O2 -c` and `ar rcs` built the static library.
  `g++ -std=c++17 -O2 -fPIC -shared -Wl,-soname,libvroom.so.1` built the shared
  library. Extracting the fixture's inner TAR preserved both relative symlinks
  and yielded the ELF library through the chain.
- `cmake -S smoke -B <scratch>/build -DVROOM_NATIVE_DIR=<producer>
  -DVROOM_SOURCE_DIR=<fixture-git-checkout>`, `cmake --build <scratch>/build`
  and the executable run passed. The executable printed `42` using fixture
  paths supplied directly. Metadata-derived paths and offline cache reuse remain
  unmeasured.
- `git ls-remote git://127.0.0.1:18083/vroom-source` returned the fixture branch
  and tag while the Git daemon was running and failed after shutdown.
- With an isolated `CARGO_HOME`, `cargo package --no-verify --offline --registry vroom`
  packaged the tool and coverage crates. The tool archive member retained all
  executable bits. The explicitly included nested hidden file was present and
  the unlisted file was absent.
- The same Cargo packaging command accepted 1, 10 and 50 MiB opaque payloads.
  The archive sizes were 1,050,146, 10,490,206 and 52,445,989 bytes,
  respectively. SHA-256 matched between each original file and its local
  archive member. End-to-end transport and any Nexus size limits remain unmeasured.

## Campaign status

| Experiment | Expected or open question | Status |
| --- | --- | --- |
| Publish/acquire | Authenticated Nexus publish, transitive resolution, metadata paths and hash equality | Blocked before publishing |
| Selective/platform | All optional dependencies in one lockfile, selected archives for metadata, both platform features available | Unexecuted |
| Failure isolation | An inactive archive failure can be avoided, with separate tests for missing index and incompatible requirements | Unexecuted |
| Versions | Semver unification, locked versions, explicit updates and incompatible majors | Unexecuted |
| Git | Lock a branch/tag/rev, reproduce after branch advance and measure inactive access | Unexecuted |
| Integrity | Registry round trip with modes, symlinks, hidden files, hashes and size checks | Local packaging and TAR checks only |
| Offline/native | Reuse selected archive and Git caches with services down, reject missing scope, and build a native executable | Direct fixture smoke only |

Cargo's local packaging and the native fixture build worked. Whether Cargo with
one consumer manifest and lockfile can selectively acquire the required native
scopes from Nexus remains open. Index and archive fault isolation, mixed-source
resolution, end-to-end artifact properties and the minimum Pass 2 integration
all depend on registry measurements. The observed blocker is Nexus onboarding.
There is no measured result yet on a fundamental Cargo or Nexus limitation.
