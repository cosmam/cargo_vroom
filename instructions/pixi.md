# Pixi — Project-oriented native dependency management demonstration

Repository: `cosmam/cargo_vroom`
Issue: #7
Base: latest `main`, including merged PR #12
Working branch: `pixi/native-demo`

Read AGENTS.md, README.md, PASS4.md, CONDA.md, instructions/conda-review.md and issues #7–8. One worker. Standing authorization for unattended work applies. Implement and test the Pixi demonstration, then open a PR against main. Do not merge or begin the final comparative evaluation.

## Goal and constraints

Evaluate Pixi as a project manager and consumer of the same Conda packages, not as another package format. The point is to discover whether Pixi's project manifest, single lockfile, features and named environments give a simpler developer workflow than Conda's six specifications and seven locks, while retaining meaningful lifecycle isolation.

Reuse the exact same shipment quote workload, Git fixture, native binaries, tools, coverage theme, test/runtime data and component RPMs. CMake 3.27+ and CPack own native builds and packaging. No custom resolver or lock format, no forced experimental features, and no generic abstraction over all three package managers. Prefer a small, natural Pixi implementation; preserve Cargo and Conda behavior.

## 1. Tool bootstrap and shared channel

- Pin a stable Pixi release, install it in a project-owned location using a verified release digest, and record version, license, sources and prerequisites. Do not modify the user's shell, system-wide installation, or normal caches.
- Reuse `conda/channel/publish.py`, `packages.toml` and the already published `vroom-conda-frozen-v1` native Nexus channel at http://127.0.0.1:18081/repository/vroom-conda-frozen-v1. Confirm all 15 archives against `conda/channel/vroom-conda-frozen-v1.sha256`. Do not create or publish a second set merely for Pixi.
- If the original seed is not available, report it; prefer restoring those exact archive bytes from the existing mirror. If unavoidable, use an explicitly distinct immutable seed built with the shared recipes and report any differences. Do not overwrite existing identities or silently claim hash parity.
- Reuse the standard Conda-index mirror on 18084 for the experiment requiring both indexed platform builds. Nexus CE 3.95.6-01 serves both archives but omits rhel9_1 from repodata. Attempt a small, supported Pixi exact-archive dependency/lock workaround for this known server defect, if applicable. If not possible, clearly distinguish the hosted-channel results from the identical-byte mirror results. Do not implement a custom indexer or silently use an external channel.
- The isolated 3.98.3 server is pending operator EULA acceptance; do not accept terms automatically, require a server upgrade, or block Pixi on this experiment. Preserve the existing Nexus volume, seeds and evidence.
- Use isolated Pixi configuration, caches and workspaces, only the intended channel for workload dependencies, and credential-free URLs/locks. Test anonymous/read-only access to the shared hosted artifacts; reuse the Conda publication/authentication evidence rather than repeating package publication. No secrets in logs, files, command arguments or environment dumps. Tool bootstrap may use public sources separately.

## 2. Native Pixi workspace and locking

Start with a project-local `pixi.toml` and a single native `pixi.lock`. Use standard features, environments, solve groups and system requirements as documented by the pinned Pixi release. Use `linux-64` and real glibc constraints, not fabricated OS platform names.

- Model build (default), test, coverage, install and package, and the RHEL8/RHEL9 platform choices. Keep common requirements in one place. Compare a test environment that extends the build environment with separate add-on environments, choosing whichever preserves the build inputs with the fewest declarations and least storage/complexity.
- Investigate solve groups for keeping build and test versions aligned, and separate groups where independent scope resolution is preferable. Test native behavior rather than assume every environment is independently resolved or that a group shares an installed prefix.
- Explicitly generate the lock once against the immutable seed. Ordinary configure, test, coverage, install and packaging must not silently change it. Test actual `--locked` versus `--frozen` behavior with unchanged, missing and stale manifests/locks. In particular, frozen replay is not necessarily a manifest-consistency check. Prefer locked operation for the ordinary workflow unless a demonstrated reason calls for frozen; state why.
- Verify exact versions, build strings, package URLs and hashes; cold recreation with a second cache/workspace; shared cache reuse across named environments; locked replay with repodata unavailable; actual checksum enforcement against an injected corrupt archive; and offline reuse. Use native CLI/lock inspection rather than implementing a parallel resolver.
- Use a deliberate compatible update from static 1.0.0 to 1.1.0 and back, using normal Pixi manifest/update/lock commands. Verify the executable changes from quote=46 to quote=53 and returns to 46. Preserve consistent build/test versions and document the exact update and restore commands. Check whether an update confined to one scope changes unrelated lock entries.
- Keep the lock with its exact seed. A checked-in native lock is desirable if it references a stable available immutable seed; otherwise document explicit one-time initialization and do not commit a misleading portable lock. Keep local caches, prefixes and generated binaries out of Git.

