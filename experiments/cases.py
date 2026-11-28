"""Measurements and assertions for the Pass 1 experiments."""

import hashlib
from pathlib import Path
import tarfile

from fixtures import GIT_URL, commit

META = ("metadata", "--format-version", "1")
BUILD = {"common", "native"}
PACKAGE_SPEC = 'vroom-package = { version = "=1.0.0"'
TOOL_VERSION = {"1.0.0"}
BASE_VERSION = {"1.1.0"}


def features(*names):
    return ("--no-default-features", "--features", ",".join(names))


def successful_archives(evidence):
    return {req["package"] for req in evidence["requests"]
            if req["kind"] == "archive" and req["status"] == 200 and req["complete"]}


def archives(evidence, names):
    expected = {"vroom-" + name for name in names}
    assert successful_archives(evidence) == expected, evidence
    assert {name.rsplit("-", 1)[0] for name in evidence["archives"]} == expected, evidence
    assert evidence["archives"] == evidence["extracted"], evidence


def selective(c):
    cases = [
        ("metadata-default", META, BUILD, True),
        ("metadata-coverage", (*META, *features("coverage")), {"coverage"}, False),
        ("metadata-package", (*META, *features("package")), {"package"}, False),
        ("metadata-all", (*META, "--all-features"), BUILD | {
            "shared", "tool", "coverage", "package", "platform-rhel8", "platform-rhel9"}, True),
        ("tree-default", ("tree",), BUILD, True),
        ("tree-package", ("tree", *features("package")), {"package"}, False),
        ("build-test", (*META, "--features", "test"), BUILD | {"tool"}, True),
        ("install-only", (*META, *features("install")), {"shared", "common"}, False),
        ("build-rhel8", (*META, "--features", "rhel8"), BUILD | {"platform-rhel8"}, True),
        ("build-rhel9", (*META, "--features", "rhel9"), BUILD | {"platform-rhel9"}, True),
        ("coverage-rhel8", (*META, *features("coverage", "rhel8")),
         {"coverage", "platform-rhel8", "common"}, False),
        ("package-rhel9", (*META, *features("package", "rhel9")),
         {"package", "platform-rhel9", "common"}, False),
        ("both-platforms", (*META, *features("rhel8", "rhel9")),
         {"common", "platform-rhel8", "platform-rhel9"}, False),
    ]
    for label, command, expected, git_active in cases:
        evidence, paths = c.measure(label, c.home(label), *command, "--locked", expect=True)
        archives(evidence, expected)
        if command[0] == "metadata":
            graph = {"vroom-" + name for name in expected} | {"vroom-consumer"}
            if git_active:
                graph.add("vroom-source")
            assert paths.keys() == graph, evidence
        else:
            assert ("vroom-source" in evidence["graph"]) == git_active, evidence

    evidence, _ = c.measure("fetch", c.home("fetch"), "fetch", "--locked", expect=True)
    archives(evidence, cases[3][2])


def hits(evidence, kind, package):
    return [req for req in evidence["requests"]
            if req["kind"] == kind and req["package"] == package and req["injected"]]


