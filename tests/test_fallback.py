import unittest

from tests.support import ROUND, Lab, expect_error, sample, sample_ids


from issuance.eligibility import current_policy


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.lab = self.enterContext(Lab())
        material = sample('fallback.json')
        self.lesson = self.lab.office('/publish', **material['lesson'])
        self.lab.office('/open', lesson_id=self.lesson['lesson_id'], **material['round'])
        self.requests = material['requests']

    def open_original(self, request='original'):
        fields = self.requests[request]
        return self.lab.issue(fields['request_id'], *fields['candidates'],
                              console_id=fields['console_id'])

    def apply_fallback(self, candidates=('X', 'Y'), request_id='backup'):
        fields = self.requests['fallback']
        return self.lab.fallback(request_id, *candidates,
                                 grant_id=fields['grant_id'])

    def test_only_y_after_a_spent(self):
        self.open_original()
        issued = self.apply_fallback()
        self.assertEqual('issued', issued['status'])
        self.assertIn(issued['policy'], ('first_safe', 'any_safe'))
        self.assertEqual(self.requests['fallback']['request_id'], issued['grant']['grant_id'])
        self.assertEqual('east', issued['grant']['console_id'])
        self.lab.lose_present_reply('original', 'A')
        self.assertEqual('displayed', self.lab.reconcile('original')['status'])
        expect_error(self, self.lab.present, 409, 'sample_not_promised', 'backup', 'X')
        displayed = self.lab.present('backup', 'Y')
        self.assertEqual('displayed', displayed['status'])
        self.assertEqual('original', displayed['receipt']['basis']['grant_id'])
        self.assertEqual('A', displayed['receipt']['basis']['receipt']['sample_id'])
        self.assertEqual(['A', 'Y'], sample_ids(self.lab.entries()))
        self.assertEqual(displayed, self.lab.reconcile('backup'))
        record = self.lab.seal()
        self.assertEqual(['A', 'Y'], sample_ids(record['entries']))
        self.assertEqual(displayed['receipt']['basis'], record['entries'][1]['receipt']['basis'])

    def test_only_x_after_b_spent(self):
        self.open_original()
        self.apply_fallback()
        self.lab.present('original', 'B')
        self.lab.reconcile('original')
        expect_error(self, self.lab.present, 409, 'sample_not_promised', 'backup', 'Y')
        self.assertEqual('displayed', self.lab.present('backup', 'X')['status'])
        self.assertEqual(['B', 'X'], sample_ids(self.lab.entries()))
        self.assertEqual(['B', 'X'], sample_ids(self.lab.seal()['entries']))

    def test_original_unused_opens_both(self):
        self.open_original()
        self.apply_fallback()
        self.assertEqual('unused', self.lab.retire('original', 'settle-original')['status'])
        self.assertEqual('unused', self.lab.reconcile('original')['status'])
        expected_z = 'issued' if current_policy() == 'first_safe' else 'pending'
        self.assertEqual(expected_z, self.lab.issue('ask-z', 'Z', console_id='west')['status'])
        shown = 'X' if current_policy() == 'first_safe' else 'Y'
        self.assertEqual('displayed', self.lab.present('backup', shown)['status'])
        lookup = self.lab.console('/lookup', round_id=ROUND, grant_id='backup')
        self.assertEqual(shown, lookup['receipt']['sample_id'])
        self.assertEqual('unused', lookup['receipt']['basis']['status'])

    def test_fallback_pending_until_original_known_onsite(self):
        self.open_original()
        issued = self.apply_fallback()
        self.assertEqual('issued', issued['status'])
        # The install lands on site, the original has no terminal outcome there.
        pending = self.lab.console('/present', round_id=ROUND, grant_id='backup',
                                   console_id='east', sample_id='Y')
        self.assertEqual(('pending', None), (pending['status'], pending.get('receipt')))
        self.assertEqual([], sample_ids(self.lab.entries()))
        self.assertEqual('pending', self.lab.console('/lookup', round_id=ROUND, grant_id='backup')['status'])
        self.assertEqual('unused', self.lab.console(
            '/retire', round_id=ROUND, grant_id='backup', request_id='drop-backup')['status'])
        self.assertEqual([], sample_ids(self.lab.entries()))

    def test_fallback_offline_with_known_basis(self):
        self.open_original()
        self.apply_fallback()
        self.lab.present('original', 'A')
        self.lab.stop_office()
        expect_error(self, self.lab.present, 409, 'sample_not_promised', 'backup', 'X')
        self.assertEqual('displayed', self.lab.present('backup', 'Y')['status'])
        self.assertEqual(['A', 'Y'], sample_ids(self.lab.entries()))
        self.lab.start_office()
        self.assertEqual('Y', self.lab.reconcile('backup')['receipt']['sample_id'])

    def test_joint_with_ordinary_voucher(self):
        self.open_original()
        self.apply_fallback()
        self.assertEqual('issued', self.lab.issue('west-d', 'D', console_id='west')['status'])
        self.lab.present('original', 'A')
        self.lab.reconcile('original')
        self.lab.present('backup', 'Y')
        self.lab.reconcile('backup')
        self.assertEqual('unused', self.lab.retire('west-d', 'settle-west-d')['status'])
        self.assertEqual(['A', 'Y'], sample_ids(self.lab.seal()['entries']))

    def test_result_keeps_first_display(self):
        self.open_original()
        self.apply_fallback()
        self.lab.present('original', 'A')
        self.lab.reconcile('original')
        first = self.lab.present('backup', 'Y')
        self.assertEqual(first, self.lab.present('backup', 'Y'))
        expect_error(self, self.lab.present, 409, 'choice_conflict', 'backup', 'X')
        self.assertEqual('displayed', self.lab.console('/lookup', round_id=ROUND,
                                                       grant_id='backup').get('status'))
        self.assertEqual(first, self.lab.entries()[-1])
        self.assertEqual(2, len(self.lab.entries()))

    def test_denied_when_any_outcome_unsafe(self):
        self.lab.issue('seen-b', 'B')
        self.lab.present('seen-b', 'B')
        self.lab.reconcile('seen-b')
        self.assertEqual('issued', self.lab.issue('pending-a-d', 'A', 'D')['status'])
        denied = self.lab.fallback('bad', 'X', 'Y', grant_id='pending-a-d')
        self.assertEqual(('denied', None), (denied['status'], denied.get('grant')))
        self.assertEqual('denied', self.lab.fallback('bad', 'X', 'Y', grant_id='pending-a-d')['status'])
        expect_error(self, self.lab.present, 404, 'grant_not_installed', 'bad', 'Y')

    def test_fallback_requires_unique_original(self):
        original = self.open_original()
        self.assertEqual('issued', original['status'])
        self.assertEqual('issued', self.lab.issue('second', 'D', console_id='west')['status'])
        expect_error(self, self.lab.fallback, 409, 'original_not_unique',
                     'backup', 'X', 'Y', grant_id='original')
        expect_error(self, self.lab.fallback, 409, 'original_not_unique',
                     'backup', 'X', 'Y', grant_id='second')
        self.lab.retire('second', 'settle-second')
        self.assertEqual('issued', self.apply_fallback()['status'])

    def test_replay_and_conflicts(self):
        self.open_original()
        expect_error(self, self.lab.fallback, 400, 'invalid_candidates',
                     'one', 'X', grant_id='original')
        expect_error(self, self.lab.fallback, 400, 'unknown_candidate',
                     'unknown', 'X', 'Q', grant_id='original')
        first = self.apply_fallback()
        self.assertEqual(first, self.apply_fallback())
        expect_error(self, self.lab.fallback, 409, 'fallback_request_conflict',
                     'backup', 'Y', 'X', grant_id='original')
        expect_error(self, self.lab.fallback, 409, 'fallback_already_requested',
                     'other', 'X', 'Y', grant_id='original')
        expect_error(self, self.lab.fallback, 409, 'request_id_conflict',
                     'original', 'X', 'Y', grant_id='original')
        expect_error(self, self.lab.fallback, 404, 'unknown_grant',
                     'nope', 'X', 'Y', grant_id='missing')
        expect_error(self, self.lab.fallback, 409, 'grant_not_owned_by_learner',
                     'nope', 'X', 'Y', learner_id='yu', grant_id='original')

    def test_fallback_after_original_settled_is_rejected(self):
        self.open_original()
        self.lab.present('original', 'A')
        self.lab.reconcile('original')
        expect_error(self, self.lab.fallback, 409, 'original_not_unique',
                     'backup', 'X', 'Y', grant_id='original')

    def test_first_safe_promises_leading_option(self):
        if current_policy() != 'first_safe':
            self.skipTest('policy is any_safe')
        self.open_original()
        issued = self.apply_fallback()
        self.assertEqual('first_safe', issued['policy'])
        self.lab.retire('original', 'settle-original')
        self.lab.reconcile('original')
        expect_error(self, self.lab.present, 409, 'sample_not_promised', 'backup', 'Y')
        self.assertEqual('displayed', self.lab.present('backup', 'X')['status'])

    def test_any_safe_permits_either_promised_option(self):
        self.open_original()
        issued = self.apply_fallback()
        if issued['policy'] != 'any_safe':
            self.skipTest('policy is first_safe')
        self.lab.retire('original', 'settle-original')
        self.lab.reconcile('original')
        self.assertEqual('displayed', self.lab.present('backup', 'Y')['status'])

    def test_basis_drives_ordinary_safety_before_reconcile(self):
        self.open_original()
        self.apply_fallback()
        self.lab.present('original', 'A')
        self.lab.present('backup', 'Y')
        self.lab.reconcile('backup')
        # The basis proves A although the original is still unreconciled.
        self.assertEqual('issued', self.lab.issue('west-d', 'D', console_id='west')['status'])

    def test_replay_after_office_restart(self):
        self.open_original()
        first = self.apply_fallback()
        self.lab.restart_office()
        self.assertEqual(first, self.apply_fallback())
        self.assertEqual('installed', self.apply_fallback()['delivery'])

    def test_seal_waits_for_both_terminal_states(self):
        self.open_original()
        self.apply_fallback()
        self.lab.present('original', 'A')
        self.lab.reconcile('original')
        self.assertEqual(['backup'], self.lab.seal()['unsettled'])
        self.lab.present('backup', 'Y')
        record = self.lab.seal('settle-both')
        self.assertEqual(['A', 'Y'], sample_ids(record['entries']))
        self.assertEqual('original', record['entries'][1]['receipt']['basis']['grant_id'])

    def test_fallback_delivery_pending_then_replay(self):
        self.lab.stop_console()
        self.open_original()
        issued = self.apply_fallback()
        self.assertEqual(('issued', 'pending'), (issued['status'], issued['delivery']))
        self.lab.start_console()
        replay = self.apply_fallback()
        self.assertEqual('installed', replay['delivery'])
        self.assertEqual(issued['grant'], replay['grant'])
