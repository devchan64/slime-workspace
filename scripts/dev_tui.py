"""Linux development watchdog console."""
import curses
import fcntl
import json
import os
from pathlib import Path
from queue import SimpleQueue
import re
import select
import signal
import socket
import subprocess
import sys
import time
import unicodedata
from enum import Enum, auto
from itertools import chain
from threading import Event, Lock, Thread
from typing import NamedTuple
from concurrent.futures import ThreadPoolExecutor, as_completed, wait

import yaml

if __package__:
    from . import dev_services as infra
else:
    import dev_services as infra


COMMAND_FIELD = "command"
FLAGS_FIELD = "flags"
REFRESH_FILE = "refresh.json"
STATUS_REFRESH_SECONDS = 3
LOG_REFRESH_SECONDS = 0.5
SERVICE_INTERVALS = (1, 2, 3, 5, 10, 15, 30, 60)
LOG_INTERVALS = (0.2, 0.5, *SERVICE_INTERVALS)
INTERVAL_STEPS = {ord("["): -1, ord("]"): 1}
SETUP_KEY = "u"
START_KEY = infra.START_SERVICE
STOP_KEY = infra.STOP_SERVICE
RESTART_KEY = infra.RESTART_SERVICE
AUTH_SETUP_KEY = infra.SETUP_AUTH
SERVICE_SETUP_KEY = infra.SETUP_SERVICE
WORKSPACE_SETUP_KEY = "w"
INSTALL_MISSING_KEY = "f"
MARK_SERVICE_KEY = "m"
BATCH_PROGRESS_KEY = "b"
MARK_GROUP_KEY = "g"
BATCH_PLAN_KEY = "t"
CANCEL_KEY = "c"
QUIT_KEY = "q"
SPACE_KEY = " "
CONFIRM_KEY = "y"
MARK_ALL_KEY = "a"
CLEAR_MARKS_KEY = "c"
PREVIOUS_PAGE_KEY = "p"
NEXT_PAGE_KEY = "n"
MONITOR_FIXED_LINES = 9  # 제목·열 이름과 선택 항목 상세·조작부


def asset_profile():
    return dict(cwd="slime-assets", port=8791,
                command=["./scripts/asset.sh", "dev", "start"],
                setup=["./scripts/asset.sh", "dev", "setup"],
                watch="asset_service.api:ASSET_INTERNAL_API_APP",
                flags=["-m", "uvicorn"])


class ServiceConfigError(ValueError):
    """Safe CLI diagnostic with field names only, never the supplied value."""


def option_values(argv, option):
    for i, arg in enumerate(argv):
        if arg == option:
            yield argv[i + 1] if i + 1 < len(argv) else ""
        elif arg.startswith(option + "="):
            yield arg.split("=", 1)[1]


def management_port(value, field):
    if not re.fullmatch(r"[0-9]{4,5}", str(value)) or not 1024 <= int(value) <= 65535:
        raise ServiceConfigError(f"{field} 포트는 1024~65535 범위여야 합니다.")
    return int(value)


def configure_workflow_ports(services):
    managed = {}
    for name, spec in services.items():
        mode = infra.workflow_mode(spec)
        if not mode:
            continue
        if mode in managed:
            raise ServiceConfigError(f"워크플로 {mode} 중복 등록")
        managed[mode] = spec
        if mode == infra.WORKFLOW_REVIEW:
            if spec["port"] != 8786:
                raise ServiceConfigError("review.port는 8786만 허용합니다.")
            continue
        variable = "MANAGEMENT_GATEWAY_PORT" if mode == infra.WORKFLOW_GATEWAY else "REVIEW_SERVER_PORT"
        port = management_port(os.getenv(variable) or spec["port"], variable + " 또는 " + name + ".port")
        if mode == infra.WORKFLOW_GUI and (port != 8770 or spec["port"] != 8770):
            raise ServiceConfigError("gui.port와 REVIEW_SERVER_PORT는 8770만 허용합니다.")
        args = list(option_values(spec["command"], "--port"))
        if len(args) > 1 or (args and args[0] != str(port)):
            raise ServiceConfigError(f"{name}.command --port와 {variable}, {name}.port 설정을 확인하세요.")
        spec["port"] = port
        if mode == infra.WORKFLOW_GATEWAY and port != 8771:
            if not args:
                spec["command"] = [*spec["command"], "--port", str(port)]
            spec["tag"] += f":{port}"

    for mode, spec in managed.items():
        if any(other is not spec and other["port"] == spec["port"] for other in services.values()):
            raise ServiceConfigError(f"{mode} 포트가 다른 서비스와 중복됩니다.")
    if infra.WORKFLOW_GATEWAY not in managed:
        return
    used = {spec["port"] for spec in services.values()}
    for agent, default in (("CODEX", 8772), ("ANTIGRAVITY", 8773)):
        variable = f"SLIME_AGENT_HUB_{agent}_MCP_PORT"
        port = management_port(os.getenv(variable, default), variable)
        if port in used:
            raise ServiceConfigError(f"{variable} 포트가 중복됩니다.")
        used.add(port)

    if infra.WORKFLOW_GUI in managed:
        gui = managed[infra.WORKFLOW_GUI]
        port = managed[infra.WORKFLOW_GATEWAY]["port"]
        url = f"http://127.0.0.1:{port}"
        urls = list(option_values(gui["command"], "--gateway-url"))
        target = urls[0] if urls else os.getenv("SLIME_MANAGEMENT_GATEWAY_URL", url)
        if len(urls) > 1 or target not in (url, f"http://localhost:{port}"):
            raise ServiceConfigError("gui --gateway-url 또는 SLIME_MANAGEMENT_GATEWAY_URL과 gateway 포트가 일치해야 합니다.")
        if not urls and port != 8771:
            gui["command"] = [*gui["command"], "--gateway-url", url]


LOCAL_API_LAUNCHER = ("bash", "../slime-security/local_cognito/run.sh", "api")


LOGIN_API = infra.LOGIN_API
LOGIN_ENTRY = "local_cognito.bridge:create_login_api"
LOGIN_PORT = 18766
LOGIN_PROVIDER = infra.LOGIN_PROVIDER
GAME_DATABASE = "game-db"
GAME_FRONTEND = "frontend"


def separate_local_login(services):
    """기존 로컬 Cognito 설정만 확장한다. 공개판과 사용자 지정 인증 구성은 유지한다."""
    if LOGIN_API in services:
        return
    for name, api in list(services.items()):
        if not isinstance(api, dict) or api.get("command") != list(LOCAL_API_LAUNCHER):
            continue
        if not api.get("auth_ready") or LOGIN_PROVIDER not in services or GAME_DATABASE not in services:
            continue
        services[LOGIN_API] = dict(
            cwd=infra.PROFILES[infra.GAME_API_PROFILE]["cwd"], port=LOGIN_PORT,
            profile=infra.LOGIN_PROFILE, auth_record=api.get("auth_record", "cognito-ready"),
            command=[*LOCAL_API_LAUNCHER[:-1], LOGIN_API], watch=LOGIN_ENTRY,
            flags=["-m", "uvicorn"], healthcheck=api.pop("auth_ready"),
            requires=[GAME_DATABASE, LOGIN_PROVIDER],
        )
        api["login_setup"] = True
        api["requires"] = [dep for dep in api.get("requires", [GAME_DATABASE]) if dep != LOGIN_PROVIDER]
        frontend = services.get(GAME_FRONTEND)
        if isinstance(frontend, dict) and frontend.get("auth_ready"):
            dependencies = frontend.get("requires", [])
            frontend["requires"] = [dep for dep in dependencies if dep not in (LOGIN_PROVIDER, name, LOGIN_API)]
            frontend["requires"].append(LOGIN_API)
        return


REVIEW_MAP_ENV = "SLIME_REVIEW_MAP_SNAPSHOT"
REVIEW_MAP_SESSION = "review_map_session"
REVIEW_CACHE = "review-maps"
REVIEW_MODULE = "app.review_maps"
SERVER_PYTHON = ".venv/bin/python"
MAP_ROOT_ENV = "SLIME_MAP_ASSET_ROOT"


class ReviewMaps:
    """한 TUI에서 처음 시작하는 서비스가 API와 worker의 맵을 함께 고정한다."""

    def __init__(self):
        self.lock = Lock()
        self.directory = None

    def prepare(self, server: Path, logs: Path) -> Path:
        with self.lock:
            if self.directory is None:
                cache = (logs / REVIEW_CACHE).resolve()
                env = os.environ.copy()
                env.pop(REVIEW_MAP_ENV, None)
                env.pop(MAP_ROOT_ENV, None)
                result = subprocess.run(
                    [server / SERVER_PYTHON, "-m", REVIEW_MODULE, cache],
                    cwd=server, env=env, capture_output=True, text=True, timeout=120,
                )
                directory = Path(result.stdout.strip())
                if (result.returncode or directory.parent != cache
                        or not re.fullmatch(r"[0-9a-f]{64}", directory.name)):
                    raise ValueError("검수 맵 준비 실패 " + result.stderr.strip()[-240:])
                self.directory = directory
            return self.directory


def configure_review_api(services, review_api_option):
    """코드 감시는 API만 끄고 맵 검수본은 worker와 공유한다."""
    session = ReviewMaps()
    found = False
    for spec in services.values():
        command = tuple(spec.get("command", ()))
        if command == LOCAL_API_LAUNCHER:
            spec["command"] = [*command, review_api_option]
            found = True
        elif command != (*infra.GAME, "worker"):
            continue
        spec[REVIEW_MAP_SESSION] = session
    if not found:
        raise ServiceConfigError("검수 모드는 로컬 인증 API 실행기가 필요합니다.")


