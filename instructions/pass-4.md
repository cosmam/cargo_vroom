# Cargo Vroom — Pass 4: Simplification and final Cargo verification

Repository: `cosmam/cargo_vroom`
Issue: #4
Base: latest `main`, including merged PR #10
Working branch: `pass-4/cargo-finalization`

Read AGENTS.md, README.md, RESULTS.md, PASS2.md, DEMO.md and issue #4. One worker. Standing authorization applies. Open a PR against main; do not merge or begin the Conda/Pixi assignments.

## Objective

Finish the Cargo demonstration as a credible, independently reproducible reference for the subsequent Conda and Pixi comparisons. The complete workload already works on Ubuntu WSL. This pass is for simplification, actual RHEL 8/9 qualification, and final verification, not additional functionality.

Keep one consumer Cargo.toml and Cargo.lock per immutable registry seed, standard Cargo dependency management, CMake 3.27 minimum, CMake/CPack as the build and package systems, and no Rust compilation. Keep the shared workload and producer recipes reusable by the other candidates.

## 1. Critical simplification review

Review the entire merged Cargo implementation, not just the latest changes. In particular, examine scripts/, cmake/CargoDependencies.cmake, the top-level CMakeLists.txt, demo/cmake/, demo/produce.py, demo/run.py and the earlier experiment infrastructure.

- Remove demonstrably redundant glue, repeated logic, unnecessary intermediate files/processes and overly complicated control flow. Prefer ordinary Cargo, CMake and CPack capabilities.
- Keep the reusable helpers independent of the example. A normal consumer should declare dependencies in Cargo.toml, select the needed features and integrate direct libraries by name. Do not reintroduce manual transitive declarations or knowledge of producer-specific library/header filenames.
- Review the repeated lock consistency and deferred acquisition hooks. Consolidate only where it clearly reduces complexity while preserving stale-build rejection, configure-only rejection and install/package failure before staging.
- Review the demo startup, fixture generation, registry authentication, error messages and cleanup. Keep existing safety checks. Do not add speculative abstractions or general-purpose dependency-manager interfaces.
- Preserve the experimental results and the earlier acceptance suites. It is acceptable to leave sound code unchanged; no mandatory reduction in line count or gratuitous refactoring.

Report the specific simplifications made and any significant alternatives rejected. Distinguish reusable integration code from experimental/test/demo infrastructure when reporting size or maintenance burden.

## 2. Qualify the full workload on RHEL-compatible Linux 8 and 9

Pass 3 tested only the platform-specific libraries inside Rocky Linux 8/9; other binaries were produced on Ubuntu. Do not infer complete ABI compatibility from those probes.

Extend the existing pinned Rocky container setup to run the complete native workload on both major versions, using x86-64 containers and project-owned tooling. Keep Ubuntu WSL support. Use stable Cargo, CMake 3.27.x, appropriate GCC/gcov, Python 3.12 and standard RPM tools. Install prerequisites inside the containers or an isolated project directory, not system-wide on the host. Record image identities, tool versions, compiler/standard library versions, glibc, and Python runtime assumptions. Rocky compatibility testing is not a claim of testing on an actual Red Hat installation.

- Test genuine Cargo acquisition from the local Nexus registry and Git fixture from inside each consumer environment, not merely linking copied files. Keep local service endpoints reachable through a documented Docker networking arrangement. No credentials in image layers, tracked files, command logs or public package registries.
- Produce native static/shared libraries, the bundled Python generator and the gcovr runtime with compatible ABI/runtime baselines. First test whether a single lowest-supported Linux baseline works on both platforms and Ubuntu. If it does, prefer that. If it does not, use explicit native build variants/features only where necessary and document why. Do not create a generalized classifier framework.
- Check the actual precompiled payloads and their runtime requirements using appropriate tools (e.g. readelf, ldd, RPM queries); execute them in the target environment. Pay particular attention to the bundled Python generator and native Python extensions in the coverage tool. Use the target compiler's matching gcov.
- On each platform, exercise automatic feature selection and build, execute the quote application, run GoogleTest via CTest, produce real gcovr HTML coverage using the separate theme, install, and create the CPack TGZ containing both actual component RPMs. Verify the installed and extracted package executable uses its deployed shared library and runtime configuration. Query the embedded RPMs and check hashes/payloads without installing them on the host.
- Run the ordinary Ubuntu workflow after any compatibility changes. Demonstrate rejection of invalid/simultaneous platform selections.

