# Pass 2 — Review corrections

Repository: cosmam/cargo_vroom. Update the existing PR #9 on `pass-2/cargo-integration`. Fetch and fast-forward the existing branch, preserve unrelated local work, and read AGENTS.md and the review comments. Standing authorization applies.

## 1. Keep CMake and the lockfile consistent

- In configure mode, register the actual consumer Cargo.toml and Cargo.lock as CMake configure dependencies so ordinary incremental builds reconfigure after a dependency update. Do not register configure dependencies in script mode.
- Record the configured manifest and lockfile content identities after successful locked acquisition. Deferred install and CPack scripts must validate these before acquiring or staging additional dependencies. Fail clearly on changed/missing files and tell the user to reconfigure and rebuild. Do not silently regenerate a lockfile.
- Keep the check reusable and small. Ensure normal install and CPack check before staging files, not merely after copying the application. CPack with an unchanged lock must still work without rebuilding or reconfiguring.
- Add a real regression using a compatible dependency update: confirm normal incremental build reconfigures and uses the new acquired dependency. Before rebuilding, verify that direct install and CPack reject the changed dependency identity. Include a manifest-only change and restore the original inputs as appropriate. Check unchanged-lock packaging recovery as before.

## 2. Eliminate redundant transitive CMake declarations

- Introduce a minimal opt-in producer convention using ordinary Cargo package metadata, e.g. `[package.metadata.vroom]` with `cmake = true`.
- A call to `cargo_make_available(vroom-source)` must integrate its marked native transitive dependencies in graph order. Traverse the active graph only from explicitly requested roots; retain package IDs and reject ambiguous native versions/sources instead of guessing. Integrate each library once even when several roots share it.
- Explicitly requested libraries remain supported without the marker. Do not execute CMakeLists.txt from tools or resources just because the files exist. Preserve EXCLUDE_FROM_ALL, imported target visibility, and out-of-source builds.
- Update the synthetic producer manifests and smoke consumer. Test a genuinely transitive-only library (not declared directly by the consumer or named in its CMake call), shared dependencies and deduplication, and a data/tool package with a CMakeLists.txt that must not be executed. Use real Nexus/Cargo for the native integration test; small unit tests for graph edge cases are fine.

## 3. Default to ordinary builds

Make BUILD_TESTING default OFF in the smoke demonstration, while preserving the normal explicit -DBUILD_TESTING=ON workflow. Verify a default cold configure does not acquire test/coverage/package archives.

## Verification and delivery

- Keep the changes narrow; no larger refactor, new resolver, portable-lock bootstrap redesign, full RPM/coverage demonstration or Conda/Pixi work.
- Run the updated Pass 2 suite on CMake 3.27.9 and 3.28.3. Preserve all previous assertions for scope selection, archive outage/recovery, symlink layouts, dependency install exclusion and offline use.
- Rerun the Pass 1 regression suite if its shared infrastructure or fixtures change. Document any unexecuted tests or genuine blockers.
- Update PASS2.md with the actual simpler consumer API, lock consistency behavior and observed results. Run git diff --check.
- Commit and push to the existing PR branch. Update PR #9 and reply to the review comments with the changes and test results. Do not open a new PR, merge or start Pass 3.

Return for re-review.
