"""게임 Setup 기록을 실제 dev_game.sh와 같은 sha256sum 형식으로 검사한다."""
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.dev_services import needs_setup


class GameSetupTests(TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.folder = self.root / ".local/dev-game"
        self.inputs = ["requirements.txt", "requirements-postgres.txt", "vendor/SHA256SUMS",
                       "vendor/slime_engine-1.9.0-py3-none-any.whl"]
        for name in self.inputs + [".venv/bin/python", ".local/dev-game/api", ".local/dev-game/worker"]:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        self.record = check_output(["sha256sum", *self.inputs], cwd=self.root)
        (self.folder / "ready").write_bytes(self.record)
        self.worker = dict(cwd=self.root, profile="game-worker")

    def test_complete_setup_and_auth_copy(self):
        api = dict(cwd=self.root, profile="game-api", auth_record="cognito-ready")
        self.assertFalse(needs_setup(self.worker))
        self.assertTrue(needs_setup(api))
        self.assertFalse(needs_setup(api, game_only=True))
        (self.folder / "cognito-ready").write_bytes(self.record)
        self.assertFalse(needs_setup(api))

    def test_engine_change_or_missing_wheel_requires_setup(self):
        wheel = self.root / self.inputs[-1]
        wheel.write_bytes(b"changed")
        self.assertTrue(needs_setup(self.worker))
        wheel.unlink()
        self.assertTrue(needs_setup(self.worker))

    def test_old_record_or_different_filename_requires_setup(self):
        ready = self.folder / "ready"
        ready.write_bytes(check_output(["sha256sum", *self.inputs[:2]], cwd=self.root))
        self.assertTrue(needs_setup(self.worker))
        ready.write_bytes(self.record.replace(b"1.9.0", b"1.8.0"))
        self.assertTrue(needs_setup(self.worker))