def load(root):
    path = root / "dev.local.yaml"
    if path.exists():
        config = yaml.load(path.read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        if not isinstance(config, dict) or "services" not in config:
            raise ServiceConfigError("dev.local.yaml의 services 목록을 확인하세요.")
        services = config["services"]
    else:
        services = infra.defaults(root)
    if not isinstance(services, dict) or not services:
        raise ServiceConfigError("services 목록을 확인하세요")
    separate_local_login(services)
    for name, spec in services.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ServiceConfigError("서비스 이름 오류")
        if not isinstance(spec, dict):
            raise ServiceConfigError(f"{name} 서비스 설정 오류")
        profile = spec.get("profile")
        if profile is not None and not isinstance(profile, str):
            raise ServiceConfigError(f"{name}.profile 문자열이 필요합니다.")
        if profile == infra.ASSET_PROFILE:
            services[name] = spec = {**asset_profile(), **spec}
        elif profile in infra.PROFILES:
            services[name] = spec = {**infra.PROFILES[profile], **spec}
        fields = ("container", "project", "compose") if "container" in spec else ("watch",)
        for key in ("cwd", *fields):
            value = spec.get(key)
            if not isinstance(value, str) or not value.strip() or not value.isprintable():
                raise ServiceConfigError(f"{name}.{key} 문자열이 필요합니다.")
        if "container" in spec:
            spec.update(group="INFRA", command=spec.get("create") or infra.compose(spec, "start"),
                        watch=spec["container"])
        spec.setdefault("group", {"frontend":"CLIENT",infra.WORKFLOW_GATEWAY:"TOOL",infra.WORKFLOW_GUI:"TOOL",infra.WORKFLOW_REVIEW:"TOOL"}.get(name,"SERVER"))
        for key in (COMMAND_FIELD, FLAGS_FIELD, "restart", "setup", "auth_setup", "create"):
            if key not in spec and key != COMMAND_FIELD:
                continue
            values = spec.get(key)
            if (not isinstance(values, list) or (not values and key != FLAGS_FIELD)
                    or not all(isinstance(v, str) and v and "\0" not in v for v in values)):
                raise ServiceConfigError(f"{name}.{key} 명령 배열 오류")
        for field in ("setup_record", "auth_record"):
            if field in spec and (not isinstance(spec[field], str) or not spec[field]):
                raise ServiceConfigError(f"{name}.{field} 경로 오류")
        paths = spec.get("setup_files", [])
        if not isinstance(paths, list) or not all(isinstance(path, str) and path for path in paths):
            raise ServiceConfigError(f"{name}.setup_files 경로 목록 오류")
        if type(spec.get("publish_on_stop", False)) is not bool:
            raise ServiceConfigError(f"{name}.publish_on_stop 설정 오류")
        port = spec.get("port")
        valid_port = (profile == infra.GAME_WORKER_PROFILE and port is None) or (type(port) is int and 0 < port < 65536)
        if not valid_port:
            raise ServiceConfigError(f"{name}.port 설정을 확인하세요.")
        infra.configure_probe(name, spec)
        spec["cwd"] = (root / spec["cwd"]).resolve()
        if not spec["cwd"].is_relative_to(root):
            raise ServiceConfigError("작업공간 밖 경로")
        spec["pidfile"] = root / ".dev-tui" / (name + ".pid")
        spec["tag"] = f"{root}/{name}"
    configure_workflow_ports(services)
    infra.batch_steps(services)  # Validate the full graph before enabling controls.
    return services


def matches(spec, argv):
    # Match the interpreter's script, including node_modules/.bin/vite.
    script = spec["watch"]
    # 이전 실행기로 기동한 커뮤니티도 첫 전환까지 TUI에서 관리한다.
    if script == infra.COMMUNITY_ENTRY and infra.COMMUNITY_LEGACY_ENTRY in argv[:6]:
        script = infra.COMMUNITY_LEGACY_ENTRY
    # Keep the previous API controllable until the first switch to the local adapter.
    if spec.get("profile") == infra.GAME_API_PROFILE and spec.get("auth_setup") and "app.postgres_game_api:create_game_api" in argv[:6]:
        script = "app.postgres_game_api:create_game_api"
    if infra.workflow_mode(spec) == infra.WORKFLOW_GATEWAY:
        # The launcher prepends environment options before forwarded arguments.
        ports = list(option_values(argv, "--port"))
        if (ports[-1] if ports else "8771") != str(spec["port"]):
            return False
    return any(arg == script or arg.endswith("/" + script) for arg in argv[:6]) and all(
        flag in argv for flag in spec.get("flags", [])
    )


def processes(services):
    result = {name: (set(), set()) for name in services}
    if not services:
        return result
    by_directory = {}
    leaders = {}
    for name, spec in services.items():
        by_directory.setdefault(spec["cwd"], []).append((name, spec))
        try:
            leaders[name] = int(spec["pidfile"].read_text())
        except (OSError, ValueError):
            continue
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            cwd = proc.joinpath("cwd").readlink()
            candidates = by_directory.get(cwd)
            if not candidates:
                continue
            pid = int(proc.name)
            argv = os.fsdecode((proc / "cmdline").read_bytes()).split("\0")
            for name, spec in candidates:
                watchers, owners = result[name]
                if matches(spec, argv):
                    watchers.add(pid)
                if leaders.get(name) == pid and os.getsid(pid) == pid:
                    tag = os.fsencode("SLIME_DEV_TUI=" + spec["tag"])
                    if tag in (proc / "environ").read_bytes().split(b"\0"):
                        owners.add(pid)
        except (OSError, ValueError):
            continue
    return result


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(.15)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def snapshot(services):
    hosts = {name: spec for name, spec in services.items() if "container" not in spec}
    result = {}
    for name, (watch, owners) in processes(hosts).items():
        port = hosts[name]["port"]
        result[name] = (watch, owners, bool(port and listening(port)))
    if len(hosts) != len(services):
        rows = infra.docker_rows()
        for name, spec in services.items():
            if "container" in spec:
                result[name] = infra.container_state(spec, rows, listening(spec["port"]))
    return {name:result[name] for name in services}


def wait_ready(name, spec, *, cancel=None):
    """Wait on one batch member without starting, stopping or restarting it."""
    deadline = time.monotonic() + spec["timeout"]
    previous = None
    detail = "상태 확인 전"
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            raise InterruptedError(f"{name} 준비 대기 취소")
        state = snapshot({name: spec})[name]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        result = infra.probe(spec, state, http_timeout=min(.35, remaining))
        detail = result.detail
        if cancel is not None and cancel.is_set():
            raise InterruptedError(f"{name} 준비 대기 취소")
        if isinstance(state, infra.Container) and state.phase in infra.FAILED_START_PHASES:
            raise ValueError(f"{name} 준비 실패 · {detail}")
        if result.ready:
            # A portless worker must survive at least two consecutive polls.
            if spec["healthcheck"] != infra.PROCESS_PROBE or previous == state[0]:
                if time.monotonic() <= deadline:
                    return detail
                break
            detail = "worker PID 안정화 대기"
        previous = frozenset(state[0]) if result.ready else None
        delay = min(.5, deadline - time.monotonic())
        if delay <= 0:
            break
        if cancel is None:
            time.sleep(delay)
        elif cancel.wait(delay):
            raise InterruptedError(f"{name} 준비 대기 취소")
    raise TimeoutError(f"{name} 준비 대기 {spec['timeout']}초 초과 · {detail}")


def inspect_host(name, spec, processes_result, listeners_result):
    """서비스별로 TCP와 상태 검사를 마친 뒤 열린 포트의 수신 PID만 연결한다."""
    port = spec["port"]
    opened = bool(port and listening(port))
    watch, owners = processes_result.result()[name]
    state = watch, owners, opened
    check = spec["healthcheck"]
    detail = None
    if opened and watch and check == infra.REVIEW_HEALTH_PATH:
        detail = infra.readiness(port, check, inspect_review=True)
    elif opened and (check.startswith("/") or check in (infra.GAME_LOGIN_PROBE, infra.ADAPTER_LOGIN_PROBE)):
        detail = infra.probe(spec, state).detail
    listener = listeners_result.result().get(port) if opened else None
    return state, listener, detail


def inspect_container(spec, docker_result):
    opened = listening(spec["port"])
    return infra.container_state(spec, docker_result.result(), opened), None, None


def inspect_services(services, report=None):
    """공유 조회는 한 번씩 실행하고 완료된 행은 설정 순서와 무관하게 전달한다."""
    hosts = {k: s for k, s in services.items() if "container" not in s}
    containers = {k: s for k, s in services.items() if "container" in s}
    states, targets, health = {}, {}, {}
    with ThreadPoolExecutor(3) as shared, ThreadPoolExecutor(4) as probes, ThreadPoolExecutor(4) as docker:
        pending = {}
        if containers:
            rows = shared.submit(infra.docker_rows)
            for name, spec in containers.items():
                pending[docker.submit(inspect_container, spec, rows)] = name
        if hosts:
            processes_result = shared.submit(processes, hosts)
            ports = [s["port"] for s in hosts.values() if s["port"]]
            listeners_result = shared.submit(listeners, ports)
            for name, spec in hosts.items():
                pending[probes.submit(inspect_host, name, spec, processes_result, listeners_result)] = name
        for future in as_completed(pending):
            name = pending[future]
            state, listener, detail = future.result()
            if not infra.active(state) and infra.needs_setup(services[name]):
                detail = infra.HEALTH_SETUP
            states[name] = state
            if listener:
                targets[services[name]["port"]] = listener
            if detail:
                health[name] = detail
            if report:
                report(name, state, listener, detail)
    return {name: states[name] for name in services}, targets, health


class Listener(NamedTuple):
    pid: int
    start: str
    inode: str
    command: str


def listeners(ports):
    """Resolve local TCP LISTEN sockets once for all displayed ports."""
    sockets = {port: set() for port in ports}
    if not sockets:
        return {}
    for table in (infra.TCP_PROBE, "tcp6"):
        try:
            lines = Path("/proc/net", table).read_text().splitlines()[1:]
        except FileNotFoundError:
            continue
        except OSError:
            return {}
        for line in lines:
            fields = line.split()
            address, number = fields[1].split(":")
            port = int(number, 16)
            if port not in sockets or fields[3] != "0A":
                continue
            # /proc/net stores each 32-bit address word in host byte order.
            raw = b"".join(int(address[i:i+8], 16).to_bytes(4, sys.byteorder)
                           for i in range(0, len(address), 8))
            if raw in (bytes(4), bytes(16), socket.inet_aton("127.0.0.1"),
                       socket.inet_pton(socket.AF_INET6, "::ffff:127.0.0.1")):
                sockets[port].add(fields[9])
    unique = {f"socket:[{next(iter(ids))}]": port for port, ids in sockets.items() if len(ids) == 1}
    found = {}
    if unique:
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                if proc.stat().st_uid != os.geteuid():
                    continue
                for fd in (proc / "fd").iterdir():
                    try:
                        inode = os.readlink(fd)
                    except OSError:
                        continue
                    if inode in unique:
                        start = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
                        command = (proc / "comm").read_text(errors="replace").strip()
                        command = "".join(c for c in command if c.isprintable())
                        found.setdefault(unique[inode], set()).add(Listener(int(proc.name), start, inode, command))
            except (OSError, IndexError):
                continue
    return {port: next(iter(items)) for port, items in found.items() if len(items) == 1}


def terminate_pid(spec, pid, unchanged):
    if not pid or pid in (1, os.getpid()):
        raise ValueError("포트 소유 PID를 확인할 수 없습니다.")
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise ValueError("개별 종료에는 Linux pidfd 지원이 필요합니다.")
    fd = os.pidfd_open(pid)
    try:
        if not unchanged():
            raise ValueError("프로세스가 변경됐습니다. 다시 선택하세요.")
        signal.pidfd_send_signal(fd, signal.SIGTERM)
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        if not poll.poll(60000 if spec.get("profile") == infra.ASSET_PROFILE else 15000):
            raise ValueError("프로세스 종료 대기 초과. 강제 종료하지 않았습니다.")
    finally:
        os.close(fd)


def stop_external(spec, target):
    port = spec["port"]
    if not target:
        raise ValueError("종료 대상을 확인하세요.")
    terminate_pid(spec, target.pid, lambda: listeners([port]).get(port) == target)
    if listening(port):
        raise ValueError(f"PID {target.pid} 종료 후에도 포트 {port} 사용 중. 감시기를 확인하세요.")
    return f"외부 PID {target.pid} 종료됨"


def display_pids(state, listener):
    return sorted(state[0] | ({listener.pid} if listener else set()))


class Process(NamedTuple):
    pid: int
    start: str
    parent: int
    command: str
    role: str
    listener: Listener | None


def service_processes(name, spec, state, listener):
    """Keep the creation time in the row identity so refresh cannot retarget a key."""
    rows = []
    if isinstance(state, infra.Container):
        return rows
    for pid in display_pids(state, listener):
        bound = listener if listener and listener.pid == pid else None
        try:
            proc = Path("/proc") / str(pid)
            if proc.stat().st_uid != os.geteuid():
                raise PermissionError
            fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
            parent, start = int(fields[1]), fields[19]
            command = (proc / "comm").read_text(errors="replace").strip()
            command = "".join(c for c in command if c.isprintable())
            argv = os.fsdecode((proc / "cmdline").read_bytes()).split("\0")
        except (OSError, IndexError, ValueError):
            rows.append(Process(pid, "", 0, "?", "미확인", bound))
            continue
        if bound:
            if pid not in state[0] and parent not in state[0] and pid not in state[1]:
                role = "외부 서버"
            elif spec["watch"] == infra.VITE_WATCH:
                role = "개발 서버"
            elif name == infra.WORKFLOW_GUI:
                role = "GUI 서버"
            elif spec.get("profile") == infra.ASSET_PROFILE:
                role = "에셋 API"
            elif name in ("api", "content", infra.WORKFLOW_GATEWAY):
                role = "API 서버"
            else:
                role = "수신 서버"
        elif command in ("sh", "bash", "dash", "npm", "pnpm", "yarn") or command.startswith("npm "):
            role = "실행기"
        elif "--watch" in argv or "--reload" in argv:
            role = "워치독"
        else:
            role = "감시"
        if bound and (start != bound.start or command != bound.command):
            start, role = "", "미확인"
        rows.append(Process(pid, start, parent, command, role, bound))
    parents = {row.parent for row in rows}
    return sorted(rows, key=lambda row: (row.pid not in parents, bool(row.listener), row.pid))


def process_line(child, members, port, wide=True):
    branch = "└─" if child == members[-1] else "├─"
    suffix = f" :{port} 수신" if child.listener else ""
    command = f"  {child.command}" if wide else ""
    return f"{branch} {child.role}  {child.pid}{suffix}{command}"


def tree_rows(groups, folded):
    rows = []
    for name, children in groups.items():
        rows.append((name, None))
        if len(children) > 1 and name not in folded:
            rows.extend((name, child) for child in children)
    return rows


def stop_child(name, spec, expected, child):
    if not child.start or child.pid in (1, os.getpid()):
        raise ValueError("프로세스를 확인할 수 없습니다.")
    if spec.get("profile") == infra.ASSET_PROFILE and child.pid not in expected[0]:
        raise ValueError("에셋 API의 종료 발행을 위해 상위 서비스를 선택하세요.")

    def unchanged():
        state = snapshot({name: spec})[name]
        bound = listeners([spec["port"]]).get(spec["port"])
        return state == expected and child in service_processes(name, spec, state, bound)

    terminate_pid(spec, child.pid, unchanged)
    if child.listener and listening(spec["port"]):
        return f"PID {child.pid} 종료됨 · 포트 재사용 중"
    return f"PID {child.pid} 종료됨"


def describe(state, spec=None, listener=None, *, summary=False, health="-"):
    if isinstance(state, infra.Container):
        mode = {
            infra.CONTAINER_RUNNING: "UP",
            infra.CONTAINER_EXITED: "OFF",
            infra.CONTAINER_ABSENT: "NEW",
            infra.CONTAINER_CREATED: "INIT",
        }.get(state.phase, state.phase)
        return f"{mode:6} {'OPEN' if state.opened else '----'}  DOC  {state.health}"
    watch, owners, opened = state
    mode = "DEV" if watch else "WAIT" if owners else "OTHER" if opened else "OFF"
    if watch and spec and spec.get("profile") == infra.GAME_WORKER_PROFILE:
        mode = "WORK"
    if watch and spec and spec.get("profile") == infra.ASSET_PROFILE:
        mode = "API"
    ids = display_pids(state, listener)
    pids = ", ".join(f"{pid}*" if listener and pid == listener.pid else str(pid) for pid in ids)
    pids = f"{len(ids)}개  {pids}" if ids else "-"
    if summary:
        tcp = "N/A" if spec["port"] is None else "OPEN" if opened else "----"
        if len(ids) > 1:
            pids = f"{len(ids)}개"
        return f"{mode:6} {tcp:4}  {'TUI' if owners else '---'}  {health:10} {pids}"
    return f"{mode:6} {'OPEN' if opened else '----'}  {'TUI' if owners else '---'}  {pids}"


def perform(name, spec, action, expected, logs, target=None):
    def current():
        return snapshot({name: spec})[name]

    if "container" in spec:
        return infra.operate(name, spec, action, expected, logs, current)
    watch, owners, opened = current()
    if (watch, owners, opened) != expected:
        raise ValueError("상태 변경됨. 다시 선택하세요")
    if action == STOP_KEY and not owners and opened:
        return stop_external(spec, target)
    env = dict(os.environ, SLIME_DEV_TUI=spec["tag"])
    env.pop(REVIEW_MAP_ENV, None)
    if action in (START_KEY, RESTART_KEY) and REVIEW_MAP_SESSION in spec:
        env[REVIEW_MAP_ENV] = str(spec[REVIEW_MAP_SESSION].prepare(spec["cwd"], logs))
        if current() != expected:
            raise ValueError("맵 준비 중 상태 변경됨. 다시 선택하세요")
    with infra.open_log(logs / (name + ".log"), spec) as log:
        io = dict(cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=log,
                  stderr=subprocess.STDOUT, start_new_session=True)
        if action == RESTART_KEY and spec.get("restart"):
            subprocess.run(spec["restart"], check=True, timeout=120, **io)
            return "재시작 명령 완료"
        if action in (RESTART_KEY, STOP_KEY):
            if len(owners) != 1:
                raise ValueError("TUI가 시작한 서비스만 종료 가능")
            pid = next(iter(owners))
            if spec.get("profile") == infra.ASSET_PROFILE or spec.get("publish_on_stop"):
                # 백엔드 감시기가 별도 세션의 자식들을 정리할 때 로그 파이프를 유지한다.
                # asset.sh forwards TERM on exit. Signal only its API to avoid
                # interrupting publication with a second termination signal.
                if len(watch) != 1 or os.getpgid(next(iter(watch))) != pid:
                    raise ValueError("관리 대상 프로세스를 확인할 수 없습니다. 로그를 확인하세요.")
                os.kill(next(iter(watch)), signal.SIGTERM)
                timeout = 60
            else:
                os.killpg(pid, signal.SIGTERM)
                timeout = 15
            for _ in range(timeout * 10):
                time.sleep(.1)
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    break
            else:
                raise ValueError("종료 대기 초과. 로그 확인 필요")
            if action == STOP_KEY:
                return "종료됨"
        watch, owners, opened = current()
        if watch or owners or opened:
            raise ValueError("이미 실행 중이거나 포트 사용 중")
        child = subprocess.Popen(spec["command"], env=env, **io)
        Thread(target=child.wait, daemon=True).start()
        spec["pidfile"].write_text(str(child.pid))
        time.sleep(.4)
        if child.returncode is not None:
            raise ValueError(f"실행기 종료 ({child.returncode}). 로그 확인 필요")
        return f"실행기 시작 PID {child.pid}"


def help_lines(name, spec, width):
    restart = infra.display_command(spec["restart"]) if spec.get("restart") else "TUI 실행 그룹 종료 후 다시 시작"
    if "container" in spec:
        restart = infra.display_command(infra.compose(spec, "restart"))
    entries = [
        "조작",
        "  목록 Home/End 처음·끝  PgUp/PgDn 또는 p/n 이전·다음 페이지",
        "  m 선택 전환  g 그룹 선택  a 전체 선택·해제  c 해제",
        "  대소문자 구분 없음 · 선택 표시가 있으면 s/x로 일괄 계획 열기",
        "  y 계획 실행  c 중단 요청  b 진행 기록  t 이전 대상 다시 계획",
        "  STEP 전체 시작 단계  * 일괄 선택  Space 자동 갱신",
        "  i 생성 순서 · 선행 조건 · 연결 서비스 · 차단 사유",
        "  l 로그 보기    Tab 로그 전환    Space 실시간 ON/OFF    End 최신",
        "  PgUp/PgDn 페이지 이동    Esc 또는 q 목록 복귀",
        "  u Setup 열기    w 저장소 준비    d 선택 서비스 준비",
        "  ↑/↓ 또는 k/j  서비스 선택    Space 자동 ON/OFF",
        "  목록·로그에서 [ 주기 단축  ] 주기 연장  (화면별 저장)",
        "  ← 접기    → 펼치기    Enter 접기·펼치기 전환",
        "  s 시작    r 재시작    x 종료    y 확인    다른 키 취소",
        "  상위 행은 서비스 제어, 하위 행은 선택 PID만 종료",
        "  감시기가 있으면 서버가 다시 시작될 수 있습니다.",
        "  q 목록에서 화면만 닫기 (서비스 유지)",
        "",
        "상태",
        "  DEV    워치독 감지. PID는 감시 프로세스 번호",
        "  DOC    Compose 서비스 · TCP와 컨테이너 상태를 별도 확인",
        "  NEW    컨테이너 미생성 · WORK 포트 없는 게임 worker",
        "  READY  게임 API와 worker의 구동 설정 일치",
        "  WAIT   TUI 실행기만 감지. 오래 걸리면 로그 확인",
        "  OTHER  포트만 열림. 기존 프로세스 확인 후 시작",
        "  OFF    실행기와 워치독 미감지, 포트 닫힘",
        "  OPEN   TCP 연결 성공. 앱 준비 상태는 별도 확인",
        "  PID의 *는 해당 포트에서 연결을 받는 프로세스입니다.",
        "  x 외부 서버 종료는 포트와 PID를 확인한 후 y",
        "  기본 재시작은 TUI 또는 DOC가 표시된 서비스에서 가능합니다.",
        "",
        f"{name}  /  127.0.0.1:{spec['port']}" if spec["port"] else f"{name}  /  포트 없음",
        "  감시  " + infra.display_command([spec["watch"], *spec.get("flags", [])]),
        "  시작  " + infra.display_command(spec["command"]),
        "  재시작  " + restart,
        f"  로그  tail -F .dev-tui/{name}.log",
        "  설정  dev.local.yaml 수정 후 TUI 다시 열기",
    ]
    if spec.get("restart"):
        entries.append("  사용자 지정 재시작은 소유 여부와 관계없이 실행됩니다.")
    if spec.get("profile") == infra.ASSET_PROFILE:
        entries[0:0] = ["API  에셋 API 감지 · DB 변경 및 전달 상태 감시",
                        "파일 전달에는 게이트웨이가 필요합니다.",
                        "종료 발행을 최대 60초 기다립니다. DB는 계속 실행됩니다.", ""]
    yield from wrap_rows(entries, width)


# Compose 및 기존 dev.local.yaml의 서비스 키는 유지한다.
DATABASE_LABELS = {
    "game-db": "game-db-postgres",
    "postgres": "content-db-postgres",
    "redis": "content-db-redis",
    "asset-db": "asset-db-postgres",
}


def service_label(key, width):
    label = DATABASE_LABELS.get(key, key)
    return label if len(label) <= width else key[:width]


MONITOR_GROUPS = ("INFRA", "SERVER", "CLIENT", "SOCIAL", "TOOL")
# 같은 그룹에서는 역할 등록 순서로 표시한다.
SERVICE_ROLES = {
    "game-db": "게임 저장 DB",
    "postgres": "콘텐츠 편집 DB",
    "redis": "콘텐츠 메시지 전달",
    "asset-db": "에셋 등록 DB",
    LOGIN_PROVIDER: "개발 계정 발급",
    LOGIN_API: "로그인·세션 API",
    "worker": "게임 처리·정산",
    "api": "게임 API",
    "assets": "에셋 편집·발행",
    "content": "콘텐츠 편집·발행",
    infra.WORKFLOW_GATEWAY: "관리 명령 게이트웨이",
    infra.WORKFLOW_GUI: "워크플로 화면·맵 편집기",
    infra.WORKFLOW_REVIEW: "검수 빌드·진행 상태",
    "frontend": "게임 클라이언트",
    infra.COMMUNITY: "커뮤니티 웹·API",
}


def monitor_names(services):
    """기동 계획의 입력 순서는 보존하고 화면에서만 정렬한다."""
    groups = {group: i for i, group in enumerate(MONITOR_GROUPS)}
    roles = {name: i for i, name in enumerate(SERVICE_ROLES)}

    def display_order(name):
        group = services[name]["group"]
        return groups.get(group, len(groups)), group, roles.get(name, len(roles))

    return sorted(services, key=display_order)


def service_footer(width, all_marked, busy):
    """작은 화면에서도 닫기와 도움말은 잘리지 않게 한다."""
    if busy:
        return " ? 도움말  l 로그"
    toggle = "전체해제" if all_marked else "전체선택"
    if width < 56:
        return f" a {toggle} m 선택 g 그룹 ? l q"
    return f" a {toggle}  m 선택  g 그룹  ? 도움말  l 로그  q 닫기"


def cell_width(char):
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def wrap_rows(entries, width):
    for entry in entries:
        row, used = "", 0
        for char in entry:
            cells = cell_width(char)
            if used + cells > width and row:
                yield row
                row, used = "", 0
            row += char
            used += cells
        yield row


JOB_ERROR_TONE = "error"
JOB_SUCCESS_TONE = "ok"


class SetupResult(NamedTuple):
    returncode: int
    message: str


def completed_job_message(result: SetupResult | str) -> tuple[str, str]:
    """설치는 종료 코드를 전달하고, 서비스 조작과 일괄 작업은 실패 시 예외를 던진다."""
    if isinstance(result, SetupResult):
        return (JOB_ERROR_TONE if result.returncode else JOB_SUCCESS_TONE), result.message
    return JOB_SUCCESS_TONE, result


def install_missing(logs, services, name, expected) -> SetupResult:
    spec = services[name]
    if not expected or expected != infra.workflow_install_plan(spec):
        raise ValueError("설치 항목이 변경됐습니다. Setup에서 다시 확인하세요.")
    related = {key: item for key, item in services.items() if infra.workflow_mode(item)}
    for step in expected:
        if step.command == ("npm", "ci"):
            related.update({k: v for k, v in services.items()
                            if "container" not in v and v["cwd"] == step.cwd})
    path = logs / f"{name}.service-setup.log"
    with infra.open_log(path, spec, setup=True) as log:
        for index, step in enumerate(expected, 1):
            for key, state in snapshot(related).items():
                if infra.active(state):
                    raise ValueError(f"{key} 사용 중 · 종료 후 Setup을 실행하세요.")
            entry = f"{time.ctime()} [{index}/{len(expected)}] {step.label} · {step.cwd} · {infra.display_command(step.command)}"
            log.write(f"\n{entry}\n".encode())
            log.flush()
            result = subprocess.run(step.command, cwd=step.cwd, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
            if result.returncode:
                log.write(f"실패 ({result.returncode}) {step.label}\n".encode())
                return SetupResult(result.returncode, f"실패 ({result.returncode}) {step.label} · .dev-tui/{path.name}")
    remaining = list(infra.workflow_setup_issues(spec))
    if remaining:
        return SetupResult(0, f"설치 후 확인 필요 · {remaining[0].label} · u에서 확인")
    return SetupResult(0, f"설치 완료 · .dev-tui/{path.name}")


def run_setup(logs, name, spec, target) -> SetupResult:
    root = logs.parent
    if target == WORKSPACE_SETUP_KEY:
        command = [sys.executable, "-u", "scripts/workspace.py", "setup"]
        cwd, filename = root, "workspace.setup.log"
    else:
        if spec.get("profile") == infra.ASSET_PROFILE and any(snapshot({name: spec})[name]):
            raise ValueError("에셋 API와 실행기를 먼저 종료하세요.")
        command = spec["auth_setup" if target == AUTH_SETUP_KEY else "setup"]
        cwd, filename = spec["cwd"], f"{name}.service-setup.log"
    path = logs / filename
    with (path.open("ab") if target == WORKSPACE_SETUP_KEY else infra.open_log(path, spec, setup=True)) as log:
        log.write(f"\n{time.ctime()}  {infra.display_command(command)}\n".encode())
        log.flush()
        result = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    outcome = "완료" if result.returncode == 0 else f"실패 ({result.returncode})"
    return SetupResult(result.returncode, f"{outcome}  .dev-tui/{filename}")


def dependency_lines(name, services, states, health=None):
    health = health or {}
    spec = services[name]
    deps = spec.get("requires", [])
    users = infra.dependents(name, services)

    def status(key):
        if key not in states:
            return "조회 중"
        return health.get(key, infra.dependency_status(states[key]))

    statuses = {k: status(k) for k in deps}
    yield from infra.dependency_labels(spec, statuses=statuses)
    yield f"전체 시작 {infra.startup_stages(services)[name]}단계"
    if "container" in spec and name in states:
        yield infra.next_step(name, services, states)
    check = spec["healthcheck"]
    if check == infra.GAME_LOGIN_PROBE:
        yield "인증  개발 서버 자체 계정 · MODE! 표시 시 frontend 재시작 필요"
        yield "AUTH 오류 시 api 및 프록시 경로를 확인하세요."
    if check == infra.ADAPTER_LOGIN_PROBE:
        yield "별도 인증 서비스 · MODE!는 frontend 실행 모드 불일치"
    if spec.get("auth_ready"):
        yield "AUTH MODE · api 종료 후 u → a → y로 인증만 준비"
        yield "AUTH ERR · 인증 서비스 상태, 공개 키 일치 여부와 DB 설정 확인"
    condition = {
        infra.ADAPTER_LOGIN_PROBE: "Vite 모드 + 인증 API",
        infra.GAME_LOGIN_PROBE: "game-dev + 로그인 POST 경로",
        infra.DOCKER_PROBE: "RUNNING + TCP + HEALTHY",
        infra.TCP_PROBE: "감시 프로세스 + TCP",
        infra.PROCESS_PROBE: "동일 worker PID 2회 확인",
    }.get(check, f"감시 프로세스 + HTTP 200 {check}")
    yield f"준비 검사  {condition} · 최대 {spec['timeout']}초"
    if users:
        yield "연결 서비스  " + " · ".join(
            f"{k} {status(k)}" for k in users)
    game = ("game-db", infra.GAME_API_PROFILE, infra.GAME_WORKER_PROFILE)
    if spec.get("profile") in game:
        peers = {v.get("profile"): k for k, v in services.items()
                 if v.get("profile") in game}
        if all(k in peers for k in game):
            db, api, worker = (peers[k] for k in game)
            if services[api].get("auth_setup"):
                yield f"첫 실행  1 {db} HEALTHY 및 인증 서비스 READY 확인"
                yield f"         2 {api} Setup (u → d → y)"
            else:
                yield f"첫 실행  1 {db} s → y (HEALTHY 확인)"
                yield f"  2 공유 Setup 1회 (u → d → y) · {api} 또는 {worker}"
            yield f"         3 {worker} s → y → 4 {api} s → y (READY 확인)"
            if services[api].get("login_setup"):
                yield f"로그인  {LOGIN_PROVIDER} → {LOGIN_API} → {GAME_FRONTEND} · 게임 API와 독립"
                yield f"재설치 전 {api}, {worker}, {LOGIN_API}를 종료하세요."
            else:
                yield f"재설치 전 {api}와 {worker}를 모두 종료하세요."
    else:
        for dep in deps:
            yield infra.next_step(dep, services, states) if dep in states else f"{dep} 조회 중"
        if deps:
            yield f"선행 서비스 준비 후 {name} 시작 (s → y)"
    for action, label in ((SERVICE_SETUP_KEY, "Setup"), (START_KEY, "시작"), (STOP_KEY, "종료"), (RESTART_KEY, "재시작")):
        if action == SERVICE_SETUP_KEY and not spec.get("setup"):
            continue
        reason, warning = infra.dependency_notice(name, action, services, states, health)
        if reason or warning:
            yield f"{label} " + ("차단 · " + reason if reason else "주의 · " + warning)


def setup_lines(root, repositories, name, spec):
    if infra.workflow_mode(spec):
        steps = infra.workflow_install_plan(spec)
        yield "f  누락 항목 설치" if steps else "자동 설치할 누락 항목 없음"
        for step in steps:
            yield f"   {step.label} · {step.cwd} · {infra.display_command(step.command)}"
        if any(step.command == ("npm", "ci") for step in steps):
            yield "   npm ci는 해당 폴더의 node_modules를 교체합니다."
    for issue in infra.workflow_setup_issues(spec):
        level = "필수 누락" if issue.required else "시작 전 참고"
        yield f"{level}  {issue.label} · {issue.remedy}"
    if spec.get("auth_setup"):
        yield "a  기존 게임 DB에 개발 인증만 준비 · api 종료 필요"
    yield "w  워크스페이스 저장소 검사 및 누락분 복제"
    for repo in repositories:
        path = root / repo
        label = "검사" if path.exists() or path.is_symlink() else "복제"
        yield f"   {label}  {repo}"
    yield ""
    yield f"d  {name} 개발 환경 준비"
    yield "   " + (infra.display_command(spec["setup"]) if spec.get("setup") else "setup 명령 미등록")
    if spec.get("profile") == infra.ASSET_PROFILE:
        yield "   최초 설치는 slime-assets에서 ./scripts/asset.sh dev install"
    yield "   의존성 또는 DB가 변경될 수 있습니다. 관련 서비스를 종료하세요."


def log_view(path, spec, tab, history):
    if tab == 2:
        return path.name, log_tail(path), 0
    previous = sorted(path.parent.glob(path.name + ".previous-*"), reverse=True)
    current = infra.matches_log(path, infra.log_identity(spec, setup=tab == 1))
    if not current and path.exists():
        previous.insert(0, path)
    count = len(previous)
    if 0 < history <= count:
        old = previous[history - 1]
        return f"이전 {history}/{count} {path.name}", log_tail(old), count
    label = f"현재 {spec['cwd'].name} / {path.name}"
    rows = log_tail(path) if current else ["현재 경로에서 기록된 로그가 없습니다."]
    if count and not current:
        rows.append(f"p 이전 로그 보기 ({count}개)")
    return label, rows, count


def log_tail(path):
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, stream.seek(0, os.SEEK_END) - 32768))
            text = stream.read(32768).decode(errors="replace")
    except FileNotFoundError:
        return ["아직 기록된 로그가 없습니다."]
    except OSError as error:
        return [str(error)]
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)
    return ["".join(c if c.isprintable() else " " for c in row)
            for row in text.expandtabs(4).splitlines()[-300:]] or ["로그 대기 중"]


