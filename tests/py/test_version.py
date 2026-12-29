from __future__ import annotations

import contextlib
import importlib
import io
import unittest
from unittest import mock

import _support
from test_auth import BridgeTestCase


class VersionTest(unittest.TestCase):
    """The CC5 version cache and the 5.20 gate (cc5_api.remember_cc5_version, cc5_version, at_least, needs_cc5_52)."""

    def setUp(self):
        self.rl = _support.install_fake_rlpy()
        self.api = _support.fresh_import("cc5_api")

    def test_reads_product_version_and_edition(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RApplication.GetProductEdition.return_value = "CC5PIPE"
        self.api.remember_cc5_version()
        self.assertEqual(self.api.cc5_version(), (5, 20, 2228))
        self.assertEqual(self.api.cc5_edition(), "CC5PIPE")

    def test_at_least_compares_integer_tuples(self):
        # The last four tell integer tuples apart from a compare of strings ("5.7" > "5.20") or decimals (5.7 > 5.2), which
        # agree with them on the first four.
        for v, want in (([5, 13, 2031], False), ([5, 20, 2228], True), ([6, 0, 1], True), ([5, 19, 9], False),
                        ([5, 7, 1], False), ([5, 9, 0], False), ([5, 100, 0], True), ([10, 0, 0], True)):
            self.rl.RApplication.GetProductVersion.return_value = v
            self.api.remember_cc5_version()
            self.assertIs(self.api.at_least(5, 20), want, v)

    def test_unknown_when_the_read_fails_or_is_not_numbers(self):
        for bad in (RuntimeError("SWIG"), None):
            self.rl.RApplication.GetProductVersion.side_effect = bad
            self.api.remember_cc5_version()
            self.assertIsNone(self.api.cc5_version())   # MagicMock return (side_effect None) is not a version either
            self.assertIs(self.api.at_least(5, 20), False)

    def test_needs_cc5_52_names_the_version(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        self.api.remember_cc5_version()
        self.assertIn("this CC5 reports 5.13.2031", self.api.needs_cc5_52()["error"])
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.api.remember_cc5_version()
        self.assertIsNone(self.api.needs_cc5_52())

    def test_import_reads_nothing(self):
        self.rl.reset_mock()
        _support.fresh_import("cc5_api")
        self.rl.RApplication.GetProductVersion.assert_not_called()

    # --- what the brief and ruling R1 fix beyond those five ---

    def test_the_refusal_is_the_exact_one_line_text_for_a_known_and_an_unknown_version(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 13, 2031]
        self.api.remember_cc5_version()
        self.assertEqual(self.api.needs_cc5_52(), {
            "success": False,
            "error": "This tool needs Character Creator 5.2 or later (CC5 5.20+); this CC5 reports 5.13.2031. "
                     "Update CC5 in the Reallusion Hub."})
        self.api._cc5_version_info = None       # a first read: a re-read would keep the 5.13.2031 above (R14)
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        refusal = self.api.needs_cc5_52()
        self.assertFalse(refusal["success"])
        self.assertIn("this CC5 reports no readable version. Update CC5", refusal["error"])

    def test_the_cache_is_none_until_read_and_then_a_dict_of_version_and_edition(self):
        # Task 2's /health reads this dict on an HTTP thread, and its tests set it by hand in this shape.
        self.assertIsNone(self.api._cc5_version_info)
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RApplication.GetProductEdition.return_value = "CC5PIPE"
        self.api.remember_cc5_version()
        self.assertEqual(self.api._cc5_version_info, {"version": (5, 20, 2228), "edition": "CC5PIPE"})
        self.rl.RApplication.GetProductVersion.return_value = "garbage"
        self.api.remember_cc5_version()
        self.assertEqual(self.api._cc5_version_info, {"version": (5, 20, 2228), "edition": "CC5PIPE"})   # R14: kept

    def test_cc5_version_reads_rlpy_once_when_nothing_is_cached(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.assertEqual(self.api.cc5_version(), (5, 20, 2228))
        self.assertEqual(self.api.cc5_version(), (5, 20, 2228))
        self.assertTrue(self.api.at_least(5, 20))
        self.assertEqual(self.rl.RApplication.GetProductVersion.call_count, 1)

    def test_a_version_that_could_not_be_read_is_not_read_again_until_remembered(self):
        get = self.rl.RApplication.GetProductVersion
        get.side_effect = RuntimeError("SWIG")
        self.assertIsNone(self.api.cc5_version())      # nothing cached: reads once, finds nothing
        get.side_effect = None
        get.return_value = [5, 20, 2228]
        self.assertIsNone(self.api.cc5_version())      # read and unknown: not read again
        self.assertIs(self.api.at_least(5, 20), False)
        self.assertEqual(get.call_count, 1)
        self.api.remember_cc5_version()                # only an explicit read tries again
        self.assertEqual(self.api.cc5_version(), (5, 20, 2228))

    def test_only_two_or_more_plain_ints_make_a_version(self):
        for value, want in (
                ([5, 20], (5, 20, 0)),                  # a missing build counts as 0
                ((5, 20, 2228), (5, 20, 2228)),         # RLPy's IntVector iterates like any sequence
                ([5, 20, 2228, 7], (5, 20, 2228)),      # a fourth part is dropped
                ([5], None), ([], None), (None, None), (5, None), ("5.20", None),
                (["5", "20", "2228"], None), ([5.0, 20.0, 2228.0], None), ([5, None, 1], None),
                ([True, True, True], None)):            # a bool is an int to Python and no version part
            self.api._cc5_version_info = None   # each value is a first read: a re-read keeps a known version (R14)
            self.rl.RApplication.GetProductVersion.return_value = value
            self.api.remember_cc5_version()
            self.assertEqual(self.api.cc5_version(), want, value)

    def test_the_edition_counts_only_when_it_is_text_and_costs_the_version_nothing(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        edition = self.rl.RApplication.GetProductEdition
        for bad in (None, 5, ["CC5PIPE"]):
            edition.return_value = bad
            self.api.remember_cc5_version()
            self.assertIsNone(self.api.cc5_edition(), bad)
        edition.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        self.assertIsNone(self.api.cc5_edition())
        self.assertEqual(self.api.cc5_version(), (5, 20, 2228))

    def test_the_edition_getter_reads_only_the_cache(self):
        # /health and /api serve HTTP threads, which must never reach RLPy: cc5_edition has no read of its own.
        self.assertIsNone(self.api.cc5_edition())
        self.rl.RApplication.GetProductEdition.assert_not_called()
        self.rl.RApplication.GetProductVersion.assert_not_called()

    def test_the_cache_survives_a_reload(self):
        # /reload re-runs the module in the same namespace; a fresh None would send the next gate back to RLPy.
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.api.remember_cc5_version()
        reloaded = importlib.reload(self.api)
        self.assertEqual(reloaded._cc5_version_info["version"], (5, 20, 2228))
        self.rl.RApplication.GetProductVersion.reset_mock()
        self.assertTrue(reloaded.at_least(5, 20))
        self.rl.RApplication.GetProductVersion.assert_not_called()

    # --- ruling R14: one failed read must not shut the 5.20 gate for the whole CC5 session ---

    def test_a_known_version_survives_a_read_that_gives_nothing_usable(self):
        # start_server reads again on the watchdog restart: a failed re-read must not turn a known version into unknown.
        get = self.rl.RApplication.GetProductVersion
        get.return_value = [5, 20, 2228]
        self.api.remember_cc5_version()
        for bad in (RuntimeError("SWIG"), "garbage", None, [5], [], [True, True, True]):
            if isinstance(bad, Exception):
                get.side_effect, get.return_value = bad, None
            else:
                get.side_effect, get.return_value = None, bad
            self.api.remember_cc5_version()
            self.assertEqual(self.api.cc5_version(), (5, 20, 2228), bad)
            self.assertIs(self.api.at_least(5, 20), True, bad)
            self.assertIsNone(self.api.needs_cc5_52(), bad)
        get.side_effect, get.return_value = None, [5, 21, 7]       # and a usable read still replaces it
        self.api.remember_cc5_version()
        self.assertEqual(self.api.cc5_version(), (5, 21, 7))

    def test_a_usable_edition_is_updated_even_when_the_version_read_gives_nothing(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RApplication.GetProductEdition.return_value = "CC5PIPE"
        self.api.remember_cc5_version()
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.rl.RApplication.GetProductEdition.return_value = "CC5STD"
        self.api.remember_cc5_version()
        self.assertEqual(self.api._cc5_version_info, {"version": (5, 20, 2228), "edition": "CC5STD"})

    def test_a_part_that_could_not_be_read_keeps_what_the_cache_held_and_the_dict_is_replaced_whole(self):
        self.rl.RApplication.GetProductVersion.return_value = [5, 20, 2228]
        self.rl.RApplication.GetProductEdition.return_value = "CC5PIPE"
        self.api.remember_cc5_version()
        first = self.api._cc5_version_info
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.rl.RApplication.GetProductEdition.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        second = self.api._cc5_version_info
        self.assertEqual(second, {"version": (5, 20, 2228), "edition": "CC5PIPE"})
        self.assertIsNot(second, first)                  # a new dict: a thread that serves HTTP never sees one change
        self.rl.RApplication.GetProductVersion.side_effect = None
        self.rl.RApplication.GetProductVersion.return_value = [5, 21, 7]
        self.api.remember_cc5_version()
        self.assertIsNot(self.api._cc5_version_info, second)
        self.assertEqual(first, {"version": (5, 20, 2228), "edition": "CC5PIPE"})      # the old dicts stayed as they were
        self.assertEqual(second, {"version": (5, 20, 2228), "edition": "CC5PIPE"})
        self.assertEqual(self.api._cc5_version_info, {"version": (5, 21, 7), "edition": "CC5PIPE"})

    def test_a_first_read_that_fails_still_caches_unknown(self):
        self.rl.RApplication.GetProductVersion.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        self.assertEqual(self.api._cc5_version_info, {"version": None, "edition": None})

    def test_needs_cc5_52_reads_an_unknown_version_once_more_and_opens_the_gate_when_that_works(self):
        get = self.rl.RApplication.GetProductVersion
        self.rl.RApplication.GetProductEdition.return_value = "CC5PIPE"    # only the version read fails
        get.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()                    # the read at start failed: read and unknown
        get.side_effect = None
        get.return_value = [5, 20, 2228]                   # CC5 answers now
        self.assertIs(self.api.at_least(5, 20), False)     # at_least and cc5_version never retry
        self.assertIsNone(self.api.cc5_version())
        self.assertEqual(get.call_count, 1)
        self.assertIsNone(self.api.needs_cc5_52())         # the gate does, and opens
        self.assertEqual(get.call_count, 2)
        self.assertIs(self.api.at_least(5, 20), True)      # the cache holds the version from then on
        self.assertEqual(get.call_count, 2)

    def test_needs_cc5_52_still_refuses_with_no_readable_version_when_the_second_read_fails_too(self):
        get = self.rl.RApplication.GetProductVersion
        get.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        for reads in (2, 3):                               # one more read per call while the version stays unknown
            refusal = self.api.needs_cc5_52()
            self.assertIs(refusal["success"], False)
            self.assertIn("this CC5 reports no readable version. Update CC5", refusal["error"])
            self.assertEqual(get.call_count, reads)

    def test_the_refusal_after_the_second_read_names_what_that_read_found(self):
        get = self.rl.RApplication.GetProductVersion
        get.side_effect = RuntimeError("SWIG")
        self.api.remember_cc5_version()
        get.side_effect = None
        get.return_value = [5, 13, 2031]
        self.assertIn("this CC5 reports 5.13.2031. Update CC5", self.api.needs_cc5_52()["error"])

    def test_needs_cc5_52_reads_nothing_more_for_a_known_version(self):
        get = self.rl.RApplication.GetProductVersion
        for version, refused in (([5, 13, 2031], True), ([5, 20, 2228], False)):
            get.return_value = version
            self.api.remember_cc5_version()
            reads = get.call_count
            self.assertIs(self.api.needs_cc5_52() is not None, refused, version)
            self.assertEqual(get.call_count, reads, version)       # known, too old or not: no retry

    def test_needs_cc5_52_reads_once_when_nothing_was_cached(self):
        get = self.rl.RApplication.GetProductVersion
        get.side_effect = RuntimeError("SWIG")
        self.assertIs(self.api.needs_cc5_52()["success"], False)   # its own first read finds nothing
        self.assertEqual(get.call_count, 1)                         # and it does not look a second time at once


class BridgeVersionTest(BridgeTestCase):
    """What the bridge says about the CC5 version: /health and /api, and the read that fills them (start_server)."""

    def test_health_reports_the_cached_cc5_version(self):
        self.srv.cc5_api._cc5_version_info = {"version": (5, 20, 2228), "edition": "CC5PIPE"}
        status, body = self.get("/health", token=False)
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["cc5_version"], [5, 20, 2228])
        self.assertEqual(body["result"]["version"], "1.1.0")
        self.assertNotIn("cc5_edition", body["result"])

    def test_health_cc5_version_is_null_when_unknown(self):
        self.srv.cc5_api._cc5_version_info = {"version": None, "edition": None}
        self.assertIsNone(self.get("/health", token=False)[1]["result"]["cc5_version"])

    def test_health_without_a_token_says_only_status_service_and_the_two_versions(self):
        self.srv.cc5_api._cc5_version_info = {"version": (5, 20, 2228), "edition": "CC5PIPE"}
        self.assertEqual(self.get("/health", token=False)[1], {"result": {
            "status": "ok", "service": "cc5-mcp-bridge", "version": "1.1.0", "cc5_version": [5, 20, 2228]}})

    def test_api_reports_the_edition_with_the_token(self):
        self.srv.cc5_api._cc5_version_info = {"version": (5, 20, 2228), "edition": "CC5PIPE"}
        status, body = self.get("/api")
        self.assertEqual(status, 200)
        self.assertEqual(body["result"], {
            "service": "cc5-mcp-bridge", "version": "1.1.0", "cc5_version": [5, 20, 2228], "cc5_edition": "CC5PIPE"})

    def test_api_without_the_token_gives_no_edition(self):
        self.srv.cc5_api._cc5_version_info = {"version": (5, 20, 2228), "edition": "CC5PIPE"}
        status, body = self.get("/api", token=False)
        self.assertEqual(status, 401)
        self.assertNotIn("CC5PIPE", repr(body))

    def test_api_says_null_for_what_is_unknown(self):
        self.srv.cc5_api._cc5_version_info = {"version": None, "edition": None}
        result = self.get("/api")[1]["result"]
        self.assertIsNone(result["cc5_version"])
        self.assertIsNone(result["cc5_edition"])

    def test_dev_mode_api_adds_the_version_to_the_discovery_info(self):
        self.srv.cc5_api._cc5_version_info = {"version": (5, 20, 2228), "edition": "CC5PIPE"}
        with mock.patch.object(self.srv, "DEV_MODE", True):
            result = self.get("/api")[1]["result"]
        self.assertEqual(result["cc5_version"], [5, 20, 2228])
        self.assertEqual(result["cc5_edition"], "CC5PIPE")
        self.assertIn("endpoints", result)           # the dev-mode discovery info is still all there
        self.assertIn("required_params", result)

    def test_health_and_api_answer_from_the_cache_and_never_call_rlpy(self):
        # They run on HTTP worker threads, where RLPy must never be called. With nothing cached, cc5_version() would
        # read RLPy (once), so they must say null instead and leave the cache alone.
        api = self.srv.cc5_api
        api._cc5_version_info = None
        with mock.patch.object(api.RLPy.RApplication, "GetProductVersion", return_value=[5, 20, 2228]) as get_version, \
                mock.patch.object(api.RLPy.RApplication, "GetProductEdition", return_value="CC5PIPE") as get_edition:
            health = self.get("/health", token=False)[1]["result"]
            info = self.get("/api")[1]["result"]
            get_version.assert_not_called()
            get_edition.assert_not_called()
        self.assertIsNone(health["cc5_version"])
        self.assertIsNone(info["cc5_version"])
        self.assertIsNone(info["cc5_edition"])
        self.assertIsNone(api._cc5_version_info)

    def test_health_and_api_survive_a_cc5_api_that_has_no_cache(self):
        # server.py and cc5_api.py are installed as two files: an older cc5_api has no _cc5_version_info at all.
        del self.srv.cc5_api._cc5_version_info
        self.assertIsNone(self.get("/health", token=False)[1]["result"]["cc5_version"])
        info = self.get("/api")[1]["result"]
        self.assertIsNone(info["cc5_version"])
        self.assertIsNone(info["cc5_edition"])

    def test_start_server_reads_the_version_once_before_it_binds(self):
        # The cache must be complete before the socket is bound: /health answers from the first request on.
        self.srv.stop_server()      # setUp's bridge; this test starts its own
        order = []
        real_server = self.srv.ReusableHTTPServer

        def bind(*args, **kwargs):
            order.append("bind")
            return real_server(*args, **kwargs)

        with mock.patch.object(self.srv.cc5_api, "remember_cc5_version",
                               side_effect=lambda: order.append("read")) as rem, \
                mock.patch.object(self.srv, "ReusableHTTPServer", side_effect=bind):
            self.srv.start_server(port=0)
        self.srv.stop_server()
        rem.assert_called_once_with()
        self.assertEqual(order, ["read", "bind"])

    def test_start_server_goes_on_when_the_read_fails_and_says_so_in_one_line(self):
        self.srv.stop_server()      # setUp's bridge; this test starts its own
        self.srv.cc5_api._cc5_version_info = None
        out = io.StringIO()
        with mock.patch.object(self.srv.cc5_api, "remember_cc5_version", side_effect=RuntimeError("SWIG\n  boom")), \
                contextlib.redirect_stdout(out):
            thread = self.srv.start_server(port=0)
        try:
            self.port = self.srv._httpd.server_address[1]
            self.assertTrue(thread.is_alive())
            lines = out.getvalue().splitlines()
            self.assertEqual(len(lines), 1, lines)
            self.assertIn("SWIG boom", lines[0])
            status, body = self.get("/health", token=False)
            self.assertEqual(status, 200)
            self.assertIsNone(body["result"]["cc5_version"])
        finally:
            self.srv.stop_server()

    # --- ruling R14, end to end: start_server's own read (no mock on remember_cc5_version), from RLPy to /health ---

    def test_a_restarted_bridge_reports_the_version_rlpy_gives(self):
        self.srv.stop_server()      # setUp's bridge; this test starts its own
        app = self.srv.cc5_api.RLPy.RApplication
        with mock.patch.object(app, "GetProductVersion", return_value=[5, 20, 2228]), \
                mock.patch.object(app, "GetProductEdition", return_value="CC5PIPE"):
            self.srv.start_server(port=0)
        try:
            self.port = self.srv._httpd.server_address[1]
            self.assertEqual(self.get("/health", token=False)[1]["result"]["cc5_version"], [5, 20, 2228])
            self.assertEqual(self.get("/api")[1]["result"]["cc5_edition"], "CC5PIPE")
        finally:
            self.srv.stop_server()

    def test_a_watchdog_restart_whose_read_fails_keeps_the_version_health_reported(self):
        # main.py's watchdog calls start_server again when the HTTP thread died; CC5 may fail the read that time.
        self.srv.stop_server()      # setUp's bridge; this test starts its own
        app = self.srv.cc5_api.RLPy.RApplication
        with mock.patch.object(app, "GetProductVersion", return_value=[5, 20, 2228]):
            self.srv.start_server(port=0)                    # plugin start
        self.srv.stop_server()
        with mock.patch.object(app, "GetProductVersion", side_effect=RuntimeError("SWIG")):
            self.srv.start_server(port=0)                    # the watchdog restart: the re-read fails
        try:
            self.port = self.srv._httpd.server_address[1]
            self.assertEqual(self.get("/health", token=False)[1]["result"]["cc5_version"], [5, 20, 2228])
        finally:
            self.srv.stop_server()


if __name__ == "__main__":
    unittest.main()
