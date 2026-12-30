import sys
import tempfile
import unittest
from pathlib import Path

import yaml
from scripts import dev_tui as dev


class ConsoleTest(unittest.TestCase):
    def test_local_login_can_start_without_game_processes(self):
        services = {
            "api": dict(profile="game-api", command=list(dev.LOCAL_API_LAUNCHER), auth_ready="/v1/auth/local/ready",
                        requires=["game-db", "cognito"]),
            "cognito": {}, "game-db": {},
            "frontend": dict(auth_ready="/v1/auth/local/ready", requires=["api", "cognito"]),
        }
        dev.separate_local_login(services)
        self.assertEqual(services["auth"]["port"], 18766)
        self.assertEqual(services["auth"]["requires"], ["game-db", "cognito"])
        self.assertEqual(services["auth"]["healthcheck"], "/v1/auth/local/ready")
        self.assertNotIn("auth_ready", services["api"])
        self.assertEqual(services["api"]["requires"], ["game-db"])
        self.assertEqual(services["frontend"]["requires"], ["auth"])
        related = dev.infra.action_services("api", dev.infra.SETUP_AUTH, services)
        self.assertEqual(set(related), {"api", "auth", "cognito", "game-db"})
        states = {name: (set(), set(), False) for name in related}
        states["auth"] = ({1}, {1}, True)
        reason, _ = dev.infra.dependency_notice("api", dev.infra.SETUP_AUTH, services, states)
        self.assertIn("로그인 API", reason)
        public = {"api": dict(command=["bash", "scripts/dev_game.sh", "api"])}
        dev.separate_local_login(public)
        self.assertNotIn("auth", public)


    def test_monitor_order_does_not_reorder_startup_input(self):
        services = {
            "community": {"group": "SOCIAL"}, "gui": {"group": "TOOL"},
            "frontend": {"group": "CLIENT"}, "api": {"group": "SERVER"},
            "game-db": {"group": "INFRA"}, "auth": {"group": "SERVER"},
            "extra": {"group": "LOCAL"},
        }
        original = list(services)
        expected = ["game-db", "auth", "api", "frontend", "community", "gui", "extra"]
        self.assertEqual(dev.monitor_names(services), expected)
        self.assertEqual(dev.monitor_names(dict(reversed(services.items()))), expected)
        self.assertEqual(list(services), original)

    def test_monitor_pages_preserve_selection_and_cover_every_row(self):
        for height in (10, 12, 16, 25, 60):
            for count in (1, 3, 7, 14, 40):
                pages = [dev.monitor_page(i, count, height) for i in range(count)]
                self.assertEqual([i for page in dict.fromkeys(pages) for i in range(page.start, page.stop)],
                                 list(range(count)))
                for index, page in enumerate(pages):
                    self.assertTrue(page.start <= index < page.stop <= count)
                    self.assertEqual(page.total, pages[-1].number)
                    self.assertLessEqual(page.stop - page.start, height - 9)
                    for key, step in ((dev.curses.KEY_PPAGE, -1), (ord("p"), -1),
                                      (dev.curses.KEY_NPAGE, 1), (ord("n"), 1)):
                        target = dev.navigation_index(key, index, count, page.size)
                        self.assertEqual(pages[target].number, min(page.total, max(1, page.number + step)))
                        if page.number == pages[target].number:
                            self.assertEqual(target, index)

    def test_monitor_screen_keeps_marks_and_selection_across_pages_and_resize(self):
        from unittest.mock import Mock, patch

        services = {f"svc{i}": self.spec for i in range(10)}
        states = {name: (set(), set(), False) for name in services}
        screen = Mock()
        screen.getmaxyx.return_value = (13, 90)
        frame = {}
        screen.erase.side_effect = frame.clear
        screen.addnstr.side_effect = lambda y, x, text, *args: frame.update({y: text})
        steps = iter([
            ("1/3쪽", 2, "svc0", ord("m")),
            ("1/3쪽", 2, "svc0", ord("n")),
            ("2/3쪽", 2, "svc4", dev.curses.KEY_NPAGE),
            ("3/3쪽", 2, "svc8", ord("n")),
            ("3/3쪽", 2, "svc8", dev.curses.KEY_RESIZE),
            ("2/2쪽", 4, "svc8", ord("p")),
            ("1/2쪽", 4, "svc2", ord("q")),
        ])

        def read():
            if "조회 중" in frame[screen.getmaxyx.return_value[0] - 7]:
                return -1
            label, row, service, key = next(steps)
            self.assertIn(label, frame[0])
            self.assertIn(service, frame[row])
            self.assertIn(">", frame[row])
            if key != ord("m"):
                self.assertIn("선택 1", frame[0])
            if key == dev.curses.KEY_RESIZE:
                screen.getmaxyx.return_value = (15, 90)
            return key

        screen.getch.side_effect = read
        with patch.object(dev, "inspect_services", return_value=(states, {}, {})):
            dev.console(screen, services, self.logs)
        self.assertIsNone(next(steps, None))

    def test_community_does_not_start_or_stop_game_services(self):
        root = self.logs.parent
        config = {"services": {name: {"profile": name} for name in ("community", "game-db")}}
        config["services"]["api"] = {"profile": "game-api"}
        (root / "dev.local.yaml").write_text(yaml.safe_dump(config))
        services = dev.load(root)
        self.assertEqual(dev.infra.batch_steps(services, "community"), (("community",),))
        self.assertEqual(dev.infra.batch_steps(services, ["game-db", "api"], stop=True),
                         (("api",), ("game-db",)))
        self.assertNotEqual(services["api"]["group"], services["community"]["group"])
        self.assertTrue(dev.matches(services["community"], services["community"]["command"]))
        self.assertIn("operations.development:create_app", services["community"]["command"])
        self.assertTrue(dev.matches(services["community"], ["python", "-m", "uvicorn", "backend.app:create_app"]))

    def test_panel_access_depends_on_service_state_not_title(self):
        self.assertEqual(set(dev.PANEL_TITLES), set(dev.ConsolePanel))
        for running in (True, False):
            with self.subTest(running=running):
                expected = None if running else dev.ConsolePanel.SETUP
                self.assertIs(dev.requested_console_panel("u", job_running=running), expected)
                self.assertIs(dev.requested_console_panel("l", job_running=running), dev.ConsolePanel.LOG)
                self.assertIsNone(dev.requested_console_panel("q", job_running=running))

    def test_setup_status_uses_exit_code_even_when_wording_changes(self):
        self.assertEqual(dev.completed_job_message(dev.SetupResult(3, "중단")), ("error", "중단"))
        self.assertEqual(dev.completed_job_message(dev.SetupResult(0, "실패 없음")), ("ok", "실패 없음"))
        self.assertEqual(dev.completed_job_message("종료 확인"), ("ok", "종료 확인"))

    def test_database_domain_labels(self):
        self.assertEqual(dev.service_label("postgres", 19), "content-db-postgres")
        self.assertEqual(dev.service_label("redis", 19), "content-db-redis")
        self.assertEqual(dev.service_label("game-db", 19), "game-db-postgres")
        self.assertEqual(dev.service_label("asset-db", 19), "asset-db-postgres")
        self.assertEqual(dev.service_label("postgres", 11), "postgres")
        self.assertEqual(dev.service_label("worker", 19), "worker")

    def test_footer_fits_terminal_and_tracks_selection(self):
        for width in (36, 44, 55, 56, 72, 83, 100):
            for marked in (True, False):
                footer = dev.service_footer(width, marked, False)
                self.assertLess(sum(map(dev.cell_width, footer)), width)
                self.assertIn("전체해제" if marked else "전체선택", footer)
                self.assertIn("q", footer)
        self.assertNotIn("전체선택", dev.service_footer(84, False, True))


    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.logs = root / ".dev-tui"
        self.logs.mkdir()
        (root / "watch.py").write_text("import time; time.sleep(30)")
        service = dict(command=[sys.executable, "watch.py", "--watch"],
                       cwd=".", watch="watch.py", flags=["--watch"], port=59997)
        (root / "dev.local.yaml").write_text(yaml.safe_dump(dict(services=dict(test=service))))
        self.services = dev.load(root)
        self.spec = self.services["test"]

    def test_review_http_success_reports_build_failure_without_blocking_start(self):
        from unittest.mock import Mock, patch

        spec = dict(self.spec, healthcheck="/management/review-health")
        process = Mock()
        process.result.return_value = {"review": ({123}, {123})}
        listeners = Mock()
        listeners.result.return_value = {}
        with patch.object(dev, "listening", return_value=True), patch.object(dev.infra, "HTTPConnection") as http:
            response = http.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            for raw, expected in (
                (b'{"state":"failed","exitCode":1}', "FAILED"),
                (b'{"state":"waiting"}', "WAITING"),
                (b'{"state":"building","missingLabels":0}', "BUILDING"),
                (b'{"state":"building","missingLabels":2}', "LABELS 2"),
                (b'{"state":"ready","missingLabels":2}', "LABELS 2"),
                (b'{"state":"ready","missingLabels":0}', "READY"),
                (b'{"state":"ready","missingLabels":false}', "BAD STATUS"),
                (b'{"state":"unknown"}', "BAD STATUS"),
                (b'broken', "BAD STATUS"),
            ):
                with self.subTest(raw=raw):
                    response.read.return_value = raw
                    state, _, detail = dev.inspect_host("review", spec, process, listeners)
                    self.assertEqual(detail, expected)
                    self.assertTrue(dev.infra.probe(spec, state).ready)
            response.status = 503
            self.assertEqual(dev.inspect_host("review", spec, process, listeners)[2], "HTTP 503")
            http.return_value.request.side_effect = TimeoutError
            self.assertEqual(dev.inspect_host("review", spec, process, listeners)[2], "NO REPLY")

    def test_review_alarm_stays_through_retry_until_clean_publication(self):
        from unittest.mock import patch

        with patch.object(dev.curses, "beep") as beep:
            alarm = ""
            for detail in ("WAITING", "BUILDING", "READY"):
                self.assertFalse(dev.update_review_alarm(alarm, detail))
            beep.assert_not_called()
            for detail in ("FAILED", "FAILED", "BUILDING", "FAILED"):
                alarm = dev.update_review_alarm(alarm, detail)
                self.assertIn("빌드 실패", alarm)
            beep.assert_called_once()
            alarm = dev.update_review_alarm(alarm, "READY")
            self.assertFalse(alarm)
            alarm = dev.update_review_alarm(alarm, "LABELS 2")
            self.assertIn("라벨 누락 2건", alarm)
            self.assertIn("3건", dev.update_review_alarm(alarm, "LABELS 3"))
            self.assertEqual(beep.call_count, 2)
            self.assertFalse(dev.update_review_alarm(alarm, None))

    def test_review_alert_visible_in_header_with_different_service_selected(self):
        from unittest.mock import Mock, patch
        import time

        services = {"gui": self.spec, "review": dict(self.spec, port=8786, healthcheck="/management/review-health")}
        screen = Mock()
        screen.getmaxyx.return_value = (16, 80)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        deadline = time.monotonic() + 2

        def read():
            if "검수 빌드 실패" in rows.get(0, ""):
                return ord("q")
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.005)
            return -1

        screen.getch.side_effect = read
        states = dict.fromkeys(services, ({123}, {123}, True))
        result = states, {}, {"gui": "READY", "review": "FAILED"}, dict.fromkeys(services, ())
        with patch.object(dev, "inspect_tree", return_value=result), patch.object(dev.curses, "beep") as beep:
            dev.console(screen, services, self.logs)
        self.assertIn("FAILED", rows[3])
        beep.assert_called_once()

    def test_service_list_visible_before_first_inspection(self):
        from unittest.mock import Mock, patch

        screen = Mock()
        screen.getmaxyx.return_value = (10, 36)
        screen.getch.return_value = ord("q")

        def inspect(services, report):
            screen.refresh.assert_called_once()
            row = next(c.args[2] for c in screen.addnstr.call_args_list if c.args[0] == 2)
            self.assertEqual(row.split()[:3], [">", "test", "59997"])
            return {"test": (set(), set(), False)}, {}, {}

        with patch.object(dev, "inspect_services", side_effect=inspect):
            dev.console(screen, self.services, self.logs)

    def test_initial_layout_matches_loaded_list(self):
        from unittest.mock import Mock, patch

        for width in (36, 60, 80, 110):
            with self.subTest(width=width):
                frames = []
                screen = Mock()
                screen.getmaxyx.return_value = (12, width)
                screen.erase.side_effect = lambda: frames.append({})
                screen.addnstr.side_effect = lambda y, x, text, *args: frames[-1].update({y: text})
                screen.getch.return_value = ord("q")
                states = {"test": (set(), set(), False)}
                with patch.object(dev, "inspect_services", return_value=(states, {}, {})):
                    dev.console(screen, self.services, self.logs)
                first, last = frames[0], frames[-1]
                self.assertIn("조회 중", first[5])
                self.assertNotIn("조회 중", last[5])
                self.assertEqual(first.keys(), last.keys())
                for row in (1, 6, 7, 10, 11):
                    self.assertEqual(first[row], last[row])
                for value in ("test", "59997", ">"):
                    self.assertEqual(first[2].index(value), last[2].index(value))

    def test_initial_navigation_keeps_selection_and_ignores_actions(self):
        from threading import Event
        from unittest.mock import Mock, patch

        services = {f"svc{i}": self.spec for i in range(12)}
        screen = Mock()
        screen.getmaxyx.return_value = (16, 60)
        release = Event()
        keys = iter([dev.curses.KEY_END, dev.curses.KEY_HOME, dev.curses.KEY_NPAGE,
                     ord("k"), dev.curses.KEY_DOWN, ord("r"), ord("y")])
        selections = []

        def inspect(_, report):
            self.assertTrue(release.wait(3))
            return {name: (set(), set(), False) for name in services}, {}, {}

        def read():
            detail = next(c.args[2] for c in reversed(screen.addnstr.call_args_list) if c.args[0] == 9)
            if "조회 중" not in detail:
                self.assertIn("8/12  svc7", detail)
                return ord("q")
            if release.is_set():
                return -1
            selections.append(detail.split()[1])
            key = next(keys, -1)
            if key == -1:
                release.set()
            return key

        screen.getch.side_effect = read
        with patch.object(dev, "inspect_services", side_effect=inspect), patch.object(dev, "confirmed_action") as action:
            dev.console(screen, services, self.logs)
        self.assertEqual(selections, ["svc0", "svc11", "svc0", "svc7", "svc6", "svc7", "svc7", "svc7"])
        self.assertTrue(any("8/12  svc7" in call.args[2] for call in screen.addnstr.call_args_list))
        action.assert_not_called()

    def test_fast_row_visible_while_docker_and_first_probe_pending(self):
        from threading import Event
        from unittest.mock import Mock, patch
        import time

        services = self.infrastructure()
        services = {"redis": services["redis"], "api": dict(self.spec), "assets": dict(self.spec, port=59998)}
        services["assets"]["healthcheck"] = "/fast"
        services["api"]["healthcheck"] = "/slow"
        release = Event()
        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        deadline = time.monotonic() + 3

        def docker_rows():
            self.assertTrue(release.wait(4))
            return []

        def probe(spec, state):
            if spec["healthcheck"] == "/slow":
                self.assertTrue(release.wait(4))
            return Mock(detail="READY")

        def read():
            if time.monotonic() > deadline:
                release.set()
                self.fail("조회 결과가 화면에 표시되지 않았습니다.")
            if not release.is_set() and "READY" in rows[4]:
                self.assertIn("...", rows[2])
                self.assertIn("...", rows[3])
                self.assertIn("assets", rows[4])
                release.set()
            if release.is_set() and "READY" in rows[3] and "..." not in rows[2]:
                return ord("q")
            time.sleep(.002)
            return -1

        screen.getch.side_effect = read
        with (
            patch.object(dev, "processes", return_value=dict.fromkeys(services, ({123}, set()))) as processes,
            patch.object(dev, "listening", return_value=True),
            patch.object(dev, "listeners", return_value={}) as listeners,
            patch.object(dev.infra, "docker_rows", side_effect=docker_rows) as docker,
            patch.object(dev.infra, "probe", side_effect=probe),
        ):
            dev.console(screen, services, self.logs)
        for query in (processes, listeners, docker):
            query.assert_called_once()

    def test_ready_service_can_start_during_unrelated_docker_query(self):
        from threading import Event
        from unittest.mock import Mock, patch
        import time

        services = {"test": self.spec, "redis": self.infrastructure()["redis"]}
        off = (set(), set(), False)
        release = Event()
        executed = Event()
        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        target = dev.monitor_names(services).index("test")
        keys = iter("j" * target + "iqsy")
        deadline = time.monotonic() + 3

        def docker_rows():
            self.assertTrue(release.wait(4))
            return []

        def perform(*args):
            self.assertFalse(release.is_set())
            self.assertEqual(args[:4], ("test", self.spec, "s", off))
            executed.set()
            return "시작 완료"

        def read():
            if time.monotonic() > deadline:
                release.set()
                self.fail("다른 서비스의 조회가 끝나기 전에 시작할 수 없습니다.")
            if executed.is_set() and "시작 완료" in rows[15]:
                release.set()
                return ord("q")
            if "OFF" in rows[2 + target] or "의존성" in rows[0]:
                key = next(keys, None)
                if key == "y":
                    self.assertIn("test 시작?", rows[15])
                if key:
                    return ord(key)
            time.sleep(.002)
            return -1

        screen.getch.side_effect = read
        with (
            patch.object(dev, "processes", return_value={"test": off[:2]}),
            patch.object(dev, "listening", return_value=False),
            patch.object(dev, "listeners", return_value={}),
            patch.object(dev.infra, "docker_rows", side_effect=docker_rows),
            patch.object(dev, "perform", side_effect=perform) as action,
        ):
            dev.console(screen, services, self.logs)
        action.assert_called_once()

    def test_partial_dependency_checks_wait_only_for_affected_services(self):
        services = {"db": self.spec, "api": dict(self.spec, requires=["db"]),
                    "client": dict(self.spec, requires=["api"])}
        states = {"api": (set(), set(), False)}
        for action, missing in (("s", ["db"]), ("x", ["client"]), ("r", ["db", "client"])):
            reason, warning = dev.infra.dependency_notice("api", action, services, states)
            self.assertEqual(reason, "상태 조회 중 · " + ", ".join(missing))
            self.assertFalse(warning)
        self.assertIn("조회 중", " ".join(dev.dependency_lines("api", services, states)))

    def test_health_checks_overlap_and_keep_service_names(self):
        from threading import Barrier
        from unittest.mock import Mock, patch

        services = {name: dict(self.spec, healthcheck="/" + name) for name in ("api", "content")}
        states = {name: ({123}, set(), True) for name in services}
        ready = Barrier(2, timeout=2)

        def probe(spec, state):
            ready.wait()
            return Mock(detail=spec["healthcheck"])

        with (
            patch.object(dev, "processes", return_value={k: v[:2] for k, v in states.items()}),
            patch.object(dev, "listening", return_value=True),
            patch.object(dev, "listeners", return_value={}),
            patch.object(dev.infra, "probe", side_effect=probe),
        ):
            _, _, health = dev.inspect_services(services)
        self.assertEqual(health, {"api": "/api", "content": "/content"})

    def test_list_and_log_refresh_can_pause_independently(self):
        import time
        from unittest.mock import Mock, patch

        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 0
        result = ({"test": (set(), set(), False)}, {}, {})
        keys = iter(" l j  qq")
        deadline = time.monotonic() + 3

        def read():
            if time.monotonic() > deadline:
                self.fail("첫 상태 조회 지연")
            timeout = screen.timeout.call_args.args[0]
            if timeout == 15:
                time.sleep(.002)
                return -1
            key = next(keys)
            if key == "l":
                self.assertEqual(timeout, -1)
                clock.monotonic.return_value = 10
            if key == "j":
                self.assertEqual(timeout, -1)
                clock.monotonic.return_value = 20
                self.assertEqual(log.call_count, 1)
            return ord(key)

        screen.getch.side_effect = read
        with (
            patch.object(dev, "time", clock),
            patch.object(dev, "inspect_services", return_value=result) as check,
            patch.object(dev, "log_view", return_value=("test", ["line"], 0)) as log,
        ):
            dev.console(screen, {"test": self.spec}, self.logs)
        self.assertEqual(check.call_count, 1)
        self.assertEqual(log.call_count, 2)
        screen.timeout.assert_called_with(-1)

    def test_refresh_settings_survive_reopening_console(self):
        import time
        from unittest.mock import Mock, patch

        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        result = ({"test": (set(), set(), False)}, {}, {})
        deadline = time.monotonic() + 3

        def read():
            if time.monotonic() > deadline:
                self.fail("첫 상태 조회 지연")
            if screen.timeout.call_args.args[0] == 15:
                time.sleep(.002)
                return -1
            key = next(keys)
            if key == "l":
                self.assertIn("Space 자동 OFF  [ ] 5초", rows[0])
            if reopening and key == " ":
                self.assertIn("실시간 OFF  [ ] 0.2초", rows[17])
                self.assertIn("line 29", rows[16])
                self.assertEqual(screen.timeout.call_args.args[0], -1)
            return ord(key)

        screen.getch.side_effect = read
        lines = [f"line {i}" for i in range(30)]
        with (
            patch.object(dev, "inspect_services", return_value=result),
            patch.object(dev, "log_view", return_value=("test", lines, 0)),
        ):
            reopening = False
            keys = iter(" ]vl[ qq")
            dev.console(screen, {"test": self.spec}, self.logs)
            self.assertEqual(dev.load_refresh_settings(self.logs), (False, False, 5, 0.2))
            reopening = True
            keys = iter("l kqq")
            dev.console(screen, {"test": self.spec}, self.logs)
            self.assertEqual(dev.load_refresh_settings(self.logs), (False, True, 5, 0.2))

    def test_invalid_refresh_settings_default_to_enabled(self):
        path = self.logs / "refresh.json"
        path.write_text("{")
        self.assertEqual(dev.load_refresh_settings(self.logs), dev.RefreshSettings())
        path.write_text('{"services": false, "logs": "false"}')
        self.assertEqual(dev.load_refresh_settings(self.logs), dev.RefreshSettings(services=False))

    def test_refresh_interval_limits_and_invalid_values(self):
        self.assertEqual(dev.adjust_interval(1, dev.SERVICE_INTERVALS, -1), 1)
        self.assertEqual(dev.adjust_interval(60, dev.LOG_INTERVALS, 1), 60)
        path = self.logs / "refresh.json"
        path.write_text('{"service_seconds": true, "log_seconds": -1}')
        self.assertEqual(dev.load_refresh_settings(self.logs), dev.RefreshSettings())

    def test_periodic_refresh_keeps_old_row_until_its_result_arrives(self):
        import time
        from threading import Event
        from unittest.mock import Mock, patch

        services = {"slow": self.spec, "fast": dict(self.spec, port=59998)}
        off = (set(), set(), False)
        running = ({123}, {123}, True)
        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        release = Event()
        deadline = time.monotonic() + 3
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 0

        def inspect(_, report):
            if clock.monotonic() == 0:
                return {"slow": running, "fast": off}, {}, {"slow": "READY", "fast": "SETUP"}
            report("fast", running, None, "READY")
            self.assertTrue(release.wait(4))
            report("slow", off, None, None)
            return {"slow": off, "fast": running}, {}, {"fast": "READY"}

        def read():
            if time.monotonic() > deadline:
                release.set()
                self.fail("정기 갱신 중 먼저 완료된 행이 표시되지 않았습니다.")
            if clock.monotonic() == 0 and "SETUP" in rows[3]:
                if ">" in rows[2]:
                    return ord("j")
                clock.monotonic.return_value = dev.STATUS_REFRESH_SECONDS
            elif "READY" in rows[3]:
                self.assertIn(">", rows[3])
                self.assertIn("123", rows[3])
                if not release.is_set():
                    self.assertIn("READY", rows[2])
                    self.assertIn("123", rows[2])
                    self.assertNotIn("SETUP", rows[3])
                    release.set()
                elif "OFF" in rows[2]:
                    self.assertNotIn("123", rows[2])
                    self.assertNotIn("READY", rows[2])
                    return ord("q")
            time.sleep(.002)
            return -1

        screen.getch.side_effect = read
        with patch.object(dev, "time", clock), patch.object(dev, "inspect_services", side_effect=inspect) as check:
            dev.console(screen, services, self.logs)
        self.assertEqual(check.call_count, 2)

    def test_periodic_refresh_allows_ready_actions_before_slow_service(self):
        import time
        from threading import Event
        from unittest.mock import Mock, patch

        services = {"slow": self.spec, "fast": dict(self.spec, port=59998)}
        off = (set(), set(), False)
        running = ({123}, {123}, True)
        release = Event()
        executed = Event()
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 0
        screen = Mock()
        screen.getmaxyx.return_value = (18, 100)
        rows = {}
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.update({y: text})
        keys = iter("syjmsqcsy")
        deadline = time.monotonic() + 3

        def inspect(_, report):
            if clock.monotonic() and not executed.is_set():
                report("fast", off, None, None)
                self.assertTrue(release.wait(4))
            return {"slow": off, "fast": running}, {}, {}

        def perform(name, spec, action, expected, logs, target):
            self.assertFalse(release.is_set())
            self.assertEqual((name, action, expected), ("fast", "s", off))
            executed.set()
            return "시작 완료"

        def read():
            if time.monotonic() > deadline:
                release.set()
                self.fail("정기 갱신 중 조작이 완료되지 않았습니다.")
            if not clock.monotonic() and "123" in rows[3]:
                clock.monotonic.return_value = dev.STATUS_REFRESH_SECONDS
            elif executed.is_set() and "시작 완료" in rows[15]:
                release.set()
                return ord("q")
            elif "OFF" in rows[3] or "일괄 계획" in rows[0]:
                key = next(keys, None)
                if key == "q":
                    self.assertIn("일괄 계획", rows[0])
                    self.assertIn("fast", rows[3])
                if key == "y":
                    if ">" in rows[2]:
                        self.assertNotIn("[y/N]", rows[15])
                    else:
                        self.assertIn("fast 시작?", rows[15])
                if key:
                    return ord(key)
            time.sleep(.002)
            return -1

        screen.getch.side_effect = read
        with (
            patch.object(dev, "time", clock),
            patch.object(dev, "inspect_services", side_effect=inspect),
            patch.object(dev, "snapshot", return_value={"fast": off}) as snapshot,
            patch.object(dev, "perform", side_effect=perform) as action,
        ):
            dev.console(screen, services, self.logs)
        snapshot.assert_called_once_with({"fast": services["fast"]})
        action.assert_called_once()

    def test_navigation_during_slow_refresh(self):
        from threading import Event
        from unittest.mock import Mock, patch

        services = {f"svc{i}": self.spec for i in range(6)}
        states = {name: (set(), set(), False) for name in services}
        started, release = Event(), Event()
        screen = Mock()
        screen.getmaxyx.return_value = (11, 90)
        keys = iter([ord(" "), ord(" "), dev.curses.KEY_NPAGE, dev.curses.KEY_END,
                     dev.curses.KEY_PPAGE, dev.curses.KEY_HOME, ord("q")])
        selections = []

        def inspect(_, report):
            if selections:
                started.set()
                self.assertTrue(release.wait(3))
            return states, {}, {}

        def read():
            if len(selections) == 1:
                self.assertEqual(screen.timeout.call_args.args[0], -1)
            elif selections:
                self.assertTrue(started.wait(2))
            else:
                self.assertGreater(screen.timeout.call_args.args[0], 1000)
            rows = screen.addnstr.call_args_list
            selections.append(next(c.args[2].split()[1] for c in reversed(rows) if c.args[0] == 4))
            key = next(keys)
            if key == ord("q"):
                release.set()
            return key

        screen.getch.side_effect = read
        with patch.object(dev, "inspect_services", side_effect=inspect) as check:
            dev.console(screen, services, self.logs)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(selections, ["svc0", "svc0", "svc0", "svc2", "svc5", "svc3", "svc0"])

    def state(self):
        return dev.snapshot(self.services)["test"]

    def act(self, key):
        dev.perform("test", self.spec, key, self.state(), self.logs)

    def external_server(self, port=0):
        import subprocess
        server = subprocess.Popen([sys.executable, "-c", """
import socket, sys, time
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", int(sys.argv[1])))
    sock.listen(64)
    print(sock.getsockname()[1], flush=True)
    time.sleep(30)
""", str(port)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(server.wait, 3)
        self.addCleanup(server.terminate)
        with server.stdout:
            self.spec["port"] = int(server.stdout.readline())
        return server

    def test_external_stop_only_confirmed_listener(self):
        from unittest.mock import Mock
        server = self.external_server()
        port = self.spec["port"]
        target = dev.listeners([port])[port]
        self.assertEqual(target.pid, server.pid)
        state = self.state()
        self.assertEqual(state, (set(), set(), True))
        self.assertFalse(dev.unavailable("x", state, self.spec, target))
        self.assertTrue(dev.unavailable("r", state, self.spec, target))
        screen = Mock()
        screen.getmaxyx.return_value = (24, 90)
        screen.getch.side_effect = map(ord, "xnq")
        dev.console(screen, self.services, self.logs)
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any(f":{port} PID {server.pid}" in row for row in rows))
        self.assertIsNone(server.poll())
        dev.perform("test", self.spec, "x", state, self.logs, target)
        self.assertEqual(server.wait(3), -dev.signal.SIGTERM)
        self.assertFalse(dev.listening(port))

    def test_external_stop_refuses_changed_listener(self):
        server = self.external_server()
        port = self.spec["port"]
        target = dev.listeners([port])[port]
        before = self.state()
        server.terminate()
        server.wait(3)
        other = self.external_server(port)
        with self.assertRaises((ProcessLookupError, ValueError)):
            dev.perform("test", self.spec, "x", before, self.logs, target)
        replacement = dev.listeners([port])[port]
        with self.assertRaisesRegex(ValueError, "변경"):
            dev.perform("test", self.spec, "x", before, self.logs, replacement._replace(inode="old"))
        self.assertIsNone(other.poll())

    def test_two_pids(self):
        from unittest.mock import Mock, patch
        state = ({123, 456}, {111}, True)
        target = dev.Listener(456, "2", "socket:[3]", "node")
        rows = [dev.Process(123, "1", 111, "sh", "실행기", None),
                dev.Process(456, "2", 123, "node", "개발 서버", target)]
        self.assertIn("2개  123, 456*", dev.describe(state, self.spec, target))
        self.assertEqual(dev.tree_rows({"test": rows}, {"test"}), [("test", None)])
        self.assertEqual(dev.tree_rows({"test": rows[:1]}, set()), [("test", None)])
        screen = Mock()
        screen.getmaxyx.return_value = (24, 44)
        screen.getch.side_effect = [dev.curses.KEY_LEFT, dev.curses.KEY_RIGHT, 10, 10,
                                    *map(ord, "jjrsxnq")]
        with patch.object(dev, "processes", return_value={"test": state[:2]}), \
             patch.object(dev, "listening", return_value=state[2]), \
             patch.object(dev, "listeners", return_value={self.spec["port"]: target}), \
             patch.object(dev, "service_processes", return_value=rows), \
             patch.object(dev, "stop_child") as stop, patch.object(dev, "perform") as perform:
            dev.console(screen, self.services, self.logs)
            stop.assert_not_called()
            perform.assert_not_called()
        text = "\n".join(call.args[2] for call in screen.addnstr.call_args_list)
        for part in ("▶test", "▼test", "├─ 실행기  123", "└─ 개발 서버  456", "PPID 123",
                     "상위 서비스", "개별 종료?", "자동 재시작", "취소됨"):
            self.assertIn(part, text)

    def test_child_stop_preserves_other_process(self):
        self.act("s")
        try:
            server = self.external_server()
            state = self.state()
            target = dev.listeners([self.spec["port"]])[self.spec["port"]]
            children = dev.service_processes("test", self.spec, state, target)
            self.assertEqual(len(children), 2)
            watch, bound = children
            self.assertEqual(watch.role, "워치독")
            self.assertEqual(bound.pid, server.pid)
            with self.assertRaisesRegex(ValueError, "변경"):
                dev.stop_child("test", self.spec, state, bound._replace(start="old"))
            self.assertIsNone(server.poll())
            dev.stop_child("test", self.spec, state, bound)
            self.assertEqual(server.wait(3), -dev.signal.SIGTERM)
            self.assertEqual(self.state()[0], {watch.pid})
            server = self.external_server()
            dev.stop_child("test", self.spec, self.state(), watch)
            self.assertIsNone(server.poll())
            self.assertTrue(dev.listening(self.spec["port"]))
        finally:
            if self.state()[1]:
                self.act("x")

    def test_child_confirm_dispatch(self):
        from unittest.mock import Mock, patch
        from threading import Event
        state = ({123, 456}, {111}, False)
        rows = [dev.Process(pid, "1", 111, "python", "워치독", None) for pid in state[0]]
        screen = Mock()
        screen.getmaxyx.return_value = (24, 90)
        finished = Event()
        keys = iter(map(ord, "\njxy"))
        def get_key():
            return next(keys, None) or (ord("q") if finished.wait(1) else -1)
        screen.getch.side_effect = get_key
        def stop(*args):
            finished.set()
            return "종료됨"
        with patch.object(dev, "processes", return_value={"test": state[:2]}), \
             patch.object(dev, "listening", return_value=state[2]), \
             patch.object(dev, "service_processes", return_value=rows), \
             patch.object(dev, "stop_child", side_effect=stop) as child, patch.object(dev, "perform") as group:
            dev.console(screen, self.services, self.logs)
            child.assert_called_once_with("test",self.spec,state,rows[0])
            group.assert_not_called()

    def infrastructure(self):
        root = self.logs.parent
        (root / "dev.local.yaml").write_text("""services:
  game-db: {profile: game-db}
  api: {profile: game-api}
  worker: {profile: game-worker}
  redis: {cwd: ., container: redis, project: demo, port: 26379, compose: compose.test.yml}
  asset-db: {profile: asset-db}
  assets: {profile: assets, requires: [asset-db]}
""")
        return dev.load(root)

    def test_batch_order_and_target_scope(self):
        services = {
            "client": {"requires": ["api"]},
            "api": {"requires": ["db"], "after": ["worker"]},
            "worker": {"requires": ["db"]},
            "db": {},
            "other": {},
        }
        plan = dev.infra.batch_steps
        expected = (("db", "other"), ("worker",), ("api",), ("client",))
        self.assertEqual(plan(services), expected)
        self.assertEqual(plan(services, stop=True), expected[::-1])
        self.assertEqual(plan(services, "client"), (("db",), ("api",), ("client",)))
        self.assertEqual(plan(services, ["worker", "api"]), (("db",), ("worker",), ("api",)))
        self.assertEqual(plan(services, ["worker", "api"], stop=True), (("api",), ("worker",)))
        self.assertEqual(plan(services, []), ())
        with self.assertRaisesRegex(ValueError, "missing"):
            plan(services, ["missing"])

    def test_invalid_batch_graph_rejected_on_load(self):
        root = self.logs.parent
        path = root / "dev.local.yaml"
        for key in ("requires", "after"):
            for deps, error in (("db", "목록"), ([{}], "목록"), (["missing"], "missing"),
                                (["a"], "자기 자신"), (["b", "b"], "중복"), (["b"], "순환")):
                with self.subTest(key=key, deps=deps):
                    services = {"a": {"profile": "game-db", key: deps},
                                "b": {"profile": "asset-db", "after": ["a"]}}
                    path.write_text(yaml.safe_dump({"services": services}))
                    with self.assertRaisesRegex(ValueError, error):
                        dev.load(root)

    def test_public_default_order(self):
        root = self.logs.parent
        (root / "dev.local.yaml").unlink()
        self.assertEqual(dev.infra.batch_steps(dev.load(root)), (("frontend",),))
        folder = root / "slime-server"
        folder.mkdir()
        (folder / "compose.dev-db.yaml").touch()
        services = dev.load(root)
        self.assertEqual(dev.infra.batch_steps(services),
                         (("game-db",), ("worker",), ("api",), ("frontend",)))
        self.assertEqual(dev.infra.batch_steps(services, "frontend"), (("frontend",),))
        self.assertEqual(dev.infra.dependents("worker", services), [])
        self.assertIn("worker", " ".join(dev.dependency_lines(
            "api", services, dict.fromkeys(services, (set(), set(), False)))))

    def test_local_provider_profile_and_dependencies(self):
        from unittest.mock import patch
        root = self.logs.parent
        (root / "dev.local.yaml").write_text("""services:
  game-db: {profile: game-db}
  provider:
    profile: auth-provider
    cwd: .
    port: 19001
    command: [python3, -m, demo.provider]
    watch: demo.provider
    healthcheck: /health
  api:
    profile: game-api
    requires: [game-db, provider]
    auth_setup: [bash, auth-setup.sh]
    watch: demo.adapter:api
    auth_ready: /demo/ready
  frontend:
    cwd: slime-frontend
    watch: vite
    port: 8080
    command: [npm, run, dev, --, --mode, demo-mode]
    auth_ready: /demo/ready
    requires: [api, provider]
""")
        specs = dev.load(root)
        self.assertEqual(dev.infra.batch_steps(specs, "frontend"),
                         (("game-db", "provider"), ("api",), ("frontend",)))
        self.assertTrue(dev.matches(specs["provider"], ["python3", "-m", "demo.provider"]))
        self.assertTrue(dev.matches(specs["api"], ["python", "-m", "uvicorn", "app.postgres_game_api:create_game_api"]))
        running = ({1}, {1}, True)
        states = dict.fromkeys(specs, running)
        states["game-db"] = dev.infra.Container("db", "RUNNING", True, "HEALTHY")
        self.assertIn("frontend", dev.infra.dependency_notice("provider", "x", specs, states)[1])
        self.assertIn("종료", dev.infra.dependency_notice("api", "a", specs, states)[0])
        states["api"] = (set(), set(), False)
        with patch.object(dev.infra, "needs_setup", return_value=True) as setup:
            self.assertIn("전체 Setup", dev.infra.dependency_notice("api", "a", specs, states)[0])
            setup.assert_called_once_with(specs["api"], game_only=True)
            setup.return_value = False
            self.assertEqual(dev.infra.dependency_notice("api", "a", specs, states, {"provider":"READY"}), ("", ""))
        states["api"] = running
        states["provider"] = (set(), set(), False)
        self.assertIn("provider", dev.infra.dependency_notice("api", "s", specs, states)[0])
        with patch.object(dev.infra, "readiness", side_effect=["READY", "HTTP 404"]):
            self.assertEqual(dev.infra.probe(specs["api"], running).detail, "AUTH MODE")
        with patch.object(dev.infra, "readiness", side_effect=["READY", "HTTP 503"]):
            self.assertEqual(dev.infra.probe(specs["api"], running).detail, "AUTH ERR")
        states["provider"] = running
        with patch.object(dev.infra, "readiness") as read:
            lines = list(dev.dependency_lines("frontend", specs, states,
                                              {"api": "AUTH ERR", "provider": "READY"}))
            self.assertIn("api AUTH ERR", lines[0])
            self.assertIn("provider READY", lines[0])
            self.assertTrue(any("시작 차단" in line for line in lines))
            read.assert_not_called()
        with patch.object(Path, "read_bytes", return_value=b"vite\0--mode\0demo-mode\0"), \
             patch.object(dev.infra, "readiness", return_value="READY") as probe:
            self.assertTrue(dev.infra.probe(specs["frontend"], running).ready)
            probe.assert_called_once_with(8080, "/demo/ready", timeout=.35)

    def test_game_login_requires_mode_and_post_route(self):
        from unittest.mock import patch
        spec = dict(watch="vite", port=8080, command=["npm", "run", "dev", "--", "--mode", "game-dev"])
        dev.infra.configure_probe("frontend", spec)
        state = ({111}, {110}, True)
        with patch.object(Path, "read_bytes", return_value=b"node\0vite\0") as args, \
             patch.object(dev.infra, "HTTPConnection") as http:
            self.assertEqual(dev.infra.probe(spec, state).detail, "MODE!")
            http.assert_not_called()
            args.return_value = b"node\0vite\0--mode\0game-dev\0"
            client = http.return_value
            response = client.getresponse.return_value.__enter__.return_value
            for status, allow, expected in [(200, "", False), (405, "GET", False),
                                            (503, "", False), (405, "POST", True)]:
                response.status = status
                response.getheader.return_value = allow
                self.assertEqual(dev.infra.probe(spec, state).ready, expected)
                client.request.assert_called_with("GET", "/v1/auth/community/login")
            args.side_effect = [b"/bin/sh\0-c\0vite\0", args.return_value]
            self.assertTrue(dev.infra.probe(spec, ({111,112}, {110}, True)).ready)
            args.side_effect = None
            client.request.side_effect = ConnectionRefusedError()
            self.assertEqual(dev.infra.probe(spec, state).detail, "AUTH DOWN")
        spec = dict(watch="vite", port=8080, command=["vite", "--mode", "community"])
        dev.infra.configure_probe("frontend", spec)
        self.assertEqual(spec["healthcheck"], "tcp")

    def test_probe_configuration(self):
        root = self.logs.parent
        path = root / "dev.local.yaml"
        config = yaml.safe_load(path.read_text())
        service = config["services"]["test"]
        service.update(healthcheck="/management/health", timeout=15)
        path.write_text(yaml.safe_dump(config))
        self.assertEqual(dev.load(root)["test"]["timeout"], 15)
        for key, bad in (("timeout", 0), ("timeout", True), ("timeout", 1.5),
                         ("healthcheck", "http://example.com"), ("healthcheck", "//host"),
                         ("healthcheck", "process"), ("healthcheck", [])):
            with self.subTest(key=key, bad=bad):
                service.update(healthcheck="/management/health", timeout=15)
                service[key] = bad
                path.write_text(yaml.safe_dump(config))
                with self.assertRaisesRegex(ValueError, key):
                    dev.load(root)

    def test_probe_requires_watcher_and_port(self):
        for state in ((set(), {1}, False), (set(), set(), True), ({1}, {1}, False)):
            self.assertFalse(dev.infra.probe(self.spec, state).ready)
        self.assertTrue(dev.infra.probe(self.spec, ({1}, set(), True)).ready)
        services = {"test": self.spec, "child": dict(self.spec, requires=["test"])}
        reason, _ = dev.infra.dependency_notice("child", "s", services, {"test": (set(), set(), True)})
        self.assertIn("포트만", reason)

    def test_http_readiness_and_retry(self):
        from unittest.mock import patch
        spec = self.infrastructure()["api"]
        state = {"api": ({11}, {11}, True)}
        with patch.object(dev, "snapshot", return_value=state), \
             patch.object(dev.time, "sleep"), patch.object(dev.infra, "HTTPConnection") as http:
            conn = http.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status = 503
            self.assertEqual(dev.infra.probe(spec, state["api"]).detail, "HTTP 503")
            response.status = 200
            conn.request.side_effect = [ConnectionRefusedError(), None]
            self.assertEqual(dev.wait_ready("api", spec), "READY")
            conn.request.assert_called_with("GET", "/readyz")
            self.assertEqual(conn.close.call_count, 3)
            conn.request.side_effect = None
            response.length = 2
            response.read.return_value = b"{}"
            gateway = dict(self.spec, healthcheck="/management/health")
            self.assertEqual(dev.infra.probe(gateway, state["api"]).detail, "READY")
            response.read.assert_called_once_with(2)
            response.read.return_value = b"{"
            self.assertEqual(dev.infra.probe(gateway, state["api"]).detail, dev.infra.NO_REPLY)
            response.read.side_effect = TimeoutError()
            self.assertEqual(dev.infra.probe(gateway, state["api"]).detail, dev.infra.NO_REPLY)
            response.length = dev.infra.GATEWAY_HEALTH_LIMIT + 1
            self.assertEqual(dev.infra.probe(gateway, state["api"]).detail, dev.infra.NO_REPLY)
            self.assertEqual(response.read.call_count, 3)
            conn.request.assert_called_with("GET", "/management/health")

    def test_wait_for_healthy_and_worker_stability(self):
        from unittest.mock import patch
        specs = self.infrastructure()
        db = dev.infra.Container("a", "RUNNING", True, "HEALTHY")
        samples = [{"game-db": s} for s in (db._replace(health="STARTING"),
                                             db._replace(opened=False), db)]
        samples += [{"worker": ({pid}, set(), False)} for pid in (1, 2, 2)]
        with patch.object(dev, "snapshot", side_effect=samples) as read, patch.object(dev.time, "sleep"):
            self.assertEqual(dev.wait_ready("game-db", specs["game-db"]), "HEALTHY")
            self.assertEqual(dev.wait_ready("worker", specs["worker"]), "WORK")
            self.assertEqual(read.call_count, 6)
        with patch.object(dev, "snapshot", return_value={"game-db": db._replace(phase="OTHER")}):
            with self.assertRaisesRegex(ValueError, "OTHER"):
                dev.wait_ready("game-db", specs["game-db"])

    def test_wait_timeout_and_cancel(self):
        from unittest.mock import patch
        from threading import Event
        spec = dict(self.spec, timeout=1)
        with patch.object(dev, "snapshot", return_value={"test": ({1}, set(), False)}), \
             patch.object(dev.time, "monotonic", side_effect=[0, 0, .1, .2, 1]), \
             patch.object(dev.time, "sleep"):
            with self.assertRaisesRegex(TimeoutError, "test.*1초.*TCP 닫힘"):
                dev.wait_ready("test", spec)
        cancel = Event()
        cancel.set()
        with patch.object(dev, "snapshot") as read, self.assertRaises(InterruptedError):
            dev.wait_ready("test", spec, cancel=cancel)
        read.assert_not_called()

    def test_game_profiles(self):
        specs = self.infrastructure()
        for name in ("api", "worker"):
            self.assertEqual(specs[name]["cwd"], self.logs.parent / "slime-server")
            self.assertEqual(specs[name]["command"], ["bash", "scripts/dev_game.sh", name])
            self.assertEqual(specs[name]["requires"], ["game-db"])
        self.assertIsNone(specs["worker"]["port"])
        self.assertEqual(specs["game-db"]["port"],15433)
        self.assertEqual(specs["redis"]["container"], "redis")
        self.assertTrue(dev.matches(specs["worker"], ["python", "-m", "app.postgres_worker"]))
        self.assertFalse(dev.matches(specs["api"], ["python", "-m", "app.postgres_worker"]))
        self.assertTrue(dev.infra.needs_setup(specs["api"]))
        self.assertIn("포트 없음", "\n".join(dev.help_lines("worker", specs["worker"], 80)))

    def test_infra_health_and_identity(self):
        spec = self.infrastructure()["redis"]
        row = ["abc", "demo", "redis", "running", "healthy", "127.0.0.1:26379->6379/tcp",
               str(spec["cwd"] / spec["compose"])]
        state = dev.infra.container_state(spec, [row], True)
        self.assertIn("HEALTHY", dev.describe(state, spec))
        self.assertEqual(dev.status_tone(state), "ok")
        self.assertFalse(dev.service_processes("redis", spec, state, None))
        for rows in (None, [], [row,row], [row[:-1]+["/other/compose.yaml"]]):
            self.assertTrue(dev.unavailable("x", dev.infra.container_state(spec,rows,True), spec))
        self.assertFalse(dev.unavailable("s", dev.infra.Container("", "ABSENT", False, "-"),
                                        self.infrastructure()["game-db"]))

    def test_container_phase_and_health_have_separate_start_rules(self):
        spec = self.infrastructure()["redis"]
        for phase, health, expected_phase, can_start in (
            ("running", "none", "RUNNING", False),
            ("exited", "healthy", "EXITED", True),
            ("created", "healthy", "CREATED", True),
            ("restarting", "healthy", "RESTARTING", False),
            ("future", "healthy", "FUTURE", False),
        ):
            with self.subTest(phase=phase):
                row = ["abc", "demo", "redis", phase, health, "127.0.0.1:26379->6379/tcp",
                       str(spec["cwd"] / spec["compose"])]
                state = dev.infra.container_state(spec, [row], False)
                self.assertEqual((state.phase, state.health), (expected_phase, "-"))
                self.assertEqual(not dev.infra.blocked("s", state, spec), can_start)

    def test_compose_actions_only_target_selected_service(self):
        from unittest.mock import patch
        spec = self.infrastructure()["redis"]
        up = dev.infra.Container("redis-id","RUNNING",True,"HEALTHY")
        down = dev.infra.Container("redis-id","EXITED",False,"-")
        for key,verb,before,after in [("x","stop",up,down), ("s","start",down,up), ("r","restart",up,up)]:
            with patch.object(dev,"snapshot",side_effect=[{"redis":before},{"redis":after}]), \
                 patch.object(dev.subprocess,"run") as run, patch.object(dev.os,"killpg") as kill:
                dev.perform("redis",spec,key,before,self.logs)
                self.assertEqual(run.call_args.args[0],["docker","compose","-p","demo","-f",
                                                      "compose.test.yml",verb,"redis"])
                kill.assert_not_called()
        with patch.object(dev,"snapshot",return_value={"redis":up._replace(identity="other")}), \
             patch.object(dev.subprocess,"run") as run, self.assertRaises(ValueError):
            dev.perform("redis",spec,"x",up,self.logs)
        run.assert_not_called()

    def test_dependency_checks(self):
        from unittest.mock import patch
        specs = self.infrastructure()
        idle = (set(),set(),False)
        states = dict.fromkeys(specs,idle)
        db = dev.infra.Container("db","RUNNING",True,"STARTING")
        states["game-db"] = db
        states["asset-db"] = db
        check = dev.infra.dependency_notice
        self.assertIn("game-db",check("worker","d",specs,states)[0])
        self.assertFalse(check("assets","d",specs,states)[0])
        states["game-db"] = db._replace(health="HEALTHY")
        states["worker"] = ({11},{11},False)
        self.assertIn("worker",check("game-db","x",specs,states)[1])
        self.assertIn("종료",check("api","d",specs,states)[0])
        with patch.object(dev,"snapshot",return_value=states), patch.object(dev,"perform") as run:
            with self.assertRaisesRegex(ValueError,"변경"):
                dev.confirmed_action(specs,"game-db","x",db,self.logs,None,"")
            run.assert_not_called()
        states["assets"] = ({12},{12},True)
        self.assertIn("발행",check("asset-db","r",specs,states)[0])

    def test_creation_guidance(self):
        specs = self.infrastructure()
        states = dict.fromkeys(specs, (set(), set(), False))
        new = dev.infra.Container("", "ABSENT", False, "-")
        states["asset-db"] = states["game-db"] = new
        check = dev.infra.dependency_notice
        for action in ("s", "d"):
            self.assertIn("game-db s → y", check("api", action, specs, states)[0])
        self.assertIn("assets Setup", dev.infra.next_step("asset-db", specs, states))
        states["game-db"] = new._replace(phase="RUNNING", opened=True, health="STARTING")
        self.assertIn("HEALTHY 대기", check("worker", "d", specs, states)[0])
        states["game-db"] = states["game-db"]._replace(health="HEALTHY")
        self.assertFalse(check("api", "d", specs, states)[0])
        self.assertIn("Setup 필요", check("api", "s", specs, states)[0])
        states["game-db"] = states["game-db"]._replace(opened=False)
        self.assertIn("TCP 닫힘", check("api", "d", specs, states)[0])

    def test_dependency_panel_and_setup_gate(self):
        from unittest.mock import Mock, patch
        specs = self.infrastructure()
        states = {name: dev.infra.Container("", "ABSENT", False, "-") if "container" in spec
                  else (set(), set(), False) for name, spec in specs.items()}
        states["game-db"] = dev.infra.Container("", "ABSENT", False, "-")
        states["worker"] = ({123}, {123}, False)
        self.assertEqual(dev.status_tone(states["worker"], specs["worker"]), "ok")
        for width in (36, 55, 74):
            screen = Mock()
            screen.getmaxyx.return_value = (25, width)
            target = dev.monitor_names(specs).index("api")
            screen.getch.side_effect = map(ord, "j" * target + "iqudq")
            with patch.object(dev, "inspect_services", return_value=(states, {}, {})), \
                 patch.object(dev, "run_setup") as setup:
                dev.console(screen, specs, self.logs)
                setup.assert_not_called()
            rows = [c.args[2] for c in screen.addnstr.call_args_list]
            for row in rows:
                self.assertLess(sum(map(dev.cell_width, row)), width)
            text = "\n".join(rows)
            for part in ("game-db NEW", "공유 Setup", "먼저 game-db s → y", "N/A"):
                self.assertIn(part, text)
            self.assertNotIn("Setup 실행?", text)

    def test_compose_console(self):
        from unittest.mock import Mock, patch
        specs = self.infrastructure()
        screen = Mock()
        screen.getmaxyx.return_value = (28, 96)
        screen.getch.side_effect = map(ord,"xnq")
        states = {name: dev.infra.Container("", "ABSENT", False, "-") if "container" in spec
                  else (set(), set(), False) for name, spec in specs.items()}
        states["game-db"] = dev.infra.Container("abc","RUNNING",True,"HEALTHY")
        states["worker"] = ({11},{11},False)
        with patch.object(dev, "inspect_services",return_value=(states,{},{})), \
             patch.object(dev,"perform") as run:
            dev.console(screen,specs,self.logs)
            run.assert_not_called()
        text = "\n".join(c.args[2] for c in screen.addnstr.call_args_list)
        for value in ("INFRA", "HEALTHY", "사용 중 · worker", "취소됨"):
            self.assertIn(value,text)

    def test_watch(self):
        self.assertFalse(dev.matches(self.spec, ["python", "watch.py"]))
        self.assertTrue(dev.matches(self.spec, ["python", "/a/watch.py", "--watch"]))
        self.assertTrue(dev.describe((set(), set(), True)).startswith("OTHER"))
        with self.assertRaises(ValueError):
            self.act("x")

    def test_lifecycle(self):
        try:
            self.act("s")
            first, owners, _ = self.state()
            self.assertTrue(first)
            self.assertEqual(first, owners)
            with self.assertRaises(ValueError):
                self.act("s")
            self.act("r")
            self.assertTrue(self.state()[0] - first)
        finally:
            if self.state()[1]:
                self.act("x")
        self.assertFalse(self.state()[0])

    def test_restart_command(self):
        self.spec["restart"] = [sys.executable, "-c", "print('restarted')"]
        self.act("r")
        self.assertEqual((self.logs / "test.log").read_text(), "restarted\n")

    def test_help_navigation(self):
        from unittest.mock import Mock, patch
        screen = Mock()
        screen.getmaxyx.return_value = (12, 44)
        screen.getch.side_effect = map(ord, "?syrxjqh\x1bq")
        with patch.object(dev, "perform") as perform:
            dev.console(screen, self.services, self.logs)
            perform.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any("도움말" in row for row in rows))
        self.spec["restart"] = ["custom", "restart"]
        help_text = "\n".join(dev.help_lines("test", self.spec, 80))
        self.assertIn("custom restart", help_text)
        self.assertIn(".dev-tui/test.log", help_text)

    def test_setup(self):
        self.spec["setup"] = [sys.executable, "-c", "print('service setup')"]
        result = dev.run_setup(self.logs, "test", self.spec, "d")
        self.assertEqual(result.returncode, 0)
        self.assertIn("완료", result.message)
        self.assertIn("service setup", (self.logs / "test.service-setup.log").read_text())
        scripts = self.logs.parent / "scripts"
        scripts.mkdir()
        (scripts / "workspace.py").write_text(
            "import sys; assert sys.argv[1:] == ['setup']; sys.exit(3)"
        )
        result = dev.run_setup(self.logs, "test", self.spec, "w")
        self.assertEqual(result.returncode, 3)
        self.assertIn("실패 (3)", result.message)

    def test_install_missing_protects_running_services_and_stale_plans(self):
        from unittest.mock import patch
        root = self.logs.parent
        launcher = root / "scripts/workflow.sh"
        launcher.parent.mkdir()
        launcher.touch(mode=0o755)
        self.spec["command"] = ["./scripts/workflow.sh", "gateway", "--watch"]
        steps = dev.infra.workflow_install_plan(self.spec)
        self.assertEqual([step.label for step in steps], ["management", "hermes-mcp"])
        off = (set(), set(), False)
        with patch.object(dev, "snapshot", return_value={"test": (set(), set(), True)}) as snap, \
             patch.object(dev.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "사용 중"):
                dev.install_missing(self.logs, self.services, "test", steps)
            run.assert_not_called()
            snap.return_value = {"test": off}
            run.return_value.returncode = 3
            result = dev.install_missing(self.logs, self.services, "test", steps)
            self.assertEqual(result.returncode, 3)
            self.assertIn("실패 (3)", result.message)
            run.assert_called_once()
            launcher.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "변경"):
                dev.install_missing(self.logs, self.services, "test", steps)
            run.assert_called_once()
        self.assertEqual(dev.infra.workflow_install_plan(self.spec)[0].command[0], "chmod")

    def test_install_only_missing_mcp_and_recheck(self):
        from unittest.mock import patch
        root = self.logs.parent
        for name in ("scripts/workflow.sh", ".venv/bin/python"):
            file = root / name
            file.parent.mkdir(parents=True)
            file.touch(mode=0o755)
        self.spec["command"] = ["./scripts/workflow.sh", "gateway", "--watch"]

        def install(command, **kwargs):
            self.assertEqual(command, ("./scripts/workflow.sh", "setup", "--scope", "hermes-mcp"))
            self.assertEqual(kwargs["cwd"], root)
            mcp = root / ".local/hermes-mcp/bin/python"
            mcp.parent.mkdir(parents=True)
            mcp.touch(mode=0o755)
            return dev.subprocess.CompletedProcess(command, 0)

        with patch.dict(dev.os.environ, {}, clear=True), \
             patch.object(dev, "snapshot", return_value={"test": (set(), set(), False)}), \
             patch.object(dev.subprocess, "run", side_effect=install) as run:
            steps = dev.infra.workflow_install_plan(self.spec)
            self.assertIn("설치 완료", dev.install_missing(self.logs, self.services, "test", steps).message)
            run.assert_called_once()
            self.assertEqual(dev.infra.workflow_install_plan(self.spec), [])
            self.assertIn("hermes-mcp", (self.logs / "test.service-setup.log").read_text())

    def test_renderer_restores_only_absent_manifests(self):
        import subprocess
        root = self.logs.parent
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        field = root / "gui/ui/map/vendor/field-renderer/manifest.yaml"
        battle = root / "gui/ui/battle/vendor/battle-renderer/manifest.yaml"
        for path in (field, battle):
            path.parent.mkdir(parents=True)
            path.write_text("tracked")
        subprocess.run(["git", "add", "gui"], cwd=root, check=True)
        field.unlink()
        battle.write_text("edited")
        launcher = root / "scripts/workflow.sh"
        launcher.parent.mkdir()
        launcher.write_text("#!/bin/sh\n[ \"$*\" = 'setup --scope renderer' ]\n")
        launcher.chmod(0o755)
        subprocess.run(["bash", Path(__file__).with_name("install_renderers.sh").resolve()],
                       cwd=root, check=True, env=dict(dev.os.environ, SLIME_RENDERER_RELEASE_PATH="bundles"))
        self.assertEqual(field.read_text(), "tracked")
        self.assertEqual(battle.read_text(), "edited")

    def test_gui_install_order_and_cancel(self):
        from unittest.mock import Mock, patch
        root = self.logs.parent
        for file in ("scripts/workflow.sh", "frontend/package.json", ".venv/bin/python"):
            path = root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o755)
        self.spec["command"] = ["./scripts/workflow.sh", "gui", "--watch", "--frontend-repo=frontend"]
        screen = Mock()
        screen.getmaxyx.return_value = (32, 100)
        screen.getch.side_effect = map(ord, "ufnq")
        with patch.dict(dev.os.environ, {}, clear=True), \
             patch.object(dev.infra.shutil, "which", return_value="/bin/tool"), \
             patch.object(dev, "install_missing") as run:
            steps = dev.infra.workflow_install_plan(self.spec)
            self.assertEqual([s.label for s in steps],
                             ["프론트엔드 의존성", "필드·전투 렌더러", "GUI 의존성", "GUI 번들"])
            self.assertEqual(steps[0].cwd, root / "frontend")
            dev.console(screen, self.services, self.logs)
            run.assert_not_called()
            self.assertTrue(any("설치? [y/N]" in c.args[2] for c in screen.addnstr.call_args_list))

    def test_setup_keys_during_initial_inspection_recheck_before_execution(self):
        from threading import Event
        from unittest.mock import Mock, patch
        import time

        self.spec["setup"] = ["example"]
        screen = Mock()
        screen.getmaxyx.return_value = (24, 80)
        off = {"test": (set(), set(), False)}
        release = Event()
        keys = iter("udy")
        deadline = time.monotonic() + 3

        def inspect(services, report):
            release.wait(4)
            return off, {}, {}

        def read():
            key = next(keys, None)
            if key:
                return ord(key)
            if time.monotonic() > deadline:
                release.set()
                self.fail("조회 중 입력한 Setup이 실행되지 않았습니다.")
            time.sleep(.002)
            return ord("q") if release.is_set() else -1

        def setup(*args):
            release.set()
            return dev.SetupResult(0, "완료")

        screen.getch.side_effect = read
        with (patch.object(dev, "inspect_services", side_effect=inspect),
              patch.object(dev, "snapshot", return_value=off) as check,
              patch.object(dev, "run_setup", side_effect=setup) as run):
            dev.console(screen, self.services, self.logs)
        check.assert_called_once_with(self.services)
        run.assert_called_once_with(self.logs, "test", self.spec, "d")

    def test_setup_and_confirmation_pause_periodic_refresh(self):
        from unittest.mock import Mock, patch
        import time

        self.spec["setup"] = ["example"]
        screen = Mock()
        screen.getmaxyx.return_value = (24, 80)
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 0
        keys = iter("udnq")

        def read():
            key = next(keys)
            if key in "ud":
                clock.monotonic.return_value += dev.STATUS_REFRESH_SECONDS
            if key in "dn":
                self.assertEqual(screen.timeout.call_args.args[0], -1)
            return ord(key)

        screen.getch.side_effect = read
        states = {"test": (set(), set(), False)}
        with (patch.object(dev, "time", clock),
              patch.object(dev, "inspect_services", return_value=(states, {}, {})) as inspect,
              patch.object(dev, "run_setup") as run):
            dev.console(screen, self.services, self.logs)
        run.assert_not_called()
        self.assertEqual(inspect.call_count, 2)

    def test_setup_cancel(self):
        from unittest.mock import Mock, patch
        self.spec["setup"] = ["example"]
        screen = Mock()
        screen.getmaxyx.return_value = (24, 80)
        screen.getch.side_effect = map(ord, "uwnudnq")
        with patch.object(dev, "run_setup") as run:
            dev.console(screen, self.services, self.logs, ["slime-demo"])
            run.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any("복제  slime-demo" in row for row in rows))
        self.assertTrue(any("test Setup 실행?" in row for row in rows))

    def test_log_source_changes_preserve_history(self):
        path = self.logs / "test.log"
        path.write_text("legacy")
        view = lambda spec, index: dev.log_view(path, spec, 0, index)[1]
        self.assertNotIn("legacy", view(self.spec, 0))
        self.assertEqual(view(self.spec, 1), ["legacy"])
        with dev.infra.open_log(path, self.spec) as first:
            first.write(b"one\n")
            first.flush()
            with dev.infra.open_log(path, self.spec) as second:
                second.write(b"two\n")
            changed = dict(self.spec, cwd=self.logs.parent / "new")
            self.assertNotIn("one", view(changed, 0))
            with dev.infra.open_log(path, changed) as third:
                third.write(b"new")
            first.write(b"late")
        self.assertEqual(view(changed, 0), ["new"])
        self.assertEqual(view(changed, 1), ["one", "two", "late"])
        self.assertEqual(view(changed, 2), ["legacy"])
        self.assertNotIn("new", view(dict(changed, command=["other"]), 0))

    def test_setup_command_change_only_splits_setup(self):
        spec = dict(self.spec, setup=["old"])
        changed = dict(spec, setup=["new"])
        for tab, filename in enumerate(["test.log", "test.service-setup.log"]):
            path = self.logs / filename
            with dev.infra.open_log(path, spec, setup=bool(tab)) as stream:
                stream.write(b"old")
            _, rows, count = dev.log_view(path, changed, tab, 0)
            self.assertEqual(count, tab)
            self.assertEqual("old" in rows, not tab)

    def test_compact_log_panel(self):
        from unittest.mock import Mock, patch
        (self.logs / "test.log").write_text("\x1b[31m실행 기록\x1b[0m")
        (self.logs / "test.service-setup.log").write_text("설치 기록")
        (self.logs / "workspace.setup.log").write_text("저장소 기록")
        screen = Mock()
        screen.getmaxyx.return_value = (10, 36)
        screen.getch.side_effect = map(ord, "lsyrxp\tp\tqq")
        with patch.object(dev, "perform") as perform:
            dev.console(screen, self.services, self.logs)
            perform.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        for entry in ["실행 기록", "설치 기록", "저장소 기록"]:
            self.assertIn(entry, rows)
        for row in rows:
            self.assertEqual(list(dev.wrap_rows([row], 35)), [row])

    def test_action_guidance(self):
        state = (set(), set(), True)
        self.assertIn("포트", dev.unavailable("s", state, self.spec))
        self.assertTrue(dev.unavailable("x", state, self.spec))
        self.assertTrue(dev.unavailable("r", state, self.spec))
        self.assertFalse(dev.unavailable("r", state, {"restart": ["custom"]}))

    def test_asset_profile(self):
        root = self.logs.parent
        (root / "dev.local.yaml").write_text("services:\n  assets: {profile: assets}\n")
        asset = dev.load(root)["assets"]
        self.assertEqual(asset["port"], 8791)
        self.assertEqual(asset["command"], ["./scripts/asset.sh", "dev", "start"])
        argv = ["python", "-m", "uvicorn", "asset_service.api:ASSET_INTERNAL_API_APP"]
        self.assertTrue(dev.matches(asset, argv))
        self.assertFalse(dev.matches(asset, ["python", "-m", "uvicorn", "other:app"]))
        self.assertTrue(dev.describe(({42}, set(), True), asset).startswith("API"))

    def test_asset_stop_targets_owned_api_only(self):
        from unittest.mock import patch
        self.spec["profile"] = "assets"
        state = ({123}, {100}, True)
        with patch.object(dev, "snapshot", return_value={"test": state}), \
             patch.object(dev.os, "getpgid", return_value=99) as group, \
             patch.object(dev.os, "kill") as kill, \
             patch.object(dev.os, "killpg", side_effect=ProcessLookupError) as probe:
            with self.assertRaises(ValueError):
                dev.perform("test", self.spec, "x", state, self.logs)
            kill.assert_not_called()
            group.return_value = 100
            dev.perform("test", self.spec, "x", state, self.logs)
            kill.assert_called_once_with(123, dev.signal.SIGTERM)
            probe.assert_called_once_with(100, 0)
            with self.assertRaises(ValueError):
                dev.run_setup(self.logs, "test", self.spec, "d")

    def test_split_backend_restart_keeps_other_watchdog(self):
        root = self.logs.parent
        specs = {}
        for name, port in (("api", 59995), ("content", 59996)):
            flag = f"--{name}-only"
            specs[name] = dict(cwd=".", watch="scripts/example.py", flags=[flag], publish_on_stop=True,
                               port=port, command=[sys.executable, "scripts/example.py", flag])
        (root / "scripts").mkdir()
        (root / "scripts/example.py").write_text("import time; time.sleep(30)")
        (root / "dev.local.yaml").write_text(yaml.safe_dump(dict(services=specs)))
        services = dev.load(root)

        def run(name, action):
            dev.perform(name, services[name], action, dev.snapshot(services)[name], self.logs)

        try:
            run("content", "s")
            run("api", "s")
            for name, other in (("content", "api"), ("api", "content")):
                before = dev.snapshot(services)
                run(name, "r")
                after = dev.snapshot(services)
                self.assertEqual(after[other], before[other])
                self.assertTrue(after[name][0] - before[name][0])
        finally:
            for name in services:
                if dev.snapshot(services)[name][1]:
                    run(name, "x")

    def test_terminal_colors(self):
        from unittest.mock import patch
        active = ({42}, set(), True)
        waiting = ({42}, set(), False)
        with patch.dict(dev.os.environ, {"TERM": "xterm"}, clear=True), \
             patch.object(sys.stdout, "isatty", return_value=True) as tty:
            self.assertIn("\033[32m", dev.status_text(active, self.spec))
            self.assertIn("\033[33m", dev.status_text(waiting, self.spec))
            tty.return_value = False
            self.assertEqual(dev.status_text(active, self.spec), dev.describe(active))
            tty.return_value = True
            dev.os.environ["NO_COLOR"] = "1"
            self.assertEqual(dev.status_text(active, self.spec), dev.describe(active))
            self.assertFalse(any(dev.palette().values()))


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.logs = self.root / ".dev-tui"
        self.logs.mkdir()
        self.services = {}
        for port, name in enumerate(("store", "web"), 45501):
            self.services[name] = dict(cwd=self.root, watch=name, port=port,
                                       group="SERVER", healthcheck="tcp", timeout=3)
        self.services["web"]["requires"] = ["store"]
        self.off = (set(), set(), False)
        self.on = ({41}, {41}, True)
        self.states = dict.fromkeys(self.services, self.off)

    def test_live_start_reuse_and_reverse_stop(self):
        import socket
        config = {}
        for name in self.services:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            script = name + ".py"
            (self.root / script).write_text(
                "import socket,sys\ns=socket.socket()\ns.bind(('127.0.0.1',int(sys.argv[1])))\n"
                "s.listen()\nwhile True: s.accept()[0].close()\n")
            config[name] = dict(cwd=".", command=[sys.executable, script, str(port)],
                                port=port, watch=script, timeout=5)
        config["web"]["requires"] = ["store"]
        (self.root / "dev.local.yaml").write_text(yaml.safe_dump(dict(services=config)))
        services = dev.load(self.root)
        events = []
        def run(targets, stop=False):
            plan = dev.batch_plan(services, dev.snapshot(services), targets, stop=stop)
            dev.run_batch(services, self.logs, plan, stop=stop, report=events.append)
            return [item.name for item in plan if item.change]
        try:
            self.assertEqual(run(["web"]), ["store", "web"])
            self.assertLess(events.index("[1/2] store OPEN"), events.index("[2/2] web 시작 중"))
            before = dev.snapshot(services)
            self.assertEqual(run(["web"]), [])
            self.assertEqual(dev.snapshot(services), before)
            self.assertEqual(run(["web", "store"], True), ["web", "store"])
            self.assertEqual(dev.snapshot(services), self.states)
        finally:
            for name in ("web", "store"):
                state = dev.snapshot(services)[name]
                if state[1]:
                    dev.perform(name, services[name], "x", state, self.logs)

    def test_shared_dependency_and_external_protection(self):
        self.states.update(store=self.on, web=self.on)
        with self.assertRaisesRegex(ValueError, "보호"):
            dev.batch_plan(self.services, self.states, ["store"], stop=True)
        plan = dev.batch_plan(self.services, self.states, ["web"], stop=True)
        self.assertEqual([item.name for item in plan], ["web"])
        self.states["web"] = ({12}, set(), True)
        with self.assertRaisesRegex(ValueError, "외부"):
            dev.batch_plan(self.services, self.states, stop=True)

    def test_port_conflict_and_setup_block_preflight(self):
        from unittest.mock import patch
        self.states["web"] = (set(), set(), True)
        with self.assertRaisesRegex(ValueError, "포트"):
            dev.batch_plan(self.services, self.states)
        self.states["web"] = self.off
        with patch.object(dev.infra, "needs_setup", side_effect=[False, True]):
            with self.assertRaisesRegex(ValueError, "web Setup"):
                dev.batch_plan(self.services, self.states)
        self.services["web"]["port"] = self.services["store"]["port"]
        with self.assertRaisesRegex(ValueError, "중복"):
            dev.batch_plan(self.services, self.states)

    def test_timeout_retry_cancel_and_changed_preview(self):
        from unittest.mock import patch
        plan = dev.batch_plan(self.services, self.states)
        cancel = dev.Event()
        with patch.object(dev, "snapshot", return_value=self.states), \
             patch.object(dev, "confirmed_action") as action, patch.object(dev, "wait_ready") as wait:
            def run():
                dev.run_batch(self.services, self.logs, plan, report=lambda text: None, cancel=cancel)
            wait.side_effect = TimeoutError("준비 시간 초과")
            with self.assertRaisesRegex(ValueError, "store.*초과"):
                run()
            self.assertEqual(action.call_count, 1)
            self.states["store"] = self.on
            with self.assertRaisesRegex(ValueError, "상태 변경"):
                run()
            plan = dev.batch_plan(self.services, self.states)
            wait.side_effect = lambda *a, **kw: cancel.set() or "OPEN"
            with self.assertRaises(InterruptedError):
                run()
            self.assertEqual(action.call_count, 1)
            cancel.clear()
            wait.side_effect = None
            wait.return_value = "OPEN"
            run()
            self.assertEqual(action.call_count, 2)
            self.assertEqual(action.call_args.args[1:3], ("web", "s"))

    def test_tui_plan_selection_and_cancel(self):
        from unittest.mock import Mock, patch
        services = dev.load(self.root)
        states = {k: dev.infra.Container("", "EXITED", False, "-") if "container" in v
                  else self.off for k,v in services.items()}
        screen = Mock()
        screen.getmaxyx.return_value = (30, 100)
        screen.getch.side_effect = map(ord, "mCgmASqXqtqq")
        with patch.object(dev, "inspect_services", return_value=(states, {}, {})), \
             patch.object(dev, "snapshot", return_value=states), \
             patch.object(dev.infra, "needs_setup", return_value=False), \
             patch.object(dev, "perform") as perform:
            dev.console(screen, services, self.logs)
            perform.assert_not_called()
        rows = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any("일괄 계획  /  시작" in row for row in rows))
        self.assertTrue(any("일괄 계획  /  종료" in row for row in rows))

    def test_tui_confirm_and_finish(self):
        from unittest.mock import Mock, patch
        import time
        services = dev.load(self.root)
        screen = Mock()
        screen.getmaxyx.return_value = (18, 105)
        keys = iter("asY")
        rows = []
        screen.addnstr.side_effect = lambda y, x, text, *args: rows.append(text)
        deadline = time.monotonic() + 4

        def read_key():
            if time.monotonic() > deadline:
                self.fail("일괄 진행 화면에서 완료 결과가 표시되지 않았습니다.")
            key = next(keys, None)
            if key:
                return ord(key)
            if any("일괄 시작  완료" in row for row in rows):
                return ord("q")
            time.sleep(.01)
            return -1

        screen.getch.side_effect = read_key
        states = dict.fromkeys(services, self.off)
        with patch.object(dev, "inspect_services", return_value=(states, {}, {})), \
             patch.object(dev, "snapshot", return_value=states), \
             patch.object(dev, "confirmed_action") as action, \
             patch.object(dev, "wait_ready", return_value="READY"):
            dev.console(screen, services, self.logs)
        self.assertEqual(action.call_count, len(services))
        self.assertTrue(any("일괄 진행" in row for row in rows))
        self.assertTrue(any("REQUIRES" in row for row in rows))

    def test_shared_container_rechecked_before_stop(self):
        from unittest.mock import patch
        self.services["store"]["container"] = "db"
        self.states["store"] = dev.infra.Container("example", "RUNNING", True, "HEALTHY")
        plan = dev.batch_plan(self.services, self.states, ["store"], stop=True)
        changed = dict(self.states, web=self.on)
        with patch.object(dev, "snapshot", side_effect=[self.states, changed]), \
             patch.object(dev, "perform") as perform:
            with self.assertRaisesRegex(ValueError, "연결 서비스"):
                dev.run_batch(self.services, self.logs, plan, stop=True, report=lambda text: None)
            perform.assert_not_called()

    def test_full_stage_and_selected_plan_labels(self):
        self.services["worker"] = dict(self.services["web"], port=45503)
        self.services["web"]["after"] = ["worker"]
        self.states["worker"] = self.off
        lines = list(dev.dependency_lines("web", self.services, self.states))
        self.assertIn("전체 시작 3단계", lines)
        self.assertIn("필수 의존성  store OFF", lines)
        self.assertIn("함께 선택 시 시작 순서  worker 이후", lines)
        plan = dev.batch_plan(self.services, self.states, ["web"])
        self.assertEqual([(row.step, row.name) for row in plan], [(1, "store"), (2, "web")])
        self.assertNotIn("worker", " ".join(dev.batch_lines(plan, self.services, False)))
        plan = dev.batch_plan(self.services, self.states)
        self.assertIn("worker 이후", " ".join(dev.batch_lines(plan, self.services, False)))
        plan = dev.batch_plan(self.services, self.states, stop=True)
        self.assertNotIn("시작 순서", " ".join(dev.batch_lines(plan, self.services, True)))

    def test_case_insensitive_selection_toggle(self):
        from unittest.mock import Mock, patch
        config = {name: dict(cwd=".", command=["app"], watch=name, port=port)
                  for port, name in enumerate(("one", "two"), 45501)}
        (self.root / "dev.local.yaml").write_text(yaml.safe_dump({"services": config}))
        services = dev.load(self.root)
        states = dict.fromkeys(services, self.off)
        for sequence in ("masqxqasnq", "MASQXQASNQ", "mAsQXqaSnQ"):
            with self.subTest(sequence=sequence):
                screen = Mock()
                screen.getmaxyx.return_value = (24, 100)
                screen.getch.side_effect = map(ord, sequence)
                with patch.object(dev, "inspect_services", return_value=(states, {}, {})), \
                     patch.object(dev, "snapshot", return_value=states), \
                     patch.object(dev, "perform") as perform:
                    dev.console(screen, services, self.logs)
                    perform.assert_not_called()
                rows = [c.args[2] for c in screen.addnstr.call_args_list]
                self.assertTrue(any("선택 1 " in row for row in rows))
                self.assertTrue(any("선택 2 " in row for row in rows))
                self.assertTrue(any("전체해제" in row for row in rows))
                self.assertEqual(sum("일괄 계획  /" in row for row in rows), 2)
                self.assertTrue(any("one 시작?" in row for row in rows))

