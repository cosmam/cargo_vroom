# Cargo Vroom

Compare Cargo, Conda and Pixi as alternatives to Maven for native dependency
management. Nexus hosts the artifacts, and CMake/CPack build and package the
same synthetic C++ shipment quote application for each candidate.

- [Run the Pixi demo](PIXI.md) with one workspace lock and the shared Nexus channel.
- [Run the Conda demo](CONDA.md) with native locks and the shared Nexus channel.
- [Run the Cargo demo](DEMO.md) end to end on x86-64 Ubuntu or qualify it in the pinned Rocky Linux 8 and 9 containers.
- [Review the Cargo qualification](PASS4.md) for tested platforms, reproducibility and the comparison baseline.
- [Use the Cargo helpers](PASS2.md) to publish prepared native libraries and acquire them from a CMake project.
- [Read the Pass 1 experiments](RESULTS.md) for the resolution, cache, integrity and archive-size evidence.

The Cargo consumer uses a single manifest and one lockfile per immutable Nexus
seed. Cargo resolves, locks and downloads precompiled libraries, headers, tools,
assets and component RPMs, as well as a Git source dependency. CMake 3.27 or
later builds the application and tests. CPack packages the application and the
already built RPMs. Use isolated package caches and keep generated builds, locks,
credentials and Nexus data out of Git.

## Pass 1 experiments

Run from WSL with Docker Compose, stable Cargo, Git, Python 3.12+, GCC/G++,
GNU ar and CMake 3.27+. Keep ports 18081–18083 free and checkout ancestors
clear of `.cargo/config` and `.cargo/config.toml`. The generated Cargo home is
allowed. Run the experiments and the demo sequentially.

~~~bash
docker compose up -d nexus
~~~

On a new volume, run `python3 experiments/nexus.py --accept-eula` if you
agree to the Sonatype Community Edition EULA. If you changed the Nexus admin
password, supply it in `VROOM_NEXUS_PASSWORD` in your environment.
[Sonatype Community Edition EULA](https://www.sonatype.com/dnt/usage/community-edition-eula)

~~~bash
python3 experiments/run.py
python3 experiments/pass2.py
docker compose down
~~~

Each experiment creates a separate write-once test repository and isolated
consumer cache. The earlier evidence is in [RESULTS.md](RESULTS.md) and
[PASS2.md](PASS2.md). Compose teardown preserves the dedicated Nexus volume.

## Comparison tracks

- [Conda (#6)](https://github.com/cosmam/cargo_vroom/issues/6) for native packages, environment-based locking and variants.
- [Pixi (#7)](https://github.com/cosmam/cargo_vroom/issues/7) for project locking and named environments using the same Conda packages.
- [Final comparison (#8)](https://github.com/cosmam/cargo_vroom/issues/8) for measured results and migration tradeoffs against Maven.

This public demonstration uses synthetic fixtures, local Nexus and local Git.
The [common workload](demo/workload) and [producer recipes](demo/produce.py)
can be reused across package managers.
