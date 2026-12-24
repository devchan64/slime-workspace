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
        self.assertEqual(set(repos), {"slime-engine", "slime-server", "slime-frontend", "slime-assets"})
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