Preserve the write-once repository rule: any changed published payload must get a new version (or an explicitly separate immutable qualification seed). Never overwrite an existing version or silently regenerate an existing lockfile. Prefer one common seed/lock with platform features for the normal demo. If a separate qualification seed is needed for safe testing, distinguish it from the normal consumer and document its one-time lock initialization.

If a platform or toolchain limitation prevents completing a case, record the exact failure, reproduction and practical workaround. Continue independent tests. Do not paper over an ABI failure with an Ubuntu-only test or replace a real tool with a mock.

## 3. Final acceptance and reproducibility

Use the existing runners rather than developing another test framework. Run the final demo against a clean consumer checkout/cache and fresh dedicated seed, retaining the seed-specific explicit lock initialization established in Pass 3. A fresh seed need not have identical crate bytes to an independently rebuilt seed; demonstrate exact locked reuse against the same immutable published artifacts, not version-string equivalence.

Verify:

- Actual Nexus publishing, authentication and acquisition, with the local-only credential safeguards intact.
- Default build downloads only build dependencies; tests, coverage, runtime installation and CPack acquire their own additional archives at the required stage. Include cold and warm cases and verify actual archive requests.
- A missing component RPM archive does not prevent build, test or ordinary install. CPack fails during the outage and succeeds on the same build after recovery, with unchanged configured inputs and executable. Cold index failure and inactive Git outage remain documented global resolution limitations.
- Standard Cargo version updates trigger the correct incremental native build; deferred stages reject stale manifest/lock or configure-only binaries. Restore the baseline.
- Locked cold-cache acquisition against the same seed, service restart, and warm-cache offline build/install/package (including coverage if already acquired). Confirm lock and crate checksum stability.
- No Rust targets compile. No cached dependency is modified. Native dependencies are integrated once and excluded from parent install rules.
- Pass 1 and Pass 2 suites, all configuration safety regressions, and Pass 3 acceptance on CMake 3.27.9 and 3.28.3. RHEL 8/9 qualification results must identify precisely what was executed.

Rehearse the documented developer walkthrough from a clean checkout rather than relying solely on the test runner. Keep shared ports and disposable services serialized, respect the existing Nexus EULA choice, and leave unrelated user resources untouched.

## 4. Documentation and comparison baseline

Make README.md a concise entry point. Provide a short copyable setup and walkthrough for a reviewer, preferably reusing DEMO.md. Preserve detailed experiment evidence in the existing results documents rather than putting all of it in the quickstart.

Document:

- Prerequisites, one-time setup, exact commands, how to return to the demo, and teardown.
- Publishing and consuming a normal precompiled library, declaring its dependencies and CMake marker, updating/pinning versions, and requesting build/test/coverage/install/package scopes.
- The ordinary migration from Maven: retain prepared native payloads and existing CMake conventions, replace Maven declarations/acquisition with Cargo manifests and minimal helpers.
- Real limitations: global lock/index resolution, inactive Git access on cold caches, multiple incompatible native versions, variant selection, symlinks, seed-specific lock initialization, external tool/runtime prerequisites and tested platform coverage.
- A concise Cargo baseline for issue #8: native vs custom capabilities, required files/commands, reusable glue size, dependency scope behavior, and representative observed acquisition time, transferred bytes and cache/staging size. Record measurement conditions so later candidates can be compared fairly. Do not rank tools not yet tested or build a large benchmark harness.

Keep the existing common workload (quote application, tools, data, RPMs and producer recipes) usable by Conda and Pixi. If the compatibility pass changes payload versions/layout, record the final versions and expected output for those assignments.

## 5. Completion

This is the last planned Cargo implementation pass. Avoid unrelated new features, a portable lockfile artifact-distribution system, a rewrite of the experimental harness, or Conda/Pixi implementation.

Run the applicable suites and git diff --check; perform a final review for correctness, simplicity and reproducibility. Commit and push to the assigned branch. Open a PR referencing #4, with a concise summary of changes, actual platform/test results, remaining limitations and instructions for independently reproducing the demonstration.

Return for review. Do not merge or begin the next assignment.
