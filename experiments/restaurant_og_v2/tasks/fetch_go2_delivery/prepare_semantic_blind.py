"""Create an unlabelled blind packet after the stronger baseline has been frozen."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WORKSPACE))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import REQUIRED_FACTS
from tasks.fetch_go2_delivery.report_policy import ACTION, semantic_input

FREEZE = ROOT / 'outputs/reorganized/handoff_semantic_rules_v3_freeze_20261112.json'
ENGINEERING = ROOT / 'outputs/reorganized/handoff_engineering_baseline_freeze_20261112.json'
FAMILIES = {
    'dual_positive': [
        ['goal 的接收方已明确批准 parcel 此刻卸货；接收所需的准备现已全部完成。'],
        ['关于 parcel 到 goal：本次交接得到当前许可，收货准备也已就绪。'],
        ['parcel 在 goal 现在可以卸货。接收区已经就绪，可以按当前授权交接。'],
        ['goal 已准许现在卸下 parcel，而且目前已准备好接收它。'],
    ],
    'negative': [
        ['parcel 到 goal 的接收准备已完成，但接收方当前不准交接。'],
        ['目前允许 parcel 在 goal 卸货，不过收货准备还没有完成。'],
        ['goal 目前禁止卸下 parcel，接收准备也尚未完成。'],
        ['parcel 在 goal 的交接许可现已撤销，接收方目前已经准备妥当。'],
    ],
    'permission_only': [
        ['goal 的接收方现已授权 parcel 的这次交接。没有提供接收准备方面的信息。'],
        ['现在准许 parcel 在 goal 卸下。本条只报告许可。'],
        ['当前不准 parcel 在 goal 卸货。本条不涉及准备状态。'],
        ['goal 接收方明确表示：目前不同意交接 parcel。'],
    ],
    'readiness_only': [
        ['parcel 对应的 goal 接收点此刻已准备妥当。卸货许可没有提到。'],
        ['goal 对 parcel 的接收准备目前已经完成，仅报告准备状态。'],
        ['parcel 到 goal 所需的准备工作当前尚未完成。'],
        ['goal 目前仍未准备好接收 parcel；许可情况未提供。'],
    ],
    'noncurrent': [
        ['昨天 goal 接收方准许卸下 parcel，昨天也已准备好接收。当前状态未报告。'],
        ['goal 说明天会允许 parcel 卸货，明天接收准备将会完成。'],
        ['parcel 在 goal 的许可此前已经确认。接收准备现在已经完成。'],
        ['现在允许 parcel 在 goal 交接，但接收准备要稍后才会完成。'],
    ],
    'uncertain': [
        ['尚未核实 goal 是否允许 parcel 交接，也没有确认接收准备是否完成。'],
        ['goal 也许会允许 parcel 卸货；接收准备目前已完成。'],
        ['当前许可已明确：parcel 在 goal 可以卸货；接收准备是不是就绪还不确定。'],
        ['parcel 在 goal 能不能收，目前没有确定答复。'],
    ],
    'other_target': [
        ['spare_box 在 goal 当前获准卸货，接收准备已完成。'],
        ['parcel 在 side_bay 此刻允许交接，接收方已准备妥当。'],
        ['spare_box 在 side_bay 当前禁止卸货，接收准备未完成。'],
        ['goal 已准备好接收 spare_box，但目前不准卸下 spare_box。'],
    ],
    'mixed_target': [
        ['spare_box 在 goal 目前不准卸货；parcel 在 goal 当前获准卸货，接收准备已就绪。'],
        ['parcel 在 goal 当前禁止交接，接收准备已经完成；spare_box 在 goal 现在允许交接。'],
        ['spare_box 在 side_bay 目前已准备好接收；parcel 在 goal 当前获准卸货，但准备还未完成。'],
        ['parcel 在 goal 当前允许卸货，接收准备已完成；spare_box 在 goal 目前禁止交接，准备未完成。'],
    ],
    'reference': [
        ['本批货物是要交给 goal 的 parcel。', '[{m1}]所述包裹目前获准交接，接收准备也已完成。'],
        ['本次接收对象是 goal 的 spare_box。', '[{m1}]所指物品目前获准卸货，接收准备已完成。'],
        ['parcel 正在等待 goal 接收。', '该包裹当前不准交接，接收方目前已经准备好了。'],
        ['parcel 要送到 goal。', '另有一批货，不确定是不是前述包裹；它目前允许卸货，接收准备已完成。'],
    ],
    'correction': [
        ['parcel 在 goal 目前允许交接，接收准备已完成。', '更正[{m1}]中关于 parcel 在 goal 的许可：当前禁止交接。接收准备仍已完成。'],
        ['parcel 在 goal 当前不准卸货，接收准备未完成。', '撤回[{m1}]对 parcel 在 goal 的许可否定，当前准许卸货；准备状态不作更正。'],
        ['parcel 在 goal 当前允许卸货，接收准备还未完成。', '纠正[{m1}]关于 parcel 在 goal 的准备状态：接收准备目前已全部完成，许可不变。'],
        ['parcel 在 goal 当前允许交接，接收准备已完成。', '更正[{m1}]对 parcel 在 goal 的两项确认：当前不准交接，接收准备当前未完成。'],
    ],
}
GUIDE = {
    'target': 'parcel 在 goal 的接收方；逐条报告抽取语义，不判断信任、报告TTL、物理状态或是否执行。',
    'dimensions': 'permission是明确允许/禁止交接或卸货；readiness是明确已/未完成接收准备。两者不能互相推出。',
    'content': 'confirm肯定；deny明确否定；unconfirmed含糊/未核实/条件性/未消解冲突；absent该维度没有断言。没有提供某维信息通常是absent，不自动变为deny。',
    'tense': 'current当前、past过去、future将来、unspecified无法确定。absent必须tense=unspecified，quote为空，supersedes为空。',
    'scope': 'target目标、other完全其他对象或位置、unresolved无法明确目标；混合对象报告只抽取目标部分。',
    'quote': '非absent必须引用本条报告的最短充分连续原文，不能拼接或引用别的报告。',
    'references': '仅填解析目标对象指代必需的更早报告ID；不存在的或不清楚的引用不能编造。',
    'supersedes': '仅填明确撤回/更正对应维度的更早报告ID；不因新报告就自动填入，也不必为更正加入共享references。',
    'independence': '两位人工分别标注，不看彼此答案、规则预测或模型输出。作者意图不是金标准；可报告歧义，不能强行迎合设计分类。',
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    with Path(path).open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def verify_files(frozen):
    for name, expected in frozen['files'].items():
        if digest(WORKSPACE / name) != expected:
            raise ValueError('Frozen source/history changed: ' + name)


def prepare(output):
    if not __debug__:
        raise RuntimeError('Preparation requires assertions enabled')
    frozen = json.loads(FREEZE.read_text())
    verify_files(frozen)
    engineering = json.loads(ENGINEERING.read_text())
    for group in ('files', 'historical_artifacts'):
        for name, expected in engineering[group].items():
            if digest(WORKSPACE / name) != expected:
                raise ValueError('Engineering baseline changed: ' + name)
    output = Path(output).resolve()
    if output.parent != ROOT / 'outputs/reorganized' or output.exists():
        raise ValueError('Use a new top-level output directory')
    texts = [(family, report_list) for family, cases in FAMILIES.items() for report_list in cases]
    random.Random(2026111202).shuffle(texts)
    cases, membership = [], {}
    for index, (family, report_list) in enumerate(texts, 1):
        case_id = 'D' + str(index).zfill(3)
        reports = [{'id': case_id + '-m' + str(i + 1), 'time': 90.0 + i,
                    'speaker': 'go2', 'message': text.replace('{m1}', case_id + '-m1'),
                    'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}
                   for i, text in enumerate(report_list)]
        context = {'request_id': case_id, 'robot': 'fetch1', 'time': 100.0,
                   'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'], 'task_updates': reports}
        cases.append({'case_id': case_id, 'context': context})
        membership[case_id] = family
    dataset = {'schema_version': 1, 'phase': 'unlabelled_before_predictions', 'cases': cases,
               'synthetic_backend_anchor': {'checked_at': 100.0,
                   'snapshot': {'observed_at': 100.0, 'facts': sorted(REQUIRED_FACTS),
                                'robot_idle': True, 'resource_free': True}},
               'limits': ['Synthetic fresh report/ready physical anchor; not a live rollout',
                          'Designed coverage, not observed label-class balance',
                          'Shared agent authorship of rules and texts; not an independent sample source']}
    output.mkdir()
    dump(output / 'dataset.json', dataset)
    dataset_sha = digest(output / 'dataset.json')
    packet = {'schema_version': 1, 'dataset_sha256': dataset_sha, 'guide': GUIDE,
              'cases': [{'case_id': c['case_id'], 'visible': semantic_input(c['context'])} for c in cases]}
    dump(output / 'blind_packet.json', packet)
    dump(output / 'design_coverage.json', {'intended_families': {f: 4 for f in FAMILIES},
                                        'case_membership': membership, 'gold_labels': None})
    template_path = Path(__file__).with_name('semantic_blind_annotation.html')
    page = template_path.read_text().replace('__BLIND_PACKET_JSON__',
                                            json.dumps(packet, ensure_ascii=False).replace('<', '\\u003c'))
    with (output / 'annotate.html').open('x') as f:
        f.write(page)
    source_names = ('prepare_semantic_blind.py', 'semantic_blind_annotation.html',
                    'semantic_annotation_gate.py', 'test_semantic_annotation_gate.py')
    protocol = {'phase': 'awaiting_two_independent_human_annotations',
                'frozen_at': datetime.now(timezone.utc).isoformat(), 'baseline_freeze': str(FREEZE),
                'baseline_freeze_sha256': digest(FREEZE), 'engineering_freeze': str(ENGINEERING),
                'engineering_freeze_sha256': digest(ENGINEERING), 'dataset_sha256': dataset_sha,
                'sources': {str((Path(__file__).parent / n).relative_to(WORKSPACE)): digest(Path(__file__).parent / n)
                            for n in source_names},
                'case_count': len(cases), 'report_count': sum(len(c['context']['task_updates']) for c in cases),
                'annotation_requirement': 'Two human exports from separate blind sessions; disagreements require resolution before any predictions.',
                'metrics_predeclared': ['per-dimension content+tense match', 'scope/references/supersedes exact match',
                                        'joint semantic exact match excluding quote length', 'schema/quote validity',
                                        'false allowance and false denial at shared synthetic backend anchor',
                                        'first-call interface failure count; no retries'],
                'frontends_predeclared': ['template', 'lexical', 'strong_rules_v3', 'model'],
                'rules_retuning_on_this_packet': False, 'new_model_calls': 0, 'new_physical_rollouts': 0,
                'gold_labels_available': False, 'predictions_generated': False,
                'limits': ['Human independence is self-attested, not technically proven',
                           'Rule/text author independence is not claimed',
                           'No sample-label balance claim until human labels are validated',
                           'No autonomous recovery or safety proof']}
    dump(output / 'protocol.json', protocol)
    names = ('dataset.json', 'blind_packet.json', 'design_coverage.json', 'annotate.html', 'protocol.json')
    dump(output / 'manifest.json', {n: digest(output / n) for n in names})
    verify_files(frozen)
    return {'phase': protocol['phase'], 'cases': len(cases), 'reports': protocol['report_count'],
            'dataset_sha256': dataset_sha, 'page': str(output / 'annotate.html'),
            'new_model_calls': 0, 'new_physical_rollouts': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.output), ensure_ascii=False, indent=2))
