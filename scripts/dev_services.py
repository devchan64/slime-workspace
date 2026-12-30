"""Local development profiles and Compose service controls."""
from pathlib import Path
from graphlib import CycleError, TopologicalSorter
from http.client import HTTPConnection, HTTPException
from hashlib import sha256
import json
import os
import shutil
import re
import shlex
import subprocess
import time
from typing import NamedTuple


ASSET_PROFILE = "assets"
GAME_API_PROFILE = "game-api"
GAME_WORKER_PROFILE = "game-worker"
LOGIN_API = "auth"
LOGIN_PROVIDER = "cognito"
LOGIN_PROFILE = "local-login"
AUTH_PROVIDER_PROFILE = "auth-provider"
COMMUNITY = "community"
COMMUNITY_ROOT = "slime-community"
COMMUNITY_LEGACY_ENTRY = "backend.app:create_app"
COMMUNITY_ENTRY = "operations.development:create_app"
COMMUNITY_PORT = 18082
WORKFLOW_GATEWAY = "gateway"
GATEWAY_HEALTH_PATH = "/management/health"
GATEWAY_HEALTH_LIMIT = 8192
WORKFLOW_GUI = "gui"
WORKFLOW_REVIEW = "review"
REVIEW_HEALTH_PATH = "/management/review-health"
REVIEW_WAITING = "waiting"
REVIEW_BUILDING = "building"
REVIEW_FAILED = "failed"
REVIEW_READY = "ready"
REVIEW_FAILURE = "FAILED"
REVIEW_LABELS = "LABELS "
REVIEW_INVALID = "BAD STATUS"
REVIEW_RUNNING = "BUILDING"
REVIEW_PENDING = "WAITING"
REVIEW_RESPONSE_LIMIT = 8192
NO_REPLY = "NO REPLY"
EXTERNAL_REVIEW = "--external-review"
VITE_WATCH = "vite"
PROCESS_PROBE = "process"
TCP_PROBE = "tcp"
ADAPTER_LOGIN_PROBE = "adapter-login"
GAME_LOGIN_PROBE = "game-login"
DOCKER_PROBE = "docker"
HEALTH_READY = "READY"
REVIEW_RESPONSES = (HEALTH_READY, REVIEW_FAILURE, REVIEW_PENDING, REVIEW_RUNNING, REVIEW_INVALID)
HEALTH_SETUP = "SETUP"

START_SERVICE = "s"
STOP_SERVICE = "x"
RESTART_SERVICE = "r"
SETUP_AUTH = "a"
SETUP_SERVICE = "d"
GAME_PROFILES = (GAME_API_PROFILE, GAME_WORKER_PROFILE)

GAME = ["bash", "scripts/dev_game.sh"]
PROFILES = {
    COMMUNITY: dict(cwd=COMMUNITY_ROOT, port=COMMUNITY_PORT, group="SOCIAL",
                    command=[".venv/bin/python", "-m", "uvicorn", COMMUNITY_ENTRY, "--factory",
                             "--host", "127.0.0.1", "--port", str(COMMUNITY_PORT), "--no-access-log"],
                    watch=COMMUNITY_ENTRY, flags=["-m", "uvicorn"], healthcheck="/v1/community/ready",
                    setup=["make", "setup"], setup_files=[".venv/bin/python", "dist/index.html"],
                    timeout=600),
    "game-db": dict(cwd="slime-server", port=15433, project="slime-game-dev", container="game-db",
                    compose="compose.dev-db.yaml", create=GAME + ["db"]),
    "asset-db": dict(cwd="slime-assets", port=25432, project="slime-assets-local", container="asset-db",
                     compose="docker-compose.database.yml"),
    GAME_API_PROFILE: dict(cwd="slime-server", port=18080, command=GAME + ["api"], setup=GAME + ["setup"],
                     watch="app.postgres_game_api:create_game_api", flags=["-m","uvicorn"],
                     requires=["game-db"], group="SERVER"),
    GAME_WORKER_PROFILE: dict(cwd="slime-server", port=None, command=GAME + ["worker"], setup=GAME + ["setup"],
                        watch="app.postgres_worker", flags=["-m"], requires=["game-db"], group="SERVER"),
}


