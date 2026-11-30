import io
import json
import re
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import nara_live_export
import nara_web
from nara_web import build_html, build_json


class BottleVolumeTest(unittest.TestCase):
    def test_unspecified_milk_appears_in_table_api_and_formula_totals(self):
        event = {
            "childKey": "child",
            "trackGroupKey": "FEED",
            "trackTypeKey": "FEED.BOTTLE",
            "beginDt": 1787413500000,
            "payload": {
                "bottleVolumeNum": 855,
                "bottleVolumeExp": 1,
                "bottleVolumeUnit": "ML",
            },
        }
        args = dict(
            latest_feed={"child": event},
            latest_diaper={},
            latest_poopy_diapers_map={},
            child_map={"child": "Child"},
            generated_at=event["beginDt"],
        )
        self.assertIn("Bottle (85.5 mL)", build_html(**args))
        self.assertEqual(build_json(**args)["children"][0]["feed"]["label"], "Bottle (85.5 mL)")
        totals = nara_web.milk_totals_by_day([event], args["child_map"])
        self.assertEqual(totals["series"][0]["daily"], [85.5])
        self.assertEqual(totals["series"][0]["formulaDaily"], [85.5])
        self.assertEqual(totals["series"][0]["breastMilkPercent"], [0.0])

    def test_explicit_components_take_precedence_over_total(self):
        for breast, formula in ((30, None), (None, 40), (30, 40), (0, None), (None, 0)):
            with self.subTest(breast=breast, formula=formula):
                payload = {"bottleVolumeNum": 100, "bottleVolumeExp": 0, "bottleVolumeUnit": "ML"}
                for prefix, value in (("bottleBreastMilkVolume", breast), ("bottleFormulaVolume", formula)):
                    if value is not None:
                        payload[f"{prefix}Num"] = value
                        payload[f"{prefix}Exp"] = 0
                self.assertEqual(nara_web.bottle_milk_components(payload), (breast, formula, "ML"))
                self.assertEqual(nara_web.bottle_volume(payload), ((breast or 0) + (formula or 0), "ML"))

    def test_missing_or_incomplete_total_does_not_invent_volume(self):
        for payload in ({}, {"bottleVolumeNum": 100}, {"bottleVolumeExp": 1}):
            with self.subTest(payload=payload):
                self.assertEqual(nara_web.bottle_volume(payload), (None, None))
                self.assertEqual(nara_web.bottle_milk_components(payload), (None, None, None))


class BuildJsonTest(unittest.TestCase):
    def test_normalizes_fractional_timestamps_to_integer_milliseconds(self):
        child_key = "child"
        payload = build_json(
            latest_feed={child_key: {"beginDt": 1783940152000.5}},
            latest_diaper={child_key: {"beginDt": 1783940136125.748}},
            latest_poopy_diapers_map={child_key: {"beginDt": 1783892553000.25}},
            child_map={child_key: "Child"},
            generated_at=1783948813585.75,
        )

        child = payload["children"][0]
        self.assertEqual(payload["generatedAt"], 1783948813585)
        self.assertEqual(child["feed"]["beginDt"], 1783940152000)
        self.assertEqual(child["diaper"]["beginDt"], 1783940136125)
        self.assertEqual(child["lastPoopDiaperBeginDt"], 1783892553000)
        self.assertIsInstance(payload["generatedAt"], int)
        self.assertIsInstance(child["feed"]["beginDt"], int)
        self.assertIsInstance(child["diaper"]["beginDt"], int)
        self.assertIsInstance(child["lastPoopDiaperBeginDt"], int)


