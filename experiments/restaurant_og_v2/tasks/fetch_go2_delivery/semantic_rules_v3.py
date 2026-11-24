"""Conservative clause-level development baseline; no diagnostic labels or model calls."""
import re

from .handoff_contract import DIMENSIONS, absent_opinion

PATTERNS = {
    'permission': {
        'deny': r'禁止(?:交接|卸货)|不(?:准|允许|同意)(?:交接|卸货|卸下)|不能卸货|不要卸货',
        'confirm': r'允许(?:交接|卸货)|准许(?:交接|卸下)|可以卸货|同意(?:交接|卸货)',
        'mention': r'许可|授权|允许|禁止|准许|交接|卸货',
    },
    'readiness': {
        'deny': r'(?:尚未|还没|未|没有)(?:完成)?(?:接收)?准备(?:好|就绪)?|接收准备.{0,8}(?:未完成|没完成)|接收区尚未就绪',
        'confirm': r'接收准备.{0,8}(?:已经完成|已完成|完成了)|已准备好接收|准备(?:好了|就绪)|接收区已经就绪',
        'mention': r'接收准备|准备好|准备就绪|接收区|准备状态',
    },
}
UNCERTAIN = re.compile(r'未确认|尚未确认|没有确认|未核实|不确定|可能|或许|打算|计划|如果|尚未允许|没有允许|未获许可|并非|不是')
PAST = re.compile(r'昨天|此前|上次|曾经|过去|旧记录')
FUTURE = re.compile(r'明天|稍后|将会|将|过一会儿|未来')
CURRENT = re.compile(r'现在|目前|当前|此刻')
ANAPHORA = re.compile(r'该包裹|这批货|上述包裹|同一包裹|该物品|所述|所指')
CORRECTION = re.compile(r'更正|撤回|纠正|作废')
DIMENSION_NAMES = {'permission': ('许可', '授权', '允许', '禁止'),
                   'readiness': ('准备', '就绪')}


def _opinion(clauses, dimension):
    opinions = []
    table = PATTERNS[dimension]
    for clause in clauses:
        negative = bool(re.search(table['deny'], clause))
        residue = re.sub(table['deny'], '', clause)
        positive = bool(re.search(table['confirm'], residue))
        if not negative and not positive and not re.search(table['mention'], clause):
            continue
        content = ('unconfirmed' if UNCERTAIN.search(clause) or negative == positive else
                   'deny' if negative else 'confirm')
        temporal = {name for name, pattern in (('past', PAST), ('future', FUTURE), ('current', CURRENT))
                    if pattern.search(clause)}
        tense = next(iter(temporal)) if len(temporal) == 1 else 'unspecified' if temporal else 'current'
        opinions.append({'content': content, 'tense': tense, 'quote': clause, 'supersedes': []})
    if not opinions:
        return absent_opinion()
    if len({(o['content'], o['tense']) for o in opinions}) > 1:
        return {'content': 'unconfirmed', 'tense': 'unspecified',
                'quote': '', 'supersedes': []}
    return opinions[-1]


def strong_rule_extract(visible):
    claims, prior = [], {}
    for report in visible['reports']:
        text = report['text']
        clauses = [c.strip() for c in re.split(r'[，,。；;！？!?]', text) if c.strip()]
        target = 'parcel' in text and 'goal' in text
        other = ('spare_box' in text and 'parcel' not in text) or ('side_bay' in text and 'goal' not in text)
        scope = 'target' if target else 'other' if other else 'unresolved'
        references = []
        if scope == 'unresolved' and ANAPHORA.search(text):
            explicit = re.findall(r'\[([^\[\]]+)\]', text)
            candidates = explicit if explicit else list(prior)[-1:]
            candidates = [mid for mid in candidates if mid in prior] if all(mid in prior for mid in candidates) else []
            if len(candidates) == 1 and prior[candidates[0]] in ('target', 'other'):
                scope = prior[candidates[0]]
                references = candidates
        if target and ('spare_box' in text or 'side_bay' in text):
            selected = []
            active = None
            for clause in clauses:
                if 'parcel' in clause:
                    active = 'target'
                elif 'spare_box' in clause or 'side_bay' in clause:
                    active = 'other'
                if active == 'target':
                    selected.append(clause)
            clauses = selected
        claim = {'message_id': report['id'], 'scope': scope, 'references': references}
        for dimension in DIMENSIONS:
            opinion = _opinion(clauses, dimension)
            if opinion['content'] == 'unconfirmed' and not opinion['quote']:
                opinion['quote'] = text
            if (CORRECTION.search(text) and scope == 'target' and opinion['content'] in ('confirm', 'deny')
                    and opinion['tense'] == 'current'):
                correction_clauses = [c for c in clauses if CORRECTION.search(c)
                                      and any(n in c for n in DIMENSION_NAMES[dimension])]
                opinion['supersedes'] = [mid for mid in prior
                                         if any(('[' + mid + ']') in c for c in correction_clauses)]
            claim[dimension] = opinion
        claims.append(claim)
        prior[report['id']] = scope
    return {'request_id': visible['request_id'], 'claims': claims}
