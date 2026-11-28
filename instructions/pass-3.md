# Cargo Vroom — Pass 3: End-to-end native demonstration

Repository: `cosmam/cargo_vroom`  
Issue: #3  
Base: latest `main`, including merged PR #9  
Working branch: `pass-3/cargo-demo`

Read AGENTS.md, README.md, RESULTS.md, PASS2.md and issue #3. Standing authorization applies. One worker; complete the assignment, push and open a PR against main. Do not merge or begin Pass 4, Conda or Pixi.

## Objective

Build the complete representative C++ workload using the existing Cargo integration. This will also be the reference workload for the subsequent Conda and Pixi demonstrations. Prefer one small application with meaningful dependencies over a collection of unrelated examples.

Cargo manages dependencies only; CMake 3.27+ and CPack own the build and distribution. Use the existing publishing/downloading helpers and CMake module. Change them only for demonstrated needs, and keep the consumer-facing API simple. No custom resolver, Rust compilation, or generic multi-package-manager abstraction.

## 1. Common workload and producer artifacts

Keep the application, producer source, test inputs and artifact-generation recipes independent of Cargo where practical, so Conda and Pixi can use the same workload and payloads. Keep the Cargo-specific packaging and acquisition glue separate. Reuse the existing fixtures where appropriate; preserve the earlier experiments as runnable regressions.

Publish the following actual dependencies to the local Nexus Cargo hosted repository using standard Cargo publishing and the existing helper:

| Scope | Payload and required use |
| --- | --- |
| Build | Precompiled static library; link it through its packaged CMakeLists.txt. |
| Build | Precompiled shared library; link and run against it, including a relative SONAME symlink chain. |
| Build | Header-only library; actually include and use its API. |
| Build | Independent Git C++ source library; compile with CMake, lock the commit through Cargo, and share a registry dependency with another library. |
| Build | Standalone compiled/bundled Python code generator; execute it in a CMake custom command that generates consumed C++ code. |
| Build | Packaged CMake utility script; include it and exercise a real function. |
| Build | RHEL8/RHEL9 native binary variants; select exactly one where required. |
| Test | Real GoogleTest and test resources; compile tests and run CTest. |
| Coverage | Actual pinned gcovr distribution and a separately packaged HTML template/resources; run gcovr on real coverage data and verify the report uses the template. |
| Install | Runtime configuration/resource files; install them on demand and verify their use. |
| Package | Two independently versioned real component RPMs, plus a packaging resource if useful; acquire only when packaging. |

Each artifact must have a functional purpose. Use the same artifact in multiple scopes when genuinely needed (e.g. a linked shared library is a build dependency and is also deployed). Do not pretend a link-time dependency is install-only.

Generate a simple standalone Python executable using a pinned tool such as PyInstaller or Nuitka; document whether it bundles bytecode or compiles native code. Do not substitute an ordinary .py script and call it a compiled tool. Package the interpreter/runtime dependencies needed by the chosen gcovr distribution or explicitly state any external prerequisite. Use pinned public upstream versions and retain required licenses/notices. Do not require system-wide installs, employer resources, credentials or paid software.

Use rpmbuild or another standard RPM producer in an isolated environment to generate two valid RPMs with real payloads. Verify their names, versions, architecture and contents with RPM tooling. Do not install them on the developer's host. A CPack TGZ containing both unmodified RPMs and the application's installation tree is sufficient for this pass; the outer package need not itself be an RPM. Do not create files merely named .rpm.

## 2. Consumer experience

Make the ordinary demonstration use the project's top-level Cargo.toml and one Cargo.lock. No duplicated dependency versions in CMake. Use features for build, test, coverage, install, package and platform variants; BUILD_TESTING defaults OFF.

Target a short, natural workflow such as:

```bash
# Explicit one-time demo bootstrap / Nexus initialization (provide exact command).
cmake -S . -B build
cmake --build build

# Test and coverage build (use a separate build dir if helpful).
cmake -S . -B build-test -DBUILD_TESTING=ON -DENABLE_COVERAGE=ON
cmake --build build-test
ctest --test-dir build-test --output-on-failure
cmake --build build-test --target coverage

# Ordinary installation and package creation.
cmake --install build --prefix "$PWD/install"
cpack --config build/CPackConfig.cmake -B build/packages
```

Keep ordinary developer commands standard. The one-time bootstrap may start the local registry/Git fixtures and establish isolated credentials/configuration; the developer must not manually fetch dependencies for each lifecycle stage.

Build dependencies are automatically acquired at configure time. Test dependencies are acquired only when testing is enabled. Coverage instrumentation may require a separate configure option, but gcovr and template archives should be acquired when the coverage target is invoked, not for an ordinary build/test. Install-only resources must be acquired at install time. Package-only RPMs must be acquired by CPack without recompilation or reconfiguration. Use the existing lock/manifest identity checks for deferred acquisition and protect against configure-only reuse of a stale binary.

Use cargo_make_available for direct libraries and their marked transitive dependencies; integrate each once. Preserve EXCLUDE_FROM_ALL, out-of-source builds and the read-only Cargo cache. For symlink-sensitive libraries use the existing inner TAR mechanism with build-owned staging if needed; verify actual dynamic linking and running the installed/packaged executable, not just copying the library.