class WebFeedSummaryTest(unittest.TestCase):
    @mock.patch("nara_web.nara_app_signed_out", return_value=False)
    @mock.patch("nara_web.fetch_live_data")
    def test_web_pairs_latest_feeds_by_child_and_local_day(self, fetch, signed_out):
        midnight = nara_web.local_midnight_ms(1787413500000)

        def feed(child, kind, offset):
            return {
                "childKey": child,
                "trackGroupKey": "FEED",
                "trackTypeKey": f"FEED.{kind}",
                "beginDt": midnight + offset,
            }

        fetch.return_value = ({
            "children": {"a": "Baby A", "b": "Baby B", "c": "Baby C"},
            "events": [
                feed("a", "SOLID", 3000),
                feed("a", "BOTTLE", 2000),
                feed("a", "BREAST", 1000),
                feed("b", "SOLID", 0),
                feed("b", "COMBO", 2000),
                feed("c", "SOLID", -1),
                feed("c", "BOTTLE", 1000),
            ],
        }, False)

        def request(path):
            handler = SimpleNamespace(
                path=path,
                headers={},
                server=SimpleNamespace(password_hash=None),
                wfile=io.BytesIO(),
                send_response=mock.Mock(),
                send_header=mock.Mock(),
                end_headers=mock.Mock(),
            )
            nara_web.Handler.do_GET(handler)
            handler.send_response.assert_called_once_with(200)
            return handler.wfile.getvalue().decode()

        page = request("/")
        rows = page.split("<tbody>")[1].split("</tbody>")[0]
        self.assertEqual(rows.count("<tr>"), 3)
        self.assertEqual(rows.count('<tr class="older-feed">'), 2)
        self.assertRegex(rows, r'>Baby A<.*>Solid<.*</tr><tr class="older-feed">.*>Previous Bottle<')
        self.assertRegex(rows, r'>Baby B<.*>Combo<.*</tr><tr class="older-feed">.*>Previous Solid<')
        self.assertRegex(rows, r">Baby C<.*>Bottle<")
        self.assertNotIn(">Breast<", rows)

        children = json.loads(request("/json"))["children"]
        self.assertEqual([child["feed"]["label"] for child in children], ["Solid", "Combo", "Bottle"])
        self.assertEqual(children[0]["previousFeed"], {"label": "Bottle", "beginDt": midnight + 2000})
        self.assertEqual(children[1]["previousFeed"], {"label": "Solid", "beginDt": midnight})
        self.assertNotIn("previousFeed", children[2])


class RoutineIndicatorTest(unittest.TestCase):
    def test_web_and_api_order_routine_icons_oldest_first(self):
        args = dict(
            latest_feed={"child": {"beginDt": 1000}},
            latest_diaper={},
            latest_poopy_diapers_map={},
            child_map={"child": "Child"},
            generated_at=5000,
            vitamins={"child": [{"beginDt": 4000}, {"beginDt": 2000}]},
            medications={"child": [{"beginDt": 3000.5, "note": "With food", "payload": {"routineName": "Medicine"}}]},
            baths={"child": [{"beginDt": 1000}]},
        )

        page = build_html(**args)
        self.assertEqual(re.findall(r'>([🛁💊💉])</button>', page), ["🛁", "💊", "💉", "💊"])
        child = build_json(**args)["children"][0]
        self.assertEqual(child["routineIcons"], ["🛁", "💊", "💉", "💊"])
        self.assertEqual([detail["icon"] for detail in child["routineDetails"]], child["routineIcons"])
        self.assertEqual(child["routineDetails"][2], {
            "icon": "💉", "name": "Medicine", "note": "With food", "beginDt": 3000,
        })
        self.assertEqual(child["vitaminsToday"], 2)
        self.assertEqual(child["medicationToday"], 1)
        self.assertEqual(child["bathsToday"], 1)

    def test_web_status_icon_includes_routine_note_and_time(self):
        child_key = "child"
        begin_dt = 1787413500000
        medication = {
            "trackGroupKey": "ROUTINE",
            "childKey": child_key,
            "beginDt": begin_dt,
            "note": "2.5 mL & rest",
            "payload": {"routineName": 'Pain "medicine"'},
        }

        now_ms = begin_dt + (2 * 60 + 15) * 60 * 1000
        with mock.patch("nara_web.time.time", return_value=now_ms / 1000):
            page = build_html(
                latest_feed={child_key: {"beginDt": begin_dt}},
                latest_diaper={},
                latest_poopy_diapers_map={},
                child_map={child_key: "Child"},
                generated_at=now_ms,
                medications={child_key: [medication]},
            )

        expected_time = nara_web.format_routine_event_time(begin_dt)
        self.assertIn('class="status-icon"', page)
        self.assertNotRegex(page, r'class="status-icon"[^>]*\btitle=')
        self.assertIn('aria-describedby="routine-0-0"', page)
        self.assertIn('id="routine-0-0" class="routine-tooltip" role="tooltip" popover="manual"', page)
        self.assertIn("Pain &quot;medicine&quot;", page)
        self.assertIn("Note: 2.5 mL &amp; rest", page)
        self.assertIn(f"When: {expected_time}\n= 2 hours 15 minutes ago", page)

    def test_routine_count_api_remains_numeric(self):
        child_key = "child"
        now_ms = 1787413500000
        midnight_ms = nara_web.local_midnight_ms(now_ms)
        events = [
            {
                "trackGroupKey": "ROUTINE",
                "childKey": child_key,
                "beginDt": midnight_ms + offset,
                "payload": {"routineName": "Medication"},
            }
            for offset in (1000, 2000)
        ]

        self.assertEqual(
            nara_web.routine_counts_today(events, ["medication"], now_ms),
            {child_key: 2},
        )


