"""Exercise dev-commands in an isolated checkout without launching services."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

from scripts import dev_services


class DevCommandsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for file in ("workspace.py", "dev_tui.py", "dev_services.py"):
            target = self.root / "scripts" / file
            target.parent.mkdir(exist_ok=True)
            shutil.copy(Path(__file__).with_name(file), target)
        self.config = self.root / "dev.local.yaml"
        self.spec = dict(cwd=".", port=8080, watch="app", command=["app", "two words"])

    def query(self):
        return subprocess.run([sys.executable, "scripts/workspace.py", "dev-commands"],
                              cwd=self.root, capture_output=True, text=True, timeout=10)

    def test_public_defaults_and_local_commands(self):
        result = self.query()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("npm run dev -- --mode community", result.stdout)
        self.spec.update(setup=["app", "--password", "DEMO_VALUE"],
                         auth_setup=["app", "--api-key=DEMO_VALUE"])
        self.config.write_text(yaml.safe_dump({"services": {"app": self.spec}}))
        result = self.query()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("app 'two words'", result.stdout)
        self.assertEqual(result.stdout.count("[REDACTED]"), 2)
        self.assertNotIn("DEMO_VALUE", result.stdout + result.stderr)
        self.assertFalse((self.root / ".dev-tui").exists())

    def test_display_only(self):
        for args in (["--password", "DEMO_VALUE"], ["--access-token=DEMO_VALUE"],
                     ["--client_secret", "DEMO_VALUE"], ["--private-key", "DEMO_VALUE"],
                     ["PASSWORD=DEMO_VALUE"], ["postgres://u:DEMO_VALUE@db"],
                     ["-H", "Authorization: Bearer DEMO_VALUE"], ["-pDEMO_VALUE"],
                     ["-c", "echo DEMO_VALUE"], ["--apiKey", "DEMO_VALUE"]):
            argv = ["app", *args]
            with self.subTest(args=args):
                self.assertNotIn("DEMO_VALUE", dev_services.display_command(argv))
                self.assertEqual(argv, ["app", *args])
        command = "docker compose -p slime -f compose.yaml start db"
        self.assertEqual(dev_services.display_command(command.split()), command)

    def test_invalid_config_no_raw_values(self):
        for key, value in (("cwd", 123), ("profile", []), ("watch", 123),
                           ("setup", []), ("command", ["app", None]),
                           ("port", True), ("requires", ["DEMO_VALUE"])):
            with self.subTest(key=key):
                spec = dict(self.spec, **{key: value})
                self.config.write_text(yaml.safe_dump({"services": {"app": spec}}))
                result = self.query()
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("DEMO_VALUE", result.stderr)
                self.assertFalse(result.stdout)
                if key == "cwd":
                    self.assertIn("app.cwd", result.stderr)
        self.config.write_text("services: [DEMO_VALUE }")
        result = self.query()
        self.assertEqual(result.returncode, 2)
        self.assertIn("1행", result.stderr)
        self.assertNotIn("DEMO_VALUE", result.stderr)

    def test_stages_and_dependency_kinds(self):
        services = {
            "api": dict(self.spec, requires=["db"], after=["worker"]),
            "worker": dict(self.spec, port=8081, requires=["db"]),
            "db": dict(self.spec, port=8082),
        }
        self.config.write_text(yaml.safe_dump({"services": services}))
        result = self.query()
        self.assertEqual(result.returncode, 0, result.stderr)
        headings = [line for line in result.stdout.splitlines() if line.startswith(("전체 시작", "["))]
        self.assertEqual(headings, ["전체 시작 1단계", "[db] .", "전체 시작 2단계",
                                    "[worker] .", "전체 시작 3단계", "[api] ."])
        api = result.stdout.split("[api] .")[1]
        self.assertIn("필수 의존성  db", api)
        self.assertIn("함께 선택 시 시작 순서  worker 이후", api)
        self.assertIn("필수 의존성  없음", result.stdout)
        self.assertFalse((self.root / ".dev-tui").exists())

    def test_public_readme_and_manifest(self):
        import re
        workspace = Path(__file__).resolve().parents[1]
        readme = (workspace / "README.md").read_text()
        manifest = yaml.safe_load((workspace / "workspace.yaml").read_text())
        repos = manifest["repositories"]
        self.assertEqual(manifest["branch"], "main")
        self.assertEqual(set(repos), {"slime-engine", "slime-server", "slime-frontend", "slime-assets", "slime-workflow"})
        for name, repo in repos.items():
            self.assertEqual(repo, f"devchan64/{name}")
            self.assertIn(f"[{name}](https://github.com/{repo})", readme)
        # Use the documented configuration as-is, without local checkout overrides.
        section = readme.split("### PostgreSQL 자체 계정용 최소 설정", 1)[1]
        example = re.search(r"```yaml\n(.*?)\n```", section, re.S).group(1)
        self.config.write_text(example)
        result = self.query()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(re.findall(r"^\[([\w-]+)\]", result.stdout, re.M),
                         ["game-db", "worker", "api", "frontend"])
        self.assertIn("npm run dev -- --mode game-dev", result.stdout)
        self.assertIn("npm run dev -- --mode community", readme)

    def test_workflow_without_game_or_asset_services(self):
        from scripts.dev_tui import load
        script = self.root / "slime-workflow/scripts/workflow.sh"
        script.parent.mkdir(parents=True)
        script.touch()
        services = load(self.root)
        self.assertEqual(dev_services.batch_steps(services, "gui"), (("gateway",), ("gui",)))
        self.assertEqual(dev_services.batch_steps(services, ["gateway", "gui"], stop=True),
                         (("gui",), ("gateway",)))
        result = self.query()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, health in (("gateway", "/management/health"), ("gui", "/management/gui-health")):
            if name == "gui":
                self.assertEqual(services[name]["timeout"], 600)
            self.assertEqual(services[name]["healthcheck"], health)
            self.assertIn(f"[{name}] slime-workflow", result.stdout)
            self.assertIn(f"./scripts/workflow.sh {name} --watch", result.stdout)

    def test_local_gui_requires_healthy_gateway(self):
        from unittest.mock import patch
        from scripts import dev_tui
        services = {
            "gateway": dict(self.spec, port=8771, healthcheck="/management/health"),
            "gui": dict(self.spec, port=8770, requires=["gateway"], after=["api"],
                        healthcheck="/management/gui-health", timeout=600),
            "api": self.spec,
        }
        self.config.write_text(yaml.safe_dump({"services": services}))
        specs = dev_tui.load(self.root)
        self.assertEqual(dev_services.batch_steps(specs, "gui"), (("gateway",), ("gui",)))
        self.assertEqual(dev_services.batch_steps(specs, stop=True)[0], ("gui",))
        states = dict.fromkeys(specs, ({1}, {1}, True))
        with patch.object(dev_services, "readiness", return_value="HTTP 503") as check:
            reason, _ = dev_services.dependency_notice("gui", "s", specs, states)
            self.assertIn("gateway", reason)
            self.assertIn("503", reason)
            check.assert_called_once_with(8771, "/management/health", timeout=.35)
            self.assertFalse(dev_services.probe(specs["gui"], states["gui"]).ready)
            check.assert_called_with(8770, "/management/gui-health", timeout=.35)
            check.return_value = "READY"
            self.assertTrue(dev_services.probe(specs["gui"], states["gui"]).ready)
        with self.assertRaisesRegex(ValueError, "gateway 보호"):
            dev_tui.batch_plan(specs, states, ["gateway"], stop=True)

    def test_onboarding_examples(self):
        import re
        workspace = Path(__file__).resolve().parents[1]
        blocks = re.findall(r"```yaml\n(.*?)\n```", (workspace / "README.md").read_text(), re.S)
        self.assertIn((workspace / "examples/dev.game.yaml").read_text().strip(), blocks)
        self.assertEqual({p.name for p in (workspace / "examples").glob("*.yaml")}, {"dev.game.yaml"})

        # 서비스 추가와 기본 포트 변경이 README에서 빠지지 않도록 대조한다.
        from scripts.dev_tui import load
        readme = (workspace / "README.md").read_text()
        section = readme.split("### 게임 서버와 인프라", 1)[1].split("#### 첫 실행", 1)[0]
        rows = re.findall(r"^\| ([a-z-]+) \| (없음|[0-9]+) \|", section, re.M)
        for file in ("slime-server/compose.dev-db.yaml", "slime-assets/scripts/asset.sh",
                     "slime-workflow/scripts/workflow.sh"):
            path = self.root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        services = load(self.root)
        self.assertEqual(len(rows), len(services))
        self.assertEqual(dict(rows), {name: str(spec["port"] or "없음")
                                      for name, spec in services.items()})

    def test_doctor_separates_modes_and_preserves_config(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from scripts import doctor

        shutil.copytree(doctor.ROOT / "examples", self.root / "examples")
        for name in ("slime-frontend/package-lock.json", "slime-assets/ledger/manifest.yaml",
                     "slime-server/compose.yaml", "slime-server/scripts/dev_game.sh",
                     "slime-server/compose.dev-db.yaml"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
        output = StringIO()
        with (redirect_stdout(output), patch.object(doctor, "probe", return_value="v22.0.0"),
              patch.object(shutil, "which", return_value="/bin/tool")):
            self.config.write_text("services: [DEMO_SECRET")
            self.assertEqual(doctor.check(self.root, "sample"), [])
            self.assertIn("서비스 설정", doctor.check(self.root, "game"))
            self.assertNotIn("DEMO_SECRET", output.getvalue())
            config = (self.root / "examples/dev.game.yaml").read_text()
            for mode in ("game-dev", "community"):
                current = config.replace("game-dev", mode)
                self.config.write_text(current)
                self.assertEqual(bool(doctor.check(self.root, "game")), mode != "game-dev")
                self.assertEqual(self.config.read_text(), current)
            self.assertIn("로컬 점검 목록", doctor.check(self.root, "private"))
            self.assertFalse((self.root / ".dev-tui").exists())


class ShellCommandCaseTest(unittest.TestCase):
    def test_command_and_doctor_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(Path(__file__).resolve().parents[1] / "slime.sh", root)
            (root / "scripts").mkdir()
            for script in ("workspace.py", "doctor.py"):
                (root / "scripts" / script).write_text("import sys; print(*sys.argv)")

            def run(*args):
                return subprocess.check_output(["./slime.sh", *args], cwd=root, text=True).strip()

            self.assertEqual(run(), "scripts/workspace.py tui")
            self.assertEqual(run("--HELP"), run("HeLp"))
            self.assertEqual(run("DeV-CoMmAnDs"), "scripts/workspace.py dev-commands")
            self.assertEqual(run("DOCTOR", "GaMe"), "scripts/doctor.py game")
            self.assertEqual(run("DoCtOr"), "scripts/doctor.py")
