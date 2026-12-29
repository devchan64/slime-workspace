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

    def test_workflow_gateway_port_tracks_launcher_watcher_and_probe(self):
        from unittest.mock import patch
        from scripts import dev_tui as tui
        script = self.root / "slime-workflow/scripts/workflow.sh"
        script.parent.mkdir(parents=True)
        script.touch()
        with patch.dict("os.environ", {}, clear=True):
            default = tui.load(self.root)["gateway"]
            with patch.dict("os.environ", MANAGEMENT_GATEWAY_PORT="18871"):
                services = tui.load(self.root)
                result = self.query()
        gateway = services["gateway"]
        self.assertEqual(gateway["port"], 18871)
        self.assertNotEqual(default["tag"], gateway["tag"])
        self.assertEqual(gateway["command"][-2:], ["--port", "18871"])
        self.assertEqual(services["gui"]["port"], 8770)
        self.assertIn("--gateway-url http://127.0.0.1:18871", result.stdout, result.stderr)
        argv = ["python", "gateway/server.py", "--watch"]
        self.assertTrue(tui.matches(default, argv))
        self.assertFalse(tui.matches(gateway, argv))
        self.assertTrue(tui.matches(gateway, argv + ["--port", "18871", "--port=18871"]))
        self.assertFalse(tui.matches(default, argv + ["--port=18871"]))
        with patch.object(dev_services, "readiness", return_value="READY") as check:
            dev_services.probe(gateway, ({1}, {1}, True))
            check.assert_called_once_with(18871, "/management/health", timeout=.35)

    def test_local_workflow_port_validation(self):
        from unittest.mock import patch
        from scripts import dev_tui as tui
        services = {name: dict(self.spec, port=port, command=["./scripts/workflow.sh", name, "--watch"])
                    for name, port in (("gateway", 18871), ("gui", 8770))}
        self.config.write_text(yaml.safe_dump({"services": services}))
        with patch.dict("os.environ", {}, clear=True):
            local = tui.load(self.root)
            self.assertEqual(local["gateway"]["command"][-2:], ["--port", "18871"])
            self.assertEqual(local["gui"]["command"][-1], "http://127.0.0.1:18871")
            for key, value in (("MANAGEMENT_GATEWAY_PORT", "8770"), ("MANAGEMENT_GATEWAY_PORT", "8772"),
                               ("MANAGEMENT_GATEWAY_PORT", "65536"), ("REVIEW_SERVER_PORT", "8888"),
                               ("SLIME_MANAGEMENT_GATEWAY_URL", "http://localhost:8771"),
                               ("SLIME_MANAGEMENT_GATEWAY_URL", "http://localhost:18871/"),
                               ("SLIME_MANAGEMENT_GATEWAY_URL", "http://DEMO_VALUE@localhost:18871")):
                with self.subTest(key=key, value=value), patch.dict("os.environ", {key: value}):
                    with self.assertRaises(tui.ServiceConfigError) as error:
                        tui.load(self.root)
                    self.assertNotIn("DEMO_VALUE", str(error.exception))
            services["gateway"]["command"].append("--port=8771")
            self.config.write_text(yaml.safe_dump({"services": services}))
            with self.assertRaisesRegex(tui.ServiceConfigError, "--port"):
                tui.load(self.root)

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

    def test_workflow_setup_gates_and_running_services(self):
        from unittest.mock import patch
        from scripts import dev_tui as tui

        workflow = self.root / "slime-workflow"
        def install(path):
            file = workflow / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch(mode=0o755)
            return file

        install("scripts/workflow.sh")
        specs = tui.load(self.root)
        off = (set(), set(), False)
        states = dict.fromkeys(specs, off)
        with patch.dict("os.environ", {}, clear=True), patch.object(shutil, "which", return_value="/bin/tool"):
            with (
                patch.object(tui, "processes", return_value=dict.fromkeys(specs, off[:2])),
                patch.object(tui, "listening", return_value=False),
                patch.object(tui, "listeners", return_value={}),
                patch.object(dev_services, "docker_rows", return_value=[]),
            ):
                health = tui.inspect_services(specs)[2]
                self.assertEqual([health[key] for key in ("gateway", "gui")], ["SETUP", "SETUP"])
            install(".venv/bin/python")
            self.assertIn("hermes-mcp", dev_services.dependency_notice("gui", "s", specs, states)[0])
            with self.assertRaisesRegex(ValueError, "hermes-mcp"):
                tui.batch_plan(specs, states, "gui")
            mcp = install(".local/hermes-mcp/bin/python")
            self.assertFalse(dev_services.needs_setup(specs["gateway"]))
            with self.assertRaisesRegex(ValueError, "필드 렌더러"):
                tui.batch_plan(specs, states, "gui")
            for file in ("field-renderer.mjs", "town-renderer.mjs", "phaser.mjs",
                         "game-render-profile.mjs", "manifest.yaml"):
                install("gui/ui/map/vendor/field-renderer/" + file)
            with self.assertRaisesRegex(ValueError, "전투 렌더러"):
                tui.batch_plan(specs, states, "gui")
            for file in ("battle-renderer.mjs", "manifest.yaml"):
                install("gui/ui/battle/vendor/battle-renderer/" + file)
            self.assertFalse(dev_services.needs_setup(specs["gui"]))
            self.assertEqual(dev_services.batch_steps(specs, "review"), (("review",),))
            self.assertEqual(specs["review"]["healthcheck"], "/management/review-health")
            install("../slime-frontend/package.json")
            with self.assertRaisesRegex(ValueError, "npm ci"):
                tui.batch_plan(specs, states, "review")
            install("../slime-frontend/node_modules/vite/package.json")
            details = list(tui.setup_lines(self.root, [], "gui", specs["gui"]))
            self.assertIn("자동 실행", " ".join(details))
            self.assertEqual(len(tui.batch_plan(specs, states, "gui")), 2)
            for args in (["--frontend-repo", "../custom"], ["--frontend-repo=../custom"]):
                gui = dict(specs["gui"], command=[arg for arg in specs["gui"]["command"] if arg != "--external-review"] + args)
                self.assertIn("프론트엔드 원본", dev_services.setup_hint("gui", gui))
            install("../custom/package.json")
            self.assertIn("Vite", dev_services.setup_hint("gui", gui))
            gui["command"].extend(["--ui-bundle", "bundle"])
            self.assertFalse(dev_services.needs_setup(gui))
            with patch.dict("os.environ", FRONTEND_REPOSITORY_PATH="../missing"):
                self.assertTrue(dev_services.needs_setup(specs["review"]))
                self.assertFalse(dev_services.needs_setup(gui))
            with patch.object(shutil, "which", side_effect=lambda tool: None if tool == "flock" else "/bin/tool"):
                with self.assertRaisesRegex(ValueError, "flock"):
                    tui.batch_plan(specs, states, "review")
                install(".tmp/ui-review/latest.json")
                self.assertFalse(dev_services.needs_setup(specs["gui"]))
            mcp.chmod(0o644)
            states["gateway"] = ({1}, {1}, True)
            self.assertFalse(tui.batch_plan(specs, states, "gui")[0].change)
            self.assertIn("hermes-mcp", dev_services.dependency_notice("gateway", "r", specs, states)[0])
            self.assertFalse(dev_services.dependency_notice("gateway", "x", specs, states)[0])

    def test_management_setup_local_path_override(self):
        from unittest.mock import patch
        from scripts import dev_tui as tui
        runtime = self.root / "custom/bin/python"
        mcp = self.root / ".local/hermes-mcp/bin/python"
        for path in (runtime, mcp, self.root / "scripts/workflow.sh"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o755)
        spec = dict(self.spec, command=["./scripts/workflow.sh", "gateway", "--watch"])
        self.config.write_text(yaml.safe_dump({"services": {"gateway": spec}}))
        service = tui.load(self.root)["gateway"]
        with patch.dict("os.environ", VIRTUAL_ENVIRONMENT_PATH="custom"):
            self.assertFalse(dev_services.needs_setup(service))
            service["setup_files"] = ["extra"]
            self.assertTrue(dev_services.needs_setup(service))

    def test_workflow_readme_registration_matches_defaults(self):
        import re
        from unittest.mock import patch
        from scripts.dev_tui import load

        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
        blocks = [block for block in re.findall(r"```yaml\n(.*?)\n```", readme, re.S)
                  if "  gateway:" in block and "  gui:" in block]
        self.assertEqual(len(blocks), 1)
        script = self.root / "slime-workflow/scripts/workflow.sh"
        script.parent.mkdir(parents=True)
        script.touch()
        with patch.dict("os.environ", {}, clear=True):
            defaults = load(self.root)
            self.config.write_text(blocks[0])
            local = load(self.root)
        self.assertEqual(local, {name: defaults[name] for name in ("gateway", "gui", "review")})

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
            # 형식이 잘못된 템플릿은 진단 결과에만 남기고 설정 내용은 노출하지 않는다.
            self.config.write_text(config)
            template = self.root / "examples/dev.game.yaml"
            malformed = yaml.safe_load(config)
            malformed["services"]["api"] = ["DEMO_SECRET"]
            template.write_text(yaml.safe_dump(malformed))
            self.assertIn("서비스 설정", doctor.check(self.root, "game"))
            self.assertNotIn("DEMO_SECRET", output.getvalue())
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


