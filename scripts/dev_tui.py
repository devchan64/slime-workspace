"""Linux development watchdog console."""
import curses
import fcntl
import os
from pathlib import Path
import re
import shlex
import signal
import socket
import subprocess
import sys
import time
import unicodedata
from threading import Thread
from concurrent.futures import ThreadPoolExecutor

import yaml


def asset_profile():
    return dict(cwd="slime-assets", port=8791,
                command=["./scripts/asset.sh", "dev", "start"],
                setup=["./scripts/asset.sh", "dev", "setup"],
                watch="asset_service.api:ASSET_INTERNAL_API_APP",
                flags=["-m", "uvicorn"])


def load(root):
    path = root / "dev.local.yaml"
    services = yaml.safe_load(path.read_text())["services"] if path.exists() else {
        "frontend": dict(cwd="slime-frontend", command=["npm", "run", "dev", "--", "--mode", "community"],
                         setup=["npm", "ci"], watch="vite", port=8080)
    }
    if not path.exists() and (root / "slime-assets/scripts/asset.sh").is_file():
        services["assets"] = {"profile": "assets"}
    if not isinstance(services, dict) or not services:
        raise ValueError("services 목록을 확인하세요")
    for name, spec in services.items():
        if not isinstance(spec, dict):
            raise ValueError(f"{name} 서비스 설정 오류")
        if spec.get("profile") == "assets":
            services[name] = spec = {**asset_profile(), **spec}
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError("서비스 이름 오류")
        for key in ("command", "flags", "restart", "setup"):
            values = spec.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
                raise ValueError(f"{name}.{key} 명령 배열 오류")
        if not spec["command"] or not spec["watch"] or not 0 < spec["port"] < 65536:
            raise ValueError(name)
        spec["cwd"] = (root / spec["cwd"]).resolve()
        if not spec["cwd"].is_relative_to(root):
            raise ValueError("작업공간 밖 경로")
        spec["pidfile"] = root / ".dev-tui" / (name + ".pid")
        spec["tag"] = f"{root}/{name}"
    return services


def matches(spec, argv):
    # Match the interpreter's script, including node_modules/.bin/vite.
    script = spec["watch"]
    return any(arg == script or arg.endswith("/" + script) for arg in argv[:6]) and all(
        flag in argv for flag in spec.get("flags", [])
    )


def processes(services):
    result = {name: (set(), set()) for name in services}
    leaders = {}
    for name, spec in services.items():
        try:
            leaders[name] = int(spec["pidfile"].read_text())
        except (OSError, ValueError):
            continue
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            cwd = proc.joinpath("cwd").readlink()
            pid = int(proc.name)
            argv = os.fsdecode((proc / "cmdline").read_bytes()).split("\0")
            for name, spec in services.items():
                if cwd != spec["cwd"]:
                    continue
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
    return {name: (watch, owners, listening(services[name]["port"]))
            for name, (watch, owners) in processes(services).items()}


def describe(state, spec=None):
    watch, owners, opened = state
    mode = "DEV" if watch else "WAIT" if owners else "OTHER" if opened else "OFF"
    if watch and spec and spec.get("profile") == "assets":
        mode = "API"
    pids = ",".join(map(str, sorted(watch))) or "-"
    return f"{mode:6} {'OPEN' if opened else '----'}  {'TUI' if owners else '---'}  {pids}"


def perform(name, spec, action, expected, logs):
    def current():
        return snapshot({name: spec})[name]

    watch, owners, opened = current()
    if (watch, owners, opened) != expected:
        raise ValueError("상태 변경됨. 다시 선택하세요")
    with (logs / (name + ".log")).open("ab") as log:
        io = dict(cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=log,
                  stderr=subprocess.STDOUT, start_new_session=True)
        if action == "r" and spec.get("restart"):
            subprocess.run(spec["restart"], check=True, timeout=120, **io)
            return "재시작 명령 완료"
        if action in ("r", "x"):
            if len(owners) != 1:
                raise ValueError("TUI가 시작한 서비스만 종료 가능")
            pid = next(iter(owners))
            split_backend = spec["watch"] == "scripts/dev_server.py" and any(
                flag in spec.get("flags", []) for flag in ("--api-only", "--content-only"))
            if spec.get("profile") == "assets" or split_backend:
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
            if action == "x":
                return "종료됨"
        watch, owners, opened = current()
        if watch or owners or opened:
            raise ValueError("이미 실행 중이거나 포트 사용 중")
        child = subprocess.Popen(spec["command"], env=dict(os.environ, SLIME_DEV_TUI=spec["tag"]), **io)
        Thread(target=child.wait, daemon=True).start()
        spec["pidfile"].write_text(str(child.pid))
        time.sleep(.4)
        if child.returncode is not None:
            raise ValueError(f"실행기 종료 ({child.returncode}). 로그 확인 필요")
        return f"실행기 시작 PID {child.pid}"