def defaults(root):
    services = {}
    if (root / COMMUNITY_ROOT / "backend/app.py").is_file():
        services[COMMUNITY] = {"profile": COMMUNITY}
    if (root / "slime-server/compose.dev-db.yaml").is_file():
        services.update({"game-db": {"profile":"game-db"}, "worker":{"profile":GAME_WORKER_PROFILE},
                         "api":{"profile":GAME_API_PROFILE, "after":["worker"]}})
    if (root / "slime-assets/scripts/asset.sh").is_file():
        services.update({"asset-db":{"profile":"asset-db"}, "assets":{"profile":ASSET_PROFILE, "requires":["asset-db"]}})
    if (root / "slime-workflow/scripts/workflow.sh").is_file():
        for name, watch, port, health in (
            (WORKFLOW_GATEWAY, "gateway/server.py", 8771, GATEWAY_HEALTH_PATH),
            (WORKFLOW_REVIEW, "review/service.py", 8786, REVIEW_HEALTH_PATH),
            (WORKFLOW_GUI, "gui/serve.py", 8770, "/management/gui-health"),
        ):
            services[name] = dict(
                cwd="slime-workflow", port=port, watch=watch, flags=["--watch"],
                setup=["./scripts/workflow.sh", "setup", "--scope", "management"],
                command=["./scripts/workflow.sh", name, "--watch"], healthcheck=health,
            )
        services[WORKFLOW_GUI]["command"].append(EXTERNAL_REVIEW)
        services[WORKFLOW_GUI].update(requires=[WORKFLOW_GATEWAY], timeout=600)
    services["frontend"] = dict(cwd="slime-frontend", command=["npm", "run", "dev", "--", "--mode", "community"],
                                setup=["npm", "ci"], watch=VITE_WATCH, port=8080)
    if "api" in services:
        services["frontend"]["after"] = ["api"]
    return services


# Hide the remaining arguments as a unit: a credential may span multiple
# arguments (e.g. HTTP headers), and shell source is not an argv list.
_SENSITIVE = re.compile(
    r"password|passwd|passphrase|secret|token|credential|authorization|bearer|cookie|"
    r"privatekey|apikey|accesskey|signingkey|clientkey|databaseurl|connectionstring|"
    r"(?:pass|pwd|auth|key|dsn|header|pin)$|^user$|keyfile|authtype"
)


def display_command(argv):
    """Format a display copy only. Never use this string to launch a process."""
    compose = argv[:2] == ["docker", "compose"]
    python = Path(argv[0]).name.startswith("python") if argv else False
    for index, arg in enumerate(argv):
        if (index and argv[index - 1] == "--gateway-url"
                and re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]{4,5}", arg)):
            continue
        key = re.sub(r"[-_.]", "", arg.partition("=")[0]).lower()
        if (not arg.isprintable() or "://" in arg or "@" in arg
                or _SENSITIVE.search(key)
                or re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*=", arg)
                or arg.startswith(("-H", "-P", "-k", "-c", "-e"))
                or (arg.startswith("-u") and not (python and arg == "-u"))
                or (arg.startswith("-p") and not (compose and arg == "-p"))
                or arg in ("--eval", "--command", "-lc", "-xc")):
            return shlex.join(argv[:index] + ["[REDACTED]"])
    return shlex.join(argv)


def batch_steps(services, targets=None, *, stop=False):
    """Order a batch without inspecting or changing runtime state."""
    for name, spec in services.items():
        for key in ("requires", "after"):
            deps = spec.get(key, [])
            if not isinstance(deps, list) or not all(isinstance(k, str) for k in deps):
                raise ValueError(f"{name}.{key} 서비스 이름 목록이 필요합니다.")
            for dep in deps:
                if dep == name:
                    raise ValueError(f"{name}.{key} 자기 자신을 참조할 수 없습니다.")
                if dep not in services:
                    raise ValueError(f"{name}.{key} 미등록 서비스: {dep}")
            if len(set(deps)) != len(deps):
                raise ValueError(f"{name}.{key} 중복 의존성")

    if isinstance(targets, str):
        targets = [targets]
    selected = set(services if targets is None else targets)
    unknown = selected.difference(services)
    if unknown:
        raise ValueError("미등록 서비스: " + ", ".join(sorted(unknown)))
    # Only startup expands prerequisites. Never stop a shared DB implicitly.
    pending = list(selected) if not stop else []
    while pending:
        for dep in services[pending.pop()].get("requires", []):
            if dep not in selected:
                selected.add(dep)
                pending.append(dep)

    graph = TopologicalSorter()
    for name, spec in services.items():
        if name in selected:
            predecessors = dict.fromkeys(spec.get("requires", []) + spec.get("after", []))
            graph.add(name, *(dep for dep in predecessors if dep in selected))
    try:
        graph.prepare()
    except CycleError as error:
        cycle = " → ".join(error.args[1])
        raise ValueError(f"서비스 순환 의존성: {cycle}") from error

    order = {name: i for i, name in enumerate(services)}
    steps = []
    while graph.is_active():
        step = tuple(sorted(graph.get_ready(), key=order.__getitem__))
        steps.append(step)
        graph.done(*step)
    return tuple(reversed(steps)) if stop else tuple(steps)


