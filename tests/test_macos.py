"""
macOS Backend Tests
====================

The parts of the macOS port that need no Mac: the read-only Keychain access,
the LaunchAgent and the menu bar adapter.
"""
from __future__ import annotations

import plistlib
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from usage_monitor_for_claude import api
from usage_monitor_for_claude.platforms import keychain_macos, macos, popup_macos, tray_macos


class TestKeychain(unittest.TestCase):
    def setUp(self):
        keychain_macos.forget_stored_credentials()
        self.addCleanup(keychain_macos.forget_stored_credentials)

    def _run(self, secrets):
        def run(command, **_kwargs):
            secret = secrets.get(command[3])
            return subprocess.CompletedProcess(command, 0 if secret else 44, stdout=f'{secret}\n' if secret else '')

        return patch.object(keychain_macos.subprocess, 'run', side_effect=run)

    def test_only_ever_reads(self):
        with self._run({}) as run:
            keychain_macos.read_stored_credentials(Path('/Users/a/.claude'), True)

        for call in run.call_args_list:
            self.assertEqual(call.args[0][1], 'find-generic-password')

    def test_default_directory_tries_the_plain_name_first(self):
        with self._run({'Claude Code-credentials': '{"a": 1}'}):
            self.assertEqual(keychain_macos.read_stored_credentials(Path('/Users/a/.claude'), True), '{"a": 1}')

    def test_custom_directory_never_gets_the_default_login(self):
        with self._run({'Claude Code-credentials': '{"a": 1}'}):
            self.assertIsNone(keychain_macos.read_stored_credentials(Path('/Users/a/work'), False))

    def test_value_is_cached_until_forgotten(self):
        with self._run({'Claude Code-credentials': 'x'}) as run:
            keychain_macos.read_stored_credentials(Path('/c'), True)
            keychain_macos.read_stored_credentials(Path('/c'), True)
            self.assertEqual(run.call_count, 1)
            keychain_macos.forget_stored_credentials()
            keychain_macos.read_stored_credentials(Path('/c'), True)
            self.assertEqual(run.call_count, 2)

    def test_failure_to_run_reads_as_absent(self):
        with patch.object(keychain_macos.subprocess, 'run', side_effect=OSError):
            self.assertIsNone(keychain_macos.read_stored_credentials(Path('/c'), True))

    def test_token_comes_from_the_keychain_when_present(self):
        stored = '{"claudeAiOauth": {"accessToken": "from-keychain"}}'
        with patch.object(api, 'read_stored_credentials', return_value=stored):
            self.assertEqual(api.read_access_token(), 'from-keychain')


class TestLaunchAgent(unittest.TestCase):
    def test_enable_and_disable(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(macos, 'LAUNCH_AGENTS', Path(folder)):
                self.assertFalse(macos.is_autostart_enabled())
                macos.set_autostart(True)
                self.assertTrue(macos.is_autostart_enabled())
                entry = plistlib.loads(next(Path(folder).glob('*.plist')).read_bytes())
                self.assertTrue(entry['RunAtLoad'])
                self.assertIn('-m', entry['ProgramArguments'])
                macos.set_autostart(False)
                self.assertFalse(macos.is_autostart_enabled())


class TestPopupUrl(unittest.TestCase):
    def test_document_is_addressed_as_a_file_uri(self):
        self.assertTrue(popup_macos.popup_url(Path(__file__).resolve()).startswith('file://'))


class TestMenuBarAdapter(unittest.TestCase):
    def test_menu_actions_run_off_the_main_thread(self):
        icon = MagicMock()
        finished = threading.Event()
        threads = []

        def action(_source):
            threads.append(threading.current_thread())
            finished.set()

        icon._handler = lambda item: action
        tray_macos.adapt_icon(icon, threading.Event())
        self.addCleanup(tray_macos._icons.clear)

        icon._handler(None)(icon)

        self.assertTrue(finished.wait(5))
        self.assertIsNot(threads[0], threading.current_thread())

    def test_stop_releases_the_waiting_thread(self):
        icon = MagicMock()
        stopped = threading.Event()
        tray_macos.adapt_icon(icon, stopped)
        self.addCleanup(tray_macos._icons.clear)

        with patch.object(tray_macos, 'post_to_main'):
            icon._stop()

        self.assertTrue(stopped.is_set())


if __name__ == '__main__':
    unittest.main()