def help_lines(name, spec, width):
    restart = shlex.join(spec["restart"]) if spec.get("restart") else "TUI 실행 그룹 종료 후 다시 시작"
    entries = [
        "조작",
        "  l 로그 보기    Tab 로그 전환    End 최신 로그 따라가기",
        "  PgUp/PgDn 페이지 이동    Esc 또는 q 목록 복귀",
        "  u Setup 열기    w 저장소 준비    d 선택 서비스 준비",
        "  ↑/↓ 또는 k/j  서비스 선택    Space  즉시 갱신 (기본 2초)",
        "  s 시작    r 재시작    x 종료    y 확인    다른 키 취소",
        "  q 목록에서 화면만 닫기 (서비스 유지)",
        "",
        "상태",
        "  DEV    워치독 감지. PID는 감시 프로세스 번호",
        "  WAIT   TUI 실행기만 감지. 오래 걸리면 로그 확인",
        "  OTHER  포트만 열림. 기존 프로세스 확인 후 시작",
        "  OFF    실행기와 워치독 미감지, 포트 닫힘",
        "  OPEN   TCP 연결 성공. 앱 준비 상태는 별도 확인",
        "  OWN이 TUI인 경우에만 종료와 기본 재시작 가능",
        "",
        f"{name}  /  127.0.0.1:{spec['port']}",
        "  감시  " + shlex.join([spec["watch"], *spec.get("flags", [])]),
        "  시작  " + shlex.join(spec["command"]),
        "  재시작  " + restart,
        f"  로그  tail -f .dev-tui/{name}.log",
        "  설정  dev.local.yaml 수정 후 TUI 다시 열기",
    ]
    if spec.get("restart"):
        entries.append("  사용자 지정 재시작은 소유 여부와 관계없이 실행됩니다.")
    if spec.get("profile") == "assets":
        entries[0:0] = ["API  에셋 API 감지 · DB 변경 및 전달 상태 감시",
                        "파일 전달에는 게이트웨이가 필요합니다.",
                        "종료 발행을 최대 60초 기다립니다. DB는 계속 실행됩니다.", ""]
    yield from wrap_rows(entries, width)


def wrap_rows(entries, width):
    for entry in entries:
        row, used = "", 0
        for char in entry:
            cells = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
            if used + cells > width and row:
                yield row
                row, used = "", 0
            row += char
            used += cells
        yield row


def run_setup(logs, name, spec, target):
    root = logs.parent
    if target == "w":
        command = [sys.executable, "-u", "scripts/workspace.py", "setup"]
        cwd, filename = root, "workspace.setup.log"
    else:
        if spec.get("profile") == "assets" and any(snapshot({name: spec})[name]):
            raise ValueError("에셋 API와 실행기를 먼저 종료하세요.")
        command = spec["setup"]
        cwd, filename = spec["cwd"], f"{name}.service-setup.log"
    with (logs / filename).open("ab") as log:
        log.write(f"\n{time.ctime()}  {shlex.join(command)}\n".encode())
        log.flush()
        result = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    outcome = "완료" if result.returncode == 0 else f"실패 ({result.returncode})"
    return f"{outcome}  .dev-tui/{filename}"


def setup_lines(root, repositories, name, spec):
    yield "w  워크스페이스 저장소 검사 및 누락분 복제"
    for repo in repositories:
        path = root / repo
        label = "검사" if path.exists() or path.is_symlink() else "복제"
        yield f"   {label}  {repo}"
    yield ""
    yield f"d  {name} 개발 환경 준비"
    yield "   " + (shlex.join(spec["setup"]) if spec.get("setup") else "setup 명령 미등록")
    if spec.get("profile") == "assets":
        yield "   최초 설치는 slime-assets에서 ./scripts/asset.sh dev install"
    yield "   의존성 또는 DB가 변경될 수 있습니다. 관련 서비스를 종료하세요."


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


