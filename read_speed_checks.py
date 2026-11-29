import argparse
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Lock
from urllib.parse import quote

from desk.http_service import serve_desk
from rehearsal_http import JsonHandler, local_server, request_json, running_server
from tests.support import DeliveryGate, RehearsalTest, active_ids, cue, event_rows
from transport.http_service import serve_playback


class FaultRelay(JsonHandler):
    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")

    def dispatch(self, method, path, body):
        fault = None
        with self.server.control:
            armed = self.server.fault
            if armed is not None:
                _, matches_method, matches_path, _ = armed
                if method == matches_method and (matches_path is None or path == matches_path):
                    fault = armed
                    self.server.fault = None
        if fault is not None and fault[0] == "hold":
            gate = fault[3]
            gate.arrived.set()
            if not gate.release.wait(8):
                raise RuntimeError("delivery gate was not released")
        target = "/" + "/".join(quote(part, safe="") for part in path)
        response = request_json(self.server.destination, method, target, body)
        if fault is not None and fault[0] == "drop":
            with self.server.control:
                self.server.discarded = response
            return None
        return response


class RelayCase(RehearsalTest):
    def start_services(self):
        self.screen_url = self.services.enter_context(running_server(serve_playback(self.screen_db)))
        self.relay = local_server(FaultRelay, 0)
        self.relay.control = Lock()
        self.relay.destination = self.screen_url
        self.relay.fault = None
        self.relay.discarded = None
        relay_url = self.services.enter_context(running_server(self.relay))
        self.desk_service = self.services.enter_context(ExitStack())
        self.desk_url = self.desk_service.enter_context(running_server(serve_desk(self.desk_db, relay_url)))

    def arm(self, mode, path=None):
        gate = DeliveryGate() if mode == "hold" else None
        with self.relay.control:
            self.relay.fault = mode, "POST", path, gate
            self.relay.discarded = None
        return gate

    def open_show(self, next_start=6):
        revision = self.proof([cue("A", 2, 6), cue("B", next_start, 10)])["revision_id"]
        self.open(revision=revision)
        advanced = self.advance(3)
        first = advanced["events"][0]
        self.assertEqual(("A", "start", 2), (first["cue_id"], first["kind"], first["walk"]))
        return first["sequence"]

    def check_book(self, view):
        book = self.book(self.close()["book_id"])
        self.assertEqual(view["events"], book["events"])
        self.assertEqual(view["cuts"], book["cuts"])
        return book

    def during_hold(self, gate, submit, walk):
        with ThreadPoolExecutor(max_workers=1) as pool:
            reply = pool.submit(submit)
            try:
                self.assertTrue(gate.arrived.wait(5), "no matching request reached the relay")
                self.advance(walk)
            finally:
                gate.release.set()
            return reply.result(timeout=12)


class FixtureChecks(RelayCase):
    def test_v1_dropped_reply_and_readback(self):
        self.open_show()
        self.arm("drop", ("internal", "rate"))
        self.assertEqual("pending", self.rate(2, status=202)["status"])
        self.assertEqual((200, {"request_id": "r", "walk": 3, "media": 3, "rate": 2}),
                         self.relay.discarded)
        self.desk_service.close()
        self.advance(7)
        self.restart()
        self.assertEqual(3, self.rate(2)["receipt"]["walk"])
        final = self.view()
        self.assertEqual([("A", "start", 2), ("A", "end", "9/2"),
                          ("B", "start", "9/2"), ("B", "end", "13/2")], event_rows(final["events"]))
        self.check_book(final)

    def test_v1_held_request_cuts_at_actual_arrival(self):
        self.open_show()
        gate = self.arm("hold", ("internal", "rate"))
        reply = self.during_hold(gate, lambda: self.rate(2), 4)
        self.assertEqual(4, reply["receipt"]["walk"])