def startup_stages(services):
    """Full startup order for display. Subset plans use their own step numbers."""
    return {name: index for index, step in enumerate(batch_steps(services), 1) for name in step}


def dependency_labels(spec, *, statuses=None, selected=None):
    required = spec.get("requires", [])
    ordered = [name for name in spec.get("after", [])
               if name not in required and (selected is None or name in selected)]
    labels = [f"{name} {statuses[name]}" if statuses is not None else name for name in required]
    yield "필수 의존성  " + (", ".join(labels) or "없음")
    if ordered:
        yield "함께 선택 시 시작 순서  " + ", ".join(ordered) + " 이후"


def compose(spec, action):
    return ["docker", "compose", "-p", spec["project"], "-f", spec["compose"], action, spec["container"]]


CONTAINER_ABSENT = "ABSENT"
CONTAINER_ERROR = "ERROR"
CONTAINER_MULTI = "MULTI"
CONTAINER_OTHER = "OTHER"
CONTAINER_BUSY = "BUSY"
CONTAINER_EXITED = "EXITED"
CONTAINER_CREATED = "CREATED"
CONTAINER_RUNNING = "RUNNING"
CONTAINER_RESTARTING = "RESTARTING"
CONTAINER_DEAD = "DEAD"
CONTAINER_HEALTHY = "HEALTHY"
CONTAINER_UNHEALTHY = "UNHEALTHY"
CONTAINER_STARTING = "STARTING"
DOCKER_RUNNING_STATE = "running"
DOCKER_HEALTH_DISABLED = "none"

# 포트 충돌이나 Compose 대상 불일치는 시작과 종료 모두 차단한다.
AMBIGUOUS_CONTAINER_PHASES = {CONTAINER_ERROR, CONTAINER_MULTI, CONTAINER_OTHER, CONTAINER_BUSY}
STOPPED_CONTAINER_PHASES = {CONTAINER_ABSENT, CONTAINER_EXITED, CONTAINER_CREATED}
BATCH_CONTAINER_PHASES = STOPPED_CONTAINER_PHASES | {CONTAINER_RUNNING}
FAILED_START_PHASES = AMBIGUOUS_CONTAINER_PHASES | {CONTAINER_EXITED, CONTAINER_DEAD}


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
        return Container("", CONTAINER_ERROR, opened, "DOCKER?")
    matches = [r for r in rows if r[1:3] == [spec["project"],spec["container"]]]
    if not matches:
        return Container("", CONTAINER_BUSY if opened else CONTAINER_ABSENT, opened, "-")
    if len(matches) != 1:
        return Container("", CONTAINER_MULTI, opened, "-")
    identity, _, _, phase, health, ports, files = matches[0]
    running = phase == DOCKER_RUNNING_STATE
    matches_compose_file = str(spec["cwd"] / spec["compose"]) in files.split(",")
    missing_running_port = running and f"127.0.0.1:{spec['port']}->" not in ports
    if not matches_compose_file or missing_running_port:
        return Container("", CONTAINER_OTHER, opened, "-")
    visible_health = health.upper() if running and health != DOCKER_HEALTH_DISABLED else "-"
    return Container(identity, phase.upper(), opened, visible_health)


def blocked(action, state, spec):
    if state.phase in AMBIGUOUS_CONTAINER_PHASES:
        return f"{state.phase} · Compose 대상과 포트를 확인하세요."
    if action == START_SERVICE:
        if state.opened or state.phase not in STOPPED_CONTAINER_PHASES:
            return "이미 실행 중이거나 포트를 사용 중입니다."
        if state.phase == CONTAINER_ABSENT and not spec.get("create"):
            return "컨테이너 없음 · 해당 서비스의 초기 Setup이 필요합니다."
    elif state.phase != CONTAINER_RUNNING:
        return "실행 중인 컨테이너가 없습니다."
    return ""


