"""Tests for local TOML configuration loading."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from systemlens.config import DEFAULT_ALERT_THRESHOLDS, default_config_path, load_alert_config


class TestConfig(unittest.TestCase):
    def test_default_config_path_respects_xdg_config_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmpdir}, clear=False):
                self.assertEqual(
                    default_config_path(),
                    Path(tmpdir) / "systemlens" / "config.toml",
                )

    def test_missing_default_config_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmpdir}, clear=False):
                config = load_alert_config()
                self.assertEqual(config.required_samples, 3)
                self.assertEqual(config.thresholds, DEFAULT_ALERT_THRESHOLDS)

    def test_explicit_missing_config_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_alert_config("/tmp/definitely-missing-systemlens-config.toml")

    def test_loads_valid_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_file = Path(tmpdir) / "config.toml"
            config_file.write_text(
                "[alerts]\nrequired_samples = 5\ncpu_percent = 70\nswap_percent = 50.5\n",
                encoding="utf-8",
            )
            config = load_alert_config(config_file)
            self.assertEqual(config.required_samples, 5)
            self.assertEqual(config.thresholds["cpu"], 70.0)
            self.assertEqual(config.thresholds["swap"], 50.5)
            self.assertEqual(config.thresholds["memory"], 90.0)
            self.assertEqual(config.thresholds["disk"], 90.0)

    def test_rejects_invalid_values_and_unknown_keys(self) -> None:
        bad_configs = [
            "[alerts]\nunknown_key = 1\n",
            "[alerts]\nrequired_samples = 0\n",
            "[alerts]\nrequired_samples = true\n",
            "[alerts]\ncpu_percent = 120\n",
            "[alerts]\nmemory_percent = 0\n",
            "[alerts]\ndisk_percent = \"high\"\n",
        ]
        for content in bad_configs:
            with tempfile.TemporaryDirectory() as tmpdir:
                config_file = Path(tmpdir) / "config.toml"
                config_file.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError, msg=content):
                    load_alert_config(config_file)


if __name__ == "__main__":
    unittest.main()
