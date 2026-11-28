# Pass 3 — Review corrections

Repository: cosmam/cargo_vroom. Update existing PR #10 on `pass-3/cargo-demo`. Fetch and fast-forward the branch, preserving unrelated local work. Read AGENTS.md and the PR review. Standing authorization for unattended work applies.

## 1. Keep shared-library integration producer-owned

- Package a CMakeLists.txt with the shared-library distribution. It must define the imported CMake target, include directories and library location. The consumer must not need to know the shared library's internal filenames or header layout.
- Reuse the existing optional inner TAR, safe extraction into a build-owned directory, and ordinary excluded add_subdirectory integration. If a small reusable helper is useful, keep it narrow and compatible with CMake 3.27; do not create a general packaging abstraction. Prefer a consumer interface comparable to the static-library integration.
- Preserve the relative SONAME symlink chain, install RPATH, actual runtime linking and installation/CPack behavior. Keep dependency install rules excluded from parent installation; the parent explicitly deploys the required runtime library files. Prefer standard CMake targets/properties over duplicated producer layout knowledge.
- Do not change published bytes under the existing immutable version. Give the revised shared distribution a new compatible version and make the intended demo version selection explicit. Document any intentional one-time lock update needed for previously seeded demo repositories; do not silently update an existing lock during configuration/build/install/package.
- Retain a producer layout usable by the future Conda and Pixi demonstrations.

## 2. Apply the existing Cargo configuration protection consistently

- Reuse cargo_workdir from the earlier experiments to check the resolved .pass3 work directory, actual consumer directory (including disposable copies), and the effective cwd before credentialed Cargo/helper execution.
- Check reused runner-generated Cargo home configuration before using it: reject unexpected config files, registry overrides, or a registry identity differing from the intended localhost demo registry. Keep this protection specific to the synthetic demo runner, not the general-purpose publishing helper.
- Fail closed with a diagnostic identifying the conflicting configuration. Do not modify the user's configuration or transmit any credential to an unexpected endpoint.
- Add small automated negative tests in disposable directories, including an ancestor configuration under .pass3 and an overriding reused Cargo home. Prove refusal before Cargo/publishing or external network access; also test the clean case. No real external registry or credentials in the tests.

## Verification and delivery

- Rerun the full Pass 3 acceptance campaign with CMake/CTest/CPack 3.27.9 and 3.28.3, including actual dynamic linking from the installed and extracted package trees, symlink integrity, selective acquisition, RPM outage/recovery, lock updates and offline reuse.
- Verify the developer walkthrough, including a subsequent session with the same seed and lock. Exercise the migration from the prior shared-library version if using an existing seed.
- Rerun affected Pass 1/2 regressions and the configuration preflight tests. Update DEMO.md with the actual commands and observed results. Run git diff --check.
- Keep the existing seed-specific lockfile workflow. Do not redesign artifact reproducibility, qualify the entire RHEL workload, or start Conda/Pixi work in this corrective pass.
- Commit and push to the existing PR branch. Update PR #10 with concise test results and reply to the review comments. Do not open another PR or merge. Return for re-review.
