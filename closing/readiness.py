from issuance.eligibility import promised_for


def collect_closing_evidence(connection, round_id):
    """Settled outcomes for every issued voucher, or the ones still unsettled.

    Both vouchers must reach a terminal outcome before sealing. A displayed
    fallback also has to carry a basis that matches its original's stored
    outcome; a mismatch keeps that fallback unsettled. Unused vouchers count
    as settled but never take a display slot.
    """
    from issuance.queries import list_round_grants
    unsettled = []
    evidence = []
    rows = list_round_grants(connection, round_id)
    by_id = {grant['grant_id']: (grant, outcome) for grant, outcome in rows}
    for grant, outcome in rows:
        if outcome is None:
            unsettled.append(grant['grant_id'])
            continue
        original_id = grant.get('original_grant_id')
        if original_id is not None and outcome['status'] == 'displayed':
            original_outcome = by_id.get(original_id, (None, None))[1]
            if not _basis_matches(grant, original_outcome, outcome):
                unsettled.append(grant['grant_id'])
                continue
        evidence.append(outcome)
    return unsettled, evidence


def _basis_matches(fallback, original_outcome, outcome):
    basis = outcome['receipt'].get('basis')
    if original_outcome is None or not isinstance(basis, dict):
        return False
    if basis.get('status') != original_outcome['status']:
        return False
    if any(basis.get(key) != original_outcome.get(key)
           for key in ('round_id', 'grant_id', 'learner_id', 'console_id')):
        return False
    if basis['status'] == 'unused':
        return basis.get('receipt') is None
    original_sample = original_outcome['receipt']['sample_id']
    if basis.get('receipt', {}).get('sample_id') != original_sample:
        return False
    return outcome['receipt']['sample_id'] in promised_for(
        fallback.get('promise') or {}, original_outcome,
    )


def get_unsettled_grants(connection, round_id):
    unsettled, _ = collect_closing_evidence(connection, round_id)
    return unsettled