class CommandRunTest(unittest.TestCase):
    @mock.patch("nara_live_export.subprocess.run")
    def test_commands_do_not_inherit_terminal_stdin(self, subprocess_run):
        subprocess_run.return_value = SimpleNamespace(
            returncode=0,
            stdout="",
            stderr="",
        )

        nara_live_export.run(["adb", "devices"])

        self.assertIs(
            subprocess_run.call_args.kwargs["stdin"],
            nara_live_export.subprocess.DEVNULL,
        )


class LiveUpdateTest(unittest.TestCase):
    def make_cache_server(self):
        return SimpleNamespace(
            adb_path="adb",
            adb_device="emulator-5554",
            nara_db_path="nara.db",
            firebase_db_path="firebase.db",
            cache_ttl=10,
            cache_data={"cached": True},
            cache_time=0,
            cache_lock=threading.Lock(),
            db_signature="same",
            inotify_debounce_lock=threading.Lock(),
            inotify_refresh_lock=threading.Lock(),
            inotify_generation=0,
            cache_dirty=False,
        )

    def make_inotify_server(self):
        return SimpleNamespace(
            adb_path="adb",
            adb_device="emulator-5554",
            inotify_stop=threading.Event(),
            inotify_process=None,
            inotify_process_lock=threading.Lock(),
            inotify_debounce_lock=threading.Lock(),
            inotify_refresh_lock=threading.Lock(),
            inotify_debounce_timer=None,
            inotify_generation=0,
            cache_dirty=False,
            inotify_status="starting",
            emulator_check_wakeup=threading.Event(),
            change_condition=threading.Condition(),
            data_revision=0,
            sse_client_count=2,
        )

    @mock.patch("nara_web.adb_pull")
    @mock.patch("nara_web.remote_db_signature", return_value="same")
    def test_matching_signature_avoids_database_pulls(self, signature, adb_pull):
        server = self.make_cache_server()

        data, stale = nara_web.fetch_live_data(server)

        self.assertEqual(data, {"cached": True})
        self.assertFalse(stale)
        signature.assert_called_once_with(server)
        adb_pull.assert_not_called()
        self.assertGreater(server.cache_time, 0)

    @mock.patch("nara_web.collect_live_data", return_value={"fresh": True})
    @mock.patch("nara_web.adb_pull")
    @mock.patch("nara_web.remote_db_signature", side_effect=("changed", "after-pull"))
    def test_changed_signature_pulls_and_rebuilds_cache(self, signature, adb_pull, collect):
        server = self.make_cache_server()

        data, stale = nara_web.fetch_live_data(server)

        self.assertEqual(data, {"fresh": True})
        self.assertFalse(stale)
        self.assertEqual(adb_pull.call_count, 2)
        collect.assert_called_once_with("nara.db", "firebase.db")
        self.assertEqual(server.db_signature, "after-pull")

    @mock.patch("nara_web.collect_live_data", return_value={"fresh": True})
    @mock.patch("nara_web.adb_pull")
    @mock.patch("nara_web.remote_db_signature", return_value="after-pull")
    def test_detected_change_bypasses_fresh_cache(self, signature, adb_pull, collect):
        server = self.make_cache_server()
        server.cache_time = nara_web.time.time()
        server.cache_dirty = True
        server.inotify_generation = 3

        data, stale = nara_web.fetch_live_data(server)

        self.assertEqual(data, {"fresh": True})
        self.assertFalse(stale)
        self.assertEqual(adb_pull.call_count, 2)
        collect.assert_called_once_with("nara.db", "firebase.db")
        signature.assert_called_once_with(server)
        self.assertFalse(server.cache_dirty)

    def test_initial_inotify_start_failure_disables_notifications(self):
        server = self.make_inotify_server()
        process = mock.Mock()
        process.poll.return_value = 1
        process.communicate.return_value = ("inotifyd: inaccessible", None)

        with mock.patch("nara_web.start_inotify_process", return_value=process) as start, mock.patch(
            "nara_web.INOTIFY_STARTUP_GRACE_SECONDS", 0
        ):
            nara_web.inotify_monitor_loop(server)

        start.assert_called_once_with(server)
        self.assertEqual(server.inotify_status, "disabled")

    def test_inotify_restarts_after_a_later_exit(self):
        server = self.make_inotify_server()
        first = mock.Mock()
        first.poll.return_value = None
        first.stdout = []
        second = mock.Mock()
        second.poll.return_value = None

        def stop_after_restart():
            server.inotify_stop.set()
            yield from ()

        second.stdout = stop_after_restart()

        with mock.patch(
            "nara_web.start_inotify_process", side_effect=(first, second)
        ) as start, mock.patch("nara_web.INOTIFY_STARTUP_GRACE_SECONDS", 0), mock.patch(
            "nara_web.INOTIFY_RESTART_DELAY_SECONDS", 0
        ):
            nara_web.inotify_monitor_loop(server)

        self.assertEqual(start.call_count, 2)
        self.assertNotEqual(server.inotify_status, "disabled")
        self.assertTrue(server.emulator_check_wakeup.is_set())

    @mock.patch("nara_web.fetch_live_data")
    def test_inotify_refreshes_and_publishes_revision(self, fetch):
        server = self.make_inotify_server()
        server.inotify_generation = 4
        server.cache_dirty = True
        server.inotify_debounce_timer = mock.Mock()

        with self.assertLogs(level="INFO") as logs:
            nara_web.refresh_after_inotify(server, 4)

        fetch.assert_called_once_with(server)
        self.assertIsNone(server.inotify_debounce_timer)
        self.assertEqual(server.data_revision, 1)
        self.assertIn("Android database changed; refreshing", logs.output[0])
        self.assertIn("Notifying 2 browsers of revision 1", logs.output[1])

    @mock.patch("nara_web.fetch_live_data")
    def test_queued_obsolete_inotify_refresh_is_discarded(self, fetch):
        server = self.make_inotify_server()
        server.inotify_generation = 4
        server.cache_dirty = True

        class AdvanceGenerationBeforeLock:
            def __enter__(self):
                with server.inotify_debounce_lock:
                    server.inotify_generation = 5

            def __exit__(self, *_args):
                return False

        server.inotify_refresh_lock = AdvanceGenerationBeforeLock()
        nara_web.refresh_after_inotify(server, 4)

        fetch.assert_not_called()
        self.assertEqual(server.data_revision, 0)

    @mock.patch("nara_web.adb_pull")
    def test_debounce_only_publishes_when_client_already_refreshed(self, adb_pull):
        server = self.make_cache_server()
        server.cache_time = nara_web.time.time()
        server.inotify_generation = 4
        server.inotify_stop = threading.Event()
        server.inotify_debounce_timer = mock.Mock()
        server.change_condition = threading.Condition()
        server.data_revision = 0
        server.sse_client_count = 2

        with self.assertLogs(level="INFO") as logs:
            nara_web.refresh_after_inotify(server, 4)

        adb_pull.assert_not_called()
        self.assertEqual(server.data_revision, 1)
        self.assertIn("already refreshed by a client request", logs.output[0])
        self.assertIn("Notifying 2 browsers of revision 1", logs.output[1])

    @mock.patch("nara_web.threading.Timer")
    def test_inotify_event_immediately_marks_cache_dirty(self, timer):
        server = self.make_inotify_server()

        nara_web.schedule_inotify_refresh(server)

        self.assertTrue(server.cache_dirty)
        self.assertEqual(server.inotify_generation, 1)
        timer.return_value.start.assert_called_once_with()

    @mock.patch("nara_web.subprocess.Popen")
    def test_inotify_watches_for_modifications(self, popen):
        server = self.make_inotify_server()

        nara_web.start_inotify_process(server)

        command = popen.call_args.args[0]
        self.assertIn(f"{nara_web.REMOTE_NARA_DB}:c", command)
        self.assertIn(f"{nara_web.REMOTE_FIREBASE_DB}:c", command)
        options = popen.call_args.kwargs
        if nara_web.sys.platform == "cygwin":
            self.assertNotIn("creationflags", options)
            self.assertNotIn("start_new_session", options)
        elif nara_web.os.name == "nt":
            self.assertEqual(
                options["creationflags"],
                nara_web.subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            self.assertTrue(options["start_new_session"])

    def test_stopping_inotify_waits_for_process_exit(self):
        process = mock.Mock()
        process.poll.return_value = None

        nara_web.stop_inotify_process(process)

        process.terminate.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=2.0)

    def test_stopping_stuck_inotify_kills_process(self):
        process = mock.Mock()
        process.poll.return_value = None
        process.wait.side_effect = (nara_web.subprocess.TimeoutExpired("adb", 2), None)

        nara_web.stop_inotify_process(process)

        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()
        self.assertEqual(process.wait.call_count, 2)

    def test_ctrl_c_exit_code_stops_server_instead_of_restarting(self):
        server = self.make_inotify_server()
        server.shutdown = mock.Mock()
        process = mock.Mock()
        process.poll.return_value = 130
        process.returncode = 130
        process.communicate.return_value = ("", None)

        with mock.patch("nara_web.start_inotify_process", return_value=process), mock.patch(
            "nara_web.INOTIFY_STARTUP_GRACE_SECONDS", 0
        ), self.assertLogs(level="INFO") as logs:
            nara_web.inotify_monitor_loop(server)

        server.shutdown.assert_called_once_with()
        self.assertTrue(server.inotify_stop.is_set())
        self.assertEqual(server.inotify_status, "stopping")
        self.assertIn("Ctrl-C interrupted inotifyd", logs.output[0])

    def test_web_page_subscribes_to_change_events(self):
        page = build_html({}, {}, {}, {}, 0)

        self.assertIn('new EventSource("/events")', page)
        self.assertIn('addEventListener("ready", refreshContent)', page)
        self.assertIn('addEventListener("changed", refreshContent)', page)
        self.assertIn("refreshQueued = true", page)
        self.assertIn("if (refreshQueued)", page)

    @mock.patch("nara_web.fetch_live_data")
    def test_request_during_supervised_startup_returns_starting_page(self, fetch):
        handler = SimpleNamespace(
            path="/",
            headers={},
            server=SimpleNamespace(
                password_hash=None,
                emulator_avd="Nara_Tablet",
                emulator_ready=threading.Event(),
            ),
            send_emulator_starting=mock.Mock(),
        )

        nara_web.Handler.do_GET(handler)

        handler.send_emulator_starting.assert_called_once_with(html_page=True)
        fetch.assert_not_called()

    def test_sse_ready_event_waits_for_first_live_data(self):
        live_data_ready = threading.Event()
        inotify_stop = threading.Event()
        change_condition = mock.MagicMock()

        def finish_startup(_timeout):
            live_data_ready.set()
            return True

        def finish_stream(*_args, **_kwargs):
            inotify_stop.set()
            return True

        live_data_ready.wait = mock.Mock(side_effect=finish_startup)
        change_condition.wait_for.side_effect = finish_stream
        server = SimpleNamespace(
            change_condition=change_condition,
            sse_client_count=0,
            data_revision=0,
            inotify_stop=inotify_stop,
            emulator_avd="Nara_Tablet",
            live_data_ready=live_data_ready,
        )
        handler = SimpleNamespace(
            wfile=io.BytesIO(),
            send_response=mock.Mock(),
            send_header=mock.Mock(),
            end_headers=mock.Mock(),
        )

        nara_web.Handler.send_event_stream(handler, server)

        stream = handler.wfile.getvalue().decode("utf-8")
        self.assertLess(
            stream.index(": waiting for Android emulator"),
            stream.index("event: ready"),
        )

    @mock.patch("nara_web.nara_app_signed_out", return_value=False)
    @mock.patch("nara_web.fetch_live_data")
    def test_json_generated_at_is_response_time_not_cached_snapshot_time(self, fetch, auth):
        fetch.return_value = (
            {
                "events": [],
                "children": {},
                "generatedAt": 1000,
            },
            False,
        )
        handler = SimpleNamespace(
            path="/json",
            headers={},
            server=SimpleNamespace(password_hash=None),
            wfile=io.BytesIO(),
            send_response=mock.Mock(),
            send_header=mock.Mock(),
            end_headers=mock.Mock(),
        )

        with mock.patch("nara_web.time.time", return_value=1785510123.456):
            nara_web.Handler.do_GET(handler)

        payload = json.loads(handler.wfile.getvalue())
        self.assertEqual(payload["generatedAt"], 1785510123456)


