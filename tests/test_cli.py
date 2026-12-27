"""Tests for SystemLens CLI argument parsing and rendering."""

import unittest

from systemlens.cli import _parse_args


class TestCliArgs(unittest.TestCase):
    def test_db_flag_works_before_and_after_subcommand(self) -> None:
        args_before = _parse_args(["--db", "/tmp/a.sqlite3", "history", "--hours", "6"])
        self.assertEqual(args_before.db, "/tmp/a.sqlite3")
        self.assertEqual(args_before.command, "history")
        self.assertEqual(args_before.hours, 6.0)

        args_after = _parse_args(["history", "--db", "/tmp/b.sqlite3"])
        self.assertEqual(args_after.db, "/tmp/b.sqlite3")
        self.assertEqual(args_after.command, "history")

        args_diag = _parse_args(["diagnose", "--db", "/tmp/c.sqlite3"])
        self.assertEqual(args_diag.db, "/tmp/c.sqlite3")

        args_dash = _parse_args(["dashboard", "--port", "9000", "--db", "/tmp/d.sqlite3"])
        self.assertEqual(args_dash.port, 9000)
        self.assertEqual(args_dash.db, "/tmp/d.sqlite3")

        args_monitor = _parse_args(["monitor", "--interval", "10", "--db", "/tmp/m.sqlite3"])
        self.assertEqual(args_monitor.command, "monitor")
        self.assertEqual(args_monitor.interval, 10.0)
        self.assertEqual(args_monitor.db, "/tmp/m.sqlite3")

        args_json = _parse_args(["history", "--json"])
        self.assertTrue(args_json.json)

        args_cfg = _parse_args(["dashboard", "--config", "/tmp/config.toml"])
        self.assertEqual(args_cfg.config, "/tmp/config.toml")

    def test_invalid_arguments_exit(self) -> None:
        for bad_argv in (
            ["--interval", "0"],
            ["history", "--hours", "-1"],
            ["dashboard", "--port", "80"],
            ["--json"],
            ["dashboard", "--json"],
            ["monitor", "--json"],
        ):
            with self.assertRaises(SystemExit):
                _parse_args(bad_argv)


if __name__ == "__main__":
    unittest.main()
