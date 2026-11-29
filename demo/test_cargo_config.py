"""Exercise the demo preflight with disposable config files and mocked execution."""

from contextlib import ExitStack, chdir, redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import os
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

spec = spec_from_file_location("pass4_demo", Path(__file__).with_name("run.py"))
demo = module_from_spec(spec)
spec.loader.exec_module(demo)

UNEXPECTED_INDEX = "sparse+https://registry.invalid/"


class DemoCargoConfigTest(unittest.TestCase):
    def setUp(self):
        self.checkout = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.work = self.checkout / ".pass4"
        self.work.mkdir()

    def assert_startup_refused(self, conflict, *args):
        original = conflict.read_bytes()
        stderr = StringIO()
        with chdir(self.checkout), patch.object(demo, "ROOT", self.checkout), \
                patch("sys.argv", ["run.py", *args]), patch.object(demo, "start") as nexus, \
                patch.object(demo, "observe_registry") as proxy, \
                patch.object(demo.subprocess, "run") as run, patch.object(demo.subprocess, "call") as shell, \
                redirect_stdout(StringIO()), redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            demo.main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn(str(conflict), stderr.getvalue())
        self.assertEqual(conflict.read_bytes(), original)
        for action in (nexus, proxy, run, shell):
            action.assert_not_called()

    def test_work_ancestor_override_blocks_startup(self):
        conflict = self.work / ".cargo/config.toml"
        conflict.parent.mkdir()
        conflict.write_text(demo.cargo_config(UNEXPECTED_INDEX))
        self.assert_startup_refused(conflict)

    def test_reused_home_with_wrong_index_blocks_startup(self):
        conflict = self.work / "cargo/config.toml"
        conflict.parent.mkdir()
        conflict.write_text(demo.cargo_config(UNEXPECTED_INDEX))
        self.assert_startup_refused(conflict, "--shell")

    def test_reused_home_with_legacy_override_blocks_startup(self):
        home = self.work / "cargo"
        home.mkdir()
        (home / "config.toml").write_text(demo.cargo_config(demo.REGISTRY_INDEX))
        conflict = home / "config"
        conflict.write_text(demo.cargo_config(UNEXPECTED_INDEX))
        self.assert_startup_refused(conflict, "--shell")

    def campaign(self):
        directory = self.work / "campaign"
        consumer = directory / "consumer"
        consumer.mkdir(parents=True)
        proxy = Mock(requests=[])
        return demo.Demo(directory, self.enterContext(ExitStack()), proxy,
                         "test-publisher", None, Path("/usr/bin/cmake"), consumer)

    def test_consumer_config_added_after_startup_blocks_publish(self):
        campaign = self.campaign()
        conflict = campaign.consumer / ".cargo/config"
        conflict.parent.mkdir()
        conflict.write_text(demo.cargo_config(UNEXPECTED_INDEX))
        self.assert_publish_refused(campaign, conflict)

    def test_unexpected_home_setting_blocks_publish(self):
        campaign = self.campaign()
        conflict = campaign.publish_home / "config.toml"
        conflict.write_text('include = ["override.toml"]\n' + conflict.read_text())
        self.assert_publish_refused(campaign, conflict)

    def assert_publish_refused(self, campaign, conflict):
        with patch.object(campaign, "run") as run, self.assertRaises(RuntimeError) as error:
            campaign.command("publish", campaign.publish_home, "publish.py", token=campaign.token)
        self.assertIn(str(conflict), str(error.exception))
        run.assert_not_called()

    def test_clean_config_uses_generated_home_and_actual_consumer(self):
        campaign = self.campaign()
        with patch.object(campaign, "run", return_value=CompletedProcess([], 0, "", "")) as run, \
                patch.dict(os.environ, CARGO_REGISTRIES_VROOM_INDEX=UNEXPECTED_INDEX):
            campaign.command("publish", campaign.publish_home, "publish.py", token=campaign.token)
        run.assert_called_once()
        options = run.call_args.kwargs
        self.assertEqual(options["cwd"], campaign.consumer)
        self.assertEqual(options["env"]["CARGO_HOME"], str(campaign.publish_home))
        self.assertEqual(options["env"]["CARGO_REGISTRIES_VROOM_TOKEN"], "test-publisher")
        self.assertNotIn("CARGO_REGISTRIES_VROOM_INDEX", options["env"])
