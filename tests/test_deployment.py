"""Check the local deployment contract without installing packages or starting services."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import sys

from deploy import local


class DeploymentTests(TestCase):
    def setUp(self):
        self.python = local.PYTHON
        self.enterContext(patch.object(Path, "is_file", return_value=True))
        self.install = self.enterContext(patch.object(local.subprocess, "run"))
        self.launch = self.enterContext(patch.object(local.subprocess, "call", return_value=0))

    def invoke(self, *flags):
        with patch.object(sys, "argv", ["local.py", *flags]):
            return local.main()

    def test_synthetic_provisioning(self):
        self.assertEqual(self.invoke("synthetic"), 0)
        self.install.assert_called_once_with(
            [self.python, "-m", "pip", "install", "-r", "requirements.txt"],
            cwd=local.ROOT, check=True)
        self.launch.assert_called_once_with(
            [self.python, "-m", "src.app", "--mode", "offline", "--search", "synthetic", "--port", "8003"],
            cwd=local.ROOT)

    def test_live_uses_portal_packages_and_hidden_prompt(self):
        self.invoke("live")
        self.assertEqual(self.install.call_args.args[0][-1], "requirements-portal.txt")
        self.assertEqual(self.launch.call_args.args[0], [
            self.python, "-m", "src.app", "--mode", "live", "--search", "live", "--port", "8004",
            "--prompt-key"])

    def test_reuse_and_disable_synthesis(self):
        self.invoke("live", "--skip-install", "--links-only")
        self.install.assert_not_called()
        self.assertIn("--links-only", self.launch.call_args.args[0])

    def test_install_failure_stops_launch(self):
        self.install.side_effect = local.subprocess.CalledProcessError(1, "pip")
        with self.assertRaises(local.subprocess.CalledProcessError):
            self.invoke("live")
        self.launch.assert_not_called()