class LockedSetupTest(unittest.TestCase):
    """실제 Git 복제만 임시 로컬 원본으로 연결한다."""

    def setUp(self):
        import os
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.checkout = self.root / "slime-server"
        self.lock = self.root / "workspace.lock.yaml"
        self.source = self.root / "source"
        self.source.mkdir()
        shutil.copy(Path(__file__).with_name("workspace.py"), self.source)
        (self.root / "workspace.yaml").write_text(
            "branch: main\nrepositories:\n  slime-server: devchan64/slime-server\n")
        (self.root / "workspace.local.yaml").write_text("invalid: true\n")
        self.git("init", "-q")
        self.git("add", "workspace.py")
        self.commit("first")
        self.pinned = self.git("rev-parse", "HEAD")
        self.commit("second")
        self.write_lock(self.pinned)
        real_git = shutil.which("git")
        wrapper = self.root / "git"
        wrapper.write_text("""#!/bin/sh
if [ "$4" = clone ]; then
    exec "$REAL_GIT" -c "url.$SOURCE.insteadOf=https://github.com/devchan64/slime-server.git" "$@"
fi
exec "$REAL_GIT" "$@"
""")
        wrapper.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}",
                        SOURCE=str(self.source), REAL_GIT=real_git, GIT_ALLOW_PROTOCOL="file")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.source, text=True).strip()

    def commit(self, message):
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org",
                 "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", message)

    def write_lock(self, commit):
        self.lock.write_text(yaml.safe_dump(dict(status="verified", commits={"slime-server": commit})))

    def install(self):
        return subprocess.run([sys.executable, "source/workspace.py", "setup", "--locked"],
                              cwd=self.root, env=self.env, text=True, capture_output=True, timeout=15)

    def test_invalid_local_config_stops_before_clone_without_echoing_contents(self):
        for invalid in ("repositories: [PRIVATE_VALUE", "repositories: [PRIVATE_VALUE]", "repositories: {1: bad}"):
            (self.root / "workspace.local.yaml").write_text(invalid)
            result = subprocess.run(
                [sys.executable, "source/workspace.py", "setup"], cwd=self.root, env=self.env,
                text=True, capture_output=True, timeout=15,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("workspace.local.yaml", result.stderr)
            self.assertNotIn("PRIVATE_VALUE", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(self.checkout.exists())

    def test_missing_public_repository_mapping_is_a_configuration_error(self):
        (self.root / "workspace.yaml").write_text("branch: main")
        result = self.install()
        self.assertEqual(result.returncode, 2)
        self.assertIn("workspace.yaml", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.checkout.exists())

    def test_status_reports_missing_without_cloning(self):
        (self.root / "workspace.local.yaml").unlink()
        result = subprocess.run(
            [sys.executable, "source/workspace.py", "status"],
            cwd=self.root, env=self.env, text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("미설치", result.stderr)
        self.assertFalse(self.checkout.exists())

    def test_pin_and_preserve_existing_files(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("-C", self.checkout, "rev-parse", "HEAD"), self.pinned)
        self.assertEqual(self.install().returncode, 0)
        self.write_lock(self.git("rev-parse", "HEAD"))
        self.assertEqual(self.install().returncode, 1)
        self.assertEqual(self.git("-C", self.checkout, "rev-parse", "HEAD"), self.pinned)
        self.write_lock(self.pinned)
        work = self.checkout / "workspace.py"
        work.write_text("local edit")
        self.assertEqual(self.install().returncode, 1)
        self.assertEqual(work.read_text(), "local edit")

    def test_unlocked_install_requires_branch_before_clone(self):
        (self.root / "workspace.local.yaml").unlink()
        config = self.root / "workspace.yaml"
        config.write_text("repositories:\n  slime-server: devchan64/slime-server\n")
        result = subprocess.run(
            [sys.executable, "source/workspace.py", "setup"], cwd=self.root, env=self.env,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("branch", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.checkout.exists())
        self.assertEqual(self.install().returncode, 0)

    def test_lock_parse_error_does_not_echo_yaml(self):
        self.lock.write_text("commits: [PRIVATE_VALUE")
        result = self.install()
        self.assertEqual(result.returncode, 2)
        self.assertIn("workspace.lock.yaml", result.stderr)
        self.assertNotIn("PRIVATE_VALUE", result.stderr)
        self.assertFalse(self.checkout.exists())

    def test_reject_invalid_or_unavailable_pin(self):
        self.write_lock("main")
        self.assertEqual(self.install().returncode, 2)
        self.assertFalse(self.checkout.exists())
        self.write_lock("f" * 40)
        self.assertEqual(self.install().returncode, 1)
        self.assertFalse(self.checkout.exists())