def failures(c):
    baseline = c.lock.read_bytes()
    for scope, crate in (("package", "vroom-package"), ("coverage", "vroom-coverage"),
                         ("build", "vroom-native")):
        warm = c.home(f"{scope}-archive-warm")
        c.measure(f"{scope}-archive-prime", warm, *META, "--locked", "--all-features", expect=True)
        with c.proxy.block("archive", crate):
            for mode in ("cold-locked", "cold-unlocked", "warm"):
                c.lock.write_bytes(baseline)
                if mode == "cold-unlocked":
                    c.lock.unlink()
                home = warm if mode == "warm" else c.home(f"{scope}-archive-{mode}")
                flags = () if mode == "cold-unlocked" else ("--locked",)
                evidence, _ = c.measure(f"{scope}-archive-{mode}", home, *META, *flags,
                                        expect=scope != "build" or mode == "warm")
                assert bool(hits(evidence, "archive", crate)) == (
                    scope == "build" and mode != "warm"), evidence
                if scope != "build" and mode != "warm":
                    archives(evidence, BUILD)
            c.lock.write_bytes(baseline)
            evidence, _ = c.measure(f"{scope}-archive-control", c.home(f"{scope}-archive-control"),
                                    *META, "--locked", *features(scope), expect=False)
            assert hits(evidence, "archive", crate), evidence

    with c.proxy.block("archive", "vroom-package"):
        evidence, _ = c.measure("package-archive-fetch", c.home("archive-fetch"),
                                "fetch", "--locked", expect=False)
        assert hits(evidence, "archive", "vroom-package"), evidence

    warm = c.home("package-index-warm")
    c.measure("package-index-prime", warm, *META, "--locked", expect=True)
    full = c.home("package-index-all-warm")
    c.measure("package-index-all-prime", full, *META, "--locked", "--all-features", expect=True)
    with c.proxy.block("index", "vroom-package"):
        for label, home, flags, remove_lock in (
            ("cold-locked", c.home("package-index-cold-locked"), ("--locked",), False),
            ("cold-unlocked", c.home("package-index-cold-unlocked"), (), True),
            ("warm-locked", warm, ("--locked",), False),
            ("warm-frozen", warm, ("--frozen",), False),
            ("all-warm-unlocked", full, (), True),
        ):
            c.lock.write_bytes(baseline)
            if remove_lock:
                c.lock.unlink()
            evidence, _ = c.measure(f"package-index-{label}", home, *META, *flags,
                                    expect=label in {"warm-locked", "warm-frozen"})
            if label.endswith("unlocked") or label == "cold-locked":
                assert hits(evidence, "index", "vroom-package"), evidence
            if "--frozen" in flags:
                assert not evidence["requests"], evidence

    c.lock.write_bytes(baseline)
    for label, spec, crate, status in (
        ("never-published", 'vroom-package = { package = "vroom-never-published", version = "1"',
         "vroom-never-published", 404),
        ("unavailable-version", PACKAGE_SPEC.replace("1.0.0", "99.0.0"), "vroom-package", 200),
    ):
        with c.with_manifest(PACKAGE_SPEC, spec):
            for mode in ("locked", "unlocked"):
                if mode == "unlocked":
                    c.lock.unlink()
                flags = ("--locked",) if mode == "locked" else ()
                evidence, _ = c.measure(f"{label}-{mode}", c.home(f"{label}-{mode}"),
                                        *META, *flags, expect=False)
                assert any(req["kind"] == "index" and req["package"] == crate
                           and req["status"] == status for req in evidence["requests"]), evidence
                assert not evidence["archives"], evidence


def versions(c):
    assert c.package_versions("vroom-common") == BASE_VERSION
    c.publish("common", "1.2.0")
    c.publish("tool", "1.1.0")
    home = c.home("versions")
    c.measure("after-new-publish-locked", home, "tree", "--locked", "--all-features", expect=True)
    assert c.package_versions("vroom-common") == BASE_VERSION
    assert c.package_versions("vroom-tool") == TOOL_VERSION
    c.measure("update-common", home, "update", "-p", "vroom-common", expect=True)
    assert c.package_versions("vroom-common") == {"1.2.0"}
    assert c.package_versions("vroom-tool") == TOOL_VERSION
    c.measure("precise-common", home, "update", "-p", "vroom-common",
              "--precise", "1.1.0", expect=True)
    assert c.package_versions("vroom-common") == BASE_VERSION
    c.measure("update-all", home, "update", expect=True)
    assert c.package_versions("vroom-common") == {"1.2.0"}
    assert c.package_versions("vroom-tool") == {"1.1.0"}
    for version in ("2.0.0", "1.0.0"):
        with c.with_manifest("[dependencies]", f"""[dependencies]
vroom-common = {{ version = "={version}", registry = "vroom" }}"""):
            c.lock.unlink()
            duplicate = version == "2.0.0"
            evidence, _ = c.measure(f"exact-{version}", c.home("exact-" + version),
                                    "tree", "--duplicates", "--all-features", expect=duplicate)
            if duplicate:
                assert c.package_versions("vroom-common") == {"1.2.0", "2.0.0"}
                assert all(f"vroom-common v{v}" in evidence["graph"] for v in ("1.2.0", "2.0.0"))
            else:
                assert "failed to select a version" in evidence["stderr"], evidence
                assert not evidence["archives"], evidence


