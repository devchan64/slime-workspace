"""Local development profiles and Compose service controls."""
from http.client import HTTPConnection, HTTPException
from hashlib import sha256
import json
import subprocess
import time
from typing import NamedTuple


GAME = ["bash", "scripts/dev_game.sh"]
PROFILES = {
    "game-db": dict(cwd="slime-server", port=15433, project="slime-game-dev", container="game-db",
                    compose="compose.dev-db.yaml", create=GAME + ["db"]),
    "postgres": dict(cwd="slime-server-private", port=15432, project="slime", container="db",
                     compose="docker-compose.infra.yml"),
    "redis": dict(cwd="slime-server-private", port=16379, project="slime", container="redis",
                  compose="docker-compose.infra.yml"),
    "asset-db": dict(cwd="slime-assets", port=25432, project="slime-assets-local", container="asset-db",
                     compose="docker-compose.database.yml"),
    "game-api": dict(cwd="slime-server", port=18080, command=GAME + ["api"], setup=GAME + ["setup"],
                     watch="app.postgres_game_api:create_game_api", flags=["-m","uvicorn"],
                     requires=["game-db"], group="SERVER"),
    "game-worker": dict(cwd="slime-server", port=None, command=GAME + ["worker"], setup=GAME + ["setup"],
                        watch="app.postgres_worker", flags=["-m"], requires=["game-db"], group="SERVER"),
}


def defaults(root):
    services = {}
    if (root / "slime-server/compose.dev-db.yaml").is_file():
        services.update({"game-db": {"profile":"game-db"}, "worker":{"profile":"game-worker"},
                         "api":{"profile":"game-api"}})
    if (root / "slime-assets/scripts/asset.sh").is_file():
        services.update({"asset-db":{"profile":"asset-db"}, "assets":{"profile":"assets", "requires":["asset-db"]}})
    services["frontend"] = dict(cwd="slime-frontend", command=["npm", "run", "dev", "--", "--mode", "community"],
                                setup=["npm", "ci"], watch="vite", port=8080)
    return services


def compose(spec, action):
    return ["docker", "compose", "-p", spec["project"], "-f", spec["compose"], action, spec["container"]]


class Container(NamedTuple):
    identity: str
    phase: str
    opened: bool
    health: str


