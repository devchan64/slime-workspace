"""신규 개발자의 실행 경로별 준비 상태를 읽기 전용으로 확인한다."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def probe(*args):
    try:
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=8, check=True, text=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def check(root, mode):
    missing = []

    def report(ok, name, hint):
        print(f"[통과] {name}" if ok else f"[필요] {name} — {hint}")
        if not ok:
            missing.append(name)

    def files(folder, names, hint):
        for name in names:
            report((root / folder / name).is_file(), f"{folder}/{name}", hint)

    minimum = (3, 12) if mode == "private" else (3, 10)
    report(sys.version_info >= minimum, "Python", f"Python 3.{minimum[1]} 이상으로 가상환경을 준비하세요.")
    try:
        import yaml
    except ImportError:
        yaml = None
    report(hasattr(yaml, "CSafeLoader"), "PyYAML · LibYAML",
           "README 시작하기에서 venv를 만든 뒤 .venv/bin/python -m pip install PyYAML==6.0.3")
    tools = ["git", "npm"]
    if mode != "sample":
        tools += ["bash", "openssl", "sha256sum"]
    if mode == "private":
        tools += ["curl", "tar", "logrotate", "flock", "lsof"]
    absent = [tool for tool in tools if not shutil.which(tool)]
    report(not absent, "명령행 도구", "설치할 명령 " + ", ".join(absent))
    node = probe("node", "--version")
    report(node and node.startswith("v22."), "Node.js 22", "Node.js 22를 선택하세요.")
    report(probe("docker", "compose", "version") is not None, "Docker Compose", "Compose 플러그인을 설치하세요.")
    report(probe("docker", "info", "--format", "{{.ServerVersion}}"), "Docker 연결",
           "Docker 실행 상태와 현재 계정의 접근 권한을 확인하세요.")

    setup = "./slime.sh setup 후 저장소 경로와 브랜치를 확인하세요."
    files("slime-frontend", ["package-lock.json"], setup)
    files("slime-assets", ["ledger/manifest.yaml"], setup)
    if mode == "sample":
        # SQLite 체험은 로컬 TUI 설정이나 비공개 저장소를 사용하지 않는다.
        files("slime-server", ["compose.yaml"], setup)
        return missing

    files("slime-server", ["scripts/dev_game.sh", "compose.dev-db.yaml"], setup)
    if yaml is not None:
        if __package__:
            from .dev_tui import load
        else:
            from dev_tui import load
        try:
            services = load(root)
            example = yaml.safe_load((root / "examples" / f"dev.{mode}.yaml").read_text())
            required = set(example["services"])
            absent = sorted(required - services.keys())
            report(not absent, "서비스 목록", "dev.local.yaml에 추가할 서비스 " + ", ".join(absent))
            expected = "game-dev" if mode == "game" else "game-cognito"
            command = services.get("frontend", {}).get("command", [])
            report(any(pair == ("--mode", expected) for pair in zip(command, command[1:])),
                   "frontend " + expected, f"dev.local.yaml을 examples/dev.{mode}.yaml과 대조하세요.")
            api = services.get("api", {})
            report(api.get("watch") == ("local_cognito.bridge:create_api" if mode == "private"
                                        else "app.postgres_game_api:create_game_api"),
                   "API 인증 모드", f"examples/dev.{mode}.yaml의 api 설정을 확인하세요.")
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError, yaml.YAMLError):
            report(False, "서비스 설정", "./slime.sh dev-commands 로 설정 오류를 확인하세요.")

    if mode == "private":
        files("slime-security", ["local_cognito/run.sh"], setup)
        files("slime-security", [".local/cognito-libs/jwt/__init__.py"],
              "slime-security에서 bash local_cognito/run.sh setup")
        files("slime-frontend", ["node_modules/.bin/vite"], "slime-frontend에서 npm ci")
        files("slime-server-private", ["scripts/backend.sh"], setup)
        files("slime-server-private", [".local/dev-requirements.sha256", ".local/secrets/content_service_secret"],
              "slime-server-private에서 bash scripts/backend.sh dev setup")
        files("slime-assets", [".local/venvs/asset-service/bin/python", ".local/asset-service.env"],
              "slime-assets에서 ./scripts/asset.sh dev install 후 ./scripts/asset.sh dev setup")
        files("slime-workflow", [".venv/bin/python", ".local/hermes-mcp/bin/python",
                                 "gui/ui/map/vendor/field-renderer/town-renderer.mjs",
                                 "gui/ui/battle/vendor/battle-renderer/battle-renderer.mjs",
                                 "gui/dist/app.js", ".local/content/connection.yaml"],
              "slime-workflow README의 시작하기 1~3단계를 확인하세요.")
    return missing


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="./slime.sh doctor", description=__doc__)
    parser.add_argument("mode", choices=("sample", "game", "private"), nargs="?", default="sample")
    mode = parser.parse_args().mode
    section = {"sample": "공개 SQLite 샘플", "game": "PostgreSQL 자체 계정용 최소 설정",
               "private": "비공개 통합 환경 첫 설치"}[mode]
    print(section)
    missing = check(ROOT, mode)
    print(f"확인 필요 {len(missing)}건 · README.md → {section}")
    sys.exit(int(bool(missing)))
