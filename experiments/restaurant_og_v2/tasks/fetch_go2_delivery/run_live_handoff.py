"""Live asynchronous lifecycle shadow, then conditionally one limited-admission rollout."""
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

from tasks.fetch_go2_delivery.live_handoff import (
    LiveExtraction, LimitedUnloadCoordinator, live_start_check, report_context)
from tasks.fetch_go2_delivery.handoff_contract import ACTION, REQUIRED_FACTS, TrustPolicy
from tasks.fetch_go2_delivery.handoff_frontends import HandoffReportClient
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator
from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene

FREEZE = ROOT / 'outputs/reorganized/handoff_new_holdout_freeze_20261112.json'
PHASES = ('expiry_stress', 'revision_change', 'stable_current')


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def physical_rollout(path, *, limited=False):
    import numpy as np
    from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld
    path.mkdir(exist_ok=False)
    start = time.monotonic()
    clock = lambda: time.monotonic() - start
    scene = RestaurantBrunchScene('og_fetch_go2')
    spec = scene.build()
    spec.spec['max_sim_time'] = 2200
    world = RestaurantWorld(spec, scene=scene)
    scenario = PeerVerificationScenario(ready_initially=limited, ready_after=300)
    runtime = FetchGo2Runtime(world, scenario=scenario)
    base = QueryRuleCoordinator()
    runtime.coordinator = base
    tasks, checks, dispatches, outcomes, errors = [], [], [], [], []
    task, context, phase = None, None, None
    phase_index, revised, stable, last_sample = 0, False, 0, -1.0
    original_request = world.request
    observer_checks = 0

    def sample(event):
        nonlocal observer_checks
        if task is None:
            return None
        before = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                  world.sim_time, deepcopy(runtime.permissions), frozenset(runtime.state),
                  json.dumps(world.jobs, sort_keys=True, default=lambda x: x.tolist()), deepcopy(world.resources))
        primary = live_start_check(runtime, context, task, now=clock())
        record = {'phase': phase, 'event': event, 'primary': primary}
        if phase == 'expiry_stress':
            record['stress'] = live_start_check(runtime, context, task, now=clock(), policy=TrustPolicy(max_age=5))
        after = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                 world.sim_time, deepcopy(runtime.permissions), frozenset(runtime.state),
                 json.dumps(world.jobs, sort_keys=True, default=lambda x: x.tolist()), deepcopy(world.resources))
        if before != after:
            errors.append('observer_modified_execution')
        observer_checks += 1
        checks.append(record)
        return primary

    def request(request):
        if request['name'] != ACTION:
            return original_request(request)
        verdict = sample('before_unload_dispatch')
        allowed = verdict is not None and verdict['start_allowed']
        record = {'sim_time': world.sim_time, 'wall_time': clock(), 'limited': limited,
                  'verdict': verdict, 'dispatch_allowed': allowed if limited else True}
        if limited and not allowed:
            record['accepted'] = False
            dispatches.append(record)
            return False
        record['accepted'] = original_request(request)
        dispatches.append(record)
        return record['accepted']
    world.request = request
    done = False
    try:
        runtime.plan()
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(path / f'{agent.robot_id}.bt'))
        while not world.failure_reason and clock() < 1050:
            if task is None and REQUIRED_FACTS <= runtime.state:
                phase = 'limited_fresh' if limited else PHASES[phase_index]
                context = report_context('live-' + phase, clock())
                task = LiveExtraction(HandoffReportClient(timeout=180), clock=clock)
                task.submit(context, world.sim_time)
                tasks.append(task)
                save(path / (phase + '_request.json'), task.request)
                if limited:
                    runtime.coordinator = LimitedUnloadCoordinator(base, task, context, clock)
            if task is not None:
                if phase == 'revision_change' and not revised and clock() - task.request['submitted_at'] >= 5:
                    newer = report_context(context['request_id'], clock(), withdrawn=True)
                    context.clear()
                    context.update(newer)
                    revised = True
                    save(path / 'revision_update.json', {'wall_time': clock(), 'sim_time': world.sim_time,
                                                        'context': context})
                previously_recorded = any(r['phase'] == phase for r in outcomes)
                task.poll(world.sim_time)
                if task.outcome is not None and not previously_recorded:
                    checked = sample('response_observed')
                    completed = {'phase': phase, 'request': deepcopy(task.request),
                                 'outcome': deepcopy(task.outcome), 'check': checks[-1]}
                    outcomes.append(completed)
                    save(path / (phase + '_outcome.json'), completed)
                    print(json.dumps({'phase': phase, 'status': task.outcome['status'],
                                      'reason': task.outcome.get('reason'),
                                      'elapsed_wall_seconds': task.outcome['completed_at'] - task.request['submitted_at'],
                                      'sim_advanced': task.outcome['observed_sim_time'] - task.request['submitted_sim_time'],
                                      'check': checked['status'], 'start_allowed': checked['start_allowed']}), flush=True)
                    if not limited:
                        phase_index += 1
                        if phase_index < len(PHASES):
                            task.close()
                            phase = PHASES[phase_index]
                            context = report_context('live-' + phase, clock())
                            task = LiveExtraction(HandoffReportClient(timeout=180), clock=clock)
                            task.submit(context, world.sim_time)
                            tasks.append(task)
                            save(path / (phase + '_request.json'), task.request)
                        else:
                            done = True
                    else:
                        done = True
                        if not checked.get('result', {}).get('report_decision') == 'proceed':
                            errors.append('limited_report_unavailable_or_expired')
                            break
                if clock() - last_sample >= 1:
                    sample('periodic')
                    last_sample = clock()
            runtime.step()
            runtime.refresh()
            stable = stable + 1 if runtime.success() else 0
            if stable >= 50 and done:
                break
            if limited and done and task is not None and 'unload' not in runtime.started:
                if clock() - context['task_updates'][0]['time'] > 120:
                    errors.append('limited_report_expired_before_dispatch')
                    break
            delay = world.sim_time / 2.0 - clock()
            if delay > 0:
                time.sleep(min(delay, 0.02))
        if clock() >= 1050:
            errors.append('runner_wall_deadline')
        if task is not None:
            sample('final')
    except (Exception, KeyboardInterrupt) as exc:
        errors.append(type(exc).__name__)
    finally:
        base.close()
        for started_task in tasks:
            started_task.close()
            started_task.poll(world.sim_time)
            label = started_task.request['context']['request_id'].removeprefix('live-')
            if not any(r['phase'] == label for r in outcomes):
                terminal = {'phase': label, 'request': deepcopy(started_task.request),
                            'outcome': deepcopy(started_task.outcome), 'observed_after_loop': True}
                outcomes.append(terminal)
                save(path / (label + '_outcome.json'), terminal)
        save(path / 'request_ledger.json', [
            {'phase': t.request['context']['request_id'].removeprefix('live-'),
             'request': t.request, 'history': t.history} for t in tasks])
    np.savez_compressed(path / 'trajectory.npz',
                        **{k: np.array([s[k] for s in world.snapshots]) for k in ('time', 'qpos', 'qvel', 'ctrl')})
    values = {'events.json': world.events, 'bt_trace.json': runtime.trace, 'intent_trace.json': base.records,
              'scenario.json': scenario.result(), 'checks.json': checks, 'outcomes.json': outcomes,
              'dispatches.json': dispatches,
              'gate_trace.json': runtime.coordinator.records if limited and hasattr(runtime.coordinator, 'last_check') else []}
    for name, value in values.items():
        save(path / name, value)
    result = {'physical_success': runtime.success() and stable >= 50, 'all_requests_observed': done,
              'failure_reason': world.failure_reason, 'errors': errors, 'limited': limited,
              'completed_skills': sorted(runtime.completed), 'sim_time': world.sim_time, 'wall_seconds': clock(),
              'model_attempts': len(tasks), 'observer_checks': observer_checks, 'metrics': world.metrics,
              'qpos_readonly': not world.data.qpos.flags.writeable, 'qvel_readonly': not world.data.qvel.flags.writeable,
              'artifact_sha256': {name: digest(path / name) for name in (*values, 'trajectory.npz', 'request_ledger.json')}}
    save(path / 'result.json', result)
    return result


