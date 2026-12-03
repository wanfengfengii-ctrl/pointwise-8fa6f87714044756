import json


def _json(row, key):
    value = row[key]
    return json.loads(value) if value is not None else None


def get_issue_request(connection, round_id, request_id):
    row = connection.execute('''
        SELECT learner_id, console_id, candidates_json, status, grant_json
        FROM issue_requests WHERE round_id = ? AND request_id = ?
    ''', (round_id, request_id)).fetchone()
    if row is None:
        return None
    return {
        'learner_id': row['learner_id'],
        'console_id': row['console_id'],
        'candidates': json.loads(row['candidates_json']),
        'status': row['status'],
        'grant': _json(row, 'grant_json'),
    }


def get_grant(connection, round_id, grant_id):
    request = get_issue_request(connection, round_id, grant_id)
    return request['grant'] if request is not None else None


def get_fallback_grant(connection, round_id, grant_id):
    request = get_fallback_request(connection, round_id, grant_id)
    return request['grant'] if request is not None else None


def find_grant(connection, round_id, grant_id):
    """Return any issued voucher (ordinary or fallback) by its number."""
    return get_grant(connection, round_id, grant_id) or get_fallback_grant(connection, round_id, grant_id)


def get_fallback_request(connection, round_id, request_id):
    row = connection.execute('''
        SELECT learner_id, console_id, original_grant_id, candidates_json, status, policy,
               promise_json, grant_json, outcome_json
        FROM fallback_requests WHERE round_id = ? AND request_id = ?
    ''', (round_id, request_id)).fetchone()
    if row is None:
        return None
    return {
        'request_id': request_id,
        'learner_id': row['learner_id'],
        'console_id': row['console_id'],
        'original_grant_id': row['original_grant_id'],
        'candidates': json.loads(row['candidates_json']),
        'status': row['status'],
        'policy': row['policy'],
        'promise': _json(row, 'promise_json'),
        'grant': _json(row, 'grant_json'),
        'outcome': _json(row, 'outcome_json'),
    }


def get_grant_outcome(connection, round_id, grant_id):
    row = connection.execute('''
        SELECT outcome_json FROM grant_evidence WHERE round_id = ? AND grant_id = ?
    ''', (round_id, grant_id)).fetchone()
    if row is not None:
        return _json(row, 'outcome_json')
    fallback = get_fallback_request(connection, round_id, grant_id)
    return fallback['outcome'] if fallback is not None else None


def get_learner_vouchers(connection, round_id, learner_id):
    """Every issued voucher for the learner, ordinary ones first.

    Each row carries its own candidate order, the settled outcome (or None),
    and for fallbacks the original voucher number, policy and promise.
    """
    vouchers = []
    for row in connection.execute('''
        SELECT requests.grant_json, requests.candidates_json, evidence.outcome_json
        FROM issue_requests AS requests
        LEFT JOIN grant_evidence AS evidence
          ON evidence.round_id = requests.round_id AND evidence.grant_id = requests.request_id
        WHERE requests.round_id = ? AND requests.learner_id = ? AND requests.status = 'issued'
        ORDER BY requests.request_id
    ''', (round_id, learner_id)):
        vouchers.append({
            'grant': _json(row, 'grant_json'),
            'candidates': json.loads(row['candidates_json']),
            'outcome': _json(row, 'outcome_json'),
            'fallback_of': None,
            'policy': None,
            'promise': None,
        })
    for row in connection.execute('''
        SELECT grant_json, candidates_json, outcome_json, original_grant_id, policy, promise_json
        FROM fallback_requests
        WHERE round_id = ? AND learner_id = ? AND status = 'issued'
        ORDER BY rowid
    ''', (round_id, learner_id)):
        vouchers.append({
            'grant': _json(row, 'grant_json'),
            'candidates': json.loads(row['candidates_json']),
            'outcome': _json(row, 'outcome_json'),
            'fallback_of': row['original_grant_id'],
            'policy': row['policy'],
            'promise': _json(row, 'promise_json'),
        })
    return vouchers


def confirmed_samples(vouchers):
    confirmed = set()
    for voucher in vouchers:
        outcome = voucher['outcome']
        if outcome is not None and outcome['status'] == 'displayed':
            confirmed.add(outcome['receipt']['sample_id'])
            basis = outcome['receipt'].get('basis')
            if basis is not None and basis.get('status') == 'displayed':
                # A settled fallback proves what its original actually showed.
                confirmed.add(basis['receipt']['sample_id'])
    return confirmed


def get_learner_evidence(connection, round_id, learner_id):
    """Confirmed sightings and pending option sets of ordinary vouchers.

    Ordinary eligibility only tracks ordinary originals: a pending original
    is one variable on its own. Fallbacks and their originals are paired
    separately by `issuance.joint`.
    """
    confirmed = set()
    outstanding = []
    for voucher in get_learner_vouchers(connection, round_id, learner_id):
        outcome = voucher['outcome']
        if outcome is not None and outcome['status'] == 'displayed':
            confirmed.add(outcome['receipt']['sample_id'])
        if voucher['fallback_of'] is None and outcome is None:
            outstanding.append(tuple(voucher['candidates']))
    return confirmed, outstanding


def list_round_grants(connection, round_id):
    """All issued vouchers with their settled outcomes, ordinary first."""
    grants = []
    for row in connection.execute('''
        SELECT requests.grant_json, evidence.outcome_json
        FROM issue_requests AS requests
        LEFT JOIN grant_evidence AS evidence
          ON evidence.round_id = requests.round_id AND evidence.grant_id = requests.request_id
        WHERE requests.round_id = ? AND requests.status = 'issued'
        ORDER BY requests.request_id
    ''', (round_id,)):
        grants.append((_json(row, 'grant_json'), _json(row, 'outcome_json')))
    for row in connection.execute('''
        SELECT grant_json, outcome_json FROM fallback_requests
        WHERE round_id = ? AND status = 'issued' ORDER BY rowid
    ''', (round_id,)):
        grants.append((_json(row, 'grant_json'), _json(row, 'outcome_json')))
    return grants
