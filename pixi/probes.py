"""Run Pixi-specific lock, ABI and fault probes in disposable workspaces."""

from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import subprocess

from acceptance import BASE, BUILD, VROOM
from git_fixture import commit
from observe import observe
from review_conflict import CURRENT, LEGACY, UNITS, build_channel


def package_name(path):
    return Path(path).name.removeprefix(VROOM).rsplit("-", 2)[0]


@contextmanager
def local_channel(path, port=0):
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), partial(QuietHandler, directory=path)) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def lock_checks(c):
    workspace = c.copy_workspace("lock-modes")
    lock = workspace / "pixi.lock"
    original = lock.read_bytes()
    manifest = workspace / "pixi.toml"
    spec = manifest.read_text()
    for flag in ("--locked", "--frozen"):
        c.acquire("unchanged " + flag, "default", flag, workspace=workspace, downloads=[])
    assert lock.read_bytes() == original

    lock.unlink()
    for flag in ("--locked", "--frozen"):
        c.acquire("missing lock " + flag, "default", flag, workspace=workspace, downloads=[], failure=True)
        assert not lock.exists()
    lock.write_bytes(original)
    manifest.unlink()
    for flag in ("--locked", "--frozen"):
        c.acquire("missing manifest " + flag, "default", flag, workspace=workspace, downloads=[], failure=True)
        assert lock.read_bytes() == original

    manifest.write_text(spec.replace('vroom-demo-messages = "==4.1.0"', 'vroom-demo-messages = "==99.0.0"'))
    assert manifest.read_text() != spec
    c.acquire("stale inactive scope rejects locked", "default", "--locked", workspace=workspace,
              downloads=[], failure=True)
    c.acquire("stale inactive scope allows frozen", "default", "--frozen", workspace=workspace, downloads=[])
    assert lock.read_bytes() == original
    c.acquire("inactive bad constraint prevents unlocked default install", workspace=workspace,
              downloads=None, indexes=True, failure="vroom-demo-messages", cache=c.directory / "bad-solve-cache")
    c.pixi("inactive bad constraint prevents targeted update", "update", "--environment", "default",
           "vroom-demo-static", workspace=workspace, indexes=None, failure="vroom-demo-messages")
    assert lock.read_bytes() == original

    workspace = c.copy_workspace("extends-build")
    manifest = workspace / "pixi.toml"
    spec = manifest.read_text().replace('version = "==1.0.0", build = "rocky8_0"',
                                        'version = ">=1,<2", build = "rocky8_0"')
    spec = spec.replace('features = ["test"], no-default-feature = true', 'features = ["test"]')
    spec = spec.replace('[feature.test.dependencies]', '[feature.test.dependencies]\nvroom-demo-static = "==1.0.0"')
    manifest.write_text(spec)
    c.pixi("lock extending build in same solve group", "lock", workspace=workspace, indexes=None)
    extended = c.records("test", workspace=workspace)
    assert set(extended) == BUILD | {"googletest", "test-data"}
    assert extended["static"]["url"] == c.records("default", workspace=workspace)["static"]["url"]
    assert extended["static"]["version"] == "1.0.0"
    c.acquire("extended test prefix from warm cache", "test", "--locked", workspace=workspace, downloads=[])
    prefix = workspace / ".pixi/envs/test/share/vroom/vroom-demo-generator/bin/generate-policy"
    base = c.workspace / ".pixi/envs/default/share/vroom/vroom-demo-generator/bin/generate-policy"
    assert prefix.stat().st_ino == base.stat().st_ino
    c.storage("extended test storage", workspace, c.cache)

    workspace = c.copy_workspace("source-spec")
    manifest = workspace / "pixi.toml"
    source = f'vroom-routes = {{ git = "git://127.0.0.1:18083/vroom-demo-source", rev = "{BASE}" }}'
    manifest.write_text(manifest.read_text().replace("[dependencies]", "[dependencies]\n" + source))
    c.pixi("stable consumer rejects Git source package", "lock", workspace=workspace, downloads=[], failure="pixi-build")

    workspace = c.copy_workspace("bad-index")
    c.observer.fault = lambda kind, path: 503 if kind == "index" else None
    c.acquire("cold selected install with unavailable repodata", "default", "--locked",
              workspace=workspace, cache=c.directory / "no-index-install-cache",
              downloads=BUILD, indexes=True)
    c.acquire("frozen cold selected install with unavailable repodata", "default", "--frozen",
              workspace=c.copy_workspace("frozen-bad-index"), cache=c.directory / "no-index-frozen-cache",
              downloads=BUILD, indexes=True)
    (workspace / "pixi.lock").unlink()
    c.pixi("fresh lock with unavailable repodata", "lock", workspace=workspace, indexes=True,
           cache=c.directory / "no-index-lock-cache", failure=True)
    assert not (workspace / "pixi.lock").exists()
    c.observer.fault = lambda kind, path: 404 if package_name(path) == "messages" else None
    workspace = c.copy_workspace("fresh-unlocked", locked=False)
    c.acquire("unlocked cold default with inactive archive missing", workspace=workspace,
              cache=c.directory / "unlocked-cache", indexes=True,
              downloads=BUILD if c.args.mirror else BUILD | {"platform"})
    assert (workspace / "pixi.lock").is_file()
    for fault, label, diagnostic in ((404, "missing active archive", "404"),
                                      ("corrupt", "altered active archive", "hash mismatch")):
        workspace = c.copy_workspace(label.replace(" ", "-"))
        c.observer.fault = lambda kind, path: fault if package_name(path) == "static" else None
        offset = len(c.observer.events)
        c.acquire(label, "default", "--locked", workspace=workspace, failure=diagnostic,
                  cache=c.directory / (workspace.name + "-cache"))
        assert any(e["fault"] == fault for e in c.observer.events[offset:])
    c.observer.fault = None

    workspace = c.copy_workspace("empty-offline")
    c.acquire("offline empty cache fails", "default", "--locked", workspace=workspace,
              cache=c.directory / "empty-cache", offline=True, downloads=[], failure=True)