def log_identity(spec, setup=False):
    # Keep command arguments (which may contain credentials) out of metadata.
    keys = ["command", "compose", "project", "container", "restart"]
    if setup:
        keys.append("setup")
        if "auth_setup" in spec:
            keys.append("auth_setup")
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
    verb = {START_SERVICE:"start", STOP_SERVICE:"stop", RESTART_SERVICE:"restart"}[action]
    command = spec["create"] if state.phase == CONTAINER_ABSENT else compose(spec, verb)
    with open_log(logs / (name + ".log"), spec) as log:
        subprocess.run(command, cwd=spec["cwd"], stdout=log, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, timeout=120, check=True)
    after = current()
    if after.phase != (CONTAINER_EXITED if action == STOP_SERVICE else CONTAINER_RUNNING):
        raise ValueError(f"작업 후 {after.phase} · 로그를 확인하세요.")
    return f"{after.phase} · {after.health}"


def active(state):
    if isinstance(state, Container):
        return state.phase in (CONTAINER_RUNNING, CONTAINER_RESTARTING)
    return any(state)


class SetupIssue(NamedTuple):
    label: str
    remedy: str
    required: bool = True
    install: str = ""


def workflow_mode(spec):
    command = spec.get("command", [])
    if (len(command) >= 2 and command[0] in ("./scripts/workflow.sh", "scripts/workflow.sh")
            and command[1] in (WORKFLOW_GATEWAY, WORKFLOW_GUI, WORKFLOW_REVIEW)):
        return command[1]


def workflow_frontend(root, command):
    frontend_path = os.environ.get("FRONTEND_REPOSITORY_PATH") or "../slime-frontend"
    for index, arg in enumerate(command[2:], 2):
        if arg == "--frontend-repo":
            if index + 1 >= len(command):
                return None
            frontend_path = command[index + 1]
        elif arg.startswith("--frontend-repo="):
            frontend_path = arg.split("=", 1)[1]
    return (root / frontend_path).resolve()


def workflow_setup_issues(spec):
    """Read-only checks for the standard workflow launcher, including local overrides."""
    mode = workflow_mode(spec)
    if not mode:
        return
    command = spec["command"]
    root = spec["cwd"]
    launcher = root / "scripts/workflow.sh"
    if not launcher.is_file():
        yield SetupIssue("워크플로 실행기", "루트에서 ./slime.sh setup 및 저장소 확인")
        return

    if not os.access(launcher, os.X_OK):
        yield SetupIssue("실행 권한", "워크플로에서 chmod +x scripts/workflow.sh", install="chmod")
        return

    def configured(key, default):
        return root / Path(os.environ.get(key, default)).expanduser()

    runtime = configured("VIRTUAL_ENVIRONMENT_PATH", ".venv")
    management = "./scripts/workflow.sh setup --scope management"
    if not (runtime / "bin/python").is_file() or not os.access(runtime / "bin/python", os.X_OK):
        yield SetupIssue("관리 Python", management, install="management")
    if mode == WORKFLOW_GATEWAY:
        mcp = root / ".local/hermes-mcp/bin/python"
        if not mcp.is_file() or not os.access(mcp, os.X_OK):
            yield SetupIssue("Agent Hub MCP", "./scripts/workflow.sh setup --scope hermes-mcp", install="hermes-mcp")
        return

    ui = configured("MANAGEMENT_VIRTUAL_ENVIRONMENT_PATH", runtime)
    if ui != runtime and (not (ui / "bin/python").is_file() or not os.access(ui / "bin/python", os.X_OK)):
        yield SetupIssue("관리 UI Python", "MANAGEMENT_VIRTUAL_ENVIRONMENT_PATH 확인", install="management")
    if "--watch" in command:
        for tool in ("node", "npm"):
            if not shutil.which(tool):
                yield SetupIssue(tool, "Node.js 22와 npm 설치 및 PATH 확인")
    if mode == WORKFLOW_GUI and "--watch" in command:
        for label, folder, files in (
            ("필드", "map/vendor/field-renderer", ("field-renderer.mjs", "town-renderer.mjs",
                                                "phaser.mjs", "game-render-profile.mjs")),
            ("전투", "battle/vendor/battle-renderer", ("battle-renderer.mjs",)),
        ):
            if not all((root / "gui/ui" / folder / file).is_file() for file in ("manifest.yaml", *files)):
                yield SetupIssue(label + " 렌더러", "README의 렌더러 설치 절차 확인 · setup --scope renderer", install="renderer")
        if not (root / "gui/node_modules/.bin/esbuild").is_file():
            yield SetupIssue("GUI 의존성", "감시기가 npm ci 자동 실행", False, install="gui")
        if not (root / "gui/dist/app.js").is_file():
            yield SetupIssue("GUI 번들", "감시기가 npm run build 자동 실행", False, install="build")

    options = {arg.split("=", 1)[0] for arg in command[2:]}
    if mode == WORKFLOW_GUI and EXTERNAL_REVIEW in options:
        return
    if options.intersection(("--root", "--walking")):
        return
    frontend = workflow_frontend(root, command)
    if frontend is None:
        yield SetupIssue("프론트엔드 경로", "--frontend-repo 뒤에 저장소 경로 지정")
        return
    if not (frontend / "package.json").is_file():
        yield SetupIssue("프론트엔드 원본", "slime-frontend 설치 및 --frontend-repo 또는 FRONTEND_REPOSITORY_PATH 확인")
        return
    if "--ui-bundle" in options:
        return
    # Only workflow can validate a cached bundle against the current source hash.
    first_build = not (root / ".tmp/ui-review/latest.json").is_file()
    if not (frontend / "node_modules/vite/package.json").is_file():
        yield SetupIssue("검수 빌드 Vite", "프론트엔드에서 npm ci", first_build, install="frontend")
    for tool in ("logrotate", "flock"):
        if not shutil.which(tool):
            yield SetupIssue("검수 빌드 " + tool, "sudo apt-get install logrotate util-linux · PATH 확인", first_build)


