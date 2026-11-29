from tests.support import RehearsalTest, active_ids, cue, event_rows


class ArchiveTests(RehearsalTest):
    def test_running_screen_cannot_close(self):
        self.open()
        self.advance(3)
        self.assertEqual(['A'], active_ids(self.view()))
        denied = self.close(status=409)
        self.assert_error(denied, 'not_finished')
        self.assertNotIn('book_id', denied)
        self.assert_error(self.book(1, status=404), 'unknown_book')
        self.advance(8)
        self.assertEqual(1, self.close()['book_id'])

    def test_empty_gap_with_future_cue_cannot_close(self):
        revision = self.proof([cue('A', 2, 4), cue('B', 6, 8)])['revision_id']
        self.open(revision=revision)
        self.advance(5)
        self.assertEqual([], active_ids(self.view()))
        self.assert_error(self.close(status=409), 'not_finished')
        self.advance(8)
        book = self.book(self.close()['book_id'])
        self.assertEqual([('A', 'start', 2), ('A', 'end', 4), ('B', 'start', 6), ('B', 'end', 8)],
                         event_rows(book['events']))

    def test_books_are_read_by_original_number_after_restart(self):
        revision = self.proof([cue('A', 2, 4)])['revision_id']
        self.open('first', revision=revision)
        self.advance(4, 'first')
        self.open('second', rate=2, revision=revision)
        self.advance(2, 'second')
        first = self.close('first')
        second = self.close('second')
        self.assertNotEqual(first['book_id'], second['book_id'])
        self.restart()
        for origin, events in ((first, [('A', 'start', 2), ('A', 'end', 4)]),
                               (second, [('A', 'start', 1), ('A', 'end', 2)])):
            book = self.book(origin['book_id'])
            self.assertEqual(origin['session_id'], book['session_id'])
            self.assertEqual(revision, book['revision_id'])
            self.assertEqual(origin['book_id'], book['book_id'])
            self.assertEqual(events, event_rows(book['events']))
            self.assertEqual([1, 2], [event['sequence'] for event in book['events']])
            self.assertEqual(origin, self.close(origin['session_id']))

    def test_restart_preserves_existing_proof_run_request_and_book(self):
        score = self.proof()
        revision = score['revision_id']
        self.open('finished', revision=revision)
        self.advance(8, 'finished')
        edition = self.close('finished')
        first_book = self.book(edition['book_id'])
        self.open(revision=revision)
        self.advance(1)
        request = self.rate(2)
        self.advance('3/2')
        prior = self.view()
        self.restart()
        self.restart()
        self.assertEqual(score, self.call('desk', 'GET', f'/proof/{revision}'))
        self.assertEqual(first_book, self.book(edition['book_id']))
        self.assertEqual(request, self.rate_status())
        self.assertEqual(prior, self.view())
        self.advance('9/2')
        current = self.view()
        self.assertEqual([('A', 'start', '3/2'), ('A', 'end', '7/2'),
                          ('B', 'start', '7/2'), ('B', 'end', '9/2')], event_rows(current['events']))
        new_book = self.book(self.close()['book_id'])
        self.assertEqual(current['events'], new_book['events'])
        self.assertEqual([request['receipt']], new_book['cuts'])

    def test_unknown_book(self):
        self.assert_error(self.book(999, status=404), 'unknown_book')

    def test_empty_score_can_close_without_advance(self):
        revision = self.proof([])['revision_id']
        self.open(revision=revision)
        origin = self.close()
        self.assertEqual({**origin, 'events': [], 'cuts': []}, self.book(origin['book_id']))
        self.assertEqual(revision, origin['revision_id'])

    def test_empty_score_can_walk_and_remains_a_known_book(self):
        revision = self.proof([])['revision_id']
        self.open(rate=2, revision=revision)
        advanced = self.advance('5/2')
        self.assertEqual(5, advanced['media'])
        self.assertEqual([], advanced['events'])
        closed = self.close()
        self.restart()
        self.assertEqual({**closed, 'events': [], 'cuts': []}, self.book(closed['book_id']))
        self.assert_error(self.book(closed['book_id'] + 1, status=404), 'unknown_book')