def updates(c, repo, old):
    workspace = c.workspace
    manifest = workspace / "pixi.toml"
    lock = workspace / "pixi.lock"
    base_manifest, base_lock = manifest.read_text(), lock.read_bytes()
    manifest.write_text(base_manifest.replace('version = "==1.0.0", build = "rocky8_0"',
                                              'version = "==1.1.0", build = "rocky8_0"'))
    c.pixi("targeted static update", "update", "--environment", "default", "vroom-demo-static")
    for scope, records in old.items():
        current = c.records(scope)
        if scope == "default":
            assert current.pop("static")["version"] == "1.1.0"
            records = {name: record for name, record in records.items() if name != "static"}
        assert current == records
    c.install("stale", failure="changed")
    c.pack("stale", failure="changed")
    c.configure("configure-only update", downloads={"static"})
    c.install("stale", failure="not built with")
    c.pack("stale", failure="not built with")
    c.build_app()
    c.check_app(c.build / "vroom-quote", 53)

    manifest.write_text(base_manifest)
    c.pixi("targeted static restore", "update", "--environment", "default", "vroom-demo-static", indexes=None)
    assert c.verify_lock() == old
    c.record(label="restored resolution", same_lock_bytes=lock.read_bytes() == base_lock)
    # Preserve the exact checked-in snapshot after verifying the restored resolution.
    lock.write_bytes(base_lock)
    c.build_app()
    c.check_app(c.build / "vroom-quote", 46)

    manifest.write_text(base_manifest.replace("[feature.package.dependencies]",
                                              '[feature.package.dependencies]\nvroom-demo-units = "==1.0.0"'))
    c.pixi("deliberate package-only lock change", "lock")
    assert lock.read_bytes() != base_lock and c.records("default") == old["default"]
    c.pack("stale-unused-scope", failure="changed")
    manifest.write_text(base_manifest)
    c.pixi("restore package environment", "lock")
    assert c.records("package") == old["package"]
    lock.write_bytes(base_lock)
    c.build_app()

    routes = repo / "routes.cpp"
    routes.write_text(routes.read_text().replace("? 2 : 5", "? 3 : 6"))
    rev = commit(repo, "Change synthetic route fee",
                 lambda *cmd, **opts: subprocess.run(cmd, check=True, text=True, capture_output=True, **opts))
    c.configure("Git source update", f"-DVROOM_ROUTES_REVISION={rev}", downloads=[])
    c.install("stale-git", failure="not built with")
    c.build_app()
    c.check_app(c.build / "vroom-quote", 47)
    c.configure("restore Git pin", f"-DVROOM_ROUTES_REVISION={BASE}", downloads=[])
    c.build_app()
    c.check_app(c.build / "vroom-quote", 46)
    assert lock.read_bytes() == base_lock


