from tests.support import ADJACENT, RehearsalTest, cue


class ScoreTests(RehearsalTest):
    def test_adjacent_proof(self):
        proof = self.proof(ADJACENT[::-1])
        self.assertEqual([('A', 'start', 2), ('A', 'end', 6), ('B', 'start', 6), ('B', 'end', 8)],
                         [(line['cue_id'], line['kind'], line['beat']) for line in proof['boundaries']])
        self.assertEqual(ADJACENT[::-1], proof['cues'])
        self.assertEqual(proof, self.call('desk', 'GET', f"/proof/{proof['revision_id']}"))

    def test_proof_tie_break(self):
        proof = self.proof([cue('Z', 2, 4), cue('B', 2, 4), cue('C', 4, 6), cue('A', 4, 6)])
        self.assertEqual([('B', 'end'), ('Z', 'end'), ('A', 'start'), ('C', 'start')],
                         [(line['cue_id'], line['kind']) for line in proof['boundaries'] if line['beat'] == 4])

    def test_duplicate_cues_rejected_without_new_revision(self):
        original = self.proof()
        duplicate = [cue('A', 2, 4), {**cue('A', 4, 6), 'text': '不同原文'}]
        rejected = self.call('desk', 'POST', '/proof', {'cues': duplicate}, status=400)
        self.assert_error(rejected, 'invalid_score')
        self.assertNotIn('revision_id', rejected)
        next_id = original['revision_id'] + 1
        self.assert_error(self.call('desk', 'GET', f'/proof/{next_id}', status=404), 'unknown_revision')
        self.assertEqual(original, self.call('desk', 'GET', f"/proof/{original['revision_id']}"))
        self.assertEqual(original['revision_id'], self.open(revision=original['revision_id'])['revision_id'])

    def test_invalid_ticks_rejected(self):
        cases = [(False, 3), (1.5, 3), ('1', 3), (-1, 3), (4, 4), (4, 3), (1, 3.0)]
        for start, end in cases:
            with self.subTest(start=start, end=end):
                result = self.call('desk', 'POST', '/proof', {'cues': [cue('A', start, end)]}, status=400)
                self.assert_error(result, 'invalid_score')
        self.assertEqual(1, self.proof()['revision_id'])