class InstallStep(NamedTuple):
    label: str
    cwd: Path
    command: tuple


def workflow_install_plan(spec):
    root = spec["cwd"]
    issues = list(workflow_setup_issues(spec))
    missing = {item.install for item in issues}
    steps = []
    if "chmod" in missing:
        launcher = root / "scripts/workflow.sh"
        if not launcher.is_symlink() and launcher.resolve().is_relative_to(root):
            steps.append(InstallStep("실행 권한 복구", root, ("chmod", "u+x", "scripts/workflow.sh")))
        return steps
    for scope in ("management", "hermes-mcp"):
        if scope in missing:
            steps.append(InstallStep(scope, root, ("./scripts/workflow.sh", "setup", "--scope", scope)))
    if any(item.label in ("node", "npm") for item in issues):
        return steps
    if "frontend" in missing:
        frontend = workflow_frontend(root, spec["command"])
        steps.append(InstallStep("프론트엔드 의존성", frontend, ("npm", "ci")))
    if "renderer" in missing:
        script = Path(__file__).with_name("install_renderers.sh").resolve()
        steps.append(InstallStep("필드·전투 렌더러", root, ("bash", str(script))))
    if "gui" in missing:
        steps.append(InstallStep("GUI 의존성", root / "gui", ("npm", "ci")))
    if "build" in missing:
        steps.append(InstallStep("GUI 번들", root / "gui", ("npm", "run", "build")))
    return steps


def setup_hint(name, spec):
    if spec.get("profile") == LOGIN_PROFILE:
        return "api에서 게임 Setup 또는 인증 설정을 확인하세요."
    issue = next((item for item in workflow_setup_issues(spec) if item.required), None)
    if issue:
        return f"{name} Setup 필요 · {issue.label} · " + ("u → f → y · " if issue.install else "") + issue.remedy
    return f"{name} Setup 필요 · u → d → y"


GAME_REQUIREMENTS = ("requirements.txt", "requirements-postgres.txt")
ENGINE_CHECKSUMS = "vendor/SHA256SUMS"
ENGINE_WHEEL = "vendor/slime_engine-*.whl"


def game_setup_matches(root: Path, record: Path) -> bool:
    """dev_game.sh가 기록한 순서와 파일명까지 대조한다. 기록에 적힌 임의 경로는 열지 않는다."""
    wheels = list(root.glob(ENGINE_WHEEL))
    if len(wheels) != 1:
        return False
    inputs = (*GAME_REQUIREMENTS, ENGINE_CHECKSUMS, wheels[0].relative_to(root).as_posix())
    expected = [f"{sha256((root / name).read_bytes()).hexdigest()}  {name}" for name in inputs]
    return record.read_text().splitlines() == expected