def platform_checks(c):
    if c.args.rocky == 8:
        c.acquire("native rhel9 locked replay on Rocky 8", "rhel9", "--locked", downloads=[], failure="glibc")
        c.acquire("native rhel9 frozen replay on Rocky 8", "rhel9", "--frozen", downloads=[], failure="glibc")
        c.configure("CMake incompatible rhel9 override on Rocky 8", "-DVROOM_PLATFORM=rhel9",
                    build=c.directory / "wrong-glibc", downloads=[], failure="glibc")
        c.acquire("explicit native platform override on Rocky 8", "rhel9", "--locked",
                  "--platform", "glibc234", workspace=c.copy_workspace("forced-rhel9"),
                  downloads={"platform"})
    else:
        build = c.directory / "compatible-rhel8"
        c.configure("CMake compatible rhel8 override on Rocky 9", "-DVROOM_PLATFORM=rhel8",
                    build=build, downloads={"platform"})
        c.build_app(build)
        c.check_app(build / "vroom-quote", platform="rhel8")

    if not c.args.mirror:
        return
    workspace = c.copy_workspace("unpinned-variants", locked=False)
    manifest = workspace / "pixi.toml"
    spec = manifest.read_text()
    for version, build in ((8, "rhel8_0"), (9, "rhel9_1")):
        spec = spec.replace(f'{{ version = "==1.0.1", build = "{build}" }}', '"==1.0.1"')
        spec = spec.replace(f'rhel{version} = {{ features', f'rhel{version} = {{ solve-group = "variants", features')
    manifest.write_text(spec)
    c.pixi("unpinned variants in same group across ABI floors", "lock", workspace=workspace, indexes=True)
    for version, expected in ((8, "rhel8_0"), (9, "rhel9_1")):
        assert c.records(f"rhel{version}", workspace=workspace)["platform"]["build"] == expected
    c.acquire("native selection with unpinned variant", c.platform, "--locked", workspace=workspace, downloads=[])

    workspace = c.copy_workspace("incompatible-solve", locked=False)
    manifest = workspace / "pixi.toml"
    spec = manifest.read_text()
    manifest.write_text(spec.replace('platforms = ["glibc234"] }', 'platforms = ["glibc228"] }'))
    c.pixi("rhel9 MatchSpec cannot solve at glibc 2.28", "lock", workspace=workspace,
           indexes=None, downloads=[], failure="vroom-demo-platform")

    swapped = c.copy_workspace("swapped-lock", locked=False)
    wrong = swapped / "pixi.toml"
    wrong.write_text(spec.replace('"rhel8_0"', '"rhel9_1"')
                     .replace('["rhel8"], no-default-feature = true, platforms = ["glibc228"]',
                              '["rhel8"], no-default-feature = true, platforms = ["glibc234"]'))
    c.pixi("generate structurally valid swapped variant lock", "lock", workspace=swapped, indexes=None)
    wrong.write_text(spec)
    c.acquire("locked refuses swapped variant lock", "rhel8", "--locked", workspace=swapped,
              downloads=[], failure=True)


def conflict(c):
    with local_channel(build_channel(c.directory / "conflict-seed")) as upstream, observe(upstream) as (url, observer):
        c.observer = observer
        workspace = c.directory / "conflict"
        workspace.mkdir()
        manifest = workspace / "pixi.toml"
        base = f'''[workspace]
name = "vroom-pixi-conflict"
channels = ["{url}"]
platforms = ["linux-64"]

[feature.legacy.dependencies]
{LEGACY} = "==1.0.0"

[feature.current.dependencies]
{CURRENT} = "==1.0.0"

[environments]
legacy = {{ features = ["legacy"], solve-group = "legacy" }}
current = {{ features = ["current"], solve-group = "current" }}
'''
        manifest.write_text(base)
        c.pixi("separate groups resolve genuine conflict roots", "lock", workspace=workspace, indexes=True)
        for scope, version in (("legacy", "1.0.0"), ("current", "2.0.0")):
            records = c.records(scope, workspace=workspace, platform="linux-64")
            assert records[UNITS.removeprefix(VROOM)]["version"] == version
        lock = workspace / "pixi.lock"
        saved = lock.read_bytes()
        common = base.replace('solve-group = "current"', 'solve-group = "legacy"')
        manifest.write_text(common)
        # Force a fresh lock to exercise the common-group solve.
        lock.unlink()
        c.pixi("common group cannot solve both available roots", "lock", workspace=workspace,
               indexes=None, downloads=[], failure=UNITS)
        assert not lock.exists()
        lock.write_bytes(saved)
        manifest.write_text(base + '\nbroken = ["legacy", "current"]\n')
        c.pixi("inactive conflict prevents whole workspace update", "update", "-e", "legacy",
               workspace=workspace, indexes=None, downloads=[], failure=UNITS)
        assert lock.read_bytes() == saved
        c.acquire("frozen legacy install with inactive conflict", "legacy", "--frozen",
                  workspace=workspace, downloads={"conflict-legacy", "conflict-units"})
