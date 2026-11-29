# Conda — Native dependency management demonstration

Repository: `cosmam/cargo_vroom`
Issue: #6
Base: latest `main`, including merged PR #11
Working branch: `conda/native-demo`

Read AGENTS.md, README.md, DEMO.md, PASS4.md and issues #6–8. One worker. Standing authorization applies. Implement and test the Conda demonstration, then open a PR against main. Do not merge or start Pixi implementation.

## Goal

Evaluate Conda fairly against the completed Cargo reference. Use the same shipment quote application, native libraries, tools, test data, coverage theme, runtime resources, RPMs, versions and expected outputs. Keep CMake 3.27+ and CPack responsible for native builds and packaging. Prefer ordinary Conda commands and the least glue needed; do not build another package manager or force Conda into Cargo's architecture.

The Conda packages, channel bootstrap and publishing helper must be reusable by Pixi in the next assignment. Keep that shared infrastructure independent of the Conda consumer. Preserve the working Cargo demo and its earlier experiments.

## 1. Tools and Nexus

- Pin a stable Conda release with native lockfile support (26.5 or later), and a compatible standard package-building tool such as conda-build or rattler-build. Bootstrap in an isolated, project-owned location or container with verified downloads. Record versions, sources, solver, license/terms and prerequisites. Do not alter the developer's normal Conda installation, caches or shell configuration.
- Use the existing local Nexus Community Edition instance (3.95.6-01) and create a dedicated write-once Conda hosted repository/channel. Verify actual hosted support, authentication, package upload and automatically generated repodata. Use the documented Conda hosted upload API (HTTP PUT to repository/channel/subdir/filename), not a raw repository masquerading as native hosting.
- Separate publishing credentials from consumer access. Demonstrate a read-only or anonymous consumer cannot publish. Restrict experimental credentials/uploads to the intended localhost endpoint; isolate configuration and inherited channel settings. Never include credentials in command arguments, committed files, exported locks or evidence logs. Use redacted logs and a safe authentication mechanism; a loopback proxy with separately tested authenticated upstream access is acceptable if needed.
- Use only the intended Nexus channel for workload dependency resolution. Separate tool bootstrap channels from workload dependencies and document any genuinely required external channels. Do not silently fall back to defaults or accept license/EULA terms on the user's behalf.
- If the actual Nexus edition or API blocks hosting, record the exact failure and continue with a standard local Conda channel to investigate the remaining capabilities. Clearly distinguish fallback results from Nexus results. No paid license or production infrastructure.