## 3. Scope isolation and failure behavior

The important distinction is solving/locking a workspace versus installing a selected environment from an existing lock. Use the existing Conda observer/fault injection and native commands to test both.

- Cold default configure must acquire only required build artifacts, including the selected platform where applicable. Test activation/configure must add only the required test packages; coverage resources are acquired when the coverage target runs; install resources on ordinary install; component RPMs only on CPack.
- Test a package-only archive returning 404: build, test and ordinary install should remain usable if the lock supports it; CPack fails, then succeeds after recovery without recompiling or reconfiguring. Count actual archive requests, not just environment membership.
- Test cold locked selected-environment recreation with unavailable repodata, unavailable active archive, and altered bytes. Compare to fresh lock generation with unavailable metadata. Test frozen/locked selected installation when an inactive environment's constraints become unsatisfiable.
- Reuse the tiny conflict fixture from `conda/review_conflict.py` or the same four-package recipe: both versions of the common dependency are available, each root resolves independently, combined requirements genuinely conflict. Demonstrate Pixi behavior when conflicting requirements are in separate solve groups versus a common solve group; observe whether an unsatisfiable inactive environment prevents whole-workspace lock generation or update. Keep this experiment outside the shared reference seed.
- Test a warm offline recreation and actual CMake build/test/coverage/install/CPack with Nexus and Git stopped, using the existing pinned source checkout where required. Use Pixi's native offline capabilities if the release provides them; if not, distinguish network-disabled cache reuse from an explicit offline flag.
- Record requests and diagnostics separately for index/solve failures, Git failures, archive failures and incompatibility. Do not claim stronger isolation than observed.

## 4. Platform and ABI selection

The same common Rocky 8 native payloads have already been qualified across Ubuntu and Rocky 8/9. Reuse those bytes. The synthetic platform packages share a name/version and have distinct build strings and declared __glibc floors; the rhel9 label archive itself was built on Rocky 8.

- Demonstrate Pixi's native system requirements and variant MatchSpecs on the standard channel exposing both builds. Check whether features or named environments with different glibc floors can coexist in one lock and whether solve groups can legitimately share their requirements. Record actual selected build strings and hashes.
- Test real Rocky 8 (glibc 2.28) and Rocky 9 (2.34). Test that unsupported selections fail, including replay of a lock with the rhel9 requirement on Rocky 8. Distinguish what Pixi validates during solve versus install/replay; do not assume Conda's bypass behavior or Pixi's enforcement.
- Prefer native Pixi enforcement over reproducing Conda's custom platform guard. Add only a narrow consumer check if actual replay permits incompatible selection or a swapped lock. Preserve an explicit compatible lower-platform override and document unsupported overrides. Do not introduce a general ABI classifier/resolver.

## 5. Git source dependency

Use the same independently maintained C++ routes library and pinned Git commit as the other tracks. Evaluate documented stable Pixi support for non-Python Git source dependencies and mixed binary/source graphs. Check whether it locks the exact revision, resolves the shared header dependency, and supplies source for the consumer's CMake build.

