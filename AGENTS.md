# Agent instructions

## Project

Read [README.md](README.md), the assigned GitHub issue and the corresponding file under `instructions/` before starting. Follow the current assignment only; do not automatically begin a later pass.

- Cargo is for dependency management only. Use stable Cargo, normal manifests, lockfiles, registry and Git support. No Rust compilation or custom dependency resolver.
- Keep one top-level consumer manifest and lockfile unless an experiment proves otherwise. Producer and independent Git packages may have their own manifests.
- Preserve standard CMake/CPack behavior. Minimum CMake 3.27; eventual Linux targets RHEL 8 and 9.
- Prefer small, straightforward code, standard tooling, Python standard library and minimal glue. Avoid speculative abstractions and duplicate dependency declarations.
- Use synthetic data, localhost Nexus and disposable test fixtures. This is a public repository. Never use employer code, internal infrastructure, credentials or proprietary artifacts.
- Treat Cargo's shared cache as read-only; use isolated Cargo homes for experiments. Keep generated binaries, caches, Nexus storage, build output and secrets out of Git.

## Working process

- Work in WSL from the local checkout. Check the current branch and working tree; preserve unrelated user changes.
- Branch from the assigned base. Run relevant tests and review the diff before committing.
- Ordinary repository development, local tests, project-scoped Docker operations, downloading public tooling, local synthetic publishing, Git commits/pushes and opening/updating PRs are authorized by the project owner. Do not repeatedly ask for approval for routine commands when the execution environment permits them. Respect actual sandbox/approval controls.
- Do not modify system-wide configuration, delete unrelated resources, publish to crates.io, force-push shared branches or expose secrets. Ask only when a genuinely new consequential decision or authorization is required.
- Record observed results, exact commands and tool versions. Distinguish failed experiments, infrastructure defects and unexecuted tests. Never claim untested functionality passes.
- If one nonessential experiment is blocked, document it and continue the remaining work.
- Push the assigned branch, open a PR against the specified base, reference the tracking issue and summarize tests and limitations. Do not merge or begin the next pass without review.

## Assignments

- [Pass 1 — Experimental validation](instructions/pass-1.md) ([issue #1](https://github.com/cosmam/cargo_vroom/issues/1))
- Pass 2 — issue #2; instructions follow Pass 1 review.
- Pass 3 — issue #3; instructions follow Pass 2 review.
- Pass 4 — issue #4; instructions follow Pass 3 review.
