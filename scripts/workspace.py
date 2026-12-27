"""Inspect the workspace or clone missing members."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

try:
    import yaml
except ImportError:
    sys.exit("PyYAML을 불러올 수 없습니다. README.md의 시작하기에서 가상환경을 준비하고 "
             ".venv/bin/python -m pip install PyYAML==6.0.3 을 실행하세요.")

WORKSPACE_FILE = "workspace.yaml"
LOCAL_WORKSPACE_FILE = "workspace.local.yaml"
LOCK_FILE = "workspace.lock.yaml"
VERIFIED = "verified"
COMMIT_ID = re.compile("[0-9a-f]{40}")
SETUP = "setup"
DEV_COMMANDS = "dev-commands"
DEV_STATUS = "dev-status"
TUI_ACTION = "tui"
STATUS = "status"
BRANCH = "branch"
REPOSITORY_NAME = re.compile(r"slime-[a-z0-9-]+")
REPOSITORY_OWNER = "devchan64"
GIT_METADATA = ".git"
REMOTE_SUFFIX = ".git"
GIT_REMOTE = "origin"
GIT_HEAD = "HEAD"
HTTPS_PREFIX = "https://github.com/"
REMOTE_PREFIXES = (HTTPS_PREFIX, "git@github.com:", "ssh://git@github.com/")
REPOSITORIES = "repositories"
LOCK_STATUS = "status"
LOCK_COMMITS = "commits"


def read_workspace_config(path: Path) -> dict:
    """복제 전에 저장소 목록의 형식을 확인하고 오류 메시지에는 로컬 설정 원문을 남기지 않는다."""
    try:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        config = yaml.load(path.read_text(), Loader=loader)
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError(f"{path.name} 파일과 YAML 형식을 확인하세요.") from None
    repositories = config.get(REPOSITORIES) if isinstance(config, dict) else None
    if not isinstance(repositories, dict) or not all(
        isinstance(name, str) and isinstance(repo, str) for name, repo in repositories.items()
    ):
        raise ValueError(f"{path.name} 저장소 이름과 경로 목록을 확인하세요.")
    return config


def load_workspace(root: Path, *, locked: bool) -> dict:
    """잠금 설치는 로컬 설정이 손상된 경우에도 공개 목록만 사용한다."""
    config = read_workspace_config(root / WORKSPACE_FILE)
    local = root / LOCAL_WORKSPACE_FILE
    if not locked and local.is_file():
        config[REPOSITORIES].update(read_workspace_config(local)[REPOSITORIES])
    return config


def read_locked_commits(path, repositories):
    """잘못된 잠금 파일은 첫 복제 전에 거절한다."""
    try:
        payload = yaml.safe_load(path.read_text())
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError("파일 접근 권한과 YAML 형식을 확인하세요.") from None
    if not isinstance(payload, dict) or payload.get(LOCK_STATUS) != VERIFIED:
        raise ValueError("통합 검증 상태를 확인하세요.")
    commits = payload.get(LOCK_COMMITS)
    if not isinstance(commits, dict) or commits.keys() != repositories.keys():
        raise ValueError("공개 저장소 목록이 일치하지 않습니다.")
    for name, commit in commits.items():
        if not isinstance(commit, str) or not COMMIT_ID.fullmatch(commit):
            raise ValueError(f"{name} 커밋 ID를 확인하세요.")
    return commits


root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("action", choices=[STATUS, SETUP, TUI_ACTION, DEV_STATUS, DEV_COMMANDS])
parser.add_argument("--locked", action="store_true")
REVIEW_API_OPTION = "--review-api"
parser.add_argument(REVIEW_API_OPTION, action="store_true")
args = parser.parse_args()
if args.review_api and args.action != TUI_ACTION:
    parser.error(f"{REVIEW_API_OPTION}는 tui에서만 사용할 수 있습니다.")
if args.locked and args.action != SETUP:
    parser.error("--locked는 setup에서만 사용할 수 있습니다.")
if args.action == DEV_COMMANDS:
    from dev_tui import ServiceConfigError, load
    from dev_services import ASSET_PROFILE, batch_steps, dependency_labels, display_command

    try:
        services = load(root)
    except ServiceConfigError as error:
        parser.error(str(error))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        location = f" {mark.line + 1}행 {mark.column + 1}열" if mark else ""
        parser.error(f"dev.local.yaml{location} YAML 형식을 확인하세요.")
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, OverflowError):
        parser.error("개발 서비스 설정을 확인하세요. services, cwd, 명령 배열, 포트와 의존성을 검사하세요.")
    print("설정", "dev.local.yaml" if (root / "dev.local.yaml").exists() else "공개 기본값")
    print("각 저장소 루트에서 실행합니다. 서비스별로 필요한 준비 단계만 선택하세요.")
    print("필수 의존성은 일괄 시작에 자동 포함됩니다. after는 함께 선택한 서비스의 순서만 정합니다.")
    for stage, step in enumerate(batch_steps(services), 1):
        print(f"\n전체 시작 {stage}단계")
        for name in step:
            spec = services[name]
            print(f"\n[{name}] {spec['cwd'].relative_to(root)}")
            if spec.get("container") and not spec.get("create"):
                print("  기존 컨테이너용입니다. 최초 생성은 해당 저장소의 DB 준비 절차를 따르세요.")
            if spec.get("profile") == ASSET_PROFILE:
                print("  최초 설치  ./scripts/asset.sh dev install")
            for label in dependency_labels(spec):
                print(" ", label)
            for key, label in (("setup", "준비"), ("auth_setup", "인증 준비"), ("command", "시작")):
                if key in spec:
                    print(f"  {label}  {display_command(spec[key])}")
    sys.exit(0)

try:
    config = load_workspace(root, locked=args.locked)
except ValueError as error:
    parser.error(str(error))

locked_commits = {}
if args.locked:
    try:
        locked_commits = read_locked_commits(root / LOCK_FILE, config[REPOSITORIES])
    except ValueError as error:
        parser.error(f"{LOCK_FILE} 오류 — {error}")

if args.action in (TUI_ACTION, DEV_STATUS):
    from dev_tui import main
    sys.exit(main(root, args.action == DEV_STATUS, config[REPOSITORIES], review_api_option=REVIEW_API_OPTION if args.review_api else None))


def git(path, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", path, *args], text=True
    ).strip()


def clone_locked(path, url, commit):
    """지정한 커밋을 받을 수 없으면 설치 경로를 남기지 않는다."""
    with TemporaryDirectory(dir=root) as temporary:
        checkout = Path(temporary) / path.name
        git(root, "clone", "--no-checkout", url, checkout)
        git(checkout, "checkout", "--detach", commit)
        if path.exists() or path.is_symlink():
            raise ValueError("복제 중 대상 폴더가 생성되었습니다.")
        checkout.rename(path)


def ensure_repository_checkout(name: str, repo: str, expected: str | None) -> Path:
    """상태 조회는 미설치를 보고한다. 설치도 기존 경로를 덮어쓰지 않는다."""
    if not REPOSITORY_NAME.fullmatch(name) or repo != f"{REPOSITORY_OWNER}/{name}":
        raise ValueError("저장소 설정 확인 필요")
    path = root / name
    if path.is_symlink():
        raise ValueError("심볼릭 링크 확인 필요")
    if path.exists():
        return path
    if args.action == STATUS:
        raise ValueError("미설치")
    url = f"{HTTPS_PREFIX}{repo}{REMOTE_SUFFIX}"
    if expected:
        clone_locked(path, url, expected)
    else:
        branch = config.get(BRANCH)
        if not isinstance(branch, str) or not branch.strip():
            parser.error(f"{WORKSPACE_FILE}의 {BRANCH} 값을 확인하세요.")
        git(root, "clone", "--branch", branch, url, name)
    return path


def verify_checkout_origin(path: Path, repo: str) -> None:
    if not (path / GIT_METADATA).exists() or Path(git(path, "rev-parse", "--show-toplevel")) != path:
        raise ValueError("독립 저장소 확인 필요")
    origin = git(path, "remote", "get-url", GIT_REMOTE).removesuffix(REMOTE_SUFFIX)
    if origin not in {prefix + repo for prefix in REMOTE_PREFIXES}:
        raise ValueError("origin 확인 필요")


def inspect_workspace_repository(name: str, repo: str) -> None:
    """잠금 불일치도 현재 상태를 출력한 뒤 보고하며 기존 작업은 유지한다."""
    expected = locked_commits.get(name)
    path = ensure_repository_checkout(name, repo, expected)
    verify_checkout_origin(path, repo)
    branch = git(path, "rev-parse", "--abbrev-ref", GIT_HEAD)
    head = git(path, "rev-parse", "--short", GIT_HEAD)
    dirty = git(path, "status", "--porcelain")
    print(name, branch, head, "변경 있음" if dirty else "깨끗함")
    if expected and (git(path, "rev-parse", GIT_HEAD) != expected or dirty):
        raise ValueError(f"잠금 기준 {expected}과 다릅니다. 기존 작업은 유지했습니다.")


failed = False
for name, repo in config[REPOSITORIES].items():
    try:
        inspect_workspace_repository(name, repo)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(name, error, file=sys.stderr)
        failed = True
sys.exit(int(failed))
