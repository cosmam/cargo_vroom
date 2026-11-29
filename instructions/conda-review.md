# Conda — Review corrections

Repository: cosmam/cargo_vroom. Update existing PR #12 on `conda/native-demo`. Fetch and fast-forward the branch, preserving unrelated local work. Read AGENTS.md, instructions/conda.md and the PR review. Standing authorization for unattended work applies. One worker.

The full Conda demonstration is already working. This is a focused qualification/correction pass, not an architectural rewrite.

## 1. Qualify the newer Nexus Conda implementation

Test Nexus Community Edition 3.98.3 (or another available stable 3.98.x patch) with a pinned image and a new isolated disposable Compose instance, unique project name, ports and data volume. Do not upgrade, migrate, reset or delete the existing 3.95.6 instance, Cargo seed, Conda seed, locks, caches or evidence. Respect the existing EULA requirements; do not automatically accept new terms. If fresh acceptance is required and not already authorized for this instance, report that blocker and continue the other corrections.

Verify the official 3.98 release notes for NEXUS-55364 and NEXUS-55077 (metadata updates under Disable redeploy, and channel-prefixed PUT paths). See https://help.sonatype.com/en/sonatype-nexus-repository-3-98-0-release-notes.html.

- Use the version-appropriate documented root/subdir/filename PUT endpoint on the newer release. Keep scoped publisher credentials, anonymous/read-only consumer, loopback binding, no redirects and redacted evidence.
- Create a native Conda hosted repository with Disable redeploy (ALLOW_ONCE). Test multiple successive distinct uploads, regenerated repodata and channeldata, duplicate identity rejection, and unchanged existing artifact hashes. A failed PUT must not be assumed to have left no artifact.
- Publish both platform builds with the same package name/version and different build strings. Verify both appear in repodata with the correct build number, dependencies and SHA-256. Test normal Conda solves on actual Rocky 8/9 glibc, rather than deriving success from an archive URL alone.
- Reuse the exact existing 15 .conda archives; do not rebuild changed payloads to compare server behavior. Exercise a representative cold locked build and package replay on the new channel, verifying actual archive requests and integrity. If the normal publishing path works, make it the preferred shared channel setup for Conda/Pixi; retain the original tested server path as a clearly labeled compatibility fallback where useful. Do not silently migrate an existing lock to a different seed/URL.
- If the new server still omits a platform build or fails to update metadata, document exact version, request, response, repodata and outcome. Retain only the smallest necessary workaround (e.g. exact archive lock or standard local mirror). Do not write a custom channel indexer or use a raw repository as proof of native hosting.

A targeted server probe followed by representative acquisition is sufficient for the version comparison; do not repeat all four full platform campaigns solely because the server changed. Preserve all earlier results and clearly state which server each result applies to.

## 2. Demonstrate a genuine dependency conflict

The current units=2 case requests a nonexistent package. Keep that useful missing-package test, but add a separate, tiny disposable standard Conda channel/seed with real available packages that express mutually incompatible requirements on versions of a shared dependency.

- Prove each dependency set is individually satisfiable and selects its expected available version.
- Request both roots together in one environment and verify an actual incompatible-constraints solver diagnostic, not PackagesNotFoundInChannelsError.
- Verify a separately scoped environment remains solvable when the conflicting scope fails.
- Keep these synthetic conflict packages out of the shared immutable reference channel. Use the same pinned Conda solver and record native commands and results.

## 3. Explicitly test ABI constraints during locked replay

The reported Conda solver correctly considers __glibc, but exact lock replay skips the solver. Demonstrate what actually happens when the rhel9_1 lock is recreated on Rocky 8 with glibc 2.28, using a disposable prefix. Distinguish solver policy from real binary compatibility: both synthetic platform-label payloads were built on Rocky 8.

Verify that the consumer's selected platform lock really contains the intended platform build. If an inappropriate lock can silently be used, add a small, fail-closed consumer check before acquisition/integration as necessary and test wrong-lock rejection plus the valid Rocky 8/9 paths. Use native Conda lock inspection where possible; do not implement a general ABI resolver or claim arbitrary native lock replay enforces virtual-package constraints. Preserve explicit supported platform overrides and document their behavior.

## Verification and delivery

- Run the targeted server qualification, genuine conflict tests, and affected acceptance checks, including locked creation, offline reuse, scope isolation and the corresponding platform checks. Rerun the full affected Conda campaign if the normal publishing/acquisition or CMake behavior changes. Rerun Cargo regressions if shared infrastructure changes.
- Update CONDA.md with the exact tested server versions, supported publishing path, any retained workaround, genuine solver conflict and locked ABI replay results. Update the Pixi handoff with the recommended channel and its exact artifact identities. Include reproduction commands and limitations; do not claim unexecuted cases passed.
- Preserve the existing 3.95.6/Cargo evidence, original immutable package bytes, and credential safeguards. Keep the corrections narrow. No new dependency-manager abstractions, broad refactors, or Pixi implementation.
- Run git diff --check. Commit and push to the existing PR branch. Update PR #12 and reply to the review comments with results and any blockers. Do not open a new PR, merge, or begin Pixi. Return for re-review.
