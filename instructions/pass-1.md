# Cargo Vroom — Pass 1: Experimental Validation

## 1. Assignment

Repository: `cosmam/cargo_vroom`

Tracking issue: #1 — Validate Cargo and Nexus behavior

Starting branch: `main`

Create working branch: `pass-1/cargo-validation`

Read the repository README, AGENTS.md and all four tracking issues for context. Implement only Pass 1.

The objective is to experimentally determine whether Cargo can serve as a general-purpose dependency manager for native software, using Nexus for artifact hosting and eventually CMake and CPack for build integration.

This is an experimental pass, not the implementation of the final integration tooling. Prefer small, understandable experiments over elaborate infrastructure.

## 2. Development environment

Perform all development and testing inside WSL, not the native Windows environment.

Already installed and operational:

- Ubuntu 24.04 under WSL
- Cargo and Rust 1.99.1
- Python 3.12.3
- CMake 3.28.3
- GCC/G++ 13.3.0
- Docker 29.1.3
- Docker Compose 2.40.3
- Git

Available resources include 15 GiB RAM, 20 logical CPUs, and substantial disk space.

The eventual minimum supported CMake version is 3.27. The eventual deployment platforms are RHEL8 and RHEL9. This pass can be conducted on Ubuntu.

## 3. Nonnegotiable design constraints

- Use stable, unmodified Cargo.
- Cargo is exclusively a dependency manager.
- Do not compile Rust code.
- Use normal Cargo manifests and lockfiles.
- Maintain one top-level consumer `Cargo.toml` and `Cargo.lock`.
- Producer packages and independently maintained Git dependencies may have their own manifests.
- Do not implement a custom dependency resolver.
- Use Cargo's standard shared cache mechanisms.
- Use actual Nexus Cargo repository support.
- Keep all artifacts and examples synthetic.
- Do not introduce employer-specific information, infrastructure, or credentials.
- Prefer standard tooling and minimal Python glue.

Do not introduce additional consumer manifests or lockfiles to work around experimental failures. Document the problem for review first.

## 4. Establish local Nexus

Create a Docker Compose configuration for a local Nexus Community Edition instance with native Cargo repository support.

- Pin the Nexus image version.
- Bind exposed services to localhost.
- Use a dedicated Compose project and persistent volume.
- Automate startup, readiness detection, and creation of a hosted Cargo repository where practical.
- Establish working Cargo publishing authentication.
- Provide reproducible startup and shutdown commands.
- Keep generated credentials outside version control.
- Do not require a paid Nexus license.

Use Nexus's native sparse Cargo registry implementation.

Publishing must use standard `cargo publish`. Do not upload handcrafted crate archives through unrelated Nexus APIs.

Consult the actual Nexus API and documentation for the selected version rather than assuming repository configuration endpoints.

## 5. Create experimental packages

Create a small collection of synthetic packages sufficient to exercise the required behaviors.

Suggested packages:

| Package | Payload |
|---|---|
| `vroom-common` | C++ headers |
| `vroom-native` | Precompiled C++ static library, headers, CMakeLists.txt |
| `vroom-shared` | Precompiled shared library |
| `vroom-tool` | Executable script and CMake module |
| `vroom-coverage` | Coverage-related HTML resources |
| `vroom-package` | Opaque packaging artifact |
| `vroom-platform-rhel8` | RHEL8-labeled binary variant |
| `vroom-platform-rhel9` | RHEL9-labeled binary variant |
| `vroom-source` | C++ source library in an independent Git repository |

The platform variants need not actually be compiled on RHEL during this pass. They are intended to test selection and acquisition.

Likewise, the packaging artifact need not be a valid RPM yet. Actual RPM creation and CPack integration belong to later passes.

Create real native binaries where appropriate. Do not substitute text files named `.a` or `.so`.

Give both `vroom-native` and `vroom-shared` a dependency on `vroom-common`. Give the Git source library a dependency on one of the Nexus-hosted native libraries.

Use minimal Cargo manifests and Rust stubs. Consider deliberately unbuildable Rust stubs containing `compile_error!()` to demonstrate that successful acquisition does not require Rust compilation.

Publish using:

```bash
cargo publish --registry vroom --no-verify
```

Generate additional package versions as necessary for the version-resolution experiments.

## 6. Experiment: Basic publishing and acquisition

Demonstrate that Cargo can:

1. Package arbitrary non-Rust files.
2. Publish them to Nexus.
3. Resolve them from a consuming manifest.
4. Download and extract them into its cache.
5. Report their locations through documented Cargo metadata.
6. Resolve transitive dependencies automatically.

Use actual Cargo commands throughout.

Verify downloaded payloads against their original contents using SHA-256 hashes or equivalent assertions.

Use isolated `CARGO_HOME` directories for experiments so that existing caches cannot conceal network activity or failures.

