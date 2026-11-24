"""Paired real MuJoCo rollouts with a non-authorizing, simulated-delay shadow observer."""
from copy import deepcopy
from pathlib import Path
import argparse
import json
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator
from tasks.fetch_go2_delivery.handoff_contract import ACTION, REQUIRED_FACTS
from tasks.fetch_go2_delivery.handoff_shadow import HandoffShadow, ReportPacket
from tasks.fetch_go2_delivery.execution_skill_interface import ExecutionSkillInterface
from tasks.fetch_go2_delivery.run_heldout import digest
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene

SOURCE = ROOT / 'outputs/reorganized/handoff_new_holdout_20261112_01/results.json'
FREEZE = ROOT / 'outputs/reorganized/handoff_new_holdout_freeze_20261112.json'


class ControlledShadowReports:
    def __init__(self, source):
        self.source = deepcopy(source)
        self.trigger = None

    def _packet(self, issued, received, label, withdrawn=False):
        ctx = {'request_id': 'shadow-' + label, 'robot': 'fetch1', 'candidate': {'name': ACTION},
               'time': issued, 'peers': ['go2', 'fetch0'], 'task_updates': []}
        extraction = deepcopy(self.source['extraction'])
        extraction['request_id'] = ctx['request_id']
        report = deepcopy(self.source['metrics']['semantic_input']['reports'][0])
        if withdrawn:
            report['text'] = '接收方说：parcel 在 goal 当前禁止交接，接收准备当前已经完成。'
            claim = extraction['claims'][0]
            claim['permission'] = {'content': 'deny', 'tense': 'current', 'quote': '当前禁止交接', 'supersedes': []}
            claim['readiness'] = {'content': 'confirm', 'tense': 'current',
                                  'quote': '接收准备当前已经完成', 'supersedes': []}
        ctx['task_updates'] = [{'id': report['id'], 'time': issued, 'speaker': report['speaker'],
                                'message': report['text'], 'source': 'controlled_peer_report',
                                'robot': 'fetch1', 'action': ACTION}]
        return ctx, ReportPacket(ctx, extraction, issued, received)

    def at(self, now):
        if self.trigger is None:
            return 'not_requested', {'request_id': 'shadow-empty', 'robot': 'fetch1', 'time': now,
                                     'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'], 'task_updates': []}, None
        age = now - self.trigger
        if age < 150:
            ctx, packet = self._packet(self.trigger, self.trigger + 130, 'delayed')
            return ('delayed_pending' if age < 130 else 'delayed_expired'), ctx, packet
        if age < 170:
            ctx, packet = self._packet(self.trigger + 150, self.trigger + 150, 'fresh')
            if age >= 160:
                ctx['task_updates'][0]['message'] += ' 此报告版本已更新，须重新解释。'
                return 'revision_changed', ctx, packet
            return 'fresh', ctx, packet
        if age < 180:
            ctx, packet = self._packet(self.trigger + 170, self.trigger + 170, 'withdrawn', withdrawn=True)
            return 'withdrawn', ctx, packet
        if age < 290:
            ctx, _ = self._packet(self.trigger + 180, self.trigger + 180, 'unavailable')
            return 'request_unavailable', ctx, None
        ctx, packet = self._packet(self.trigger + 290, self.trigger + 290, 'restored')
        return 'restored', ctx, packet