def unavailable(action, state, spec):
    watch, owners, opened = state
    if action == "s":
        if watch or owners:
            return "이미 실행 중입니다."
        if opened:
            return f"포트 {spec['port']} 사용 중. 기존 서비스를 확인하세요."
    elif not owners and not (action == "r" and spec.get("restart")):
        return "TUI가 시작한 서비스만 제어할 수 있습니다."
    return ""


TONES = {"title": curses.COLOR_CYAN, "ok": curses.COLOR_GREEN,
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


def status_tone(state):
    watch, owners, opened = state
    if watch and opened:
        return "ok"
    if watch or owners or opened:
        return "warning"
    return None


def status_text(state, spec):
    value = describe(state, spec)
    tone = status_tone(state)
    if not tone or not sys.stdout.isatty() or not colors_enabled():
        return value
    code = 32 if tone == "ok" else 33
    return f"\033[{code}m{value}\033[0m"


def console(screen, services, logs, repositories=()):
    colors = palette()
    message_style = 0
    screen.timeout(200)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    names = list(services)
    index = 0
    pending = job = None
    panel = None
    offset = tab = 0
    follow = True
    lines_cache = []
    log_width = 0
    job_label = ""
    log_refresh = 0
    message = ""
    refresh = 0
    actions = {"s": "시작", "r": "재시작", "x": "종료"}
    with ThreadPoolExecutor(1) as pool:
        while True:
            if job and job.done():
                try:
                    result = job.result()
                    message_style = colors["error" if result.startswith("실패") else "ok"]
                    message = f"{job_label}  {result}"
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    message_style = colors["error"]
                    message = f"{job_label}  {error}"
                job = None
                refresh = 0
            if time.monotonic() >= refresh:
                states = snapshot(services)
                updated = time.strftime("%H:%M:%S")
                refresh = time.monotonic() + 2
            name = names[index]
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

            if height < 10 or width < 36:
                line(0, "최소 36열 × 10행 필요")
                line(1, "q 닫기")
                if screen.getch() == ord("q") and not job:
                    return
                continue

            if panel:
                size = height - 3
                footer = " Esc/q 닫기  ↑↓ 이동  PgUp/PgDn 페이지"
                if panel == "Setup":
                    lines = list(wrap_rows(setup_lines(logs.parent, repositories, name, spec), width - 1))
                    footer = " w 저장소  " + ("d 서비스  " if spec.get("setup") else "") + "Esc 닫기  ↑↓"
                elif panel == "로그":
                    filename = (f"{name}.log", f"{name}.service-setup.log", "workspace.setup.log")[tab]
                    if time.monotonic() >= log_refresh or log_width != width:
                        lines_cache = list(wrap_rows(log_tail(logs / filename), width - 1))
                        log_width = width
                        log_refresh = time.monotonic() + 1
                    lines = lines_cache
                    footer = " Tab 전환  End 최신  Esc 닫기  ↑↓"
                    if follow:
                        offset = max(0, len(lines) - size)
                else:
                    lines = list(help_lines(name, spec, width - 1))
                limit = max(0, len(lines) - size)
                offset = min(offset, limit)
                label = filename if panel == "로그" else name
                line(0, f" {panel}  /  {label}   {offset + 1}–{min(offset + size, len(lines))}/{len(lines)}", curses.A_BOLD | colors["title"])
                for y, row in enumerate(lines[offset:offset + size], 2):
                    style = 0
                    if panel == "로그" and re.search(r"\b(error|failed|fatal|exception)\b|실패|오류", row, re.I):
                        style = colors["error"] | curses.A_BOLD
                    elif panel == "로그" and re.search(r"\b(warn|warning)\b|경고", row, re.I):
                        style = colors["warning"]
                    line(y, row, style)
                line(height - 1, footer, curses.A_REVERSE | colors["title"])
                key = screen.getch()
                if panel == "Setup" and (key == ord("w") or (key == ord("d") and spec.get("setup"))):
                    target = "워크스페이스" if key == ord("w") else name
                    pending = chr(key), None
                    message = f"{target} Setup 실행? [y/N]"
                    panel = None
                elif key in (27, ord("q"), ord("?"), ord("h")):
                    panel = None
                elif panel == "로그" and key == 9:
                    tab = (tab + 1) % 3
                    follow, log_refresh = True, 0
                elif key in (curses.KEY_DOWN, ord("j"), curses.KEY_NPAGE, curses.KEY_END):
                    offset = limit if key == curses.KEY_END else min(limit, offset + (size if key == curses.KEY_NPAGE else 1))
                    follow = offset == limit
                elif key in (curses.KEY_UP, ord("k"), curses.KEY_PPAGE, curses.KEY_HOME):
                    offset = 0 if key == curses.KEY_HOME else max(0, offset - (size if key == curses.KEY_PPAGE else 1))
                    follow = False
                continue

            watchdogs = [key for key in names if services[key].get("profile") != "assets"]
            count = sum(bool(states[key][0]) for key in watchdogs)
            line(0, f" SLIME   DEV {count}/{len(watchdogs)}   {updated}   2s", curses.A_BOLD | colors["title"])
            wide = width >= 56
            line(1, "   SERVICE            PORT  MODE   TCP   OWN  PID" if wide else "   SERVICE      PORT  MODE   TCP", colors["title"])
            rows = max(1, height - 9)
            start = index // rows * rows
            for i, key in enumerate(names[start:start + rows], start):
                mark = ">" if i == index else " "
                length = 17 if wide else 11
                status = describe(states[key], services[key])
                if not wide:
                    status = status[:11]
                tone = status_tone(states[key])
                style = colors[tone] if tone else 0
                if i == index:
                    style |= curses.A_REVERSE | curses.A_BOLD
                line(2 + i - start, f" {mark} {key[:length]:{length}} {services[key]['port']:5}  {status}", style)
            detail = shlex.join(spec["restart"]) if spec.get("restart") else "종료 후 시작"
            line(height - 7, f" {index + 1}/{len(names)}  {name}   {describe(states[name], spec)}", curses.A_BOLD | colors["title"])
            line(height - 6, " 시작    " + shlex.join(spec["command"]))
            line(height - 5, " 재시작  " + detail)
            if job:
                message = f"{job_label} 진행 중  {int(time.monotonic() - started)}초   l 로그"
            style = colors["warning"] if pending else colors["title"] if job else message_style
            line(height - 3, message or " ↑↓ 서비스 선택   2초마다 상태 갱신", curses.A_BOLD | (style if message else 0))
            if pending:
                line(height - 2, " y 실행   그 외 취소", curses.A_REVERSE | colors["warning"])
            elif not job:
                line(height - 2, " s 시작  r 재시작  x 종료  u Setup")
            footer = " ? 도움말  l 로그" + ("" if job else "  q 닫기")
            line(height - 1, footer + ("  Space 새로고침" if wide else ""), curses.A_REVERSE | colors["title"])
            key = screen.getch()
            if key in (-1, curses.KEY_RESIZE):
                continue
            char = chr(key) if 0 <= key < 256 else ""
            if pending:
                action, expected = pending
                pending = None
                message_style = 0
                message = "취소됨"
                if char == "y":
                    started = time.monotonic()
                    job_label = "워크스페이스" if action == "w" else name
                    job_label += " " + actions.get(action, "Setup")
                    if action in ("w", "d"):
                        job = pool.submit(run_setup, logs, name, spec, action)
                        message = "Setup 실행 중"
                    else:
                        job = pool.submit(perform, name, spec, action, expected, logs)
                        message = f"{name} {actions[action]} 중"
                continue
            if char in ("?", "h", "l") or (char == "u" and not job):
                panel = {"u": "Setup", "l": "로그"}.get(char, "도움말")
                offset = tab = log_refresh = 0
                follow = True
                continue
            if char == "q" and not job:
                return
            if key in (curses.KEY_UP, ord("k"), curses.KEY_DOWN, ord("j")):
                if not job:
                    message = ""
                index = (index + (-1 if key in (curses.KEY_UP, ord("k")) else 1)) % len(names)
            elif char in actions and not job:
                message_style = colors["warning"]
                message = unavailable(char, states[name], spec)
                if message:
                    continue
                pending = char, states[name]
                message = f"{name} {actions[char]}? [y/N]"
                if spec.get("profile") == "assets":
                    note = {"x": "종료 발행", "s": "원장 동기화", "r": "발행 후 동기화"}
                    message = f"{name} {actions[char]} · {note[char]}? [y/N]"
            elif char == " ":
                refresh = 0


def main(root, status, repositories):
    try:
        services = load(root)
        if status:
            print("SERVICE            PORT  MODE   TCP   OWN  PID")
            for name, state in snapshot(services).items():
                print(f"{name:17} {services[name]['port']:5}  {status_text(state, services[name])}")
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
