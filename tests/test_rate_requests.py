from concurrent.futures import ThreadPoolExecutor

from tests.support import RehearsalTest, active_ids, event_rows


class RateRequestTests(RehearsalTest):
    def test_changed_target_for_settled_request_conflicts(self):
        self.open()
        self.advance(1)
        original = self.rate(2)
        self.assert_error(self.rate(1, status=409), 'request_conflict')
        self.assertEqual(original, self.rate_status())
        self.assertEqual([original['receipt']], self.view()['cuts'])
        self.assertEqual([('A', 'start', '3/2')], event_rows(self.advance('3/2')['events']))

    def test_same_parameters_return_original_after_restart(self):
        self.open()
        self.advance(1)
        original = self.rate(2)
        self.advance(2)
        self.restart()
        self.assertEqual(original, self.rate_status())
        self.assertEqual(original, self.rate(2))
        self.assertEqual([original['receipt']], self.view()['cuts'])

    def test_unknown_number(self):
        self.open()
        self.assert_error(self.rate_status('missing', status=404), 'unknown_request')

    def test_running_cue_cut_keeps_start_and_orders_tie(self):
        self.open()
        self.advance(2)
        start = self.view()['events'][0]
        self.advance(4)
        receipt = self.rate(2)['receipt']
        self.assertEqual({'request_id': 'r', 'walk': 4, 'media': 4, 'rate': 2}, receipt)
        self.assertEqual([('A', 'end', 5), ('B', 'start', 5)], event_rows(self.advance(5)['events']),
                         '提示边界错配')
        self.assertEqual(['B'], active_ids(self.view()), '提示边界错配')
        self.advance(6)
        view = self.view()
        self.assertEqual(start, view['events'][0])
        self.assertEqual([('A', 'start', 2), ('A', 'end', 5), ('B', 'start', 5), ('B', 'end', 6)],
                         event_rows(view['events']), '提示边界错配')
        book = self.book(self.close()['book_id'])
        self.assertEqual(view['events'], book['events'])
        self.assertEqual([receipt], book['cuts'])

    def test_pending_delivery_uses_actual_late_cut(self):
        self.open()
        self.advance(4)
        gate = self.arm_relay('hold')
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.rate, 2)
            try:
                self.assertTrue(gate.arrived.wait(5), 'rate delivery never reached the relay')
                pending = self.rate_status()
                self.assertEqual('pending', pending['status'])
                self.assertIsNone(pending['receipt'])
                self.assert_error(self.rate(1, status=409), 'request_conflict')
                result = self.advance(6)
                self.assertEqual(1, result['rate'])
                self.assertEqual([('A', 'end', 6), ('B', 'start', 6)], event_rows(result['events']))
                before_cut = self.view()
                self.assertEqual(['B'], active_ids(before_cut))
            finally:
                gate.release.set()
            settled = future.result(timeout=10)
        self.assertEqual({'request_id': 'r', 'walk': 6, 'media': 6, 'rate': 2}, settled['receipt'])
        self.assertEqual(settled, self.rate_status())
        self.assertEqual([('B', 'end', 7)], event_rows(self.advance(7)['events']))
        final = self.view()
        self.assertEqual(before_cut['events'], final['events'][:3])
        book = self.book(self.close()['book_id'])
        self.assertEqual(final['events'], book['events'])
        self.assertEqual([settled['receipt']], book['cuts'])

    def test_lost_reply_then_restart_recovers_original_cut(self):
        self.open()
        self.advance(4)
        self.arm_relay('drop_reply')
        pending = self.rate(2, status=202)
        self.assertEqual('pending', pending['status'])
        self.assertIsNone(pending['receipt'])
        actual_cut = {'request_id': 'r', 'walk': 4, 'media': 4, 'rate': 2}
        self.assertEqual(actual_cut, self.relay.discarded_reply)
        self.advance(5)
        self.assertEqual(['B'], active_ids(self.view()))
        self.restart()
        self.assertEqual(pending, self.rate_status())
        self.assert_error(self.rate(1, status=409), 'request_conflict')
        recovered = self.rate(2)
        self.assertEqual(actual_cut, recovered['receipt'])
        self.assertEqual(recovered, self.rate_status())
        self.advance(6)
        view = self.view()
        self.assertEqual([('A', 'start', 2), ('A', 'end', 5), ('B', 'start', 5), ('B', 'end', 6)],
                         event_rows(view['events']))
        book = self.book(self.close()['book_id'])
        self.assertEqual(view['events'], book['events'])
        self.assertEqual([actual_cut], view['cuts'])
        self.assertEqual([actual_cut], book['cuts'])
