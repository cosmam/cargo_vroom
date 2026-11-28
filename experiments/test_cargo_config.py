"""Check Cargo's config preflight without running Cargo or using the network."""

from contextlib import ExitStack, redirect_stderr
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from run import Campaign, main

OVERRIDE = '[registries.vroom]\nindex = "sparse+https://registry.invalid/"\n'


class CargoConfigTest(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.checkout = self.parent / "checkout"
        work = self.checkout / ".pass1"
        self.producer = work / "producer"
        self.producer.mkdir(parents=True)
        self.campaign = Campaign(work, self.enterContext(ExitStack()), Mock(), "fixture", None)
        self.home = self.campaign.publish_home
        self.subprocess = self.enterContext(patch("run.subprocess.run"))
        self.subprocess.return_value = CompletedProcess(["cargo"], 0, "", "")

    def override(self, directory, filename):
        config = directory / ".cargo" / filename
        config.parent.mkdir()
        config.write_text(OVERRIDE)
        return config

    def test_checkout_config_blocks_consumer(self):
        config = self.override(self.checkout, "config.toml")
        with self.assertRaises(RuntimeError) as error:
            self.campaign.cargo(self.home, "metadata", cwd=self.checkout)
        self.assertIn(str(config), str(error.exception))
        self.subprocess.assert_not_called()

    def test_producer_config_blocks_publish(self):
        config = self.override(self.producer, "config")
        with self.assertRaises(RuntimeError) as error:
            self.campaign.cargo(self.home, "publish", "--registry", "vroom", cwd=self.producer)
        self.assertIn(str(config), str(error.exception))
        self.subprocess.assert_not_called()

    def test_resolved_ancestor_outside_checkout_blocks_publish(self):
        outside = self.parent / "outside"
        fixture = outside / "fixture"
        fixture.mkdir(parents=True)
        alias = self.checkout / "alias"
        alias.symlink_to(fixture, target_is_directory=True)
        config = self.override(outside, "config.toml")
        with self.assertRaises(RuntimeError) as error:
            self.campaign.cargo(self.home, "publish", "--registry", "vroom", cwd=alias)
        self.assertIn(str(config), str(error.exception))
        self.subprocess.assert_not_called()

    def test_startup_blocks_ancestor_config_before_network(self):
        config = self.override(self.parent, "config")
        stderr = StringIO()
        with patch("run.ROOT", self.checkout), patch("sys.argv", ["run.py"]), \
                patch("run.start") as start, redirect_stderr(stderr), \
                self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn(str(config), stderr.getvalue())
        start.assert_not_called()
        self.subprocess.assert_not_called()

    def test_clean_directory_uses_generated_cargo_home(self):
        self.assertTrue((self.home / "config.toml").is_file())
        self.campaign.cargo(self.home, "metadata", cwd=self.checkout)
        self.subprocess.assert_called_once()
        self.assertEqual(self.subprocess.call_args.args[0], ["cargo", "metadata"])
        self.assertEqual(self.subprocess.call_args.kwargs["env"]["CARGO_HOME"], str(self.home))
        self.assertEqual(self.subprocess.call_args.kwargs["cwd"], self.checkout)