References: [Conda native lockfiles](https://docs.conda.io/projects/conda/en/stable/new-features.html), [Nexus Conda hosting](https://help.sonatype.com/en/conda-repositories.html), [Nexus upload/download](https://help.sonatype.com/en/conda-cli-usage.html).

## 2. Shared package production

Reuse `demo/workload/` and `demo/produce.py` from Pass 4. Prefer the same actual Rocky 8-produced payloads where available; otherwise rebuild using the same producer recipes and document hash/size differences. Do not obtain workload dependencies via Cargo at consumer time.

- Produce real Conda packages with standard tools and dependency metadata. Prefer .conda where supported. Package the common header library, precompiled static library (1.0.0 and 1.1.0), shared library and symlink chain, bundled Python generator, CMake utilities, GoogleTest, test data, gcovr and theme, runtime resources, both independently versioned RPMs and platform variant payloads. Use the versions and expectations in PASS4.md.
- Preserve producer-owned CMakeLists.txt and target usage requirements. Use a sensible installed prefix layout that avoids file collisions; ordinary per-package subdirectories are fine if useful for existing CMake integration. Use native Conda handling for symlinks and executable modes rather than retaining Cargo-specific TAR wrapping unnecessarily.
- Declare shared transitive requirements in Conda package metadata. Verify the header dependency is resolved once; test an incompatible version conflict. Verify bytes, modes, links and actual runtime loading after installation. Avoid unnecessary activation/install scripts.
- Evaluate native build strings and build numbers for same-name/same-version platform variants. Test solver constraints with real __glibc values and explicit selection when necessary. Build strings alone do not encode ABI compatibility. RHEL8/RHEL9 both use linux-64; distinguish OS policy from ABI constraints. Prefer the already qualified common Rocky 8 baseline for artifacts that do not need variants. Verify actual choices on both target environments.
- Provide a small, reusable package-production/publishing entry point and a stable, immutable channel layout for both Conda and Pixi. Do not republish different bytes under an existing package identity. Reuse the existing seed or explicitly create a new seed when necessary.

## 3. Native locking and scoped environments

Use native Conda environment declarations and lockfile commands first, not the older external conda-lock utility. Test the documented conda export and conda create/install lockfile workflow on the pinned release; inspect exact versions, builds, channels and hashes. Establish what native support actually provides versus what requires additional glue.

Start from ordinary environment specifications. Prefer a single project declaration and lock where natively supported, but use separate scope environments/specifications/locks if that is the simplest stable Conda model. Do not implement a custom lockfile format, resolver or feature selector to mimic Cargo.

- Build, test, coverage, install and package must acquire only the required additional artifacts. Avoid installing all scopes up front. Separate cache and environment/prefix costs when measuring.
- Preserve consistency of the build/test dependency set when using independent environments. Do not allow a packaging operation or an update to silently replace the dependencies used by an already-built executable. Demonstrate the supported workflow for deliberate updates and exact recreation.
- Verify cold and warm locked recreation, exact version/build pins, compatible updates and an unsatisfiable conflict. Test whether recreating from a lock skips the solver and repodata requests, and whether the actual locked artifact checksums are enforced.
- Test both cold unlocked resolution and locked recreation with a missing inactive archive, missing/failed channel repodata, unavailable active archive and an unsatisfiable inactive scope. Use controlled faults and positive controls. Observe actual HTTP requests, not just the solver's reported graph.
- Test offline reuse with Nexus stopped. Do not silently resolve or regenerate locks during ordinary CMake configure, install or CPack. Document explicit initial lock generation per immutable seed if needed; record whether the lock is portable across fresh environments on both Rocky versions.

## 4. Git source dependency

Keep the same independent routes source library and compile it with CMake. Determine whether stable Conda can acquire and lock a non-Python C++ Git dependency directly with its registry graph. If it cannot, demonstrate the simplest honest alternative, such as ordinary CMake FetchContent at an exact commit, using the existing local synthetic Git source. Verify pinned revision, update behavior, shared transitive native dependency and offline reuse.

A source snapshot packaged into Conda can be a useful alternative to test, but is not equivalent to a direct Git dependency. Do not silently substitute a precompiled binary, or introduce a custom Git/Conda resolver. Report exactly which file owns the Git revision and whether Conda's lock covers it.

## 5. Full native workflow

Build the existing quote workload with Conda-managed dependencies. Keep Conda-specific declarations/glue separate from Cargo, and reuse shared CMake/workload logic where it naturally fits without rewriting the Cargo demonstration or creating a generic backend abstraction.

- Normal CMake configure automatically acquires build dependencies from the locked environment. Default testing OFF. BUILD_TESTING=ON adds GoogleTest/test resources. The coverage target acquires gcovr/theme on demand and produces real HTML using the matching GCC gcov.
- Integrate producer CMake targets in dependency order; avoid duplicating target definitions or manual library/header paths. Preserve excluded dependency install rules and out-of-source source builds.
- Ordinary install acquires only the additional runtime configuration and deploys the shared library. CPack acquires the two real component RPMs only at packaging time. Verify installed and extracted package execution, RPATH, symlink integrity, RPM metadata/payload/hash and exclusion of unwanted dependency install rules.
- A missing package-only RPM archive must not prevent normal build/test/install if the architecture permits it. CPack must fail on that missing dependency and recover without rebuild/reconfigure. Record limitations rather than concealing failures.
- Verify deliberate compatible dependency update changes the quote from 46 to 53, and restore the baseline. Check stale build/lock protection for deferred operations.
- Run the full workflow on Ubuntu WSL (CMake 3.28.3 and 3.27.9 where practical) and the pinned Rocky Linux 8/9 containers (CMake 3.27.9). Reuse the existing ABI-qualified payload baseline and external Python 3.12 assumption where appropriate. Record exact tested environments and any gaps.

## 6. Evidence and handoff

Provide a concise CONDA.md with setup, reproducible commands, actual results, known limitations and a short coworker-friendly walkthrough. Update README.md to link it. Provide an automated acceptance entry point; reuse the existing fixture and fault-observation infrastructure where practical, without turning it into a large generic harness.

Match PASS4.md's comparison measurements: cold default configure, warm locked acquisition, first coverage target, cold package-only acquisition, offline coverage; record wall time, archive counts/bytes and separately measured cache/prefix/staging sizes under comparable conditions. Note tool bootstrap overhead, index/Git traffic and any artifact byte differences; do not claim a performance winner from incomparable measurements. Record the number of manifests, locks and environments, required native tools, custom integration size, scope consistency, Git workarounds and migration effort.

Leave a clear handoff for Pixi: channel URL/layout, package versions/build strings, producer recipes, seed initialization, credentials/configuration approach and expected workload results. Pixi should consume those same immutable Conda packages rather than republish its own copies.

Run relevant tests, preserve Cargo behavior (rerun affected Cargo regressions if shared files change), and run git diff --check. Keep generated artifacts, credentials, caches and local environments out of Git. Record any unexecuted cases or blockers and continue independent work. Commit, push and open a PR referencing #6. Do not merge or start Pixi.