class NaraSignInTest(unittest.TestCase):
    def make_server(self):
        return SimpleNamespace(
            adb_path="adb", adb_device="emulator-5554",
            auth_check_lock=threading.Lock(), password_hash=None,
        )

    @mock.patch("nara_web.run")
    def test_sign_out_is_cached_and_logs_once_then_logs_recovery(self, run):
        server = self.make_server()
        run.return_value = "signed-out"
        with self.assertLogs(level="WARNING") as logs:
            self.assertTrue(nara_web.nara_app_signed_out(server))
            self.assertTrue(nara_web.nara_app_signed_out(server))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("signed out", logs.output[0])
        run.assert_called_once()
        server.auth_check_until = 0
        run.return_value = "signed-in"
        with self.assertLogs(level="INFO") as logs:
            self.assertFalse(nara_web.nara_app_signed_out(server))
        self.assertIn("signed in again", logs.output[0])

    @mock.patch("nara_web.run", return_value="")
    def test_unknown_auth_state_does_not_invent_sign_out_or_recovery(self, run):
        server = self.make_server()
        self.assertFalse(nara_web.nara_app_signed_out(server))
        server.app_signed_out = True
        server.auth_check_until = 0
        self.assertTrue(nara_web.nara_app_signed_out(server))

    @mock.patch("nara_web.fetch_live_data")
    @mock.patch("nara_web.nara_app_signed_out", return_value=True)
    def test_signed_out_requests_do_not_serve_stale_data(self, auth, fetch):
        for path in ("/", "/json", "/plot"):
            with self.subTest(path=path):
                handler = SimpleNamespace(
                    path=path, headers={}, server=self.make_server(),
                    send_nara_signed_out=mock.Mock(),
                )
                nara_web.Handler.do_GET(handler)
                handler.send_nara_signed_out.assert_called_once_with(
                    html_page=path != "/json"
                )
        fetch.assert_not_called()

    def test_signed_out_responses_explain_recovery(self):
        for html_page in (False, True):
            with self.subTest(html_page=html_page):
                handler = SimpleNamespace(
                    wfile=io.BytesIO(), send_response=mock.Mock(),
                    send_header=mock.Mock(), end_headers=mock.Mock(),
                )
                nara_web.Handler.send_nara_signed_out(handler, html_page)
                handler.send_response.assert_called_once_with(503)
                handler.send_header.assert_any_call("X-NaraGaiden-Error", "nara-signed-out")
                body = handler.wfile.getvalue().decode()
                self.assertIn("signed out", body)
                if html_page:
                    self.assertIn('http-equiv="refresh"', body)