def check_commit(c, expected):
    package = next(pkg for pkg in c.locked_packages() if pkg["name"] == "vroom-source")
    assert package["source"].endswith("#" + expected), package["source"]


def git(c):
    home = c.home("git-branch")
    _, paths = c.measure("git-branch", home, *META, "--locked", expect=True)
    check_commit(c, c.initial_commit)
    assert paths["vroom-source"].is_relative_to(home / "git")
    assert "vroom-native" in paths and "vroom-common" in paths
    source = c.git_path / "source.cpp"
    source.write_text(source.read_text().replace("+ 1", "+ 2"))
    newer = commit(c.git_path, "Advance synthetic source", c.run)
    assert newer != c.initial_commit

    _, paths = c.measure("git-locked-after-advance", c.home("git-after-advance"),
                         *META, "--locked", expect=True)
    check_commit(c, c.initial_commit)
    assert "+ 1" in (paths["vroom-source"] / "source.cpp").read_text()
    c.measure("git-explicit-update", home, "update", "-p", "vroom-source", expect=True)
    check_commit(c, newer)
    _, paths = c.measure("git-updated-checkout", home, *META, "--locked", expect=True)
    assert "+ 2" in (paths["vroom-source"] / "source.cpp").read_text()

    for key, value in (("tag", "v1"), ("rev", c.initial_commit)):
        with c.with_manifest('branch = "main"', f'{key} = "{value}"'):
            c.lock.unlink()
            c.measure(f"git-{key}", c.home("git-" + key), *META, expect=True)
            check_commit(c, c.initial_commit)

    c.git_down()
    try:
        assert c.run("git", "ls-remote", GIT_URL, check=False).returncode != 0
        evidence, _ = c.measure("git-inactive-cold-locked", c.home("git-inactive-locked"),
                                *META, "--locked", *features("coverage"), expect=False)
        assert "vroom-source" in evidence["stderr"], evidence
        warm, _ = c.measure("git-inactive-warm-locked", home, *META, "--locked",
                            *features("coverage"), expect=True)
        assert successful_archives(warm) == {"vroom-coverage"}, warm
        c.lock.unlink()
        missing, _ = c.measure("git-inactive-no-lock", c.home("git-inactive-no-lock"),
                               *META, *features("coverage"), expect=False)
        assert "vroom-source" in missing["stderr"] and "failed to clone" in missing["stderr"], missing
    finally:
        c.git_up()


def verify_payloads(c, paths):
    checked = {}
    for (name, version), producer in c.packages.items():
        extracted = paths.get("vroom-" + name)
        if extracted is None or extracted.name != f"vroom-{name}-{version}":
            continue
        for source in sorted(producer.rglob("*")):
            if not source.is_file() or source.parts[len(producer.parts)] == "target":
                continue
            if source.name in {"Cargo.toml", "Cargo.lock", ".excluded"}:
                continue
            target = extracted / source.relative_to(producer)
            digest = hashlib.file_digest
            with source.open("rb") as original, target.open("rb") as downloaded:
                original_hash = digest(original, "sha256").hexdigest()
                assert original_hash == digest(downloaded, "sha256").hexdigest(), target
            checked[str(target.relative_to(extracted.parent))] = {
                "sha256": original_hash, "size": target.stat().st_size,
                "mode": oct(target.stat().st_mode & 0o777), "symlink": target.is_symlink(),
            }
    c.log("integrity.jsonl", checked)
    return checked


