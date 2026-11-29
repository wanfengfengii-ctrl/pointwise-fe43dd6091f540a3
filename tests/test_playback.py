from tests.support import RehearsalTest, active_ids, cue, event_rows


class PlaybackTests(RehearsalTest):
    def test_fixed_speed_screen_and_actual_order(self):
        self.open()
        self.assertEqual([], active_ids(self.view()))
        self.advance(2)
        self.assertEqual(['A'], active_ids(self.view()))
        at_six = self.advance(6)
        self.assertEqual([('A', 'end', 6), ('B', 'start', 6)], event_rows(at_six['events']))
        self.assertEqual(['B'], active_ids(self.view()))
        self.advance(8)
        final = self.view()
        self.assertEqual([], active_ids(final))
        self.assertEqual([('A', 'start', 2), ('A', 'end', 6), ('B', 'start', 6), ('B', 'end', 8)],
                         event_rows(final['events']))
        self.assertEqual([1, 2, 3, 4], [edge['sequence'] for edge in final['events']])

    def test_zero_start_is_visible_on_open(self):
        revision = self.proof([cue('Z', 0, 2), cue('A', 0, 1)])['revision_id']
        screen = self.open(revision=revision)['screen']
        self.assertEqual(['A', 'Z'], active_ids(screen))
        self.assertEqual([('A', 'start', 0), ('Z', 'start', 0)], event_rows(screen['events']))
        self.assertEqual([], self.advance(0)['events'])
        self.assertEqual(screen, self.open(revision=revision)['screen'])

    def test_open_errors_leave_no_screen(self):
        revision = self.proof()['revision_id']
        request = {'session_id': 'show', 'revision_id': revision, 'rate': 1}
        self.assert_error(self.call('desk', 'POST', '/open', {**request, 'revision_id': revision + 1}, status=404),
                          'unknown_revision')
        for illegal in (0, 3, '2', True):
            self.assert_error(self.call('desk', 'POST', '/open', {**request, 'rate': illegal}, status=400),
                              'invalid_value')
        self.assert_error(self.view(status=404), 'unknown_session')
        self.open(revision=revision)
        self.assert_error(self.call('desk', 'POST', '/open', {**request, 'rate': 2}, status=409), 'session_conflict')
        self.assertEqual(1, self.view()['rate'])

    def test_exact_boundary_and_same_reading(self):
        self.open()
        self.assertEqual([], self.advance('199/100')['events'])
        self.assertEqual([('A', 'start', 2)], event_rows(self.advance(2)['events']))
        self.assertEqual(['A'], active_ids(self.view()))
        repeated = self.advance('4/2')
        self.assertEqual(2, repeated['media'])
        self.assertEqual([], repeated['events'])

    def test_one_advance_crosses_multiple_boundaries(self):
        revision = self.proof([cue('A', 6, 8), cue('Z', 2, 6)])['revision_id']
        self.open(revision=revision)
        advanced = self.advance(10)
        self.assertEqual(10, advanced['media'])
        self.assertEqual([('Z', 'start', 2), ('Z', 'end', 6), ('A', 'start', 6), ('A', 'end', 8)],
                         event_rows(advanced['events']))

    def test_overlapping_cues(self):
        revision = self.proof([cue('A', 2, 6), cue('B', 4, 8)])['revision_id']
        self.open(revision=revision)
        self.advance(2)
        self.assertEqual(['A'], active_ids(self.view()))
        self.assertEqual([('B', 'start', 4)], event_rows(self.advance(4)['events']))
        screen = self.view()
        self.assertEqual(['A', 'B'], active_ids(screen))
        self.assertEqual([('A', 'start', 2), ('B', 'start', 4)], event_rows(screen['events']))
        self.advance(6)
        self.assertEqual(['B'], active_ids(self.view()))

    def test_unknown_screen(self):
        self.assert_error(self.view('missing', status=404), 'unknown_session')
        self.assert_error(self.advance(1, 'missing', status=404), 'unknown_session')

    def test_direct_rate_cut_before_first_cue(self):
        self.open()
        self.advance(1)
        receipt = self.rate(2)['receipt']
        self.assertEqual({'request_id': 'r', 'walk': 1, 'media': 1, 'rate': 2}, receipt)
        at_cut = self.view()
        self.assertEqual(1, at_cut['media'])
        self.assertEqual([], active_ids(at_cut))
        self.assertEqual([('A', 'start', '3/2')], event_rows(self.advance(1.5)['events']))
        self.assertEqual(['A'], active_ids(self.view()))
        self.assertEqual([('A', 'end', '7/2'), ('B', 'start', '7/2')], event_rows(self.advance('7/2')['events']))
        self.assertEqual(['B'], active_ids(self.view()))
        self.assertEqual([('B', 'end', '9/2')], event_rows(self.advance('9/2')['events']))
        self.assertEqual([], active_ids(self.view()))

    def test_decimal_input_retains_original_precision(self):
        self.open()
        result = self.advance(0.1)
        self.assertEqual(('1/10', '1/10'), (result['walk'], result['media']))
        self.assertEqual('1/10', self.rate(2)['receipt']['media'])
        self.assertEqual([('A', 'start', '21/20')], event_rows(self.advance('21/20')['events']))

    def test_reversal_leaves_screen_and_journal_unchanged(self):
        self.open()
        self.advance(3)
        prior = self.view()
        self.assertEqual(['A'], active_ids(prior))
        self.assert_error(self.advance(1, status=409), 'walk_reversal')
        self.assertEqual(prior, self.view())
        self.advance(8)
        self.assertEqual([('A', 'start', 2), ('A', 'end', 6), ('B', 'start', 6), ('B', 'end', 8)],
                         event_rows(self.view()['events']))
