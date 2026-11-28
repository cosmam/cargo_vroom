# Cargo Vroom — Pass 2: Reusable Cargo integration

Repository: `cosmam/cargo_vroom`  
Issue: #2  
Base: current `main` (includes merged PR #5)  
Working branch: `pass-2/cargo-integration`

Read AGENTS.md, README.md, RESULTS.md and issue #2. Complete this assignment in WSL with one agent. Standing authorization applies. Open a PR against main; do not merge or start Pass 3, Conda or Pixi.

## Objective

Turn the proven Cargo behavior into small reusable publishing, acquisition and CMake/CPack helpers. Test them with the existing synthetic fixtures and a minimal real native build/package. Do not implement the full demonstration yet.

Keep Cargo responsible for dependency resolution, locking, caching and distribution; CMake/CPack own native compilation and packaging. Use stable tools, Python 3.12 standard library and CMake 3.27-compatible code. Do not create a new dependency format, generic package-manager abstraction or custom resolver.

## 1. Publishing helper

Provide a generic CLI, for example `scripts/publish.py`, to publish an arbitrary prepared distribution directory with a package name, version and explicit alternate registry.

- Stage the files without modifying the producer's directory. Generate a minimal Cargo manifest and deliberately unbuildable Rust stub when needed.
- Accept dependencies and package metadata through ordinary Cargo.toml (e.g. an optional producer manifest/template). Do not invent another dependency declaration format. Preserve the original directory layout, files and executable modes.
- Use standard `cargo publish --registry <name> --no-verify`. Require explicit alternate registry selection and restrict the generated manifest's publish allowlist to that registry. Never default to crates.io.
- Use Cargo's normal registry configuration and credential mechanisms. Do not copy credentials into artifacts, logs or source control. For tests, retain the localhost-only safety and preflight protections from Pass 1; do not reject legitimate registry config in the general-purpose helper.
- For symlink-sensitive artifacts, demonstrate a simple opt-in inner TAR approach. Extract only when needed into an owned build/staging directory with safe extraction; never modify Cargo's cache. Preserve real relative symlink chains. Avoid blanket repackaging of ordinary artifacts.

## 2. Acquisition helper

Provide a small CLI, for example `scripts/download.py`, operating on the consumer's normal top-level Cargo.toml and Cargo.lock.

- Use `cargo metadata --format-version 1 --locked` and forward ordinary feature selection (`--features`, `--no-default-features`, `--all-features`) and offline/frozen options. Do not use cargo fetch for scoped acquisition. Allow explicit initial resolution/updates through standard Cargo commands.
- Discover paths from manifest_path and the active resolve graph; preserve package identity, version, source and dependency edges. Return a small machine-readable result or use Cargo's metadata directly if sufficient. Do not infer paths from internal cache layout.
- Use the normal shared Cargo cache. No copies of ordinary packages, no mutations of cached contents. Git source builds must be out of source.
- Reject ambiguous native package versions/sources when selecting a package by name; don't silently collapse duplicate IDs into a name-to-path map. Reject simultaneous mutually exclusive RHEL variants when used for a native build. Prefer simple, explicit validation.
- Fail clearly on missing/stale lockfiles, acquisition errors or missing packages. Never silently update a lock during build, install or package.

## 3. CMake integration

Provide a minimal reusable module (e.g. cmake/CargoDependencies.cmake). Suggested consumer API:

```cmake
include(CargoDependencies)
cargo_resolve(FEATURES build rhel9)
cargo_make_available(vroom-native)
cargo_make_available(vroom-source)
cargo_get_path(vroom-tool TOOL_ROOT)
```

The exact API is flexible; prefer fewer functions. CMake should automatically invoke the acquisition helper for requested scopes at configure time, without requiring a separate manual download. Expose paths for arbitrary tools, scripts and resources; ordinary CMake handles their use. Do not duplicate versions or repository URLs in CMake.

For libraries, retain the existing FetchContent/local-source pattern where practical. CMake 3.27 lacks FetchContent's EXCLUDE_FROM_ALL option; using standard add_subdirectory with EXCLUDE_FROM_ALL is acceptable rather than introducing elaborate compatibility code. Document how existing FetchContent consumers can use the acquired source path. Ensure transitive library integration is dependency-ordered and only happens once (including a Git source library sharing a registry dependency). Do not indiscriminately execute CMakeLists.txt from every downloaded package; distinguish explicitly requested library integration and its necessary dependencies from data/tool payloads. Respect normal imported target visibility and keep dependency install rules out of the parent package.

Build/test scopes should resolve automatically based on configured options. Make the helper callable in script mode or via a custom target for deferred coverage/install/package needs. Demonstrate platform selection with the existing two labeled fixtures; actual RHEL builds are later.

## 4. Install and CPack integration

Demonstrate automatic acquisition at install/package time, not configure time. Use ordinary CMake install scripts or CPack hooks, whichever is simpler for the actual use. Test both normal installation and CPack-specific acquisition, respecting their staging directories.

Use the existing opaque package artifact and a simple CPack TGZ smoke package in this pass. Build with the package archive unavailable, then restore it and package successfully without rebuilding or reconfiguring. Verify archive contents and that unwanted dependency install rules did not leak. When the archive is unavailable at CPack time, fail clearly. A normal install must not acquire package-only artifacts. The full component RPM and coverage demonstration remains Pass 3.

## 5. Registry and lockfile lifecycle

Use the existing local Nexus container and ordinary Cargo configuration. For the reusable consumer, keep registry/Git identities stable and publish versions immutably. Do not regenerate the lock on each build or reuse a version for different bytes.

Keep one real top-level consumer manifest and lockfile. Pass 1 intentionally creates new repositories and mutates the manifest/lock during experiments; isolate those runs in disposable fixture directories or worktrees if necessary so they cannot rewrite the demonstration's dependency set. Test fixtures are not additional project manifests. Do not weaken Pass 1's preflight.

Demonstrate locked reuse across independent cold caches against the same published artifacts and Git revision. A lockfile's checksums depend on the exact crate bytes: if a fresh local Nexus bootstrap generates different bytes, explicitly document the one-time lock generation required for that fixture set rather than checking in a machine-specific lock that cannot be restored. Prefer a committed lockfile once the demo can restore the exact artifacts; explain any deferral to Pass 3. Never claim a freshly republished artifact is equivalent just because its version matches.

## 6. Acceptance tests

Use real Nexus/Cargo for integration smoke tests. Reuse existing fixture generation and experiments where practical, without turning them into a generic framework.

- Publish and retrieve a real native library, executable/resource payload and a producer with declared transitive dependencies. Compare contents and modes.
- Automatically configure/build/run the native + Git source smoke program. Verify shared dependency integration, correct output, and no Rust compilation.
- Test selected scope downloads using cold caches and recorded archive requests: ordinary build must not download packaging or coverage-only archives. Verify packaging-only acquisition does not enable build archives.
- Test the offline/locked path and confirm the lock is unchanged. Exercise a stale lock, missing selected artifact and unavailable inactive artifact. Keep the documented global index/Git limitation visible.
- Test duplicate package names/IDs and incompatible simultaneous platform variants; verify diagnostics rather than silent selection.
- Test deferred install/CPack and actual package contents, including dependency install exclusion. Verify safe optional TAR handling if used.
- Test CMake 3.27 itself using a project-local pinned installation if necessary, and the existing 3.28.3. Do not require an upgrade to the developer's system CMake.
- Rerun Pass 1 regressions (including the config preflight tests and all experimental groups) after any changes affecting them. Use isolated paths/ports and do not overwrite existing user config.

## 7. Completion

Keep implementation small and useful outside the example. Document the actual publish, build, test and package commands, configuration/authentication, lock lifecycle and known limitations. List any prerequisites or decisions that differed from the suggested design. Record real test results, not predictions.

Do not implement real RPM generation, compiled Python codegen, full gcovr coverage, RHEL container qualification or Conda/Pixi support yet; those belong to subsequent assignments. No extra framework merely to anticipate them.

Run relevant tests and git diff --check, review for simplification, commit and push the assigned branch, then open a PR referencing #2 with concise evidence and any blockers. Return for review.