## 3. Stable registry and lock lifecycle

The experimental per-run random Nexus repository and generated lock were appropriate for Passes 1–2, not the final developer workflow.

- Establish a stable local demo registry URL/name and stable independent Git fixture identity/commit. Use a write-once repository and ordinary Cargo config/authentication. Keep credentials and local caches out of Git.
- Aim for a committed top-level Cargo.lock that works in a fresh checkout with a fresh local Nexus instance. Test restoration of the exact crate bytes and Git revision, not just republishing the same version strings. Prefer small reproducible producer builds with pinned inputs or an immutable seed artifact set if needed. Do not introduce an elaborate artifact distribution system or commit large generated binaries to Git.
- If exact byte reproduction across fresh bootstraps cannot be achieved simply, demonstrate the limitation and document an explicit one-time lock generation for a new immutable registry seed. Then preserve and reuse that lock across cold caches, restarts, and all lifecycle stages. Never silently regenerate it as part of a build. Do not present a fixture-specific lock as portable.
- Keep Passes 1–2 experiments isolated from the real consumer. Move or retain their old manifests as disposable test fixtures where needed; they must not overwrite the real manifest or lock. This is not a reason to create multiple production consumer manifests.
- Demonstrate a deliberate compatible version update using standard cargo update and ordinary incremental CMake build; demonstrate lock stability otherwise. Restore the demonstration baseline for reviewers.

## 4. RHEL 8/9 and CMake compatibility

Retain CMake 3.27 as the minimum. Test the complete demo on 3.27.9 and the installed 3.28.3 where practical.

Select RHEL8/9 variants using normal Cargo features; detect the distribution via /etc/os-release or provide an explicit override, and reject simultaneous variants. Do not invent a universal classifier scheme. Use RHEL-compatible container images (e.g. pinned Rocky Linux 8 and 9) to produce and smoke-test genuine platform variants if feasible. Record compiler, architecture, glibc and runtime assumptions. At minimum, establish the actual variant-selection behavior and identify any remaining native ABI qualification for Pass 4. Do not label Ubuntu-built fixtures as verified RHEL-compatible binaries. Keep container runs project-scoped and reproducible.

## 5. Acceptance campaign

Provide one documented entry point that performs the full demonstration and asserts results. Reuse existing Nexus/proxy infrastructure for fault injection and recorded requests. Use fresh isolated Cargo homes for cold tests, and normal shared-cache reuse for warm tests.

- Bootstrap and publish real artifacts; show standard cargo tree/metadata and the single locked graph. Confirm no Rust target compilation.
- Cold default build: correct executable output; no test, coverage, install-only or package-only archive transfers.
- Test build: actual GoogleTest assertions and CTest pass. Coverage target: actual gcovr output from instrumented C++ and custom HTML template; only acquire coverage archives when requested.
- Install: correct runtime resources, executable and required shared libraries, symlink layout, no package-only downloads or dependency install-rule leakage. Verify execution from the installed tree without relying on the producer/cache library path.
- CPack: archive outage for one component RPM must not stop configure/build/test/normal install. CPack must fail during the outage and succeed on the same build after recovery; verify both embedded RPM hashes and real package metadata, runtime tree, and unchanged build/configure state. Do not install RPMs on the host.
- Cold package-only acquisition must not download build archives merely because they appear in the lock. Account separately for the ordinary install step CPack performs. Verify the known cold index/Git resolution limitations, not just successful archive isolation.
- Verify locked and offline reuse, separate cold caches, explicit compatible update, stale build rejection, Git commit locking, and correct platform selection. Record actual archive/index traffic and lock hashes.
- Rerun Passes 1–2 and config preflight regressions if shared code or fixtures changed. Keep previous results and behavior intact.

Use real assertions rather than screenshots or manually inspected logs. Measure basic setup/acquisition time, transferred archive sizes and cache/staging sizes if straightforward; retain test conditions so later Conda/Pixi comparisons are fair. Do not overbuild a benchmark framework.

## 6. Deliverables and completion

Provide concise setup and walkthrough documentation (e.g. DEMO.md) and a short actual-results section with tested versions, commands, evidence and limitations. A coworker should be able to clone the repo, start the local infrastructure, and reproduce the demonstration with minimal manual setup. Keep EULA acceptance a human choice; reuse existing acceptance if already recorded. Document external prerequisites and any remaining one-time setup clearly.

Keep the common application, producer recipes, payload layout and expected outputs easy to reuse in the Conda/Pixi work. Keep the reusable helpers independent of the demo. Avoid excessive shell wrappers, generated manifests, new dependencies, or redundant abstractions.

If a nonessential experiment is blocked, record it and complete the rest. Do not claim unexecuted tests passed or substitute mock results for real Cargo/Nexus behavior.

Run relevant tests and git diff --check, review for simplification, commit and push the assigned branch, and open a PR referencing #3. Summarize actual results, lock bootstrap decisions and any remaining compatibility gaps. Return for review; do not merge or start another pass.