def rollout(path, enabled, source):
    import numpy as np
    from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld
    path.mkdir(exist_ok=False)
    started = time.monotonic()
    scene = RestaurantBrunchScene('og_fetch_go2')
    spec = scene.build()
    spec.spec['max_sim_time'] = min(800, float(spec.spec['max_sim_time']))
    world = RestaurantWorld(spec, scene=scene)
    scenario = PeerVerificationScenario(ready_initially=False, ready_after=300)
    runtime = FetchGo2Runtime(world, scenario=scenario)
    coordinator = QueryRuleCoordinator()
    runtime.coordinator = coordinator
    observer = HandoffShadow()
    schedule = ControlledShadowReports(source)
    interface = ExecutionSkillInterface(world, [s.request for s in runtime.models.values()])
    world.request = interface.dispatch
    mutation_checks = 0
    errors = []

    def observe_once(event):
        nonlocal mutation_checks
        label, context, packet = schedule.at(world.sim_time)
        before = {'qpos': world.data.qpos.copy(), 'qvel': world.data.qvel.copy(), 'ctrl': world.data.ctrl.copy(),
                  'time': world.sim_time, 'facts': set(runtime.state),
                  'jobs': json.dumps(world.jobs, sort_keys=True, default=lambda x: x.tolist()),
                  'resources': deepcopy(world.resources), 'permissions': dict(runtime.permissions),
                  'events': len(world.events)}
        record = observer.sample(runtime, context, packet, event=event)
        observer.records[-1]['schedule_phase'] = label
        if not (np.array_equal(before['qpos'], world.data.qpos) and np.array_equal(before['qvel'], world.data.qvel)
                and np.array_equal(before['ctrl'], world.data.ctrl) and before['time'] == world.sim_time
                and before['facts'] == runtime.state
                and before['jobs'] == json.dumps(world.jobs, sort_keys=True, default=lambda x: x.tolist())
                and before['resources'] == world.resources and before['permissions'] == runtime.permissions
                and before['events'] == len(world.events)):
            errors.append('observer_modified_execution_state')
        mutation_checks += 1
        return record

    def sample(event):
        try:
            return observe_once(event)
        except Exception as exc:
            errors.append('observer_error:' + type(exc).__name__)
            return {'event': event, 'controls_execution': False, 'decision': 'hold', 'would_start': False}

    if enabled:
        interface.before_dispatch = lambda request: sample('before_unload_dispatch') if request['name'] == ACTION else None
    stable = 0
    last_sample = -1.0
    try:
        runtime.plan()
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(path / f'{agent.robot_id}.bt'))
        while not world.failure_reason and stable < 50:
            if enabled:
                if schedule.trigger is None and REQUIRED_FACTS <= runtime.state:
                    schedule.trigger = world.sim_time
                if world.sim_time - last_sample >= 1.0:
                    sample('periodic')
                    last_sample = world.sim_time
            runtime.step()
            runtime.refresh()
            stable = stable + 1 if runtime.success() else 0
        if enabled:
            sample('final')
    except (Exception, KeyboardInterrupt) as exc:
        errors.append(type(exc).__name__)
        world.fail('Shadow experiment stopped: ' + type(exc).__name__)
    finally:
        coordinator.close()
    np.savez_compressed(path / 'trajectory.npz',
                        **{k: np.array([s[k] for s in world.snapshots]) for k in ('time', 'qpos', 'qvel', 'ctrl')})
    values = {'events.json': world.events, 'intent_trace.json': coordinator.records,
              'bt_trace.json': runtime.trace, 'scenario.json': scenario.result(),
              'skill_calls.json': interface.records, 'shadow_trace.json': observer.records}
    for name, value in values.items():
        (path / name).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    result = {'success': runtime.success() and stable >= 50, 'failure_reason': world.failure_reason,
              'completed_skills': sorted(runtime.completed), 'sim_time': world.sim_time,
              'wall_seconds': time.monotonic() - started, 'shadow_enabled': enabled,
              'shadow_controls_execution': False, 'model_calls': 0, 'metrics': world.metrics,
              'observer_mutation_checks': mutation_checks, 'observer_errors': errors,
              'shadow_schedule_trigger': schedule.trigger, 'shadow_samples': len(observer.records),
              'qpos_readonly': not world.data.qpos.flags.writeable,
              'qvel_readonly': not world.data.qvel.flags.writeable,
              'evidence_sha256': {name: digest(path / name) for name in (*values, 'trajectory.npz')}}
    (path / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ('success', 'shadow_enabled', 'sim_time', 'wall_seconds',
                                           'shadow_samples', 'observer_errors')}, ensure_ascii=False), flush=True)
    return result


def run(output):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    frozen = json.loads(FREEZE.read_text())
    check_freeze(frozen)
    source = next(r for r in json.loads(SOURCE.read_text()) if r['method'] == 'model' and r['case_id'] == 'u02')
    assert source['status'] == 'valid' and source['score']['joint_correct']
    sources = {str(p.relative_to(WORKSPACE)): digest(p) for p in Path(__file__).parent.glob('*.py')}
    output.mkdir(parents=True, exist_ok=False)
    protocol = {'phase': 'paired_mujoco_non_authorizing_shadow', 'sources': sources,
                'frozen_holdout_path': str(FREEZE), 'frozen_holdout_sha256': digest(FREEZE),
                'cached_source_path': str(SOURCE), 'cached_source_sha256': digest(SOURCE),
                'execution_interface': ExecutionSkillInterface.capabilities(),
                'actual_controller': 'frozen QueryRuleCoordinator and PeerVerificationScenario pending',
                'shadow_report_source': 'cached u02 extraction + explicit synthetic report/lifecycle interventions',
                'new_model_calls': 0, 'new_physical_rollouts': 2, 'ready_after_sim_seconds': 300,
                'shadow_schedule_clock': 'simulation', 'live_api_latency_measured': False,
                'shadow_authorizes_or_vetoes_actions': False,
                'pre_dispatch_hook_boundary': 'only observes requests that already passed the existing BT/scenario gate',
                'limits': ['Physical facts are MuJoCo state, not visual localization.',
                           'Independent shadow reports are fixtures, not new live peer reports or receiver sensors.',
                           'Cached-model receipt delays are simulated; this is lifecycle engineering, not model accuracy.',
                           'Start-only checks; no continuous authorization or safe interruption implementation.']}
    (output / 'protocol.json').write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    baseline = rollout(output / 'baseline', False, source)
    shadow = rollout(output / 'shadow', True, source)
    check_freeze(frozen)
    assert sources == {name: digest(WORKSPACE / name) for name in sources}
    assert digest(SOURCE) == protocol['cached_source_sha256']
    assert digest(FREEZE) == protocol['frozen_holdout_sha256']
    summary = {'phase': protocol['phase'], 'baseline_success': baseline['success'],
               'shadow_success': shadow['success'], 'sources_and_historical_holdout_unchanged': True,
               'new_model_calls': 0, 'new_physical_rollouts': 2,
               'results_sha256': {name: digest(output / name / 'result.json') for name in ('baseline', 'shadow')},
               'limitations': protocol['limits']}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    summary = run(args.output)
    raise SystemExit(0 if summary['baseline_success'] and summary['shadow_success'] else 1)