Do not modify the developer's normal Cargo configuration or cache.

## 7. Experiment: Selective acquisition

This is the highest-priority experiment.

Create a consumer with one `Cargo.toml` and one `Cargo.lock`. Use optional dependencies and features to represent dependency scopes:

- `build`
- `test`
- `coverage`
- `install`
- `package`
- `rhel8`
- `rhel9`

The default feature should select ordinary build dependencies.

Test the actual behavior of these commands:

```bash
cargo generate-lockfile

cargo metadata --format-version 1 --locked

cargo metadata --format-version 1 --locked \
    --no-default-features --features coverage

cargo metadata --format-version 1 --locked \
    --no-default-features --features package

cargo metadata --format-version 1 --locked \
    --all-features

cargo fetch --locked

cargo tree --locked

cargo tree --locked --no-default-features --features package
```

Also test relevant combinations of lifecycle and platform features.

For each operation, determine:

- Which dependencies appear in the lockfile.
- Which dependencies appear in the active resolved graph.
- Which registry index entries are requested.
- Which package archives are actually downloaded.
- Which packages are extracted into the cache.
- Whether the lockfile changes.

Inspecting the resolved graph alone is insufficient. We need to know whether inactive package archives are physically downloaded.

Use a fresh cache for each independent measurement.

If `cargo metadata` provides selective acquisition, demonstrate it clearly. If it does not, investigate other documented stable Cargo mechanisms.

Do not build a replacement downloader or introduce additional manifests during this pass.

## 8. Experiment: Failure isolation

Our primary motivation for selective acquisition is that a packaging dependency should not prevent ordinary development.

Introduce controlled failures against the local Nexus service. A small local reverse proxy is acceptable if necessary.

Independently test:

| Failure | Desired observation |
|---|---|
| Packaging archive unavailable | Build dependency acquisition succeeds |
| Coverage archive unavailable | Build dependency acquisition succeeds |
| Build archive unavailable | Build dependency acquisition fails |
| Packaging index entry unavailable | Determine actual behavior |
| Packaging dependency never published | Determine actual behavior |
| Packaging dependency has incompatible version requirements | Determine actual behavior |
| Nexus entirely unavailable | Previously cached dependencies remain usable offline |

Test with cold caches, warm caches, existing lockfiles, initial dependency resolution without a lockfile, and appropriate `--locked`, `--offline`, and `--frozen` combinations.

Keep the registry identity consistent between healthy and failing runs. If a reverse proxy is used, ensure that both index and archive requests pass through it.

Verify that the intended failures were actually triggered. A successful command is not meaningful if the supposedly unavailable artifact was already cached. For intentionally avoided requests, confirm the fault with an appropriate positive control.

Distinguish clearly between:

- Failure to resolve dependencies.
- Failure to obtain registry metadata.
- Failure to download an archive.
- Failure to use an already downloaded dependency.

Cargo's global lockfile resolution may limit isolation from index or version-resolution failures. That is an important result, not something to conceal.

## 9. Experiment: Version resolution

Demonstrate standard Cargo version management.

Include:

- Multiple compatible versions of a package.
- An incompatible major version.
- Shared transitive dependencies.
- Exact version requirements.
- Version ranges.
- A locked dependency remaining unchanged after publication of a newer version.
- Explicit updates of one dependency.
- Multiple incompatible versions of the same package, where Cargo permits them.
- An intentionally unresolvable version conflict.

Exercise standard commands, including:

```bash
cargo tree
cargo tree --duplicates
cargo update
cargo update -p vroom-common
cargo update -p vroom-common --precise 1.1.0
```

Verify selected versions and lockfile contents.

We will decide later whether the native integration must reject multiple versions of a library. For now, document Cargo's actual behavior.

## 10. Experiment: Git dependencies

Create a small independent local Git repository containing:

- C++ source code.
- A CMakeLists.txt.
- A minimal Cargo.toml.
- A Rust stub.

Demonstrate consumption through Cargo using Git dependency declarations.

Test:

- Tag selection.
- Branch selection.
- Exact commit selection.
- Recording the resolved commit in Cargo.lock.
- Reproducibility after the source branch advances.
- Explicit dependency updates.
- Shared dependencies between Git and Nexus-hosted packages.
- Offline reuse of cached Git source.

Also determine whether inactive optional Git dependencies require repository access during resolution.

Use a local synthetic Git repository rather than creating additional permanent GitHub repositories.

## 11. Experiment: Native artifact integrity

Determine what survives the complete packaging, publishing, downloading, and extraction process.

Test:

- Binary file contents.
- Executable permission bits.
- Nested directory structures.
- Hidden files.
- Header and CMake files.
- Static libraries.
- Shared libraries.
- Relative symbolic links.
- Versioned shared library symlink chains.
- Larger binary artifacts.