def unavailable(action, state, spec, target=None):
    if isinstance(state, infra.Container):
        return infra.blocked(action, state, spec)
    watch, owners, opened = state
    if action == START_KEY:
        if watch or owners:
            return "이미 실행 중입니다."
        if opened:
            return f"포트 {spec['port']} 사용 중. 기존 서비스를 확인하세요."
    elif action == STOP_KEY and not owners and opened:
        if not target or target.pid in (1, os.getpid()):
            return f"포트 {spec['port']}의 단일 소유 PID를 확인할 수 없습니다."
    elif not owners and not (action == RESTART_KEY and spec.get("restart")):
        return "외부 서비스는 열린 포트에서 x로 종료하세요." if action == RESTART_KEY else "종료할 서버가 없습니다."
    return ""


TONES = {"title": curses.COLOR_CYAN, JOB_SUCCESS_TONE: curses.COLOR_GREEN,
         "warning": curses.COLOR_YELLOW, "error": curses.COLOR_RED}


def colors_enabled():
    return "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def palette():
    plain = dict.fromkeys(TONES, 0)
    if not colors_enabled():
        return plain
    try:
        if not curses.has_colors():
            return plain
        curses.use_default_colors()
        styles = {}
        for number, (tone, color) in enumerate(TONES.items(), 1):
            curses.init_pair(number, color, -1)
            styles[tone] = curses.color_pair(number)
        return styles
    except curses.error:
        return plain