class ReviewApiModeTest(unittest.TestCase):
    def test_review_option_only_changes_local_api_launch(self):
        services = {"api": {"command": ["bash", "../slime-security/local_cognito/run.sh", "api"]},
                    "worker": {"command": ["bash", "scripts/dev_game.sh", "worker"]}}
        dev.configure_review_api(services, "--review-api")
        self.assertEqual(services["api"]["command"][-1], "--review-api")
        self.assertEqual(services["worker"]["command"][-1], "worker")
        with self.assertRaises(dev.ServiceConfigError):
            dev.configure_review_api({"worker": services["worker"]}, "--review-api")

    def test_review_session_retries_failed_copy_then_pins_one_directory(self):
        from unittest.mock import patch
        services = {"api": {"command": dev.LOCAL_API_LAUNCHER},
                    "worker": {"command": [*dev.infra.GAME, "worker"]}}
        dev.configure_review_api(services, "--review-api")
        session = services["worker"][dev.REVIEW_MAP_SESSION]
        self.assertIs(session, services["api"][dev.REVIEW_MAP_SESSION])
        with tempfile.TemporaryDirectory() as tmp, patch.object(dev.subprocess, "run") as run:
            root = Path(tmp).resolve()
            directory = root / dev.REVIEW_CACHE / ("a" * 64)
            run.return_value.returncode = 1
            run.return_value.stderr = "hash mismatch"
            run.return_value.stdout = ""
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                session.prepare(root, root)
            run.return_value.returncode = 0
            run.return_value.stdout = str(directory)
            for _ in services:
                self.assertEqual(session.prepare(root, root), directory)
            self.assertEqual(run.call_count, 2)
