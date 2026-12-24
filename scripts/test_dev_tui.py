import sys
import tempfile
import unittest
from pathlib import Path

import yaml
from scripts import dev_tui as dev


class ConsoleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.logs = root / ".dev-tui"
        self.logs.mkdir()
        (root / "watch.py").write_text("import time; time.sleep(30)")
        service = dict(command=[sys.executable, "watch.py", "--watch"],
                       cwd=".", watch="watch.py", flags=["--watch"], port=59997)
        (root / "dev.local.yaml").write_text(yaml.safe_dump(dict(services=dict(test=service))))
        self.services = dev.load(root)
        self.spec = self.services["test"]

    def state(self):
        return dev.snapshot(self.services)["test"]

    def act(self, key):
        dev.perform("test", self.spec, key, self.state(), self.logs)

    def test_watch(self):
        self.assertFalse(dev.matches(self.spec, ["python", "watch.py"]))
        self.assertTrue(dev.matches(self.spec, ["python", "/a/watch.py", "--watch"]))
        self.assertTrue(dev.describe((set(), set(), True)).startswith("OTHER"))
        with self.assertRaises(ValueError):
            self.act("x")

    def test_lifecycle(self):
        try:
            self.act("s")
            first, owners, _ = self.state()
            self.assertTrue(first)
            self.assertEqual(first, owners)
            with self.assertRaises(ValueError):
                self.act("s")
            self.act("r")
            self.assertTrue(self.state()[0] - first)
        finally:
            if self.state()[1]:
                self.act("x")
        self.assertFalse(self.state()[0])

    def test_restart_command(self):
        self.spec["restart"] = [sys.executable, "-c", "print('restarted')"]
        self.act("r")
        self.assertEqual((self.logs / "test.log").read_text(), "restarted\n")

    def test_help_navigation(self):
        from unittest.mock import Mock, patch
        screen = Mock()
        screen.getmaxyx.return_value = (12, 44)
        screen.getch.side_effect = map(ord, "?syrxjqh\x1bq")
        with patch.object(dev, "perform") as perform:
            dev.console(screen, self.services, self.logs)
            perform.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any("도움말" in row for row in rows))
        self.spec["restart"] = ["custom", "restart"]
        help_text = "\n".join(dev.help_lines("test", self.spec, 80))
        self.assertIn("custom restart", help_text)
        self.assertIn(".dev-tui/test.log", help_text)

    def test_setup(self):
        self.spec["setup"] = [sys.executable, "-c", "print('service setup')"]
        result = dev.run_setup(self.logs, "test", self.spec, "d")
        self.assertIn("완료", result)
        self.assertIn("service setup", (self.logs / "test.service-setup.log").read_text())
        scripts = self.logs.parent / "scripts"
        scripts.mkdir()
        (scripts / "workspace.py").write_text(
            "import sys; assert sys.argv[1:] == ['setup']; sys.exit(3)"
        )
        self.assertIn("실패 (3)", dev.run_setup(self.logs, "test", self.spec, "w"))

    def test_setup_cancel(self):
        from unittest.mock import Mock, patch
        self.spec["setup"] = ["example"]
        screen = Mock()
        screen.getmaxyx.return_value = (24, 80)
        screen.getch.side_effect = map(ord, "uwnudnq")
        with patch.object(dev, "run_setup") as run:
            dev.console(screen, self.services, self.logs, ["slime-demo"])
            run.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any("복제  slime-demo" in row for row in rows))
        self.assertTrue(any("test Setup 실행?" in row for row in rows))

    def test_compact_log_panel(self):
        from unittest.mock import Mock, patch
        (self.logs / "test.log").write_text("\x1b[31m실행 기록\x1b[0m")
        (self.logs / "test.service-setup.log").write_text("설치 기록")
        (self.logs / "workspace.setup.log").write_text("저장소 기록")
        screen = Mock()
        screen.getmaxyx.return_value = (10, 36)
        screen.getch.side_effect = map(ord, "lsyrx\t\tqq")
        with patch.object(dev, "perform") as perform:
            dev.console(screen, self.services, self.logs)
            perform.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        for entry in ["실행 기록", "설치 기록", "저장소 기록"]:
            self.assertIn(entry, rows)
        for row in rows:
            self.assertEqual(list(dev.wrap_rows([row], 35)), [row])

    def test_action_guidance(self):
        state = (set(), set(), True)
        self.assertIn("포트", dev.unavailable("s", state, self.spec))
        self.assertTrue(dev.unavailable("x", state, self.spec))
        self.assertTrue(dev.unavailable("r", state, self.spec))
        self.assertFalse(dev.unavailable("r", state, {"restart": ["custom"]}))

    def test_asset_profile(self):
        root = self.logs.parent
        (root / "dev.local.yaml").write_text("services:\n  assets: {profile: assets}\n")
        asset = dev.load(root)["assets"]
        self.assertEqual(asset["port"], 8791)
        self.assertEqual(asset["command"], ["./scripts/asset.sh", "dev", "start"])
        argv = ["python", "-m", "uvicorn", "asset_service.api:ASSET_INTERNAL_API_APP"]
        self.assertTrue(dev.matches(asset, argv))
        self.assertFalse(dev.matches(asset, ["python", "-m", "uvicorn", "other:app"]))
        self.assertTrue(dev.describe(({42}, set(), True), asset).startswith("API"))

    def test_asset_stop_targets_owned_api_only(self):
        from unittest.mock import patch
        self.spec["profile"] = "assets"
        state = ({123}, {100}, True)
        with patch.object(dev, "snapshot", return_value={"test": state}), \
             patch.object(dev.os, "getpgid", return_value=99) as group, \
             patch.object(dev.os, "kill") as kill, \
             patch.object(dev.os, "killpg", side_effect=ProcessLookupError) as probe:
            with self.assertRaises(ValueError):
                dev.perform("test", self.spec, "x", state, self.logs)
            kill.assert_not_called()
            group.return_value = 100
            dev.perform("test", self.spec, "x", state, self.logs)
            kill.assert_called_once_with(123, dev.signal.SIGTERM)
            probe.assert_called_once_with(100, 0)
            with self.assertRaises(ValueError):
                dev.run_setup(self.logs, "test", self.spec, "d")

    def test_split_backend_restart_keeps_other_watchdog(self):
        root = self.logs.parent
        specs = {}
        for name, port in (("api", 59995), ("content", 59996)):
            flag = f"--{name}-only"
            specs[name] = dict(cwd=".", watch="scripts/dev_server.py", flags=[flag],
                               port=port, command=[sys.executable, "scripts/dev_server.py", flag])
        (root / "scripts").mkdir()
        (root / "scripts/dev_server.py").write_text("import time; time.sleep(30)")
        (root / "dev.local.yaml").write_text(yaml.safe_dump(dict(services=specs)))
        services = dev.load(root)

        def run(name, action):
            dev.perform(name, services[name], action, dev.snapshot(services)[name], self.logs)

        try:
            run("content", "s")
            run("api", "s")
            for name, other in (("content", "api"), ("api", "content")):
                before = dev.snapshot(services)
                run(name, "r")
                after = dev.snapshot(services)
                self.assertEqual(after[other], before[other])
                self.assertTrue(after[name][0] - before[name][0])
        finally:
            for name in services:
                if dev.snapshot(services)[name][1]:
                    run(name, "x")

    def test_terminal_colors(self):
        from unittest.mock import patch
        active = ({42}, set(), True)
        waiting = ({42}, set(), False)
        with patch.dict(dev.os.environ, {"TERM": "xterm"}, clear=True), \
             patch.object(sys.stdout, "isatty", return_value=True) as tty:
            self.assertIn("\033[32m", dev.status_text(active, self.spec))
            self.assertIn("\033[33m", dev.status_text(waiting, self.spec))
            tty.return_value = False
            self.assertEqual(dev.status_text(active, self.spec), dev.describe(active))
            tty.return_value = True
            dev.os.environ["NO_COLOR"] = "1"
            self.assertEqual(dev.status_text(active, self.spec), dev.describe(active))
            self.assertFalse(any(dev.palette().values()))