def docker_rows():
    template = ('{{.ID}}|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}|'
                '{{.State}}|{{.HealthStatus}}|{{.Ports}}|{{.Label "com.docker.compose.project.config_files"}}')
    try:
        result = subprocess.run(["docker", "ps", "-a", "--no-trunc", "--filter",
                                 "label=com.docker.compose.project", "--format", template],
                                capture_output=True, text=True, timeout=2, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return [row.split("|", 6) for row in result.stdout.splitlines() if row.count("|") == 6]


def container_state(spec, rows, opened):
    if rows is None:
        return Container("", "ERROR", opened, "DOCKER?")
    matches = [r for r in rows if r[1:3] == [spec["project"],spec["container"]]]
    if not matches:
        return Container("", "BUSY" if opened else "ABSENT", opened, "-")
    if len(matches) != 1:
        return Container("", "MULTI", opened, "-")
    identity, _, _, phase, health, ports, files = matches[0]
    if (str(spec["cwd"] / spec["compose"]) not in files.split(",") or
            phase == "running" and f"127.0.0.1:{spec['port']}->" not in ports):
        return Container("", "OTHER", opened, "-")
    return Container(identity, phase.upper(), opened,
                     health.upper() if phase == "running" and health != "none" else "-")


def blocked(action, state, spec):
    if state.phase in ("ERROR","MULTI","OTHER","BUSY"):
        return f"{state.phase} · Compose 대상과 포트를 확인하세요."
    if action == "s":
        if state.opened or state.phase not in ("ABSENT","EXITED","CREATED"):
            return "이미 실행 중이거나 포트를 사용 중입니다."
        if state.phase == "ABSENT" and not spec.get("create"):
            return "컨테이너 없음 · 해당 서비스의 초기 Setup이 필요합니다."
    elif state.phase != "RUNNING":
        return "실행 중인 컨테이너가 없습니다."
    return ""


def log_identity(spec, setup=False):
    # Keep command arguments (which may contain credentials) out of metadata.
    keys = ["command", "compose", "project", "container", "restart"]
    if setup:
        keys.append("setup")
    source = [str(spec["cwd"])] + [spec.get(key) for key in keys]
    return sha256(json.dumps(source).encode()).hexdigest()


def matches_log(path, identity):
    try:
        return path.with_suffix(".log.source").read_text() == identity
    except FileNotFoundError:
        return False


def open_log(path, spec, setup=False):
    identity = log_identity(spec, setup)
    if not matches_log(path, identity):
        # Rename before opening so a still-running writer keeps its old inode.
        if path.exists():
            path.rename(path.with_name(f"{path.name}.previous-{time.time_ns()}"))
        path.with_suffix(".log.source").write_text(identity)
    return path.open("ab")


def operate(name, spec, action, expected, logs, current):
    state = current()
    if state != expected:
        raise ValueError("컨테이너 상태가 변경됐습니다. 다시 선택하세요.")
    reason = blocked(action, state, spec)
    if reason:
        raise ValueError(reason)
    verb = {"s":"start", "x":"stop", "r":"restart"}[action]
    command = spec["create"] if state.phase == "ABSENT" else compose(spec, verb)
    with open_log(logs / (name + ".log"), spec) as log:
        subprocess.run(command, cwd=spec["cwd"], stdout=log, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, timeout=120, check=True)
    after = current()
    if after.phase != ("EXITED" if action == "x" else "RUNNING"):
        raise ValueError(f"작업 후 {after.phase} · 로그를 확인하세요.")
    return f"{after.phase} · {after.health}"


def active(state):
    if isinstance(state, Container):
        return state.phase in ("RUNNING", "RESTARTING")
    return any(state)


def needs_setup(spec):
    root = spec["cwd"]
    if spec.get("profile") in ("game-api", "game-worker"):
        folder = root / ".local/dev-game"
        record = folder / "ready"
        inputs = ["requirements.txt", "requirements-postgres.txt"]
        if not all((folder / f).is_file() for f in ("api","worker")):
            return True
    elif spec["watch"] == "scripts/dev_server.py":
        record = root / ".local/dev-requirements.sha256"
        inputs = ["requirements.txt"]
    else:
        return False
    try:
        expected = [sha256((root / path).read_bytes()).hexdigest() for path in inputs]
        return not (root / ".venv/bin/python").is_file() or expected != [
            line.split()[0] for line in record.read_text().splitlines() if line.strip()]
    except (OSError, UnicodeError):
        return True


def ready(state):
    if isinstance(state, Container):
        return state.phase == "RUNNING" and state.opened and state.health == "HEALTHY"
    return active(state)


def dependents(name, services):
    return [k for k, spec in services.items() if name in spec.get("requires", [])]


def dependency_status(state):
    if not isinstance(state, Container):
        return "실행 중" if active(state) else "OFF"
    if state.phase == "ABSENT":
        return "NEW"
    if state.phase != "RUNNING":
        return state.phase
    return state.health if state.opened else f"{state.health} TCP 닫힘"


def next_step(name, services, states):
    state = states[name]
    spec = services[name]
    if isinstance(state, Container):
        if ready(state):
            return f"{name} HEALTHY"
        if state.phase == "ABSENT" and not spec.get("create"):
            owners = [k for k in dependents(name, services) if services[k].get("setup")]
            owner = owners[0] if owners else "연결 서비스"
            return f"{owner} Setup (u → d → y) · {name} 생성"
        if not blocked("s", state, spec):
            return f"{name} s → y → HEALTHY"
        return f"{name} {dependency_status(state)} · " + (
            "HEALTHY 대기" if state.health == "STARTING" else "상태 확인")
    return f"{name} 실행 중" if active(state) else f"{name} s → y"


def dependency_notice(name, action, services, states):
    if action in ("s", "r") or (action == "d" and services[name].get("profile") in ("game-api", "game-worker")):
        missing = [dep for dep in services[name].get("requires", []) if not ready(states[dep])]
        if missing:
            return "먼저 " + next_step(missing[0], services, states), ""
    if action in ("s", "r") and needs_setup(services[name]):
        return f"{name} Setup 필요 · u → d → y", ""
    if action == "d" and services[name].get("profile") in ("game-api","game-worker"):
        if any(active(states[k]) for k,s in services.items() if s.get("profile") in ("game-api","game-worker")):
            return "Setup 전에 api와 worker를 종료하세요.", ""
    if action in ("x", "r"):
        users = [key for key in dependents(name, services) if active(states[key])]
        if any(services[k].get("profile") == "assets" or services[k]["watch"] == "scripts/dev_server.py"
               for k in users):
            return "종료 발행을 먼저 완료하세요 · " + ", ".join(users), ""
        if users:
            return "", "사용 중 · " + ", ".join(users)
    return "", ""


def readiness(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=.35)
    try:
        conn.request("GET", "/readyz")
        return "READY" if conn.getresponse().status == 200 else "NOT READY"
    except (OSError, HTTPException):
        return "NO REPLY"
    finally:
        conn.close()
