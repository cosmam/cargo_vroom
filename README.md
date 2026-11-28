# Cargo Vroom

Compare Cargo, Conda and Pixi as alternatives to Maven for native dependency management, with Nexus as the artifact repository and CMake/CPack as the build and packaging systems. Start with the Cargo proof of concept.

## Requirements

The following describes the initial Cargo implementation and the common native workload. Apply the equivalent functional requirements to Conda and Pixi, using each tool's native project/environment and lockfile conventions rather than forcing Cargo's model onto them.

- Stable Cargo commands, a top-level `Cargo.toml` and one consumer `Cargo.lock`. Additional consumer manifests/lockfiles only if experiments demonstrate a need.
- Cargo owns resolution, versioning, locking, downloading, caching and publishing. No Rust compilation or custom resolver.
- Use Cargo's shared cache as the starting point; treat cached contents as read-only.
- CMake 3.27 minimum. Preserve the existing FetchContent/add_subdirectory pattern and exclude dependency install rules from parent packages by default.
- Support Nexus-hosted precompiled static/shared libraries, headers, compiled Python tools, CMake scripts, test tools/resources, gcovr and HTML templates, installation files and component RPMs. Support internal Git source libraries with their own minimal Cargo manifests.
- Linux: RHEL 8 and 9. Demonstrate binary variant selection; defer a general classifier scheme until needed.
- Generic publishing/downloading helpers; automatic acquisition from CMake and on-demand acquisition from CPack.
- Prefer selective downloads by lifecycle stage. A failed packaging artifact download must not prevent an ordinary build. Distinguish artifact availability from global resolution/index failures.
- Keep integration small and Cargo-like. No duplicate dependency declarations in CMake.

## Cargo implementation plan

1. **Experiments:** establish local Nexus and test the critical Cargo behaviors before settling on the integration.
2. **Integration:** build reusable publishing, downloading and CMake/CPack glue.
3. **Demonstration:** exercise the full native development and packaging workflow.
4. **Verification:** simplify, test compatibility and document limitations.

## Comparison tracks

- [Conda (#6)](https://github.com/cosmam/cargo_vroom/issues/6): native packages, environment-based locking, binary variants and CMake/CPack integration.
- [Pixi (#7)](https://github.com/cosmam/cargo_vroom/issues/7): project manifest/lockfile, named environments, solve groups and the same Conda packages in Nexus.
- [Final comparison (#8)](https://github.com/cosmam/cargo_vroom/issues/8): evidence-backed results, short background, migration tradeoffs and a recommendation against the existing Maven workflow.

Reuse the same application, test cases and payloads across candidates; share Conda package production between Conda and Pixi. Do not build a generic package manager abstraction. Early feasibility probes may run independently after Cargo Pass 1 is reviewed. Full demonstrations use the shared workload from Pass 3. Keep the original Cargo assignments intact.

Compare native locking, exact updates, shared dependencies, direct Git, RHEL variants, scope/failure isolation, caching, binary integrity, Nexus hosting, CMake/CPack integration and developer/CI effort. Distinguish native support, workarounds and unsupported features. Record versions, edition/license requirements, actual commands and test evidence; do not assume parity. Make each demo runnable with minimal manual setup. Maven is a documented baseline, not a fourth implementation.

## Acceptance criteria

- Publish and retrieve actual packages through Nexus; resolve mixed registry/Git dependencies and shared transitive dependencies where supported, documenting alternatives where not.
- Demonstrate version constraints, explicit updates, locked reproducibility, selective acquisition, failure isolation and offline cache reuse.
- Preserve binary contents and executable permissions; investigate symlinks and practical artifact size limits.
- Build a C++ application and tests with automatically acquired native libraries, Git source and build tools; generate actual coverage reports.
- Acquire install/package-only artifacts when needed and incorporate real component RPMs into a CPack distribution without rebuilding.
- Demonstrate RHEL 8/9 variant selection and verify CMake 3.27 compatibility; report the environments actually tested.
- Provide reproducible setup, runnable acceptance tests, a short demonstration walkthrough and an honest description of limitations.

## Development

Use a local Nexus instance in Docker Compose. Isolate package-manager caches and environments; pin versions of the tools used. Verify repository format and edition support. Initial development is on Ubuntu 24.04 under WSL (Cargo/Rust 1.99.1, Python 3.12, CMake 3.28.3, GCC 13.3). Test CMake 3.27 and RHEL-compatible environments separately.

This is a public, synthetic demonstration. Do not use employer code, internal URLs, credentials or proprietary artifacts. Keep secrets and generated caches/build outputs out of Git.

Work in reviewable PRs. Do not treat an untested assumption as a verified capability.

### Pass 1 experiments

Run these commands from the checkout in WSL with Docker Compose, stable Cargo, Git,
Python 3.12+, GCC/G++, GNU ar and CMake 3.27+. Ports 18081 through 18083 must be free.

The runner requires the consumer and producer working directories and all their
ancestors to be free of `.cargo/config` and `.cargo/config.toml`. These files can
override the localhost registry even with an isolated `CARGO_HOME`. If the runner
reports a conflicting path, use a checkout outside that configuration hierarchy.
The Cargo home generated by the runner is allowed.

```bash
docker compose up -d nexus
```

On a new volume, review the [Sonatype Community Edition EULA](https://www.sonatype.com/dnt/usage/community-edition-eula).
If you agree, record your acceptance for this instance by running
`python3 experiments/nexus.py --accept-eula`. Nexus also provides an onboarding wizard
at [the local admin UI](http://127.0.0.1:18081/). If you change the generated
admin password through that wizard, pass the new value in `VROOM_NEXUS_PASSWORD`
for the runner.

```bash
python3 experiments/run.py
python3 experiments/run.py selective failures
python3 experiments/run.py versions git integrity offline
docker compose down
```

Each invocation creates a hosted Cargo repository in the dedicated Compose volume
and publishes synthetic fixtures with `cargo publish --registry vroom --no-verify`.
The runner uses a localhost proxy to record requests and inject failures, an
independent local Git fixture, and a fresh Cargo home for each cold case. The
offline experiment stops Nexus and Git, then restarts the services. The smoke
test passes package paths from `cargo metadata` to CMake.

The runner copies the legacy consumer fixture into its disposable run directory
and generates a lock there for that run's checksums and Git commit. It restores
the fixture lock after each experiment. `.pass1/vroom-*/measurements.jsonl`
records exit status, lockfile hashes and contents, the active graph when available,
HTTP requests, and archive/extraction evidence. Adjacent files capture exact
commands, publish results and payload hashes. `docker compose down` preserves the
volume for inspection. Review [RESULTS.md](RESULTS.md) for observed results.

### Pass 2 reusable Cargo integration

See [Pass 2](PASS2.md) for the publishing and acquisition helpers, the
CMake/CPack smoke workflow and the verified scope and lockfile behavior.

### Pass 3 native demonstration

See [the demo walkthrough](DEMO.md) for the top-level Cargo consumer, setup,
build, test, coverage, installation, RPM distribution and acceptance results.
