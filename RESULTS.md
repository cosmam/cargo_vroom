# Pass 1 results

Standard Cargo and the native Nexus Cargo registry supported the tested native
dependency workflow in WSL. One consumer manifest and lockfile supported all
seven feature scopes. `cargo metadata` selected which registry archives to
download, while cold resolution still required the metadata for inactive
dependencies and access to the optional Git repository.

## Environment and reproduction

| Tool | Version observed |
| --- | --- |
| WSL distribution | Ubuntu 24.04.2 LTS |
| Cargo | 1.99.1 (5f94df478 2026-08-27) |
| rustc | 1.99.1 (58cf8f9c3 2026-10-13), version query only |
| Nexus | 3.95.6-01 (COMMUNITY), `sonatype/nexus3:3.95.6-alpine` |
| Docker client and server | 29.1.3 |
| Docker Compose | 2.40.3+ds1-0ubuntu1~24.04.1 |
| Python | 3.12.3 |
| CMake | 3.28.3 |
| G++ | 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1) |
| GNU ar | 2.42 |
| Git | 2.43.0 |

```bash
docker compose config --quiet
python3 experiments/run.py
```

The [README setup](README.md#pass-1-experiments) covers first-time EULA
acceptance. The full run wrote command output, lock entries and hashes, resolved
graphs, HTTP statuses, cache contents and payload hashes to
`.pass1/vroom-z88hlb9_/`. New runs create new evidence directories. The tool
versions above come from the same WSL checkout. CMake 3.27 itself and RHEL ABI
compatibility were outside this run.

### Review correction rerun

`python3 -m unittest discover -s experiments -v` passed all five preflight
tests in Python 3.12.3. The fixture overrides were rejected before any Cargo
subprocess, including an ancestor outside the checkout reached through a
symlink. The clean fixture used the generated Cargo home.

`python3 experiments/run.py` passed all six groups again with Cargo 1.99.1,
Nexus 3.95.6-01 and CMake 3.28.3. The rerun measured 65 consumer operations
and 14 successful publishes. The offline smoke executable printed `42`.
Evidence is in `.pass1/vroom-3qx6_ylk/`.

## Nexus publishing and acquisition

The pinned container reported Community Edition. The live OpenAPI document at
`GET /service/rest/swagger.json` advertised `POST /v1/repositories/cargo/hosted`.
That call created the hosted repository. The sparse `config.json` advertised
`/crates` for downloads and `auth-required: true`. First boot returned HTTP 403
for anonymous and authenticated registry reads until EULA acceptance. The free
edition then permitted the hosted workflow. [Sonatype Cargo documentation](https://help.sonatype.com/en/rust-cargo.html) · [EULA API](https://help.sonatype.com/en/eula-rest-api.html)

Standard `cargo publish --registry vroom --no-verify` published 14 synthetic
package versions. The read-only credential reached the publish endpoint and
received HTTP 403. The publishing credential received HTTP 200 for the same
package. Producer, Git and consumer Rust stubs contain `compile_error!`; the
suite ran Cargo acquisition and reporting commands and compiled only C++.

Cargo resolved the registry packages and Git dependency together. The active
default graph contained the consumer, `vroom-source`, `vroom-native` and
`vroom-common`. The Git dependency and consumer shared the same native package.
Static and shared packages shared `vroom-common` when both were active.
The CMake smoke test used package directories derived from the documented
`manifest_path` field. [Cargo metadata](https://doc.rust-lang.org/cargo/commands/cargo-metadata.html)

## Selective acquisition and platform features

Every row used a new Cargo home. `cargo generate-lockfile` requested all eight
registry index entries and checked out the Git dependency. It wrote a lockfile
containing the consumer, eight registry packages and one Git package, with zero
crate archives or extracted registry packages.

Each of the locked commands below requested those same eight index entries
(`common`, `coverage`, `native`, `package`, `platform-rhel8`,
`platform-rhel9`, `shared` and `tool`, all with the `vroom-` prefix).
Each also materialized the Git checkout, including when Git was inactive in the
reported graph. The lockfile SHA-256 stayed unchanged. For the metadata and tree
rows, the registry packages shown are the active registry graph, the archive
downloads observed at the proxy, and the packages extracted into the Cargo
cache. `cargo fetch` provides no separate active graph output.

In the table, `metadata` means `cargo metadata --format-version 1`, and every
row also uses `--locked`.

| Command | Registry archives downloaded and extracted | Git in graph |
| --- | --- | --- |
| `metadata` | common, native | yes |
| `metadata --no-default-features --features coverage` | coverage | no |
| `metadata --no-default-features --features package` | package | no |
| `metadata --all-features` | all eight | yes |
| `cargo tree` | common, native | yes |
| `cargo tree --no-default-features --features package` | package | no |
| `metadata --features test` | common, native, tool | yes |
| `metadata --no-default-features --features install` | common, shared | no |
| `metadata --features rhel8` | common, native, platform-rhel8 | yes |
| `metadata --features rhel9` | common, native, platform-rhel9 | yes |
| `metadata --no-default-features --features coverage,rhel8` | common, coverage, platform-rhel8 | no |
| `metadata --no-default-features --features package,rhel9` | common, package, platform-rhel9 | no |
| `metadata --no-default-features --features rhel8,rhel9` | common, both variants | no |
| `cargo fetch` | all eight | unavailable |

Both variant archives contained different static library bytes, shared one
platform-independent `vroom-common`, and coexisted in the same lockfile.
Cargo accepted both features together. Native integration must detect this
ambiguity when it needs a single platform variant.

## Failure isolation

The proxy kept the same registry identity throughout. Injected 404s targeted
either the package index entry or the archive endpoint. Each archive fault had
a cold run that requested it and failed, and the outage control contacted the
stopped Nexus through the proxy and received HTTP 502.

| Fault | Cold build, locked | Cold build, no lock | Warm or selected control |
| --- | --- | --- | --- |
| Packaging archive 404 | Passed | Passed | Package-only metadata and `cargo fetch --locked` requested the archive and failed. Warm default metadata passed. |
| Coverage archive 404 | Passed | Passed | Coverage-only metadata requested the archive and failed. Warm default metadata passed. |
| Native build archive 404 | Failed downloading | Failed downloading | Cold build-only control also failed. Cached default build acquisition passed. |
| Packaging index 404 | Failed resolving | Failed resolving | Warm default passed with `--locked` and `--frozen` with zero requests. All archives cached with no lock still failed on an online index refresh. |
| Optional package never published | Failed resolving | Failed resolving | Nexus returned 404 for the index. Cargo reported no matching package. |
| Optional package requires `=99.0.0` | Failed resolving | Failed resolving | Nexus returned 200 for the index. Cargo found no compatible version. |

The two manifest-edit cases used the original lockfile for the locked control,
then removed it for the fresh resolution test. Neither case downloaded any
crate archive. A cold, locked run still needs inactive index entries. A
packaging archive outage can be isolated during an ordinary build when its
index entry and the rest of the dependency graph remain resolvable.

## Version resolution

- The initial lock selected `vroom-common 1.1.0` from published `1.0.0`, `1.1.0`
  and `2.0.0`. The static package required `>=1.0, <2` and the shared package
  required `1.1` (caret). Cargo unified them.
- After publishing common `1.2.0` and tool `1.1.0`, `cargo tree --locked --all-features`
  kept common `1.1.0` and tool `1.0.0`. `cargo update -p vroom-common` moved
  only common to `1.2.0`. `cargo update -p vroom-common --precise 1.1.0`
  restored `1.1.0`. Unqualified `cargo update` moved both packages forward.
- A direct `=2.0.0` requirement coexisted with transitive `1.2.0` in a single
  lockfile. `cargo tree --duplicates --all-features` showed both.
- A direct `=1.0.0` requirement conflicted with the shared package's caret
  range. Initial resolution rejected the conflicting 1.x versions.
  [Cargo dependency resolution](https://doc.rust-lang.org/cargo/reference/resolver.html)

## Git dependencies

`cargo metadata --format-version 1` acquired the independent local repo by
branch `main`, tag `v1` and explicit revision in successive configurations of
the same consumer. The lockfile recorded the resolved commit in the Git source.
After the branch advanced, `--locked` in a fresh home returned the original
source contents. `cargo update -p vroom-source` updated the lock and checkout.

With Git stopped, a fresh home failed even for coverage-only metadata with
the Git feature inactive, both with and without the lockfile. A home with the
locked Git revision cached acquired coverage while Git stayed down. Offline
reuse also succeeded with Git and Nexus both stopped.

## Native integrity and artifact size

SHA-256 matched the producer for all 27 checked payload files in the all-feature
acquisition, including native archives, the shared library, headers, CMake
files, the executable script, nested HTML and an explicitly included hidden
file. The unlisted hidden file was absent. Cargo extracted the script at
mode `0755` and it ran successfully.

The crate's two relative shared library symlinks were flattened to regular
files containing the target library bytes. Extracting the inner TAR into a
scratch directory preserved both links in the versioned chain and the ELF bytes
they pointed to. [Cargo packaging behavior](https://doc.rust-lang.org/cargo/commands/cargo-package.html)

| Synthetic binary size | Downloaded crate bytes | Result |
| --- | ---: | --- |
| 1 MiB | 1,050,146 | Published and retrieved, SHA-256 matched |
| 10 MiB | 10,490,206 | Published and retrieved, SHA-256 matched |
| 50 MiB | 52,445,989 | Published and retrieved, SHA-256 matched |

The larger payloads were resolved with exact pins in the same consumer manifest.
The tested sizes established a working range through 50 MiB.

## Offline use and CMake smoke test

The runner acquired the default feature into a new Cargo home, then stopped
Nexus with `docker compose stop nexus` and stopped the Git daemon. Both
`cargo metadata --format-version 1 --locked --offline` and
`cargo metadata --format-version 1 --frozen` reused the acquired registry
and Git files. The registry proxy saw zero requests and the lockfile hash
stayed unchanged. The uncached package failed under `--frozen` with a
download-required error and zero requests.

Still offline, the runner passed paths from the metadata into
`cmake -S smoke -B <build> -DVROOM_NATIVE_DIR=<registry-path> -DVROOM_SOURCE_DIR=<git-path>`,
ran `cmake --build <build>`, and executed `vroom-smoke`. The program linked
the Cargo-acquired static library and compiled the Git-sourced C++ library. It
printed `42`.

## Pass 2 implications

The measured workflow supports one consumer manifest and lockfile. Feature-scoped
`cargo metadata --locked` is a candidate for acquisition and CMake path
discovery. It can isolate inactive archive failures. A cold cache still needs
access to the complete dependency index and the locked Git source, so full
isolation from inactive resolution failures is a limitation of the design.

The smallest integration supported by these results would use Cargo publishing
and metadata, pass resolved paths to standard CMake or CPack entry points,
validate duplicate native versions and mutually exclusive variants, and handle
symlink-sensitive payloads via their inner TAR where needed. No fundamental
blocker appeared for the measured workflow. RHEL ABI, actual RPM/CPack
integration and exact CMake 3.27 compatibility remain untested.