def needs_setup(spec, *, game_only=False):
    root = spec["cwd"]
    if any(item.required for item in workflow_setup_issues(spec)):
        return True
    if any(not (root / path).is_file() for path in spec.get("setup_files", [])):
        return True
    if spec.get("profile") in (*GAME_PROFILES, LOGIN_PROFILE):
        folder = root / ".local/dev-game"
        record = folder / "ready"
        if not game_only and spec.get("auth_record"):
            try:
                if (folder / spec["auth_record"]).read_bytes() != record.read_bytes():
                    return True
            except OSError:
                return True
        if not all((folder / f).is_file() for f in ("api","worker")):
            return True
        try:
            return not (root / ".venv/bin/python").is_file() or not game_setup_matches(root, record)
        except (OSError, UnicodeError):
            return True
    elif spec.get("setup_record"):
        record = root / spec["setup_record"]
        inputs = ["requirements.txt"]
    else:
        return False
    try:
        expected = [sha256((root / path).read_bytes()).hexdigest() for path in inputs]
        return not (root / ".venv/bin/python").is_file() or expected != [
            line.split()[0] for line in record.read_text().splitlines() if line.strip()]
    except (OSError, UnicodeError):
        return True


def configure_probe(name, spec):
    if "auth_ready" in spec:
        path = spec["auth_ready"]
        if not isinstance(path, str) or not re.fullmatch(r"/[a-zA-Z0-9_-][a-zA-Z0-9._/-]*", path):
            raise ValueError(f"{name}.auth_ready 경로 오류")
    if "container" in spec:
        default = DOCKER_PROBE
    elif spec["port"] is None:
        default = PROCESS_PROBE
    elif spec.get("profile") == GAME_API_PROFILE:
        default = "/readyz"
    elif spec["watch"] == VITE_WATCH and spec.get("auth_ready"):
        command = spec["command"]
        if "--mode" not in command[:-1]:
            raise ValueError(f"{name}.command에 --mode가 필요합니다.")
        spec["login_mode"] = command[command.index("--mode") + 1]
        default = ADAPTER_LOGIN_PROBE
    elif spec["watch"] == VITE_WATCH and "game-dev" in spec["command"]:
        default = GAME_LOGIN_PROBE
    else:
        default = TCP_PROBE
    check = spec.setdefault("healthcheck", default)
    if check != default and not (default == TCP_PROBE and isinstance(check, str)
                                 and re.fullmatch(r"/[a-zA-Z0-9._/-]*", check)
                                 and not check.startswith("//")):
        raise ValueError(f"{name}.healthcheck 설정 오류 (기본값 {default})")
    timeout = spec.setdefault("timeout", 60)
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError(f"{name}.timeout은 1~3600초 정수여야 합니다.")


class Probe(NamedTuple):
    ready: bool
    detail: str