def review_alarm(detail: str | None, previous: str = "") -> str:
    """재시도 중에는 직전 경고를 유지하고 정상 게시 또는 서비스 중지 시 해제한다."""
    if detail in (None, infra.HEALTH_READY, infra.HEALTH_SETUP):
        return ""
    if detail in (infra.REVIEW_RUNNING, infra.REVIEW_PENDING):
        return previous
    if detail == infra.REVIEW_FAILURE:
        return "검수 빌드 실패"
    if detail.startswith(infra.REVIEW_LABELS):
        return f"검수 라벨 누락 {detail.removeprefix(infra.REVIEW_LABELS)}건"
    return f"검수 상태 확인 실패 · {detail}"


def update_review_alarm(previous: str, detail: str | None) -> str:
    """같은 장애가 이어지는 동안 화면을 새로 그려도 한 번만 울린다."""
    current = review_alarm(detail, previous)
    if current and not previous:
        try:
            curses.beep()
        except curses.error:
            pass
    return current


def status_tone(state, spec=None):
    if isinstance(state, infra.Container):
        if state.phase in infra.STOPPED_CONTAINER_PHASES and not state.opened:
            return None
        if state.phase == infra.CONTAINER_ERROR or state.health == infra.CONTAINER_UNHEALTHY:
            return "error"
        return JOB_SUCCESS_TONE if state.opened and state.health == infra.CONTAINER_HEALTHY else "warning"
    watch, owners, opened = state
    if watch and (opened or (spec and spec.get("profile") == infra.GAME_WORKER_PROFILE)):
        return JOB_SUCCESS_TONE
    if watch or owners or opened:
        return "warning"
    return None