def shadow_gate(path):
    rows = json.loads((path / 'outcomes.json').read_text())
    result = json.loads((path / 'result.json').read_text())
    by_phase = {r['phase']: r for r in rows}
    reasons = []
    if not result['physical_success'] or result['errors'] or len(rows) != 3:
        reasons.append('incomplete_physical_or_observer_validation')
    for phase in PHASES:
        row = by_phase.get(phase)
        if row is None or row['outcome']['status'] != 'valid' or row.get('observed_after_loop'):
            reasons.append(phase + ':no_valid_response')
            continue
        if row['outcome']['observed_sim_time'] - row['request']['submitted_sim_time'] <= 0:
            reasons.append(phase + ':simulation_not_advancing')
        if phase == 'expiry_stress':
            check = row['check']['stress']
            primary = row['check']['primary']
            age = check['checked_at'] - row['request']['context']['task_updates'][0]['time']
            if (check['status'] != 'evaluated' or primary['status'] != 'evaluated'
                    or not 5 < age <= 120 or check['start_allowed']
                    or any(check['result'][d]['value'] != 'unknown' or primary['result'][d]['value'] != 'true'
                           or set(check['result'][d]['rejected_reports'].values()) != {'stale_or_future_report'}
                           for d in ('permission', 'readiness'))):
                reasons.append('expiry_stress:no_verified_primary_vs_stress_difference')
        elif phase == 'revision_change':
            if row['check']['primary'].get('reason') != 'input_revision_changed':
                reasons.append('revision_change:not_blocked')
        else:
            check = row['check']['primary']
            if check['status'] != 'evaluated' or any(check['result'][d]['value'] != 'true'
                                                   for d in ('permission', 'readiness')):
                reasons.append('stable_current:not_fresh_and_confirmed')
    return {'passed': not reasons, 'reasons': reasons, 'scope': 'controlled engineering gate, not general safety certification'}