Cargo documents that symlinks are flattened during packaging. Verify the practical implications and investigate whether placing a TAR archive inside a crate preserves the necessary information.

Do not implement a permanent extraction mechanism yet.

For artifact size testing, use reasonably sized, poorly compressible synthetic payloads, such as 1 MiB, 10 MiB, and 50 MiB.

Record any encountered Cargo or Nexus size limitations. Do not conduct unrestricted stress testing.

## 12. Experiment: Platform variants

Use ordinary Cargo optional dependencies and features to independently select RHEL8 and RHEL9 variants.

Determine whether:

- Both variants can coexist in one lockfile.
- Selecting RHEL8 downloads only the RHEL8 payload.
- Selecting RHEL9 downloads only the RHEL9 payload.
- Platform-independent dependencies can be shared.
- Selecting both variants introduces ambiguity that our future integration must reject.

Do not invent a universal native classifier system.

The objective is to establish whether straightforward Cargo features are sufficient for our current platform requirements.

## 13. Experiment: Offline operation

After successfully acquiring selected dependencies:

1. Stop Nexus.
2. Repeat acquisition using Cargo's offline options.
3. Verify access to previously downloaded payloads.
4. Verify access to cached Git sources.
5. Attempt to acquire a dependency that has not been downloaded.
6. Confirm the expected failure.
7. Confirm that the lockfile remains unchanged.

Demonstrate that the relevant native artifacts remain usable without a running repository.

## 14. Minimal native smoke test

Create a small C++ application that consumes at least one actual Cargo-acquired native library and one Git source dependency.

Use CMake to compile and link it.

Obtain dependency paths through Cargo metadata. A minimal experimental script or generated CMake file is acceptable.

Verify that the executable produces the expected result.

Do not implement the reusable CMake integration yet. This is simply an additional sanity check that the artifacts Cargo acquired are usable by the native build system.

## 15. Deliverables

Keep the repository structure simple.

Provide:

- Docker Compose configuration.
- Nexus initialization tooling.
- Synthetic package fixtures.
- A repeatable experimental test runner.
- A minimal native smoke test.
- A `.gitignore` covering generated artifacts, caches, credentials, and build outputs.
- Concise instructions for reproducing the experiments.
- A `RESULTS.md` documenting actual observations.

Prefer Python's standard library and ordinary shell commands. Avoid unnecessary third-party dependencies.

The test runner should support repeating individual experiments and, where practical, running the complete suite.

Do not commit generated binaries, Nexus storage, Cargo caches, or large experimental payloads. Generate these during setup or testing.

## 16. Results and reporting

For each experiment, record:

- What was tested.
- Relevant commands.
- Expected behavior.
- Actual observed behavior.
- Pass, failure, or limitation.
- Implications for the eventual integration.

Record the exact versions of Cargo, Nexus, Docker, and relevant native tools.

Conclude with a concise assessment answering:

1. Can standard Cargo serve as our dependency manager?
2. Can we retain one consumer manifest and lockfile?
3. Does selective downloading actually work?
4. Which repository failures can be isolated?
5. Can registry and Git dependencies coexist cleanly?
6. Which native artifact properties require special handling?
7. What minimal integration appears necessary for Pass 2?
8. Are there any fundamental blockers?

Do not report unexecuted tests as passing.

A negative experimental result is acceptable. Discovering limitations is the purpose of this pass.

## 17. Authorization and working process

Follow AGENTS.md. You have permission to perform ordinary project development operations without repeatedly requesting approval, subject to the execution environment's security requirements.

This includes:

- Creating and modifying repository files.
- Running local scripts and experiments.
- Running Cargo, CMake, GCC, Python, and Git.
- Pulling Docker images.
- Starting and stopping project-specific Docker containers.
- Creating and removing disposable experimental caches and fixtures.
- Creating local synthetic Git repositories.
- Publishing synthetic packages to the local Nexus instance.
- Making commits.
- Pushing the working branch.
- Opening and updating the pull request.
- Using the GitHub CLI for normal repository operations.

Do not modify system-wide configuration, use production infrastructure, publish to crates.io, delete unrelated Docker resources, or expose credentials.

If a nonessential experiment encounters a blocker, document it and continue with the remaining work.

Do not let one unsuccessful experiment prevent completion of the entire campaign.

## 18. Completion

Before finishing:

- Run the complete experimental suite.
- Address failures caused by defects in the experiment infrastructure.
- Preserve and document genuine Cargo or Nexus limitations.
- Review the implementation for unnecessary complexity.
- Verify that sensitive and generated files are excluded from Git.
- Commit the work and push the branch.
- Open a PR targeting `main`, referencing issue #1.
- Include a concise summary of the results and remaining limitations in the PR description.

Do not merge the PR.

Do not begin Pass 2.

The work will undergo architectural and implementation review before further development proceeds.
