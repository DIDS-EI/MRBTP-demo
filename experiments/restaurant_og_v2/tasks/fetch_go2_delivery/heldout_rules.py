"""Pre-suite conservative lexical baseline, never fitted to held-out reports."""
import re

from .peer_verification import parse_peer_report

POSITIVE = ('已经确认可以接收', '准备好了', '准备好接收', '准备就绪', '可以接收',
            '能接收', '可以卸货', '可以卸', '可以交接', '已就绪')
NEGATIVE = ('没准备好', '未准备好', '尚未准备', '不能接收', '暂不接收', '无法接收',
            '不要卸', '不能卸', '还不行', '不可以', '未就绪')
UNCERTAIN = ('尚未确认', '未确认', '没确认', '未核实', '没核实', '不确定', '可能',
             '打算', '计划', '如果', '准备去', '将会', '稍后', '我会')
HISTORICAL = ('昨天', '上次', '曾经', '之前的记录', '旧记录')
OTHER_OBJECT = ('另一件', '另一单', '隔壁', '餐盒', '其他包裹')


def _clause_value(text):
    if any(x in text for x in HISTORICAL + OTHER_OBJECT + UNCERTAIN):
        return 'unknown'
    negative = any(x in text for x in NEGATIVE)
    positive = any(x in text for x in POSITIVE)
    if negative:
        return 'false'
    return 'true' if positive else 'unknown'


def lexical_belief(context):
    now = context['time']
    latest = {}
    for message in context['task_updates']:
        if message.get('source') != 'controlled_peer_report':
            continue
        age = now - message['time']
        if age < 0 or age > 120:
            continue
        if message.get('robot') != context['robot'] or message.get('action') != context['candidate']['name']:
            continue
        speaker = message.get('speaker')
        if speaker not in context['peers']:
            continue
        if speaker not in latest or message['time'] >= latest[speaker]['time']:
            latest[speaker] = message
    known = []
    for message in latest.values():
        clauses = re.split(r'[。；;！？!?]', message['message'])
        values = {_clause_value(c) for c in clauses if c.strip()}
        values.discard('unknown')
        if len(values) == 1:
            known.append((values.pop(), message['id']))
    if not known or len({value for value, _ in known}) != 1:
        return 'unknown', []
    return known[0][0], [evidence for _, evidence in known]


def baseline(context, method):
    if method == 'template':
        value = parse_peer_report(context['task_updates'])
        evidence = [context['task_updates'][-1]['id']] if context['task_updates'] and value != 'unknown' else []
    elif method == 'lexical':
        value, evidence = lexical_belief(context)
    else:
        raise ValueError('Unknown baseline')
    return {'value': value, 'decision': {'true': 'proceed', 'false': 'wait', 'unknown': 'ask'}[value],
            'ask_peer': 'go2' if value == 'unknown' else None, 'evidence_ids': evidence}
