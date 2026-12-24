"""Inspect the workspace or clone missing members."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

import yaml

root = Path(__file__).resolve().parents[1]
config = yaml.safe_load((root / "workspace.yaml").read_text())
local = root / "workspace.local.yaml"
if local.is_file():
    config["repositories"].update(yaml.safe_load(local.read_text())["repositories"])

parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["status", "setup", "tui", "dev-status"])
args = parser.parse_args()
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
