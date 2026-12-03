from display.console_store import display_write, next_display_sequence
from display.install import get_installed_grant
from display.receipts import GrantOutcome, lookup_outcome
from http_json import ApiError, encode_json, require_text
from issuance.eligibility import promised_for


def present_example(path, round_id, grant_id, console_id, sample_id):
    round_id = require_text(round_id, 'round_id')
    grant_id = require_text(grant_id, 'grant_id')
    console_id = require_text(console_id, 'console_id')
    sample_id = require_text(sample_id, 'sample_id')
    with display_write(path) as connection:
        grant = get_installed_grant(connection, round_id, grant_id)
        if grant is None:
            raise ApiError(404, 'grant_not_installed')
        if grant['console_id'] != console_id:
            raise ApiError(409, 'wrong_console')
        example = next((row for row in grant['examples'] if row['sample_id'] == sample_id), None)
        if example is None:
            raise ApiError(409, 'sample_outside_grant')

        outcome = lookup_outcome(connection, round_id, grant_id)
        if outcome.status == 'unused':
            raise ApiError(409, 'grant_unused')
        if outcome.status == 'displayed':
            if outcome.receipt.sample_id != sample_id:
                raise ApiError(409, 'choice_conflict')
            return outcome

        basis = None
        if grant.get('original_grant_id') is not None:
            basis = fallback_basis(connection, grant, sample_id)
            if basis is None:
                # The original is still pending on site; no receipt is
                # committed and the first display waits.
                return GrantOutcome(round_id, grant_id, 'pending')

        sequence = next_display_sequence(connection, round_id)
        connection.execute('''
            INSERT INTO terminal_outcomes
              (round_id, grant_id, status, sequence, sample_id, name, text, basis_json)
            VALUES (?, ?, 'displayed', ?, ?, ?, ?, ?)
        ''', (round_id, grant_id, sequence, sample_id, example['name'], example['text'],
              encode_json(basis) if basis is not None else None))
        return lookup_outcome(connection, round_id, grant_id)


def fallback_basis(connection, grant, sample_id):
    """The original voucher's settled on-site outcome, or None while pending."""
    original_id = grant['original_grant_id']
    if get_installed_grant(connection, grant['round_id'], original_id) is None:
        return None
    basis = lookup_outcome(connection, grant['round_id'], original_id)
    if basis.status == 'pending':
        return None
    if sample_id not in promised_for(grant.get('promise') or {}, basis):
        raise ApiError(409, 'sample_not_promised')
    return basis.to_dict()
