from issuance.eligibility import promised_for


def joint_states(vouchers, confirmed):
    """Every sample set jointly possible for the learner right now.

    A pending fallback and its still-pending original are one coupled
    variable: the original may display one of its options or settle unused,
    and only then may the fallback show an option promised for that outcome.
    A fallback whose original is settled narrows to the promise for that
    exact outcome, and the original's shown sample is already confirmed.
    A settled fallback's basis also proves what its still-unreconciled
    original showed, so that original becomes fixed rather than independent.
    Every other pending voucher remains an independent variable including
    its unused outcome.
    """
    fixed = set(confirmed)
    variables = []
    paired = set()
    by_grant = {voucher['grant']['grant_id']: voucher for voucher in vouchers}
    fallback_ids = {voucher['grant']['grant_id'] for voucher in vouchers
                    if voucher['fallback_of'] is not None}
    for fallback in vouchers:
        if fallback['fallback_of'] is None:
            continue
        original = by_grant.get(fallback['fallback_of'])
        if original is None:
            continue
        if fallback['outcome'] is None:
            paired.add(original['grant']['grant_id'])
            variables.append(_coupled(fallback, original))
            continue
        basis = fallback['outcome'].get('receipt', {}).get('basis') \
            if fallback['outcome']['status'] == 'displayed' else None
        if basis is not None and basis.get('status') == 'displayed':
            original_sample = basis['receipt']['sample_id']
            if original['outcome'] is None:
                fixed.add(original_sample)
            paired.add(original['grant']['grant_id'])
        elif basis is not None and basis.get('status') == 'unused' and original['outcome'] is None:
            paired.add(original['grant']['grant_id'])
    for voucher in vouchers:
        grant_id = voucher['grant']['grant_id']
        if grant_id in fallback_ids or grant_id in paired:
            continue
        outcome = voucher['outcome']
        if outcome is None:
            variables.append(
                [frozenset({sample_id}) for sample_id in voucher['candidates']] + [frozenset()]
            )
            continue
        if outcome['status'] == 'displayed':
            fixed.add(outcome['receipt']['sample_id'])
    return _expand(fixed, variables)


def _coupled(fallback, original):
    promise = fallback['promise']
    choices = []
    if original['outcome'] is None:
        for sample_id in original['candidates']:
            for option in promised_for(promise, _displayed(sample_id)):
                choices.append(frozenset({sample_id, option}))
            choices.append(frozenset({sample_id}))
        for option in promise.get('unused') or []:
            choices.append(frozenset({option}))
        choices.append(frozenset())
    elif original['outcome']['status'] == 'displayed':
        shown = original['outcome']['receipt']['sample_id']
        for option in promised_for(promise, original['outcome']):
            choices.append(frozenset({shown, option}))
        choices.append(frozenset({shown}))
    else:
        for option in promise.get('unused') or []:
            choices.append(frozenset({option}))
        choices.append(frozenset())
    return choices


def _displayed(sample_id):
    return {'status': 'displayed', 'receipt': {'sample_id': sample_id}}


def _expand(fixed, variables):
    states = {frozenset(fixed)}
    for choices in variables:
        states = {state | choice for state in states for choice in choices}
    return states
