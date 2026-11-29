# Agent instructions

## Project

Read [README.md](README.md), the assigned GitHub issue and the corresponding file under `instructions/` before starting. Follow the current assignment only; do not automatically begin a later pass.

- Package managers are for dependency management only; CMake/CPack own native builds and packaging. Use stable, documented capabilities and native manifests/lockfiles. No custom resolver.
- For Cargo, use stable Cargo, no Rust compilation, and one top-level consumer manifest and lockfile unless an experiment proves otherwise. Producer and independent Git packages may have their own manifests.
- For Conda and Pixi, use their own native conventions; prefer a single project declaration and lockfile where supported, but document the actual environment and lockfile model. Reuse common fixtures and Conda packages. Clearly label any optional or preview features and workarounds; do not assume equivalent capabilities.
- Preserve standard CMake/CPack behavior. Minimum CMake 3.27; eventual Linux targets RHEL 8 and 9.
- Prefer small, straightforward code, standard tooling, Python standard library and minimal glue. Avoid speculative abstractions and duplicate dependency declarations.
- Use synthetic data, localhost Nexus and disposable test fixtures. This is a public repository. Never use employer code, internal infrastructure, credentials or proprietary artifacts.
- Treat shared package caches as read-only; isolate experimental Cargo homes, Conda environments/caches and Pixi caches. Keep generated binaries, caches, Nexus storage, build output and secrets out of Git.

## Working process

- Work in WSL from the local checkout. Check the current branch and working tree; preserve unrelated user changes.
- Branch from the assigned base. Run relevant tests and review the diff before committing.
- Do not modify system-wide configuration, delete unrelated resources, publish to crates.io, force-push shared branches or expose secrets. Ask only when a genuinely new consequential decision or authorization is required.
- Record observed results, exact commands and tool versions. Distinguish failed experiments, infrastructure defects and unexecuted tests. Never claim untested functionality passes.
- If one nonessential experiment is blocked, document it and continue the remaining work.
- Push the assigned branch, open a PR against the specified base, reference the tracking issue and summarize tests and limitations. Do not merge or begin the next pass without review.

## Standing authorization for unattended work

The project owner explicitly preauthorizes the following routine actions for every assigned pass; no separate conversational confirmation is needed:

- Git: status, log, diff, fetch, pull, branch/switch, add, commit and ordinary push to the assigned working branch; create and update PRs, read issues and review comments via GitHub CLI.
- Development: create/edit project files, run Python and shell scripts, Cargo, Conda and Pixi commands, CMake, CPack, compilers, tests and diagnostic tools.
- Infrastructure: pull public images, start/stop the dedicated Compose stack, manage its disposable test resources, access localhost Nexus, publish synthetic artifacts to it, and use isolated experimental caches.
- Network access needed for the assignment: GitHub, public dependency/tool repositories, Docker registries and local test services. Use existing authorized credentials normally without displaying or copying them.

Work independently through implementation, testing, correction, commit, push and PR creation. If an operation is blocked by the runtime's permission controls, respect the denial; continue independent work where possible and report the remaining blocker. Do not attempt to evade approvals or change security settings. This authorization does not grant OS, sandbox or tool permissions by itself.

The prohibitions above remain in force, including no merge without review, no destructive operations on unrelated data, no production infrastructure and no publishing to public package registries.

## Assignments

- [Pass 1 — Experimental validation](instructions/pass-1.md) ([issue #1](https://github.com/cosmam/cargo_vroom/issues/1))
- [Pass 2 — Reusable Cargo integration](instructions/pass-2.md) ([issue #2](https://github.com/cosmam/cargo_vroom/issues/2))
- [Pass 3 — End-to-end Cargo demonstration](instructions/pass-3.md) ([issue #3](https://github.com/cosmam/cargo_vroom/issues/3))
- [Pass 4 — Simplify and qualify the Cargo demonstration](instructions/pass-4.md) ([issue #4](https://github.com/cosmam/cargo_vroom/issues/4))
- [Conda — Native dependency management demonstration](instructions/conda.md) ([issue #6](https://github.com/cosmam/cargo_vroom/issues/6))
- [Pixi — Project-oriented native dependency management](instructions/pixi.md) ([issue #7](https://github.com/cosmam/cargo_vroom/issues/7))
- Final comparison — issue #8; follows review of all three demonstrations.