Distinguish direct source acquisition from Pixi building/installing a source package itself. If relevant support is preview/experimental or delegates the actual native build to Pixi's package backend, record that and, optionally, do a small isolated feasibility experiment. Do not make it part of the recommended path merely to match Cargo. If stable native support does not satisfy our CMake-owned build, reuse Conda's ordinary FetchContent exact-commit workflow and existing Git fixture; keep the pin explicit and outside pixi.lock. Verify a source update changes the quote to 47, restoration to 46, shared native header integration and offline pinned-source reuse. State precisely what the Pixi lock does and does not cover.

References (use the documentation for the selected stable version):
- https://pixi.prefix.dev/latest/workspace/lockfile/
- https://pixi.prefix.dev/latest/workspace/environment/
- https://pixi.prefix.dev/latest/concepts/package_specifications/
- https://pixi.prefix.dev/latest/workspace/multi_environment/

## 6. Full native developer workflow

Use the existing producer CMakeLists.txt and shared workload. Keep the CMake consumer as small as practical, reuse Conda's established target layout and useful existing hooks/fixture code without creating a generic multi-manager framework or copying all of its lock machinery.

- Normal CMake configure automatically acquires the chosen locked Pixi environment; no manual pixi shell activation or explicit fetch for each build. Default BUILD_TESTING OFF. CMake generates C++ via the packaged PyInstaller executable, includes the packaged CMake utility and links the static/shared/header/Git source libraries.
- CTest exercises actual GoogleTest and packaged data. The coverage target obtains gcovr and its theme on demand, uses the matching GCC gcov and renders the real HTML banner. Use the same external CPython 3.12 requirement as the other tracks.
- Ordinary install gets runtime configuration on demand, deploys the correct SONAME chain, and runs the installed executable. CPack adds the two genuine RPMs only when invoked, checks their bytes and metadata/payload, and runs the extracted executable. Preserve excluded dependency install rules and the deployed library's relative RPATH.
- Use the build's actual locked build/test/platform inputs and Git revision for rebuild/stale checks. A single workspace lock can change for an unrelated environment; investigate whether a simple whole-lock guard suffices and document the tradeoff. Prevent a configure-only run from making an old binary appear current. Do not introduce custom per-environment lock semantics unless necessary. Prove compatible incremental updates, stale-build rejection and unchanged-build packaging recovery.
- Verify package cache contents and modes remain unmodified by the native build and hooks. Record any native Pixi environment/cache prefix effects.
- Run full Ubuntu WSL acceptance on CMake 3.28.3 and 3.27.9, and the pinned Rocky 8/9 containers with 3.27.9. Use the same image/tool versions where practical and project-local Pixi. Exercise the hosted Nexus workflow and the identical-byte local mirror only as needed for missing platform metadata. Clearly document any unexecuted or unsupported case.

## 7. Evidence, documentation and completion

Provide concise `PIXI.md` with pinned setup, a copyable coworker-friendly walkthrough, native manifest/lock example, tested commands, actual results, limitations and workarounds. Link it from README.md. Provide a repeatable automated acceptance entry point; reuse shared observer, producer/channel, Git and RPM verification infrastructure wherever useful. Keep experimental/test infrastructure separate from production integration size.

Record the comparison baseline on equivalent conditions to PASS4.md and CONDA.md:
- number of project manifests, locks, named environments, solve groups and separately installed prefixes; reusable and application-specific glue size, required external tools;
- cold default configure, warm locked acquisition, first coverage target, cold package-only acquisition, offline coverage; separately measure initial lock generation/solve time, archive counts/bytes, index/Git traffic, cache/prefix/staging sizes and tool bootstrap overhead. Note hardlinks and logical vs physical sizes. Verify actual shared package hashes; distinguish command scopes and server/channel differences;
- lock consistency and inactive-environment behavior, update granularity, native Git vs workaround, ABI validation, symlinks, Nexus server limitations, migration and ordinary developer/CI commands.

Do not rank the three tools yet; the final cross-tool recommendation belongs to issue #8 after review. Preserve prior evidence. If an optional experiment is blocked, report it and continue independent work. Do not claim unexecuted cases passed. Rerun affected Cargo/Conda regressions if shared code changes; run git diff --check and review for simplicity.

Commit and push the assigned branch, open a PR referencing #7 with the actual results, and return for review. Do not merge or start issue #8.
