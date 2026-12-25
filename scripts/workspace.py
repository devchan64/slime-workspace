"""Inspect the workspace or clone missing members."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

try:
    import yaml
except ImportError:
    sys.exit("PyYAML을 불러올 수 없습니다. README.md의 시작하기에서 가상환경을 준비하고 "
             ".venv/bin/python -m pip install PyYAML==6.0.3 을 실행하세요.")

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["status", "setup", "tui", "dev-status", "dev-commands"])
args = parser.parse_args()
if args.action == "dev-commands":
    from dev_tui import ServiceConfigError, load
    from dev_services import batch_steps, dependency_labels, display_command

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
            if spec.get("profile") == "assets":
                print("  최초 설치  ./scripts/asset.sh dev install")
            for label in dependency_labels(spec):
                print(" ", label)
            for key, label in (("setup", "준비"), ("auth_setup", "인증 준비"), ("command", "시작")):
                if key in spec:
                    print(f"  {label}  {display_command(spec[key])}")
    sys.exit(0)

safe_loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
config = yaml.load((root / "workspace.yaml").read_text(), Loader=safe_loader)
local = root / "workspace.local.yaml"
if local.is_file():
    config["repositories"].update(yaml.load(local.read_text(), Loader=safe_loader)["repositories"])

if args.action in ("tui", "dev-status"):
    from dev_tui import main
    sys.exit(main(root, args.action == "dev-status", config["repositories"]))


def git(path, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", path, *args], text=True
    ).strip()


def inspect(name, repo):
    if not re.fullmatch(r"slime-[a-z0-9-]+", name) or repo != f"devchan64/{name}":
        raise ValueError("저장소 설정 확인 필요")
    path = root / name
    if path.is_symlink():
        raise ValueError("심볼릭 링크 확인 필요")
    if not path.exists():
        if args.action == "status":
            raise ValueError("미설치")
        git(root, "clone", "--branch", config["branch"], f"https://github.com/{repo}.git", name)
    if not (path / ".git").exists() or Path(git(path, "rev-parse", "--show-toplevel")) != path:
        raise ValueError("독립 저장소 확인 필요")
    origin = git(path, "remote", "get-url", "origin").removesuffix(".git")
    if origin not in (f"https://github.com/{repo}", f"git@github.com:{repo}", f"ssh://git@github.com/{repo}"):
        raise ValueError("origin 확인 필요")
    branch = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    head = git(path, "rev-parse", "--short", "HEAD")
    dirty = git(path, "status", "--porcelain")
    print(name, branch, head, "변경 있음" if dirty else "깨끗함")


failed = False
for name, repo in config["repositories"].items():
    try:
        inspect(name, repo)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(name, error, file=sys.stderr)
        failed = True
sys.exit(int(failed))