def status_text(state, spec, listener=None):
    value = describe(state, spec, listener)
    tone = status_tone(state, spec)
    if not tone or not sys.stdout.isatty() or not colors_enabled():
        return value
    code = 32 if tone == JOB_SUCCESS_TONE else 33
    return f"\033[{code}m{value}\033[0m"


def setup_block_reason(name, action, services, checked, health):
    """서비스 조회가 덜 끝나도 확인 입력은 받는다. 실행 전에는 confirmed_action이 항상 재검사한다."""
    if action == SERVICE_SETUP_KEY:
        required = infra.action_services(name, action, services)
        if not required.keys() <= checked.keys():
            return ""
    reason, _ = infra.dependency_notice(name, action, services, checked, health)
    return reason


def confirmed_action(services, name, action, expected, logs, target, warning):
    spec = services[name]
    related = infra.action_services(name, action, services)
    reason, current_warning = infra.dependency_notice(name, action, services, snapshot(related))
    if reason or warning != current_warning:
        raise ValueError(reason or "연결 서비스가 변경됐습니다. 다시 확인하세요.")
    if action in (SERVICE_SETUP_KEY, AUTH_SETUP_KEY):
        return run_setup(logs, name, spec, action)
    return perform(name, spec, action, expected, logs, target)


class BatchItem(NamedTuple):
    step: int
    name: str
    change: bool
    expected: object


def batch_plan(services, states, targets=None, *, stop=False):
    steps = infra.batch_steps(services, targets, stop=stop)
    selected = set(chain.from_iterable(steps))
    if not selected:
        raise ValueError("서비스를 선택하세요.")
    required = selected.copy()
    if stop:
        for key in selected:
            required.update(infra.dependents(key, services))
    missing = [k for k in services if k in required and k not in states]
    if missing:
        raise ValueError("상태 조회 중 · " + ", ".join(missing))
    plan = []
    ports = {}
    for index, step in enumerate(steps, 1):
        for name in step:
            spec, state = services[name], states[name]
            port = spec["port"]
            if port and ports.setdefault(port, name) != name:
                raise ValueError(f"{ports[port]} · {name} 포트 {port} 중복")
            container = isinstance(state, infra.Container)
            active = infra.active(state)
            if stop:
                if container and state.phase not in infra.BATCH_CONTAINER_PHASES:
                    raise ValueError(f"{name} · {state.phase} 상태 확인 필요")
                if active:
                    users = [k for k in infra.dependents(name, services)
                             if k not in selected and infra.active(states[k])]
                    if users:
                        raise ValueError(f"{name} 보호 · 사용 중 " + ", ".join(users))
                    if not container and len(state[1]) != 1:
                        raise ValueError(f"{name} 외부 또는 소유권 불명 · 개별 종료 필요")
                change = active
            else:
                if not container and state[2] and not (state[0] or state[1]):
                    raise ValueError(f"{name} 포트 {port} 사용 중 · 외부 프로세스 확인")
                change = not active
                if change and infra.needs_setup(spec):
                    raise ValueError(infra.setup_hint(name, spec))
            if change:
                reason = unavailable(STOP_KEY if stop else START_KEY, state, spec)
                if reason:
                    raise ValueError(f"{name} · {reason}")
            plan.append(BatchItem(index, name, change, state))
    return tuple(plan)


def batch_lines(plan, services, stop):
    selected = {item.name for item in plan}
    for item in plan:
        spec = services[item.name]
        action = ("종료" if stop else "시작") if item.change else ("이미 정지" if stop else "유지·준비 확인")
        if item.change and spec.get("profile") == infra.ASSET_PROFILE:
            action += " · 종료 발행" if stop else " · 원장 동기화"
        summary = f"{item.step:2}  {item.name:12} {action}"
        labels = infra.dependency_labels(spec, selected=selected)
        yield summary + "  " + next(labels)
        if not stop:
            for label in labels:
                yield "    " + label


def run_batch(services, logs, plan, *, stop=False, report=print, cancel=None):
    """Apply only the previewed changes. Never restart or roll back a service."""
    def check_cancel():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("일괄 작업 취소")

    check_cancel()
    names = [item.name for item in plan]
    related = {name: services[name] for name in names}
    if stop:
        for name in names:
            related.update(infra.action_services(name, STOP_KEY, services))
    current = batch_plan(services, snapshot(related), names, stop=stop)
    if current != plan:
        raise ValueError("서비스 상태 변경 · 계획을 다시 확인하세요.")
    for index, item in enumerate(plan, 1):
        check_cancel()
        name = item.name
        spec = services[name]
        prefix = f"[{index}/{len(plan)}] {name}"
        try:
            if item.change:
                report(prefix + (" 종료 중" if stop else " 시작 중"))
                check_cancel()
                confirmed_action(services, name, STOP_KEY if stop else START_KEY, item.expected, logs, None, "")
            if stop:
                after = snapshot({name: spec})[name]
                if isinstance(after, infra.Container) and after.phase not in infra.STOPPED_CONTAINER_PHASES:
                    raise ValueError(f"종료 확인 실패 · {after.phase}")
                if infra.active(after):
                    raise ValueError("종료되지 않았습니다. 로그를 확인하세요.")
                detail = "종료 확인"
            else:
                report(prefix + " 준비 대기")
                detail = wait_ready(name, spec, cancel=cancel)
            report(prefix + " " + detail)
            check_cancel()
        except InterruptedError:
            raise
        except subprocess.SubprocessError:
            raise ValueError(f"{prefix} 명령 실패 · 로그 확인 필요") from None
        except (OSError, ValueError) as error:
            raise ValueError(f"{prefix} · {error}") from error
    return "완료"


def inspect_tree(services, updates=None):
    """완성된 행을 조회별 큐로 보내고 최종 결과는 서비스 설정 순서로 반환한다."""
    groups = {name: () for name in services}

    def collect(name, state, listener, detail):
        members = service_processes(name, services[name], state, listener)
        groups[name] = members
        if updates is not None:
            updates.put((name, state, listener, detail, members))

    states, targets, health = inspect_services(services, report=collect)
    return states, targets, health, groups


def read_key(screen):
    key = screen.getch()
    # Keep curses function keys, resize events and timeout values unchanged.
    return key + 32 if ord("A") <= key <= ord("Z") else key


class MonitorPage(NamedTuple):
    start: int
    stop: int
    size: int
    number: int
    total: int