class EmulatorSupervisorTest(unittest.TestCase):
    def setUp(self):
        auth_check = mock.patch("nara_web.nara_app_signed_out", return_value=False)
        auth_check.start()
        self.addCleanup(auth_check.stop)

    def make_server(self, process=None):
        return SimpleNamespace(
            adb_path="adb",
            adb_device="emulator-5554",
            emulator_avd="Nara_Tablet",
            emulator_path="emulator",
            emulator_args=["-no-window"],
            emulator_app_package="com.naraorganics.nara",
            emulator_check_interval=0,
            emulator_failure_threshold=2,
            emulator_boot_timeout=180,
            emulator_process=process,
            emulator_process_lock=threading.Lock(),
            emulator_boot_started_at=None,
            emulator_ready=threading.Event(),
            emulator_check_wakeup=threading.Event(),
            inotify_stop=threading.Event(),
            emulator_owned=process is not None,
            emulator_adopted=False,
            change_condition=threading.Condition(),
            live_data_ready=threading.Event(),
            shutdown=mock.Mock(),
        )

    def test_emulator_arguments_default_to_headless(self):
        with mock.patch.dict(nara_web.os.environ, {}, clear=True):
            self.assertEqual(
                nara_web.configured_emulator_args(),
                ["-no-window", "-no-audio", "-no-boot-anim"],
            )

    @mock.patch("nara_web.run", return_value="Small_Phone_THIS\r\nNara_Tablet\r\n")
    def test_validates_available_avd(self, run):
        nara_web.validate_emulator_avd(self.make_server())

        run.assert_called_once_with(
            ["emulator", "-list-avds"], timeout=nara_web.adb_timeout_seconds()
        )

    @mock.patch("nara_web.threading.Thread")
    @mock.patch("nara_web.run", return_value="Small_Phone_THIS\n")
    def test_missing_avd_fails_before_starting_supervisor(self, run, thread):
        with self.assertRaisesRegex(RuntimeError, "Available AVDs: Small_Phone_THIS"):
            nara_web.start_emulator_supervisor(self.make_server())

        thread.assert_not_called()

    @mock.patch("nara_web.run", return_value="")
    def test_reports_no_available_avds(self, run):
        with self.assertRaisesRegex(RuntimeError, r"Available AVDs: \(none\)"):
            nara_web.validate_emulator_avd(self.make_server())

    def test_empty_emulator_arguments_restore_normal_ui(self):
        with mock.patch.dict(
            nara_web.os.environ, {"NARA_EMULATOR_ARGS": ""}, clear=True
        ):
            self.assertEqual(nara_web.configured_emulator_args(), [])

    def test_prints_stop_command_for_adopted_emulator(self):
        server = self.make_server()
        server.emulator_adopted = True

        with mock.patch("builtins.print") as print_message:
            nara_web.print_adopted_emulator_stop_message(server)

        self.assertEqual(print_message.call_count, 2)
        self.assertIn("already running", print_message.call_args_list[0].args[0])
        self.assertIn(
            "adb -s emulator-5554 emu kill",
            print_message.call_args_list[1].args[0],
        )

    def test_does_not_print_stop_command_for_managed_emulator(self):
        server = self.make_server()

        with mock.patch("builtins.print") as print_message:
            nara_web.print_adopted_emulator_stop_message(server)

        print_message.assert_not_called()

    @mock.patch("nara_web.adb_supervisor_run")
    def test_watchdog_gets_boot_and_foreground_state_in_one_adb_call(self, adb_run):
        server = self.make_server()
        adb_run.return_value = (
            "NARA_BOOT=1\n"
            "mResumedActivity: ActivityRecord{abc u0 "
            "com.naraorganics.nara/.MainActivity t42}\n"
        )

        problem, package = nara_web.emulator_watchdog_status(server)

        self.assertIsNone(problem)
        self.assertEqual(package, "com.naraorganics.nara")
        adb_run.assert_called_once_with(
            server, "shell", nara_web.ANDROID_WATCHDOG_COMMAND
        )

    @mock.patch("nara_web.adb_supervisor_run")
    def test_finds_resumed_android_package(self, adb_run):
        adb_run.return_value = (
            "NARA_BOOT=1\n"
            "mResumedActivity: ActivityRecord{abc u0 "
            "com.naraorganics.nara/.MainActivity t42}\n"
        )

        package = nara_web.foreground_android_package(self.make_server())

        self.assertEqual(package, "com.naraorganics.nara")

    @mock.patch("nara_web.threading.Thread")
    @mock.patch("nara_web.run")
    @mock.patch("nara_web.subprocess.Popen")
    def test_starts_configured_avd_with_extra_arguments(self, popen, run, thread):
        server = self.make_server()
        popen.return_value.poll.return_value = None

        nara_web.start_managed_emulator(server)

        if nara_web.sys.platform == "cygwin":
            popen.assert_not_called()
            command = run.call_args.args[0]
            self.assertEqual(command[1:], [
                "--hide", "emulator", "-avd", "Nara_Tablet", "-no-window"
            ])
            self.assertTrue(run.call_args.kwargs["start_new_session"])
            self.assertIsNone(server.emulator_process)
            self.assertTrue(server.emulator_owned)
            thread.assert_not_called()
            return

        self.assertEqual(
            popen.call_args.args[0],
            ["emulator", "-avd", "Nara_Tablet", "-no-window"],
        )
        self.assertIs(server.emulator_process, popen.return_value)
        options = popen.call_args.kwargs
        if nara_web.os.name == "nt":
            self.assertEqual(
                options["creationflags"],
                nara_web.subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            self.assertTrue(options["start_new_session"])
        self.assertIs(
            thread.call_args.kwargs["target"],
            nara_web.managed_emulator_monitor_loop,
        )
        thread.return_value.start.assert_called_once_with()

    def test_ctrl_c_exit_from_emulator_stops_server(self):
        process = mock.Mock()
        process.poll.return_value = 130
        server = self.make_server(process)

        with self.assertLogs(level="INFO") as logs:
            nara_web.managed_emulator_monitor_loop(server, process)

        server.shutdown.assert_called_once_with()
        self.assertTrue(server.inotify_stop.is_set())
        self.assertIn("Ctrl-C interrupted Android emulator", logs.output[0])

    @mock.patch("nara_web.run")
    def test_stops_detached_emulator_gracefully(self, run):
        server = self.make_server()
        server.emulator_owned = True

        with mock.patch("nara_web.emulator_runs_on_windows", return_value=True), mock.patch(
            "nara_web.stop_windows_emulator"
        ) as stop_windows:
            nara_web.stop_managed_emulator(server)

        run.assert_called_once_with(
            ["adb", "-s", "emulator-5554", "emu", "kill"],
            timeout=5.0,
        )
        stop_windows.assert_called_once_with(server, True)
        self.assertFalse(server.emulator_owned)

    def test_cleans_up_before_relaunching_after_windows_launcher_exits(self):
        process = mock.Mock()
        process.poll.return_value = 1
        server = self.make_server(process)

        def start_after_cleanup(_server):
            self.assertIsNone(server.emulator_process)
            server.inotify_stop.set()

        with mock.patch("nara_web.emulator_runs_on_windows", return_value=True), mock.patch(
            "nara_web.emulator_watchdog_status", return_value=("ADB offline", None)
        ), mock.patch("nara_web.recover_adb"), mock.patch(
            "nara_web.run", side_effect=RuntimeError("ADB timed out")
        ), mock.patch("nara_web.stop_windows_emulator") as stop_windows, mock.patch(
            "nara_web.start_managed_emulator", side_effect=start_after_cleanup
        ) as start:
            server.inotify_stop.wait = mock.Mock(return_value=False)
            nara_web.emulator_supervisor_loop(server)

        stop_windows.assert_called_once_with(server, False)
        start.assert_called_once_with(server)

    def test_leaves_adopted_emulator_running_on_server_shutdown(self):
        server = self.make_server()
        server.emulator_adopted = True

        with mock.patch("nara_web.run") as run, mock.patch(
            "nara_web.stop_windows_emulator"
        ) as stop_windows:
            nara_web.stop_managed_emulator(server)

        run.assert_not_called()
        stop_windows.assert_not_called()

    def test_relaunches_nara_when_another_app_is_foreground(self):
        server = self.make_server()

        def stop_after_launch(_server):
            server.inotify_stop.set()

        with mock.patch(
            "nara_web.emulator_watchdog_status",
            return_value=(None, "com.android.launcher"),
        ), mock.patch(
            "nara_web.launch_nara_android_app", side_effect=stop_after_launch
        ) as launch:
            nara_web.emulator_supervisor_loop(server)

        launch.assert_called_once_with(server)
        self.assertTrue(server.emulator_ready.is_set())

    def test_restarts_live_managed_emulator_after_failure_threshold(self):
        process = mock.Mock()
        process.poll.return_value = None
        server = self.make_server(process)

        def stop_after_restart(_server):
            server.inotify_stop.set()

        with mock.patch(
            "nara_web.emulator_watchdog_status",
            return_value=("ADB timed out", None),
        ), mock.patch(
            "nara_web.restart_managed_emulator", side_effect=stop_after_restart
        ) as restart:
            nara_web.emulator_supervisor_loop(server)

        restart.assert_called_once_with(server)

    def test_waits_for_threshold_if_preexisting_emulator_later_fails(self):
        server = self.make_server()
        health_results = iter((None, "ADB timed out", "ADB timed out"))

        def health(_server):
            return next(health_results), "com.naraorganics.nara"

        def stop_after_restart(_server):
            server.inotify_stop.set()

        with mock.patch("nara_web.emulator_watchdog_status", side_effect=health), mock.patch(
            "nara_web.start_managed_emulator"
        ) as start, mock.patch(
            "nara_web.restart_managed_emulator", side_effect=stop_after_restart
        ) as restart:
            nara_web.emulator_supervisor_loop(server)

        start.assert_not_called()
        restart.assert_called_once_with(server)

    def test_does_not_restart_managed_emulator_during_boot_grace(self):
        process = mock.Mock()
        process.poll.return_value = None
        server = self.make_server(process)
        server.emulator_boot_started_at = 100
        server.emulator_check_interval = 60

        def stop_after_wait(_timeout):
            server.inotify_stop.set()
            return True

        server.emulator_check_wakeup.wait = mock.Mock(side_effect=stop_after_wait)
        with mock.patch(
            "nara_web.emulator_watchdog_status",
            return_value=(nara_web.EMULATOR_BOOTING_PROBLEM, None),
        ), mock.patch("nara_web.time.monotonic", return_value=110), mock.patch(
            "nara_web.restart_managed_emulator"
        ) as restart:
            nara_web.emulator_supervisor_loop(server)

        restart.assert_not_called()
        server.emulator_check_wakeup.wait.assert_called_once_with(
            nara_web.EMULATOR_STARTUP_CHECK_INTERVAL_SECONDS
        )

    def test_detached_launch_restarts_after_boot_timeout(self):
        server = self.make_server()
        server.emulator_owned = True
        server.emulator_boot_started_at = 0
        server.emulator_check_wakeup.wait = mock.Mock(return_value=False)

        def stop_after_restart(_server):
            server.inotify_stop.set()

        with mock.patch(
            "nara_web.emulator_watchdog_status",
            return_value=(nara_web.EMULATOR_BOOTING_PROBLEM, None),
        ), mock.patch(
            "nara_web.time.monotonic", side_effect=[179, 180, 181]
        ), mock.patch(
            "nara_web.restart_managed_emulator", side_effect=stop_after_restart
        ) as restart:
            nara_web.emulator_supervisor_loop(server)

        restart.assert_called_once_with(server)


if __name__ == "__main__":
    unittest.main()
