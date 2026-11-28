# Cargo Vroom

Proof of concept: use Cargo instead of Maven for native dependency management, with Nexus as the artifact repository and CMake/CPack as the build and packaging systems.

## Requirements

- Stable Cargo commands, a top-level `Cargo.toml` and one consumer `Cargo.lock`. Additional consumer manifests/lockfiles only if experiments demonstrate a need.
- Cargo owns resolution, versioning, locking, downloading, caching and publishing. No Rust compilation or custom resolver.
- Use Cargo's shared cache as the starting point; treat cached contents as read-only.
- CMake 3.27 minimum. Preserve the existing FetchContent/add_subdirectory pattern and exclude dependency install rules from parent packages by default.
- Support Nexus-hosted precompiled static/shared libraries, headers, compiled Python tools, CMake scripts, test tools/resources, gcovr and HTML templates, installation files and component RPMs. Support internal Git source libraries with their own minimal Cargo manifests.
- Linux: RHEL 8 and 9. Demonstrate binary variant selection; defer a general classifier scheme until needed.
- Generic publishing/downloading helpers; automatic acquisition from CMake and on-demand acquisition from CPack.
- Prefer selective downloads by lifecycle stage. A failed packaging artifact download must not prevent an ordinary build. Distinguish artifact availability from global resolution/index failures.
- Keep integration small and Cargo-like. No duplicate dependency declarations in CMake.

## Implementation plan

1. **Experiments:** establish local Nexus and test the critical Cargo behaviors before settling on the integration.
2. **Integration:** build reusable publishing, downloading and CMake/CPack glue.
3. **Demonstration:** exercise the full native development and packaging workflow.
4. **Verification:** simplify, test compatibility, document limitations and compare with Maven.

## Acceptance criteria

- Publish and retrieve actual crate payloads through Nexus; resolve mixed registry/Git dependencies and shared transitive dependencies.
- Demonstrate version constraints, explicit updates, locked reproducibility, selective acquisition, failure isolation and offline cache reuse.
- Preserve binary contents and executable permissions; investigate symlinks and practical artifact size limits.
- Build a C++ application and tests with automatically acquired native libraries, Git source and build tools; generate actual coverage reports.
- Acquire install/package-only artifacts when needed and incorporate real component RPMs into a CPack distribution without rebuilding.
- Demonstrate RHEL 8/9 variant selection and verify CMake 3.27 compatibility; report the environments actually tested.
- Provide reproducible setup, runnable acceptance tests, a short demonstration walkthrough and an honest description of limitations.

## Development

Use a local Nexus instance in Docker Compose. Initial development is on Ubuntu 24.04 under WSL (Cargo/Rust 1.99.1, Python 3.12, CMake 3.28.3, GCC 13.3). Test CMake 3.27 and RHEL-compatible environments separately.

This is a public, synthetic demonstration. Do not use employer code, internal URLs, credentials or proprietary artifacts. Keep secrets and generated caches/build outputs out of Git.

Work in reviewable PRs. Do not treat an untested assumption as a verified capability.