def monitor_page(index: int, count: int, height: int) -> MonitorPage:
    """선택한 서비스·PID 행을 기준으로 창 크기와 펼침 상태에 맞는 페이지를 계산한다."""
    size = max(1, height - MONITOR_FIXED_LINES)
    number = index // size
    start = number * size
    return MonitorPage(start, min(start + size, count), size, number + 1, (count + size - 1) // size)


def navigation_index(key, index, count, rows):
    """한 줄 이동은 순환하고 페이지 이동은 목록 양 끝에서 멈춘다."""
    if key in (curses.KEY_UP, ord("k")):
        return (index - 1) % count
    if key in (curses.KEY_DOWN, ord("j")):
        return (index + 1) % count
    if key == curses.KEY_HOME:
        return 0
    if key == curses.KEY_END:
        return count - 1
    if key in (curses.KEY_PPAGE, ord(PREVIOUS_PAGE_KEY)):
        return index - rows if index >= rows else index
    if key in (curses.KEY_NPAGE, ord(NEXT_PAGE_KEY)):
        if index // rows == (count - 1) // rows:
            return index
        return min(count - 1, index + rows)
    return None


class ConsolePanel(Enum):
    BATCH_PLAN = auto()
    BATCH_PROGRESS = auto()
    SETUP = auto()
    DEPENDENCIES = auto()
    LOG = auto()
    HELP = auto()


PANEL_TITLES = {
    ConsolePanel.BATCH_PLAN: "일괄 계획",
    ConsolePanel.BATCH_PROGRESS: "일괄 진행",
    ConsolePanel.SETUP: "Setup",
    ConsolePanel.DEPENDENCIES: "의존성",
    ConsolePanel.LOG: "로그",
    ConsolePanel.HELP: "도움말",
}
BATCH_PANELS = {ConsolePanel.BATCH_PLAN, ConsolePanel.BATCH_PROGRESS}
PANEL_SHORTCUTS = {
    SETUP_KEY: ConsolePanel.SETUP,
    "l": ConsolePanel.LOG,
    "i": ConsolePanel.DEPENDENCIES,
    "?": ConsolePanel.HELP,
    "h": ConsolePanel.HELP,
}


def requested_console_panel(key: str, *, job_running: bool) -> ConsolePanel | None:
    """조회 중에도 Setup을 열 수 있다. 다른 작업이 실행 중이면 중복 진입을 막는다."""
    panel = PANEL_SHORTCUTS.get(key)
    if panel is ConsolePanel.SETUP and job_running:
        return None
    return panel


class RefreshSettings(NamedTuple):
    services: bool = True
    logs: bool = True
    service_seconds: float = STATUS_REFRESH_SECONDS
    log_seconds: float = LOG_REFRESH_SECONDS


def adjust_interval(seconds: float, choices: tuple[float, ...], step: int) -> float:
    """최소·최대 주기에서는 같은 방향의 추가 입력을 무시한다."""
    index = choices.index(seconds) + step
    return choices[max(0, min(index, len(choices) - 1))]


def load_refresh_settings(directory: Path) -> RefreshSettings:
    """설정이 없거나 손상된 항목은 기본값인 자동 갱신을 사용한다."""
    try:
        values = json.loads((directory / REFRESH_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return RefreshSettings()
    if not isinstance(values, dict):
        return RefreshSettings()
    defaults = RefreshSettings()
    settings = defaults._replace(**{
        field: values[field] for field in defaults._fields if field in values
    })

    def valid_interval(value, choices, default):
        # JSON의 true가 숫자 1과 같게 비교되는 것을 막는다.
        return value if type(value) in (int, float) and value in choices else default

    return RefreshSettings(
        services=settings.services if isinstance(settings.services, bool) else defaults.services,
        logs=settings.logs if isinstance(settings.logs, bool) else defaults.logs,
        service_seconds=valid_interval(settings.service_seconds, SERVICE_INTERVALS, defaults.service_seconds),
        log_seconds=valid_interval(settings.log_seconds, LOG_INTERVALS, defaults.log_seconds),
    )


def save_refresh_settings(directory: Path, settings: RefreshSettings) -> None:
    """TUI 단일 실행 잠금 안에서 완성된 설정만 교체한다."""
    path = directory / REFRESH_FILE
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings._asdict()) + "\n", encoding="utf-8")
    temporary.replace(path)


def console(screen, services, logs, repositories=()):
    colors = palette()
    message_style = 0
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    names = monitor_names(services)
    folded = set(names)
    stages = infra.startup_stages(services)
    marked = set()
    batch_request = cancel = None
    progress = []
    plan = ()
    pending = job = None
    panel = None
    offset = tab = 0
    follow = True
    lines_cache = []
    log_width = 0
    log_rows = []
    job_label = ""
    log_refresh = 0
    message = ""
    actions = {START_KEY: "시작", RESTART_KEY: "재시작", STOP_KEY: "종료"}

    def open_plan(keys, stop):
        nonlocal panel, offset, plan, preview, batch_request, progress
        progress = []
        batch_request = tuple(keys), stop
        panel, offset = ConsolePanel.BATCH_PLAN, 0
        try:
            current = checked if inspection is not None else snapshot(services)
            plan = batch_plan(services, current, batch_request[0], stop=stop)
            preview = [f"대상 {len(plan)}개 · 변경 {sum(row.change for row in plan)}개",
                       *batch_lines(plan, services, stop)]
        except (ValueError, OSError) as error:
            plan, preview = (), [f"실행 차단 · {error}"]

    preview = []
    inspection = None
    job_names = ()
    selection = (names[0], None)
    updates = None
    loading = True
    # 화면은 직전 값을 유지하고 새 조작은 이번 조회에서 확인된 상태만 사용한다.
    checked = {}
    states = {}
    targets, health = {}, {}
    groups = {name: () for name in names}
    refresh = float("inf")
    review_key = next((key for key, spec in services.items()
                       if spec.get("healthcheck") == infra.REVIEW_HEALTH_PATH), None)
    alarm = ""
    auto_refresh, log_auto_refresh, service_seconds, log_seconds = load_refresh_settings(logs)
    save_failed = False

    def persist_refresh():
        nonlocal save_failed
        try:
            settings = RefreshSettings(auto_refresh, log_auto_refresh, service_seconds, log_seconds)
            save_refresh_settings(logs, settings)
            save_failed = False
        except OSError:
            save_failed = True

    updated = "--:--:--"

    def start_inspection():
        """조회마다 큐를 분리해 이전 작업의 늦은 응답이 최신 상태를 덮지 않게 한다."""
        nonlocal updates, inspection, refresh, checked
        checked = {}
        updates = SimpleQueue()
        inspection = observer.submit(inspect_tree, services, updates)
        refresh = float("inf")

    def refresh_paused():
        return panel is ConsolePanel.SETUP or pending is not None

    def wait_for_input():
        """키 입력, 새 서비스 행, 로그 또는 작업 진행 표시 시점까지 기다린다."""
        # 복사 중에는 상태 검사나 작업 진행 타이머로 화면을 다시 그리지 않는다.
        if panel is ConsolePanel.LOG and not follow:
            screen.timeout(-1)
            return read_key(screen)
        if loading or inspection is not None:
            screen.refresh()
        if loading and inspection is None:
            start_inspection()
            wait([inspection], timeout=.025)
        if inspection is not None:
            progress_deadline = time.monotonic() + .2
            screen.timeout(15)
            while not inspection.done() and updates.empty():
                if job and (job.done() or time.monotonic() >= progress_deadline):
                    return -1
                key = read_key(screen)
                if key != -1 or (panel is ConsolePanel.LOG and time.monotonic() >= log_refresh):
                    return key
            return -1
        if job:
            screen.timeout(200)
        elif refresh_paused():
            screen.timeout(-1)
        else:
            deadline = refresh if auto_refresh else float("inf")
            if panel is ConsolePanel.LOG:
                deadline = min(deadline, log_refresh)
            if deadline == float("inf"):
                screen.timeout(-1)
                return read_key(screen)
            screen.timeout(max(1, int((deadline - time.monotonic()) * 1000) + 1))
        return read_key(screen)

    with ThreadPoolExecutor(1) as pool, ThreadPoolExecutor(2) as observer:
        while True:
            if job and job.done():
                try:
                    tone, result = completed_job_message(job.result())
                    message_style = colors[tone]
                    message = f"{job_label}  {result}"
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    message_style = colors["error"]
                    message = f"{job_label}  {error}"
                if cancel is not None:
                    progress.append(message)
                    cancel = None
                job = None
                if loading:
                    # 이미 조회된 작업 대상은 재검사 전까지 다시 조작하지 않는다.
                    for key in job_names:
                        states.pop(key, None)
                        health.pop(key, None)
                        targets.pop(services[key]["port"], None)
                        groups[key] = ()
                start_inspection()
            if inspection is not None and inspection.done():
                states, targets, health, groups = inspection.result()
                if review_key:
                    alarm = update_review_alarm(alarm, health.get(review_key))
                checked = states
                loading = False
                updated = time.strftime("%H:%M:%S")
                refresh = time.monotonic() + service_seconds
                inspection = None
                updates = None
            while updates is not None and not updates.empty():
                key, state, listener, detail, members = updates.get_nowait()
                states[key] = state
                if key == review_key:
                    alarm = update_review_alarm(alarm, detail)
                checked[key] = state
                groups[key] = members
                if listener:
                    targets[services[key]["port"]] = listener
                else:
                    targets.pop(services[key]["port"], None)
                if detail:
                    health[key] = detail
                else:
                    health.pop(key, None)
            if auto_refresh and inspection is None and not refresh_paused() and time.monotonic() >= refresh:
                start_inspection()
            tree = tree_rows({key: groups[key] for key in names}, folded)
            if selection not in tree:
                selection = (selection[0], None)
                if pending:
                    pending = None
                    message = "프로세스가 변경돼 요청을 취소했습니다."
            index = tree.index(selection)
            name, selected = selection
            spec = services[name]
            height, width = screen.getmaxyx()
            screen.erase()

            def line(y, value, style=0):
                if 0 <= y < height:
                    try:
                        visible = next(wrap_rows([value], max(1, width - 1)))
                        screen.addnstr(y, 0, visible, max(0, width - 1), style)
                    except curses.error:
                        pass

            def title_line(text):
                if alarm:
                    line(0, f" ! {alarm} · {review_key} [l] 로그  {text}", curses.A_BOLD | colors["error"])
                else:
                    line(0, text, curses.A_BOLD | colors["title"])

            if height < 10 or width < 36:
                line(0, "최소 36열 × 10행 필요")
                line(1, "q 닫기")
                key = wait_for_input()
                if key == ord(CANCEL_KEY) and cancel is not None:
                    cancel.set()
                if key == ord(QUIT_KEY) and not job:
                    return
                continue

            if panel:
                size = height - 3
                footer = " Esc/q 닫기  ↑↓ 이동  PgUp/PgDn 페이지"
                if panel is ConsolePanel.BATCH_PLAN:
                    lines = list(wrap_rows(preview, width - 1))
                    footer = " y 실행  Esc 취소  ↑↓ 이동" if plan else " t 다시 검사  Esc 닫기"
                elif panel is ConsolePanel.BATCH_PROGRESS:
                    lines = list(wrap_rows(progress, width - 1))
                    footer = " c 중단 요청  Esc 목록" if job else " t 다시 계획  Esc 목록"
                    if follow:
                        offset = max(0, len(lines) - size)
                elif panel is ConsolePanel.SETUP:
                    dependencies = dependency_lines(name, services, checked, health)
                    setup = setup_lines(logs.parent, repositories, name, spec)
                    entries = chain(setup, dependencies) if infra.workflow_mode(spec) else chain(dependencies, setup)
                    lines = list(wrap_rows(entries, width - 1))
                    footer = (" f 누락 설치  " if infra.workflow_mode(spec) else "") + (" a 인증  " if spec.get("auth_setup") else "") + " w 저장소  " + ("d 서비스  " if spec.get("setup") else "") + "Esc 닫기  ↑↓"
                elif panel is ConsolePanel.DEPENDENCIES:
                    lines = list(wrap_rows(dependency_lines(name, services, checked, health), width - 1))
                elif panel is ConsolePanel.LOG:
                    filename = (f"{name}.log", f"{name}.service-setup.log", "workspace.setup.log")[tab]
                    opening_log = log_refresh == 0
                    if opening_log or (follow and time.monotonic() >= log_refresh):
                        log_label, log_rows, archives = log_view(logs / filename, spec, tab, history)
                        log_refresh = time.monotonic() + log_seconds
                        log_width = 0
                    if log_width != width:
                        lines_cache = list(wrap_rows(log_rows, width - 1))
                        log_width = width
                    lines = lines_cache
                    mode = "ON" if follow else "OFF"
                    footer = f" Space 실시간 {mode}  [ ] {log_seconds:g}초"
                    if not follow:
                        footer += " · 복사 가능"
                    footer += (" p 이전/현재 " if archives else "") + " Tab 전환  End 최신  Esc 닫기"
                    if save_failed:
                        footer = " 설정 저장 실패 " + footer
                    if follow or opening_log:
                        offset = max(0, len(lines) - size)
                else:
                    lines = list(help_lines(name, spec, width - 1))
                limit = max(0, len(lines) - size)
                offset = min(offset, limit)
                label = log_label if panel is ConsolePanel.LOG else name
                if panel in BATCH_PANELS:
                    label = "종료" if batch_request[1] else "시작"
                title_line(f" {PANEL_TITLES[panel]}  /  {label}   {offset + 1}–{min(offset + size, len(lines))}/{len(lines)}")
                for y, row in enumerate(lines[offset:offset + size], 2):
                    style = 0
                    if panel in BATCH_PANELS and ("실패" in row or "차단" in row or "초과" in row):
                        style = colors["error"] | curses.A_BOLD
                    elif panel is ConsolePanel.LOG and re.search(r"\b(error|failed|fatal|exception)\b|실패|오류", row, re.I):
                        style = colors["error"] | curses.A_BOLD
                    elif panel is ConsolePanel.LOG and re.search(r"\b(warn|warning)\b|경고", row, re.I):
                        style = colors["warning"]
                    line(y, row, style)
                line(height - 1, footer, curses.A_REVERSE | colors["title"])
                key = wait_for_input()
                if panel is ConsolePanel.BATCH_PLAN and key == ord(CONFIRM_KEY) and plan and not job:
                    cancel = Event()
                    progress = []
                    job_label = "일괄 종료" if batch_request[1] else "일괄 시작"
                    started = time.monotonic()
                    job_names = tuple(item.name for item in plan if item.change)
                    job = pool.submit(run_batch, services, logs, plan, stop=batch_request[1],
                                      report=progress.append, cancel=cancel)
                    panel, follow, offset = ConsolePanel.BATCH_PROGRESS, True, 0
                elif panel in BATCH_PANELS and key == ord(BATCH_PLAN_KEY) and not job:
                    open_plan(*batch_request)
                elif key == ord(CANCEL_KEY) and cancel is not None:
                    cancel.set()
                    progress.append("중단 요청 · 진행 중인 명령 완료 후 중단")
                elif panel is ConsolePanel.SETUP and key == ord(SERVICE_SETUP_KEY) and not spec.get("setup"):
                    message, panel, message_style = f"{name} Setup 명령 미등록", None, colors["warning"]
                elif panel is ConsolePanel.SETUP and key in (ord(INSTALL_MISSING_KEY), ord(WORKSPACE_SETUP_KEY), ord(AUTH_SETUP_KEY)) and name not in checked:
                    message, panel, message_style = f"{name} 상태 조회 중", None, colors["warning"]
                elif panel is ConsolePanel.SETUP and key == ord(INSTALL_MISSING_KEY) and infra.workflow_mode(spec):
                    steps = infra.workflow_install_plan(spec)
                    if steps:
                        pending = INSTALL_MISSING_KEY, steps, None, ""
                        message = "설치? [y/N] " + " → ".join(step.label for step in steps)
                    else:
                        message = "설치할 항목이 없습니다. u에서 수동 준비 항목을 확인하세요."
                    panel = None
                elif panel is ConsolePanel.SETUP and (key == ord(WORKSPACE_SETUP_KEY) or (key == ord(SERVICE_SETUP_KEY) and spec.get("setup"))
                                          or (key == ord(AUTH_SETUP_KEY) and spec.get("auth_setup"))):
                    if key != ord(WORKSPACE_SETUP_KEY):
                        reason = setup_block_reason(name, chr(key), services, checked, health)
                        if reason:
                            message, panel, message_style = reason, None, colors["warning"]
                            continue
                    target = "워크스페이스" if key == ord(WORKSPACE_SETUP_KEY) else name
                    pending = chr(key), None, None, ""
                    message = "api 인증 DB 설정만 적용? [y/N]" if key == ord(AUTH_SETUP_KEY) else f"{target} Setup 실행? [y/N]"
                    panel = None
                elif key in (27, ord(QUIT_KEY), ord("?"), ord("h")):
                    panel = None
                elif panel is ConsolePanel.LOG and key in INTERVAL_STEPS:
                    interval = adjust_interval(log_seconds, LOG_INTERVALS, INTERVAL_STEPS[key])
                    if interval != log_seconds:
                        log_seconds = interval
                        log_refresh = time.monotonic() + log_seconds
                        persist_refresh()
                elif panel is ConsolePanel.LOG and key in (ord(SPACE_KEY), curses.KEY_END):
                    follow = key == curses.KEY_END or not follow
                    log_auto_refresh = follow
                    persist_refresh()
                    if follow:
                        log_refresh = 0
                elif panel is ConsolePanel.LOG and key == 9:
                    history = 0
                    tab = (tab + 1) % 3
                    log_refresh = 0
                elif panel is ConsolePanel.LOG and key == ord("p"):
                    history = (history + 1) % (archives + 1)
                    log_refresh = 0
                elif key in (curses.KEY_DOWN, ord("j"), curses.KEY_NPAGE, curses.KEY_END):
                    offset = limit if key == curses.KEY_END else min(limit, offset + (size if key == curses.KEY_NPAGE else 1))
                    if panel is not ConsolePanel.LOG:
                        follow = offset == limit
                elif key in (curses.KEY_UP, ord("k"), curses.KEY_PPAGE, curses.KEY_HOME):
                    offset = 0 if key == curses.KEY_HOME else max(0, offset - (size if key == curses.KEY_PPAGE else 1))
                    follow = False
                continue

            watchdogs = [k for k in names if "container" not in services[k]
                         and services[k].get("profile") != infra.AUTH_PROVIDER_PROFILE]
            containers = [k for k in names if "container" in services[k]]
            providers = [k for k in names if services[k].get("profile") == infra.AUTH_PROVIDER_PROFILE]
            if loading:
                count = healthy = "?"
            else:
                count = sum(bool(states[key][0]) for key in watchdogs)
                healthy = sum(infra.container_ready(states[k]) for k in containers)
                healthy += sum(health.get(k) == infra.HEALTH_READY for k in providers)
            title = f" SLIME  INFRA {healthy}/{len(containers) + len(providers)}  DEV {count}/{len(watchdogs)}"
            if marked:
                title = f" 선택 {len(marked)}  " + title
            mode = "ON" if auto_refresh else "OFF"
            title = f" Space 자동 {mode}  [ ] {service_seconds:g}초  " + title
            if width >= 56:
                title += f"    {updated}"
                if width >= 74:
                    title += f"   {index + 1}/{len(tree)}행"
            if inspection and not loading:
                title = " 조회 중 ·" + title
            if save_failed:
                title = " 설정 저장 실패 " + title
            page = monitor_page(index, len(tree), height)
            page_label = f" {page.number}/{page.total}쪽"
            if page.total > 1:
                page_label += " p/n"
            title_line(page_label + title)
            wide = width >= 56
            name_width = 19 if width >= 50 else 11
            prefix = "    GROUP   " if width >= 74 else "   "
            header = prefix + f"{'SERVICE':{name_width}}  PORT  MODE   TCP"
            if width >= 74:
                header += "   OWN  HEALTH     PID"
            elif width >= 46:
                header += "   HEALTH"
            if width >= 80:
                header = "STEP " + header
            if width >= 100:
                header = header.ljust(90) + "REQUIRES"
            line(1, header.ljust(width - 1), curses.A_REVERSE | colors["title"])
            rows = page.size
            for i, (key, child) in enumerate(tree[page.start:page.stop], page.start):
                mark = ">" if i == index else " "
                port = services[key]["port"]
                members = groups[key]
                if child:
                    text = f" {mark} " + process_line(child, members, port, wide)
                    tone = JOB_SUCCESS_TONE if child.listener else None
                else:
                    arrow = ("▶" if key in folded else "▼") if len(members) > 1 else " "
                    if key not in states:
                        status = "...    ...   ...  ...        ..."
                        badge = "..."
                        tone = None
                    else:
                        state = states[key]
                        status = describe(state, services[key], targets.get(port), summary=True,
                                          health=health.get(key, "-"))
                        badge = state.health if isinstance(state, infra.Container) else health.get(key, "-")
                        if key == review_key and alarm:
                            tone = "error"
                        else:
                            tone = "warning" if key in health and health[key] != infra.HEALTH_READY else status_tone(state, services[key])
                    label = service_label(key, name_width)
                    if width >= 74:
                        text = f" {mark}{arrow} {services[key]['group']:7} {label:{name_width}} {port or '-':>5}  {status}"
                    else:
                        text = f" {mark}{arrow}{label:{name_width}} {port or '-':>5}  {status[:11]}"
                        if width >= 46:
                            text += f"  {badge}"
                if not child and key in marked:
                    text = "*" + text[1:]
                if width >= 80:
                    text = ("     " if child else f" {stages[key]:2}  ") + text
                if width >= 100 and not child:
                    text += " " * max(1, 90 - sum(map(cell_width, text)))
                    text += ",".join(service_label(dep, 19) for dep in services[key].get("requires", [])) or "-"
                style = colors[tone] if tone else 0
                if i == index:
                    text += " " * max(0, width - 1 - sum(map(cell_width, text)))
                    style = colors["title"] | curses.A_REVERSE | curses.A_BOLD
                y = 2 + i - page.start
                # 정상 행은 상태 열만 강조해 서비스명과 경고가 눈에 띄게 한다.
                highlight_status = not child and i != index and tone == JOB_SUCCESS_TONE
                line(y, text, 0 if highlight_status else style)
                if highlight_status:
                    status_column = header.index("MODE")
                    status_end = header.index("PID") if "PID" in header else width - 1
                    try:
                        screen.chgat(y, status_column, status_end - status_column, style)
                    except curses.error:
                        pass
            listener = targets.get(spec["port"])
            members = groups[name]
            pid_count = "조회 중" if name not in states else f"{len(members)}개"
            line(height - 7, f" {names.index(name) + 1}/{len(names)}  {name}   PID {pid_count}",
                 curses.A_BOLD | colors["title"])
            if "container" in spec:
                identity = "" if name not in states else states[name].identity[:12]
                summary = "조회 중" if name not in states else f"{states[name].phase}  {states[name].health}"
                line(height - 7, f" {service_label(name, 19)}  {summary}", curses.A_BOLD | colors["title"])
                line(height - 6, f" Compose  {spec['project']} / {spec['container']}  {identity}")
                users = infra.dependents(name, services)
                line(height - 5, " 연결 서비스  " + (", ".join(users) or "-"))
            elif selected:
                line(height - 6, f" {selected.role}  PID {selected.pid}  PPID {selected.parent}")
                line(height - 5, f" {selected.command}  " + (f"포트 {spec['port']} 수신" if selected.listener else ""))
            else:
                detail = infra.display_command(spec["restart"]) if spec.get("restart") else "종료 후 시작"
                if len(members) > 1:
                    detail = " · ".join(f"{m.role} {m.pid}" for m in members)
                if name in health:
                    line(height - 7, f" {name}  {health[name]}  PID {len(members)}개", colors["title"])
                line(height - 6, " 시작    " + infra.display_command(spec["command"]))
                line(height - 5, (" PID     " if len(members) > 1 else " 재시작  ") + detail)
            visible_count = page.stop - page.start
            if width >= 80 and rows - visible_count >= 3:
                line(2 + visible_count, " STEP 시작 순서 · 종료는 역순    ▶ PID 펼치기    PID 뒤 * 포트 수신", curses.A_DIM)
            if visible_count < rows:
                role = SERVICE_ROLES.get(name, spec["group"])
                caption = f" {role}  "
                line(height - 8, caption + "─" * max(0, width - 1 - sum(map(cell_width, caption))),
                     colors["title"] | curses.A_BOLD)
            if not selected:
                if name not in checked:
                    hint = f"조회 중 {len(checked)}/{len(names)}"
                elif "container" in spec:
                    hint = infra.next_step(name, services, states)
                else:
                    hint = next(dependency_lines(name, services, checked, health))
                    if health.get(name) == "AUTH MODE":
                        hint = "기존 API 실행 중 · api Setup과 재기동 필요"
                    elif health.get(name) == "MODE!":
                        hint = "Vite 모드 불일치 · frontend 재기동 필요"
                    elif not infra.active(states[name]):
                        reason, _ = infra.dependency_notice(name, START_KEY, services, checked, health)
                        hint = reason or hint + "  ·  s → y 시작"
                line(height - 4, f" i 전체 시작 {stages[name]}단계 · " + hint, colors["title"])
            if job:
                message = f"{job_label} 진행 중  {int(time.monotonic() - started)}초   l 로그"
            if cancel is not None and progress:
                message = progress[-1]
            style = colors["warning"] if pending else colors["title"] if job else message_style
            guide = " ↑↓ 이동 · 조회 후 조작 가능" if name not in checked else " ↑↓ 선택   ←→ 접기·펼치기   Enter 전환"
            if name in checked and len(members) <= 1 and not selected:
                guide = " ↑↓ 이동   PgUp/PgDn 페이지   Home/End 처음·끝" if wide else " ↑↓ 이동   m 선택   ? 도움말"
            line(height - 3, message or guide, curses.A_BOLD | (style if message else 0))
            if pending:
                prompt = " y 실행   그 외 취소"
                if pending[3]:
                    prompt = f" {pending[3]} · y 실행"
                elif selected and isinstance(pending[2], Process):
                    prompt = " y 종료 · 그 외 취소"
                    if spec.get("profile") == infra.ASSET_PROFILE:
                        prompt += " · 종료 발행 대기"
                    elif selected.listener:
                        prompt += " · 자동 재시작 가능"
                    else:
                        prompt += " · 자식 종료 가능"
                line(height - 2, prompt, curses.A_REVERSE | colors["warning"])
            elif not job:
                if selected:
                    controls = " x 개별 종료   ← 서비스로"
                elif marked:
                    controls = f" s 시작계획  x 종료계획  c 해제  ({len(marked)}개)"
                else:
                    controls = " s 시작  r 재시작  x 종료  u Setup"
                line(height - 2, controls, curses.A_DIM if name not in checked else 0)
            if cancel is not None:
                line(height - 2, " b 진행 보기  c 중단 요청")
            footer = service_footer(width, len(marked) == len(names), bool(job))
            line(height - 1, footer + " " * max(0, width - 1 - sum(map(cell_width, footer))),
                 curses.A_REVERSE | colors["title"])
            key = wait_for_input()
            if key in (-1, curses.KEY_RESIZE):
                continue
            if not pending and key in INTERVAL_STEPS:
                interval = adjust_interval(service_seconds, SERVICE_INTERVALS, INTERVAL_STEPS[key])
                if interval != service_seconds:
                    service_seconds = interval
                    if inspection is None:
                        refresh = time.monotonic() + service_seconds
                    persist_refresh()
                continue
            if not pending and key == ord(SPACE_KEY):
                auto_refresh = not auto_refresh
                persist_refresh()
                if auto_refresh and inspection is None:
                    refresh = 0
                continue
            if name not in states and not pending:
                if key == ord(SETUP_KEY) and not job:
                    panel, offset = ConsolePanel.SETUP, 0
                    continue
                if key == ord(QUIT_KEY) and not job:
                    return
                destination = navigation_index(key, index, len(tree), rows)
                if destination is not None:
                    selection = tree[destination]
                continue
            char = chr(key) if 0 <= key < 256 else ""
            if pending:
                action, expected, target, warning = pending
                pending = None
                message_style = 0
                message = "취소됨"
                if char == CONFIRM_KEY:
                    started = time.monotonic()
                    job_names = (name,)
                    job_label = "워크스페이스" if action == WORKSPACE_SETUP_KEY else name
                    job_label += " " + actions.get(action, "Setup")
                    if action == WORKSPACE_SETUP_KEY:
                        job = pool.submit(run_setup, logs, name, spec, action)
                        message = "Setup 실행 중"
                    elif action == INSTALL_MISSING_KEY:
                        job = pool.submit(install_missing, logs, services, name, expected)
                        message = "누락 항목 설치 중"
                    elif isinstance(target, Process):
                        job = pool.submit(stop_child, name, spec, expected, target)
                        message = f"{name} PID {target.pid} 종료 중"
                    else:
                        job = pool.submit(confirmed_action, services, name, action, expected, logs, target, warning)
                        message = f"{job_label} 중"
                continue
            if char == CANCEL_KEY and cancel is not None:
                cancel.set()
                progress.append("중단 요청 · 진행 중인 명령 완료 후 중단")
                continue
            if char == BATCH_PROGRESS_KEY and progress:
                panel, follow, offset = ConsolePanel.BATCH_PROGRESS, True, 0
                continue
            if not job and char in (MARK_ALL_KEY, CLEAR_MARKS_KEY):
                marked = set(names) if char == MARK_ALL_KEY and len(marked) < len(names) else set()
                message = ""
                continue
            if not job and marked and not selected and char in (START_KEY, STOP_KEY):
                open_plan(marked, char == STOP_KEY)
                continue
            if not job and char in (MARK_SERVICE_KEY, MARK_GROUP_KEY, BATCH_PLAN_KEY):
                if char == BATCH_PLAN_KEY:
                    if batch_request:
                        open_plan(*batch_request)
                elif selected:
                    message = "상위 서비스에서 일괄 작업을 선택하세요."
                elif char == MARK_SERVICE_KEY:
                    marked.symmetric_difference_update([name])
                elif char == MARK_GROUP_KEY:
                    marked = {k for k in names if services[k]["group"] == spec["group"]}
                continue
            requested_panel = requested_console_panel(char, job_running=bool(job))
            if requested_panel is not None:
                panel = requested_panel
                offset = tab = history = log_refresh = 0
                follow = log_auto_refresh if panel is ConsolePanel.LOG else True
                continue
            if char == QUIT_KEY and not job:
                return
            destination = navigation_index(key, index, len(tree), rows)
            if destination is not None:
                if not job:
                    message = ""
                selection = tree[destination]
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT, curses.KEY_ENTER, 10, 13):
                if len(members) > 1:
                    if key == curses.KEY_LEFT or (key != curses.KEY_RIGHT and name not in folded):
                        folded.add(name)
                        selection = (name, None)
                    else:
                        folded.discard(name)
                if not job:
                    message = ""
            elif char in actions and not job:
                if name not in checked:
                    continue
                message_style = colors["warning"]
                if selected:
                    if char != STOP_KEY:
                        message = "시작·재시작은 상위 서비스에서 실행하세요."
                    elif not selected.start or selected.pid in (1, os.getpid()):
                        message = "PID를 확인할 수 없어 종료하지 않습니다."
                    else:
                        pending = char, states[name], selected, ""
                        message = f"PID {selected.pid} {selected.role} 개별 종료? [y/N]"
                    continue
                reason, warning = infra.dependency_notice(name, char, services, checked, health)
                message = reason or unavailable(char, states[name], spec, listener)
                if message:
                    continue
                pending = char, states[name], listener, warning
                message = f"{name} {actions[char]}? [y/N]"
                if spec.get("profile") == infra.ASSET_PROFILE:
                    note = {STOP_KEY: "종료 발행", START_KEY: "원장 동기화", RESTART_KEY: "발행 후 동기화"}
                    message = f"{name} {actions[char]} · {note[char]}? [y/N]"
                if warning:
                    message = f"{name} {actions[char]}? {warning} [y/N]"
                if char == STOP_KEY and "container" not in spec and not states[name][1] and listener:
                    verb = "종료 발행" if spec.get("profile") == infra.ASSET_PROFILE else "종료"
                    message = f"외부 {verb} :{spec['port']} PID {listener.pid} {listener.command} [y/N]"


def main(root, status, repositories, *, review_api_option=None):
    try:
        services = load(root)
        if review_api_option:
            configure_review_api(services, review_api_option)
        if status:
            print("GROUP   SERVICE      PORT  MODE   TCP   OWN  PID (* 수신) / HEALTH")
            states, targets, health = inspect_services(services)
            for name in monitor_names(services):
                state = states[name]
                spec = services[name]
                port = spec["port"]
                listener = targets.get(port)
                status = status_text(state, spec, listener)
                print(f"{spec['group']:7} {name:11} {port or '-':>5}  {status}  {health.get(name, '')}".rstrip())
                members = service_processes(name, spec, state, listener)
                if len(members) > 1:
                    for child in members:
                        print("  " + process_line(child, members, port))
            return 0
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError("대화형 터미널에서 실행하세요")
        logs = root / ".dev-tui"
        logs.mkdir(mode=0o700, exist_ok=True)
        with (logs / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            curses.wrapper(console, services, logs, repositories)
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError, curses.error) as error:
        print(error, file=sys.stderr)
        return 1