def integrity(c):
    _, paths = c.measure("payload-integrity", c.home("integrity"), *META, "--locked",
                         "--all-features", expect=True)
    checked = verify_payloads(c, paths)
    tool = paths["vroom-tool"] / "bin/vroom-tool"
    assert tool.stat().st_mode & 0o111 == 0o111
    assert c.run(tool).stdout.strip() == "vroom-tool"
    assert not (paths["vroom-coverage"] / ".excluded").exists()
    low = checked["vroom-platform-rhel8-1.0.0/lib/libvroom.a"]["sha256"]
    high = checked["vroom-platform-rhel9-1.0.0/lib/libvroom.a"]["sha256"]
    assert low != high

    shared = paths["vroom-shared"]
    for name in ("libvroom.so", "libvroom.so.1"):
        assert not (shared / "lib" / name).is_symlink()
    layout = c.directory / "tar-layout"
    with tarfile.open(shared / "shared-layout.tar") as archive:
        archive.extractall(layout, filter="data")
    assert (layout / "lib/libvroom.so").readlink() == Path("libvroom.so.1")
    assert (layout / "lib/libvroom.so.1").readlink() == Path("libvroom.so.1.0")
    assert (layout / "lib/libvroom.so").read_bytes() == (shared / "lib/libvroom.so.1.0").read_bytes()

    errors = []
    for version, size in (("1.1.0", 10), ("1.2.0", 50)):
        try:
            c.publish("package", version, size=size)
            with c.with_manifest(PACKAGE_SPEC, PACKAGE_SPEC.replace("1.0.0", version)):
                c.lock.unlink()
                _, paths = c.measure(f"size-{size}MiB", c.home(f"size-{size}MiB"),
                                     *META, *features("package"), expect=True)
                assert (paths["vroom-package"] / "share/package/component.bin").stat().st_size == (
                    size * 1024 * 1024)
                verify_payloads(c, paths)
        except AssertionError as error:
            errors.append(str(error))
    assert not errors, errors


def smoke(c, paths, label):
    build = c.directory / label
    c.run("cmake", "-S", c.root / "smoke", "-B", build,
          f"-DVROOM_NATIVE_DIR={paths['vroom-native']}", f"-DVROOM_SOURCE_DIR={paths['vroom-source']}")
    c.run("cmake", "--build", build)
    assert c.run(build / "vroom-smoke").stdout.strip() == "42"


def offline(c):
    home = c.home("offline")
    evidence, _ = c.measure("offline-prime", home, *META, "--locked", expect=True)
    archives(evidence, BUILD)
    assert evidence["git_checkouts"], evidence
    with c.nexus_down():
        c.git_down()
        try:
            unavailable = c.run("git", "ls-remote", GIT_URL, check=False)
            assert unavailable.returncode != 0
            for flags in (("--locked", "--offline"), ("--frozen",)):
                evidence, paths = c.measure("offline-" + flags[-1].removeprefix("--"), home,
                                            *META, *flags, expect=True)
                assert not evidence["requests"], evidence
                verify_payloads(c, paths)
            smoke(c, paths, "native-smoke-offline")
            evidence, _ = c.measure("offline-missing-package", home, *META, "--frozen",
                                    *features("package"), expect=False)
            assert not evidence["requests"], evidence
            assert "vroom-package" in evidence["stderr"], evidence
        finally:
            c.git_up()
        evidence, _ = c.measure("outage-online-control", c.home("outage-control"),
                                *META, "--locked", expect=False)
        assert any(req["status"] == 502 for req in evidence["requests"]), evidence


CASES = {"selective": selective, "failures": failures, "versions": versions,
         "git": git, "integrity": integrity, "offline": offline}
