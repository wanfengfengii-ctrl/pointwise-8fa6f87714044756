import json
from urllib.error import HTTPError

from tests.support import Lab, sample, sample_ids, scenario


def main():
    with Lab() as lab:
        lesson = lab.prepare()
        issued_a = lab.issue('hint-a', 'A')
        if issued_a['delivery'] != 'installed':
            raise AssertionError(issued_a)
        lab.present('hint-a', 'A')
        lab.reconcile('hint-a')
        choice = lab.issue('choice', 'B', 'X')
        if choice['delivery'] != 'installed':
            raise AssertionError(choice)
        lab.stop_office()
        lab.lose_present_reply('choice', 'X')
        onsite = sample_ids(lab.entries())
        lab.start_office()
        before = lab.issue('hint-c', 'C', console_id='west')['status']
        compatible = lab.issue('hint-d', 'D', console_id='west')['status']
        verified = lab.reconcile('choice')['receipt']['sample_id']
        after = lab.issue('hint-c', 'C', console_id='west')['status']
        actual = {'C_before': before, 'D_before': compatible, 'verified': verified, 'C_after': after}
        expected = {'C_before': 'pending', 'D_before': 'issued', 'verified': 'X', 'C_after': 'issued'}
        if onsite != ['A', 'X'] or actual != expected:
            raise AssertionError({'onsite': onsite, 'decisions': actual})
        lab.present('hint-c', 'C', console_id='west')
        lab.retire('hint-d', 'close-unused-d')
        record = lab.seal('end-class')
        lab.restart_office()
        restored = lab.office('/record', record_id=record['record_id'])
        displayed = sample_ids(restored['entries'])
        if record != restored or displayed != ['A', 'X', 'C']:
            raise AssertionError(restored)
        print(f"课例 {lesson['lesson_id']}，关轮件 {restored['record_id']}")
        for entry in restored['entries']:
            receipt = entry['receipt']
            print(f"{receipt['sequence']} {entry['console_id']} {receipt['sample_id']} {receipt['text']}")
        scenario('v5.lookup_x', {'confirmed': ['A'], 'choice': ['B', 'X'], 'selected': 'X',
                                 'group': ['A', 'B', 'C']}, expected, actual, ['A', 'X', 'C'], displayed,
                 ['display/present.py', 'issuance/reconcile.py', 'issuance/eligibility.py', 'closing/seal.py'],
                 '核回前 AB 会与 C 补齐解法，AX 与 C 可并存。D 相容并最终未用。')

    with Lab() as lab:
        material = sample('fallback.json')
        lesson = lab.office('/publish', **material['lesson'])
        lab.office('/open', lesson_id=lesson['lesson_id'], **material['round'])
        requests = material['requests']
        original = lab.issue(requests['original']['request_id'],
                             *requests['original']['candidates'])
        if original['delivery'] != 'installed':
            raise AssertionError(original)
        fallback = lab.fallback(requests['fallback']['request_id'],
                                *requests['fallback']['candidates'],
                                grant_id=requests['fallback']['grant_id'])
        lab.lose_present_reply('original', 'A')
        basis = lab.reconcile('original')
        other = None
        try:
            lab.present(requests['fallback']['request_id'], 'X')
        except HTTPError as error:
            other = (error.code, json.load(error))
        shown = lab.present(requests['fallback']['request_id'], 'Y')
        onsite = sample_ids(lab.entries())
        if onsite != ['A', 'Y'] or shown['receipt']['basis']['receipt']['sample_id'] != 'A':
            raise AssertionError({'onsite': onsite, 'basis': shown})
        lab.reconcile(requests['fallback']['request_id'])
        record = lab.seal('fallback-class')
        actual = {'policy': fallback['policy'], 'basis': basis['status'],
                  'shown': shown['receipt']['sample_id'], 'other': other}
        expected = {'policy': fallback['policy'], 'basis': 'displayed',
                    'shown': 'Y', 'other': (409, {'status': 'error', 'code': 'sample_not_promised'})}
        if actual != expected:
            raise AssertionError(actual)
        print(f"兜底券 {record['record_id']}：{shown['receipt']['basis']['receipt']['sample_id']} 后只领 {shown['receipt']['sample_id']}")
        scenario('fallback.policy', {'original': ['A', 'B'], 'fallback': ['X', 'Y'],
                                         'selected': 'A'}, expected, actual, ['A', 'Y'],
                 sample_ids(record['entries']),
                 ['issuance/fallbacks.py', 'issuance/eligibility.py', 'display/present.py', 'closing/readiness.py'],
                 '原券实显 A 后扫描组被占，兜底只可领 Y；X 与 A 补齐 scan 组须拒绝。')


if __name__ == '__main__':
    main()
