import os
from enum import StrEnum

# The whole service publishes one policy for picking fallback first displays.
FIRST_SAFE = 'first_safe'
ANY_SAFE = 'any_safe'
POLICIES = (FIRST_SAFE, ANY_SAFE)


class EligibilityVerdict(StrEnum):
    ISSUED = 'issued'
    DENIED = 'denied'
    PENDING = 'pending'


def current_policy():
    value = os.environ.get('QINGHE_FALLBACK_POLICY') or os.environ.get('FALLBACK_POLICY')
    return value if value in POLICIES else ANY_SAFE


def safe_with(groups, seen, candidates):
    """Options that do not complete any solution group together with `seen`."""
    seen = frozenset(seen)
    return [
        sample_id for sample_id in candidates
        if not any(group.members <= seen | {sample_id} for group in groups)
    ]


def voucher_is_safe(groups, seen, candidates):
    """A voucher is safe only when every option it may display is safe."""
    return len(safe_with(groups, seen, candidates)) == len(set(candidates))


def classify_seen_sets(groups, seen_sets, candidates):
    """All cumulative results safe -> issued, none safe -> denied, mixed -> pending."""
    found_safe = False
    found_unsafe = False
    for seen in seen_sets:
        if voucher_is_safe(groups, seen, candidates):
            found_safe = True
        else:
            found_unsafe = True
        if found_safe and found_unsafe:
            return EligibilityVerdict.PENDING
    if found_unsafe:
        return EligibilityVerdict.DENIED
    return EligibilityVerdict.ISSUED


def fallback_promise(groups, confirmed, original_options, candidates, policy):
    """Allowed backup options per original terminal outcome, or None if unsafe.

    The original voucher contributes at most one sample: any one of its own
    options, or nothing when it is settled unused. Every such outcome needs
    at least one safe backup, otherwise the whole application is denied.
    """
    promise = {'displayed': {}, 'unused': None}
    for original_choice in original_options:
        safe = safe_with(groups, set(confirmed) | {original_choice}, candidates)
        if not safe:
            return None
        promise['displayed'][original_choice] = _promised(safe, policy)
    safe = safe_with(groups, set(confirmed), candidates)
    if not safe:
        return None
    promise['unused'] = _promised(safe, policy)
    return promise


def _promised(safe, policy):
    return safe[:1] if policy == FIRST_SAFE else list(safe)


def promised_for(promise, basis):
    """Options a fallback may show once the original settles as `basis`."""
    if basis is None:
        return []
    status = basis['status'] if isinstance(basis, dict) else basis.status
    if status not in ('displayed', 'unused'):
        return []
    if status == 'unused':
        return list(promise.get('unused') or [])
    receipt = basis['receipt'] if isinstance(basis, dict) else basis.receipt
    sample_id = receipt['sample_id'] if isinstance(receipt, dict) else receipt.sample_id
    return list((promise.get('displayed') or {}).get(sample_id, []))