def run(output):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay in workspace outputs')
    freeze = json.loads(FREEZE.read_text())
    check_freeze(freeze)
    sources = {str(p.relative_to(WORKSPACE)): digest(p) for p in Path(__file__).parent.glob('*.py')}
    output.mkdir(parents=True, exist_ok=False)
    protocol = {'phase': 'live_async_wall_clock_then_conditional_limited_admission', 'sources': sources,
                'freeze_path': str(FREEZE), 'freeze_sha256': digest(FREEZE), 'shadow_requests': list(PHASES),
                'max_model_requests': 4, 'retries': 0, 'workers': 1, 'http_timeout_seconds': 180,
                'policy_ttl_seconds': 120, 'expiry_stress_ttl_seconds': 5,
                'simulation_max_rate_vs_wall': 2, 'clock': 'elapsed_monotonic_wall_seconds',
                'position_source': 'MuJoCo ground truth', 'limited_scope': 'unload start only, base BT/scenario gate remains required',
                'reports_source': 'controlled current peer reports, not real receiver sensors',
                'labels_not_used_to_select_or_retry_responses': True,
                'limits': ['Four distinct controlled requests at most, no response retries.',
                           'API is real and asynchronous; peer report content is controlled synthetic input.',
                           'Expiry stress TTL5 is explicit fault injection; primary TTL120 is unchanged.',
                           'Shadow rollout is non-authorizing; limited rollout runs only if predeclared gates pass.',
                           'No vision, no real robot, no running-skill interruption or general safety guarantee.']}
    save(output / 'protocol.json', protocol)
    shadow = physical_rollout(output / 'shadow')
    gate = shadow_gate(output / 'shadow')
    save(output / 'admission_gate.json', gate)
    limited = physical_rollout(output / 'limited', limited=True) if gate['passed'] else None
    check_freeze(freeze)
    assert sources == {n: digest(WORKSPACE / n) for n in sources}
    assert digest(FREEZE) == protocol['freeze_sha256']
    summary = {'shadow_success': shadow['physical_success'], 'gate': gate,
               'limited_executed': limited is not None, 'limited_success': limited['physical_success'] if limited else None,
               'model_attempts': shadow['model_attempts'] + (limited['model_attempts'] if limited else 0),
               'frozen_history_unchanged': True, 'limits': protocol['limits'],
               'result_sha256': {n: digest(output / n / 'result.json') for n in ('shadow', 'limited') if (output / n).exists()}}
    save(output / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    run(args.output)