def game_login_probe(watch, port, timeout, *, mode="game-dev", auth_ready=None):
    # npm may keep an intermediate sh -c vite process next to the Node listener.
    candidates = []
    for pid in watch:
        try:
            argv = (Path("/proc") / str(pid) / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if argv[0].split(b"/")[-1] not in (b"sh", b"bash", b"dash"):
            candidates.append(argv)
    if len(candidates) != 1:
        return Probe(False, "MODE?")
    args = candidates[0]
    mode = mode.encode()
    if not any(pair == (b"--mode", mode) for pair in zip(args, args[1:])):
        return Probe(False, "MODE!")
    if auth_ready:
        status = readiness(port, auth_ready, timeout=timeout)
        return Probe(status == HEALTH_READY, status)
    # GET on this POST-only route never sends credentials or issues a session.
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/v1/auth/community/login")
        with conn.getresponse() as response:
            methods = response.getheader("Allow", "").upper().split(",")
            if response.status == 405 and "POST" in (method.strip() for method in methods):
                return Probe(True, HEALTH_READY)
            return Probe(False, f"AUTH {response.status}")
    except (OSError, HTTPException):
        return Probe(False, "AUTH DOWN")
    finally:
        conn.close()


def probe(spec, state, *, http_timeout=.35):
    if isinstance(state, Container):
        return Probe(container_ready(state), dependency_status(state))
    watch, owners, opened = state
    if not watch:
        return Probe(False, "포트만 열림" if opened else "실행기 대기" if owners else "OFF")
    check = spec["healthcheck"]
    if check == PROCESS_PROBE:
        return Probe(True, "WORK")
    if not opened:
        return Probe(False, "TCP 닫힘")
    if check in (GAME_LOGIN_PROBE, ADAPTER_LOGIN_PROBE):
        return game_login_probe(watch, spec["port"], http_timeout,
                                mode=spec.get("login_mode", "game-dev"), auth_ready=spec.get("auth_ready"))
    if check == TCP_PROBE:
        return Probe(True, "OPEN")
    status = readiness(spec["port"], check, timeout=http_timeout)
    if status == HEALTH_READY and spec.get("auth_ready"):
        status = readiness(spec["port"], spec["auth_ready"], timeout=http_timeout)
        if status != HEALTH_READY:
            return Probe(False, "AUTH MODE" if status == "HTTP 404" else "AUTH ERR")
    return Probe(status == HEALTH_READY, status)


def container_ready(state):
    return state.phase == CONTAINER_RUNNING and state.opened and state.health == CONTAINER_HEALTHY


def dependents(name, services):
    return [k for k, spec in services.items() if name in spec.get("requires", [])]


def dependency_status(state):
    if not isinstance(state, Container):
        return "실행 중" if active(state) else "OFF"
    if state.phase == CONTAINER_ABSENT:
        return "NEW"
    if state.phase != CONTAINER_RUNNING:
        return state.phase
    return state.health if state.opened else f"{state.health} TCP 닫힘"


def next_step(name, services, states):
    state = states[name]
    spec = services[name]
    if isinstance(state, Container):
        if container_ready(state):
            return f"{name} HEALTHY"
        if state.phase == CONTAINER_ABSENT and not spec.get("create"):
            owners = [k for k in dependents(name, services) if services[k].get("setup")]
            owner = owners[0] if owners else "연결 서비스"
            return f"{owner} Setup (u → d → y) · {name} 생성"
        if not blocked(START_SERVICE, state, spec):
            return f"{name} s → y → HEALTHY"
        return f"{name} {dependency_status(state)} · " + (
            "HEALTHY 대기" if state.health == CONTAINER_STARTING else "상태 확인")
    if not active(state) and needs_setup(spec):
        return setup_hint(name, spec)
    return f"{name} 실행 중" if active(state) else f"{name} s → y"


def requires_service_dependencies(action, spec):
    if action in (START_SERVICE, RESTART_SERVICE):
        return True
    return action in (SETUP_SERVICE, SETUP_AUTH) and spec.get("profile") in GAME_PROFILES


def action_dependencies(spec, action):
    # 로컬 인증 매핑을 만드는 설치 단계에서만 게임 API에 발급기가 필요하다.
    dependencies = list(spec.get("requires", []))
    if action in (SETUP_SERVICE, SETUP_AUTH) and spec.get("login_setup"):
        dependencies.append(LOGIN_PROVIDER)
    return dependencies


def action_services(name, action, services):
    """확인 화면과 실행 직전 재검사에서 같은 범위의 상태를 요구한다."""
    spec = services[name]
    required = {name}
    if requires_service_dependencies(action, spec):
        required.update(action_dependencies(spec, action))
    if action in (STOP_SERVICE, RESTART_SERVICE):
        required.update(dependents(name, services))
    if action in (SETUP_SERVICE, SETUP_AUTH) and spec.get("profile") in GAME_PROFILES:
        if services.get(LOGIN_API, {}).get("profile") == LOGIN_PROFILE:
            required.add(LOGIN_API)
    if action == SETUP_SERVICE and spec.get("profile") in GAME_PROFILES:
        required.update(k for k, item in services.items() if item.get("profile") in GAME_PROFILES)
    return {k: item for k, item in services.items() if k in required}


def dependency_notice(name, action, services, states, health=None):
    related = action_services(name, action, services)
    if action not in (SETUP_SERVICE, SETUP_AUTH):
        # 일반 실행 요청의 대상 자체는 TUI에서 별도로 검사한다.
        related.pop(name)
    missing = [k for k in related if k not in states]
    if missing:
        return "상태 조회 중 · " + ", ".join(missing), ""
    if (action in (SETUP_SERVICE, SETUP_AUTH) and LOGIN_API in related
            and related[LOGIN_API].get("profile") == LOGIN_PROFILE and active(states[LOGIN_API])):
        return "Setup 전에 로그인 API(auth)를 종료하세요.", ""
    if action == SETUP_AUTH:
        spec = services[name]
        if not spec.get("auth_setup") or spec.get("profile") != GAME_API_PROFILE:
            return "인증 Setup 미등록", ""
        if active(states[name]):
            return "인증 Setup 전에 api를 종료하세요.", ""
        if needs_setup(spec, game_only=True):
            return "게임 환경 전체 Setup 필요 · u → d → y", ""
    if requires_service_dependencies(action, services[name]):
        for dep in action_dependencies(services[name], action):
            # Reuse the last screen snapshot. Confirmed actions always recheck live.
            if health is not None and dep in health and health[dep] != HEALTH_SETUP:
                if services[dep].get("healthcheck") == REVIEW_HEALTH_PATH:
                    # 검수 경고가 다른 서비스의 시작 가능 여부를 바꾸지 않는다.
                    detail = health[dep]
                    responded = detail in REVIEW_RESPONSES or detail.startswith(REVIEW_LABELS)
                    result = Probe(responded, detail)
                else:
                    result = Probe(health[dep] == HEALTH_READY, health[dep])
            else:
                result = probe(services[dep], states[dep])
            if not result.ready:
                if not isinstance(states[dep], Container) and active(states[dep]):
                    return f"먼저 {dep} 준비 확인 · {result.detail}", ""
                return "먼저 " + next_step(dep, services, states), ""
    if action in (START_SERVICE, RESTART_SERVICE) and needs_setup(services[name]):
        return setup_hint(name, services[name]), ""
    if action == SETUP_SERVICE and services[name].get("profile") == AUTH_PROVIDER_PROFILE and active(states[name]):
        return "인증 서비스 종료 후 Setup을 실행하세요.", ""
    if action == SETUP_SERVICE and services[name].get("profile") in GAME_PROFILES:
        if any(active(states[k]) for k,s in services.items() if s.get("profile") in GAME_PROFILES):
            return "Setup 전에 api와 worker를 종료하세요.", ""
    if action in (STOP_SERVICE, RESTART_SERVICE):
        users = [key for key in dependents(name, services) if active(states[key])]
        if any(services[k].get("profile") == ASSET_PROFILE or services[k].get("publish_on_stop")
               for k in users):
            return "종료 발행을 먼저 완료하세요 · " + ", ".join(users), ""
        if users:
            return "", "사용 중 · " + ", ".join(users)
    return "", ""


def review_detail(data: dict) -> str:
    """검수 서비스의 HTTP 가용성과 마지막 빌드 결과를 구분한다."""
    if not isinstance(data, dict):
        return REVIEW_INVALID
    state = data.get("state")
    if state == REVIEW_FAILED:
        return REVIEW_FAILURE
    if state == REVIEW_WAITING:
        return REVIEW_PENDING
    if state not in (REVIEW_READY, REVIEW_BUILDING):
        return REVIEW_INVALID
    missing = data.get("missingLabels")
    if type(missing) is not int or missing < 0:
        return REVIEW_INVALID
    if missing:
        return f"{REVIEW_LABELS}{missing}"
    return HEALTH_READY if state == REVIEW_READY else REVIEW_RUNNING


def readiness(port, path="/readyz", *, timeout=.35, inspect_review=False):
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        with conn.getresponse() as response:
            if response.status != 200:
                return f"HTTP {response.status}"
            if path == GATEWAY_HEALTH_PATH:
                # 헤더 수신 직후 닫으면 게이트웨이가 본문을 전송하는 중 연결이 끊긴다.
                size = response.length
                if size is None or not 0 < size <= GATEWAY_HEALTH_LIMIT:
                    return NO_REPLY
                if len(response.read(size)) != size:
                    return NO_REPLY
            if not inspect_review:
                return HEALTH_READY
            try:
                return review_detail(json.loads(response.read(REVIEW_RESPONSE_LIMIT)))
            except (ValueError, RecursionError):
                return REVIEW_INVALID
    except (OSError, HTTPException):
        return NO_REPLY
    finally:
        conn.close()