class ReadSpeedChecks(RelayCase):
    decision_path = None

    def order(self, sequence, latest, minimum=3):
        return {"session_id": "show", "request_id": "guard-1", "start_sequence": sequence,
                "min_duration": minimum, "latest_walk": latest}

    def submit(self, order, status=200):
        return self.call("desk", "POST", "/read-speed", order, status=status)

    def lookup(self):
        return self.call("desk", "GET", "/read-speed/show/guard-1")

    def check_commitment(self, reply, expected):
        self.assertEqual("accepted", reply["status"])
        receipt = reply["receipt"]
        self.assertEqual(expected, (receipt["mode"], receipt["cut_walk"], receipt["end_walk"]))
        self.assertEqual(reply, self.lookup())

    def check_timeline(self, cut, b_start, b_end):
        self.advance(7)
        final = self.view()
        self.assertEqual([{"request_id": "guard-1", "walk": cut, "media": cut, "rate": 2}], final["cuts"])
        self.assertEqual([("A", "start", 2), ("A", "end", 5),
                          ("B", "start", b_start), ("B", "end", b_end)], event_rows(final["events"]))
        self.assertEqual(6, final["events"][1]["beat"])
        return self.check_book(final)

    def test_only_delay_survives_lost_reply_and_disconnection(self):
        sequence = self.open_show()
        order = self.order(sequence, 4)
        self.arm("drop", self.decision_path)
        pending = self.submit(order, status=202)
        self.assertEqual("pending", pending["status"])
        self.assertEqual(pending, self.lookup())
        self.assertIsNotNone(self.relay.discarded)
        before = self.view()
        self.assertEqual((1, [], ["A"]), (before["rate"], before["cuts"], active_ids(before)))
        self.rate(2, request="ordinary-too-early", status=409)
        self.assertEqual(before, self.view())
        self.desk_service.close()
        self.advance("7/2")
        before_cut = self.view()
        self.assertEqual((1, [], ["A"]), (before_cut["rate"], before_cut["cuts"], active_ids(before_cut)))
        self.restart()
        self.assertEqual(before_cut, self.view())
        self.assertEqual(pending, self.lookup())
        self.desk_service.close()
        self.advance(6)
        self.assertEqual([("A", "start", 2), ("A", "end", 5), ("B", "start", 5)],
                         event_rows(self.view()["events"]))
        self.restart()
        self.assertEqual(pending, self.lookup())
        accepted = self.submit({**order, "min_duration": "6/2"})
        self.check_commitment(accepted, ("deferred", 4, 5))
        self.assertEqual(accepted, self.submit(order))
        self.assert_error(self.submit({**order, "latest_walk": 5}, status=409), "request_conflict")
        book = self.check_timeline(4, 5, 7)
        self.restart()
        self.assertEqual(book, self.book(book["book_id"]))

    def test_only_immediate_uses_the_gap(self):
        sequence = self.open_show(8)
        self.check_commitment(self.submit(self.order(sequence, 3)), ("immediate", 3, 5))
        self.advance("9/2")
        view = self.view()
        self.assertEqual(["A"], active_ids(view))
        self.assertEqual((6, 2), (view["media"], view["rate"]))
        self.close(status=409)
        self.check_timeline(3, "11/2", "13/2")

    def test_both_feasible_and_original_receipt_is_stable(self):
        sequence = self.open_show(8)
        order = self.order(sequence, 4)
        reply = self.submit(order)
        mode = reply["receipt"]["mode"]
        if mode == "deferred":
            self.check_commitment(reply, (mode, 4, 5))
            self.check_timeline(4, 6, 7)
        else:
            self.check_commitment(reply, ("immediate", 3, 5))
            self.check_timeline(3, "11/2", "13/2")
        self.assertEqual(reply, self.submit(order))

    def test_impossible_request_does_not_change_playback(self):
        sequence = self.open_show()
        before = self.view()
        order = self.order(sequence, 3)
        rejected = self.submit(order, status=409)
        self.assertEqual("rejected", rejected["status"])
        self.assertEqual(rejected, self.lookup())
        self.assertEqual(before, self.view())
        self.advance(10)
        self.assertEqual(rejected, self.submit(order, status=409))
        final = self.view()
        self.assertEqual([("A", "start", 2), ("A", "end", 6),
                          ("B", "start", 6), ("B", "end", 10)], event_rows(final["events"]))
        self.assertEqual([], final["cuts"])
        self.check_book(final)

    def test_late_request_cannot_protect_the_next_cue(self):
        sequence = self.open_show()
        order = self.order(sequence, 8)
        gate = self.arm("hold", self.decision_path)
        rejected = self.during_hold(gate, lambda: self.submit(order, status=409), 6)
        self.assertEqual("rejected", rejected["status"])
        self.assertEqual(rejected, self.lookup())
        at_six = self.view()
        self.assertEqual((1, [], ["B"]), (at_six["rate"], at_six["cuts"], active_ids(at_six)))
        self.assertEqual(rejected, self.submit(order, status=409))


def main():
    parser = argparse.ArgumentParser(description="Run rehearsal HTTP scenarios")
    parser.add_argument("mode", choices=("baseline", "verify"))
    parser.add_argument("--decision-path", help="Relay path for the execution-side decision POST")
    args = parser.parse_args()
    if args.decision_path:
        ReadSpeedChecks.decision_path = tuple(args.decision_path.strip("/").split("/"))
    cases = FixtureChecks if args.mode == "baseline" else ReadSpeedChecks
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(cases)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
