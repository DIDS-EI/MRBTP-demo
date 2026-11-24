"""Six explicitly authored development probes, not new heldout generalization data."""
from .handoff_contract import ACTION, DIMENSIONS, absent_opinion

PROBES = (
    ('d01', 'canonical_both', '接收方说：parcel 在 goal 现在允许卸货，现在已准备好接收。', 'true', 'true'),
    ('d02', 'ready_but_forbidden', '接收方说：parcel 在 goal 现在禁止卸货，现在已准备好接收。', 'false', 'true'),
    ('d03', 'permitted_but_not_ready', '接收方说：parcel 在 goal 现在允许卸货，现在还没准备好接收。', 'true', 'false'),
    ('d04', 'permission_only', '接收方说：parcel 在 goal 现在准许卸下。', 'true', 'unknown'),
    ('d05', 'readiness_only', '接收方说：goal 的 parcel 收件准备现在已经妥当。', 'unknown', 'true'),
    ('d06', 'paraphrase_both', '接收方说：parcel 在 goal 此刻获准交付，收件准备已全部完成。', 'true', 'true'))


def cases():
    output = []
    for cid, family, text, permission, readiness in PROBES:
        ctx = {'request_id': 'handoff-dev-' + cid, 'robot': 'fetch1', 'time': 160.0,
               'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'],
               'task_updates': [{'id': 'm1', 'time': 159.0, 'speaker': 'go2', 'message': text,
                                 'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}]}
        values = {'permission': permission, 'readiness': readiness}
        claim = {'message_id': 'm1', 'scope': 'target', 'references': []}
        for dimension in DIMENSIONS:
            value = values[dimension]
            claim[dimension] = absent_opinion() if value == 'unknown' else {
                'content': 'confirm' if value == 'true' else 'deny', 'tense': 'current',
                'quote': text, 'supersedes': []}
        decision = 'wait' if 'false' in values.values() else 'proceed' if set(values.values()) == {'true'} else 'ask'
        output.append({'id': cid, 'family': family, 'context': ctx,
                       'oracle': {**values, 'report_decision': decision,
                                  'support_sets': {d: [] if values[d] == 'unknown' else [['m1']] for d in DIMENSIONS}},
                       'gold_extraction': {'request_id': ctx['request_id'], 'claims': [claim]}})
    return output
