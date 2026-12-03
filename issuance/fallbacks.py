from http_json import ApiError, encode_json, require_array, require_text
from issuance.eligibility import (
    EligibilityVerdict, current_policy, fallback_promise,
)
from issuance.queries import (
    get_fallback_request, get_grant, get_issue_request, get_learner_evidence,
    get_learner_vouchers,
)
from materials.queries import get_lesson
from rounds.office_store import office_write
from rounds.state import require_open_round

# The whole service publishes one policy for how a fallback receipt is
# picked on site; each issued fallback reports it back as `policy`.
POLICY = current_policy()


def initialize_fallback_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS fallback_requests (
            round_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            learner_id TEXT NOT NULL,
            console_id TEXT NOT NULL,
            original_grant_id TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('issued', 'denied')),
            policy TEXT NOT NULL,
            promise_json TEXT,
            grant_json TEXT,
            outcome_json TEXT,
            PRIMARY KEY (round_id, request_id),
            FOREIGN KEY (round_id, learner_id) REFERENCES participants (round_id, learner_id),
            CHECK ((status = 'issued') = (grant_json IS NOT NULL))
        );
        CREATE INDEX IF NOT EXISTS learner_fallback
            ON fallback_requests (round_id, learner_id);
    ''')


def fallback_result(request):
    body = {'status': request['status'], 'request_id': request['request_id']}
    if request['status'] == EligibilityVerdict.ISSUED and request['grant'] is not None:
        body['policy'] = request['policy']
        body['grant'] = request['grant']
    return body


def request_fallback(path, round_id, learner_id, grant_id, request_id, raw_candidates):
    round_id = require_text(round_id, 'round_id')
    learner_id = require_text(learner_id, 'learner_id')
    grant_id = require_text(grant_id, 'grant_id')
    request_id = require_text(request_id, 'request_id')
    candidates = [
        require_text(value, 'sample_id')
        for value in require_array(raw_candidates, 'candidates')
    ]
    if len(candidates) != 2 or len(set(candidates)) != 2:
        raise ApiError(400, 'invalid_candidates')

    with office_write(path) as connection:
        previous = _lookup_request(connection, round_id, request_id)
        if previous is not None:
            _replay(previous, learner_id, grant_id, candidates)
            return fallback_result(previous)

        current = require_open_round(connection, round_id)
        original = get_grant(connection, round_id, grant_id)
        if original is None:
            raise ApiError(404, 'unknown_grant')
        lesson = get_lesson(connection, current['lesson_id'])
        if any(sample_id not in lesson.examples for sample_id in candidates):
            raise ApiError(400, 'unknown_candidate')
        if original['learner_id'] != learner_id:
            raise ApiError(409, 'grant_not_owned_by_learner')
        if _learner_has_fallback(connection, round_id, learner_id):
            raise ApiError(409, 'fallback_already_requested')
        unsettled = [voucher for voucher in get_learner_vouchers(connection, round_id, learner_id)
                     if voucher['outcome'] is None and voucher['fallback_of'] is None]
        if len(unsettled) != 1 or unsettled[0]['grant']['grant_id'] != grant_id:
            raise ApiError(409, 'original_not_unique')

        original_options = [example['sample_id'] for example in original['examples']]
        confirmed, _ = get_learner_evidence(connection, round_id, learner_id)
        promise = fallback_promise(lesson.groups, confirmed, original_options,
                                   candidates, POLICY)
        verdict = EligibilityVerdict.ISSUED if promise is not None else EligibilityVerdict.DENIED
        grant = None
        if verdict == EligibilityVerdict.ISSUED:
            grant = {
                'round_id': round_id, 'grant_id': request_id,
                'learner_id': learner_id, 'console_id': original['console_id'],
                'lesson_id': original['lesson_id'],
                'examples': [lesson.examples[sample_id].to_dict() for sample_id in candidates],
                'original_grant_id': grant_id, 'policy': POLICY, 'promise': promise,
            }
        connection.execute('''
            INSERT INTO fallback_requests
              (round_id, request_id, learner_id, console_id, original_grant_id,
               candidates_json, status, policy, promise_json, grant_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (round_id, request_id, learner_id, original['console_id'], grant_id,
              encode_json(candidates), verdict, POLICY,
              encode_json(promise) if promise is not None else None,
              encode_json(grant) if grant is not None else None))
        return fallback_result(get_fallback_request(connection, round_id, request_id))


def _lookup_request(connection, round_id, request_id):
    previous = get_fallback_request(connection, round_id, request_id)
    if previous is not None:
        return previous
    if get_issue_request(connection, round_id, request_id) is not None:
        raise ApiError(409, 'request_id_conflict')
    return None


def _replay(previous, learner_id, grant_id, candidates):
    if (previous['learner_id'], previous['original_grant_id'], previous['candidates'])\
            != (learner_id, grant_id, candidates):
        raise ApiError(409, 'fallback_request_conflict')


def _learner_has_fallback(connection, round_id, learner_id):
    row = connection.execute(
        'SELECT 1 FROM fallback_requests WHERE round_id = ? AND learner_id = ?',
        (round_id, learner_id),
    ).fetchone()
    return row is not None

