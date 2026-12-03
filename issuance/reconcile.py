from http_json import ApiError, encode_json, require_positive_int, require_text
from issuance.eligibility import promised_for
from issuance.queries import get_fallback_request, get_grant, get_grant_outcome
from rounds.office_store import office_write

TERMINAL_KEYS = ('round_id', 'grant_id', 'learner_id', 'console_id')


def verify_outcome(grant, outcome, original=None, promise=None):
    if not isinstance(outcome, dict):
        return None
    status = outcome.get('status')
    if status not in ('displayed', 'unused'):
        return None
    if any(outcome.get(key) != grant[key] for key in TERMINAL_KEYS):
        return None
    verified = {key: grant[key] for key in TERMINAL_KEYS}
    verified['status'] = status
    receipt = outcome.get('receipt')
    if status == 'unused':
        return verified if receipt is None else None
    if not isinstance(receipt, dict):
        return None
    try:
        receipt_id = require_text(receipt.get('receipt_id'), 'receipt_id')
        sequence = require_positive_int(receipt.get('sequence'), 'sequence')
    except ApiError:
        return None
    for example in grant['examples']:
        if all(receipt.get(key) == value for key, value in example.items()):
            verified['receipt'] = {**example, 'receipt_id': receipt_id, 'sequence': sequence}
            break
    else:
        return None
    if original is None:
        return verified
    basis = verify_basis(original, receipt.get('basis'))
    if basis is None:
        return None
    promise = promise or grant.get('promise') or {}
    if verified['receipt']['sample_id'] not in promised_for(promise, basis):
        return None
    verified['receipt']['basis'] = basis
    return verified


def verify_basis(original, basis):
    """The original voucher's settled on-site outcome, self-consistent."""
    if not isinstance(basis, dict) or basis.get('status') not in ('displayed', 'unused'):
        return None
    if any(basis.get(key) != original[key] for key in TERMINAL_KEYS):
        return None
    verified = {key: original[key] for key in TERMINAL_KEYS}
    verified['status'] = basis['status']
    if basis['status'] == 'unused':
        return verified if basis.get('receipt') is None else None
    receipt = basis.get('receipt')
    if not isinstance(receipt, dict):
        return None
    for example in original['examples']:
        if all(receipt.get(key) == value for key, value in example.items()):
            verified['receipt'] = {
                **example,
                'receipt_id': receipt.get('receipt_id'),
                'sequence': receipt.get('sequence'),
            }
            return verified
    return None


def apply_outcome(path, round_id, grant_id, outcome, original=None):
    with office_write(path) as connection:
        request = get_fallback_request(connection, round_id, grant_id)
        if request is not None:
            return _apply_fallback_outcome(connection, round_id, grant_id, request, outcome, original)
        grant = get_grant(connection, round_id, grant_id)
        if grant is None:
            raise ApiError(404, 'unknown_grant')
        existing = get_grant_outcome(connection, round_id, grant_id)
        verified = verify_outcome(grant, outcome)
        if existing is not None:
            return _resolve_store(existing, verified)
        return _store(connection, round_id, grant_id, verified, grant_evidence=True)


def _apply_fallback_outcome(connection, round_id, grant_id, request, outcome, original):
    grant = request['grant']
    if grant is None:
        raise ApiError(409, 'fallback_not_issued')
    existing = request['outcome']
    original_id = request['original_grant_id']
    if original is None:
        original = get_grant(connection, round_id, original_id)
    expected_basis = get_grant_outcome(connection, round_id, original_id)
    verified = verify_outcome(grant, outcome, original, request['promise'])
    if verified is not None and verified['status'] == 'displayed' and expected_basis is not None:
        if not _same_outcome(verified['receipt'].get('basis'), expected_basis):
            verified = None
    if existing is not None:
        return _resolve_store(existing, verified)
    return _store(connection, round_id, grant_id, verified, grant_evidence=False)


def _same_outcome(basis, expected):
    if not isinstance(basis, dict) or expected is None:
        return False
    if basis.get('status') != expected.get('status'):
        return False
    if any(basis.get(key) != expected.get(key)
           for key in TERMINAL_KEYS):
        return False
    if basis['status'] == 'unused':
        return basis.get('receipt') is None
    return basis.get('receipt', {}).get('sample_id') == expected.get('receipt', {}).get('sample_id')


def _resolve_store(existing, verified):
    if verified is not None and verified != existing:
        raise ApiError(409, 'outcome_conflict')
    return existing


def _store(connection, round_id, grant_id, verified, *, grant_evidence):
    if verified is None:
        return {'status': 'pending', 'round_id': round_id, 'grant_id': grant_id}
    receipt = verified.get('receipt', {})
    if grant_evidence:
        cursor = connection.execute('''
            INSERT INTO grant_evidence (round_id, grant_id, receipt_id, sequence, outcome_json)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
        ''', (round_id, grant_id, receipt.get('receipt_id'), receipt.get('sequence'),
              encode_json(verified)))
        if cursor.rowcount == 1:
            return verified
        return {'status': 'pending', 'round_id': round_id, 'grant_id': grant_id}
    connection.execute('''
        UPDATE fallback_requests SET outcome_json = ? WHERE round_id = ? AND request_id = ?
    ''', (encode_json(verified), round_id, grant_id))
    return verified
