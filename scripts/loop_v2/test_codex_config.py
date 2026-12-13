import unittest
from types import SimpleNamespace
from unittest.mock import patch

import agents
import quota


class CodexConfigTests(unittest.TestCase):
    def test_codex_workers_disable_integrations_and_keep_guard(self):
        guard = ["codex", "--enable", "hooks", "-c", 'web_search="disabled"']
        with patch.dict("sys.modules", codex_agent=SimpleNamespace(guarded_args=lambda: guard)):
            for readonly in (True, False):
                with self.subTest(readonly=readonly):
                    args = agents.command(quota.ASTRA, "low", readonly)
                    self.assertEqual(args[:len(guard)], guard)
                    before_exec = args[:args.index("exec")]
                    self.assertEqual([before_exec[i + 1] for i, flag in enumerate(before_exec)
                                      if flag == "--disable"], ["apps", "plugins"])
                    self.assertEqual(args[-2], "read-only" if readonly else "workspace-write")

    def test_usage_probe_disables_integrations(self):
        self.assertEqual(quota.CODEX_SERVER, ("codex", "--disable", "apps", "--disable", "plugins", "app-server"))
