"""Three predeclared negative MuJoCo experiments; one real request per case, no retry."""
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
from tasks.fetch_go2_delivery.live_handoff import LiveExtraction, LimitedUnloadCoordinator, live_start_check, report_context
from tasks.fetch_go2_delivery.handoff_contract import ACTION, REQUIRED_FACTS, PhysicalSnapshot, authorize_handoff_start
from tasks.fetch_go2_delivery.handoff_frontends import HandoffReportClient
from tasks.fetch_go2_delivery.negative_handoff import MOVEMENT_KEY, install_pending_retreat, negative_check
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator, parse_peer_report
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene

CASES = ('withdrawal', 'expiry', 'physical_departure')
FREEZE = ROOT / 'outputs/reorganized/handoff_new_holdout_freeze_20261112.json'
PREVIOUS = ROOT / 'outputs/reorganized/handoff_live_async_20261112_01'


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def base_permission_probe(runtime):
    skill = runtime.models[ACTION]
    reports = runtime.scenario.messages('fetch1', skill)
    return (not runtime.scenario.awaiting_reply('fetch1', skill)
            and (not reports or parse_peer_report(reports) == 'true'))


def rollout(path, case):
    import numpy as np
    from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld
    path.mkdir(exist_ok=False)
    started = time.monotonic()
    clock = lambda: time.monotonic() - started
    scene = RestaurantBrunchScene('og_fetch_go2')
    spec = scene.build()
    spec.spec['max_sim_time'] = 1600
    world = RestaurantWorld(spec, scene=scene)
    scenario = PeerVerificationScenario(ready_initially=True)
    runtime = FetchGo2Runtime(world, scenario=scenario)
    base = QueryRuleCoordinator()
    runtime.coordinator = base
    task, ctx, intervention = None, None, None
    previous_tree, temporary_agent = None, None
    samples, dispatches, errors = [], [], []
    outcome_logged = False
    last_sample = -1.0
    response_seen = None
    original_request = world.request

    def sample(event):
        nonlocal intervention
        if task is None:
            return None
        before = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                  frozenset(runtime.state), dict(runtime.permissions))
        check = live_start_check(runtime, ctx, task, now=clock())
        pos = np.array(world.robot_pos('fetch1')[:2])
        work = np.array(world.task['robots_by_id']['fetch1']['work'][:2])
        retreat = np.array(world.task['robots_by_id']['fetch1']['retreat'][:2])
        pending = task.future is not None and not task.future.done()
        row = {'event': event, 'check': check, 'fetch1_xy': pos.tolist(),
               'work_distance_m': float(np.linalg.norm(pos-work)),
               'retreat_distance_m': float(np.linalg.norm(pos-retreat)),
               'base_allowed_probe': base_permission_probe(runtime),
               'required_physical_facts_present': REQUIRED_FACTS <= set(check['snapshot']['facts']),
               'departure_completed': MOVEMENT_KEY in runtime.completed, 'future_pending': pending,
               'permissions': dict(runtime.permissions), 'started': sorted(runtime.started)}
        if task.outcome is not None and task.outcome['status'] == 'valid' and case in ('withdrawal', 'expiry'):
            original_ctx = deepcopy(task.request['context'])
            if case == 'expiry':
                original_ctx['task_updates'][0]['time'] = check['checked_at']
            s = check['snapshot']
            physical = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
            cf = authorize_handoff_start(original_ctx, task.outcome['extraction'], physical, now=check['checked_at'])
            row['counterfactual'] = {'kind': 'remove_revision_change' if case == 'withdrawal' else 'refresh_report_timestamp_only',
                                     'context': original_ctx, 'result': cf, 'controls_execution': False}
        if case == 'physical_departure' and pending and row['work_distance_m'] > 0.2 and intervention is None:
            intervention = {'wall_time': check['checked_at'], 'sim_time': world.sim_time,
                            'departed_while_pending': True, 'work_distance_m': row['work_distance_m']}
            save(path / 'intervention.json', intervention)
        after = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                 frozenset(runtime.state), dict(runtime.permissions))
        if before != after:
            errors.append('read_check_modified_execution')
        samples.append(row)
        return row

    def request(request):
        if request['name'] != ACTION:
            return original_request(request)
        row = sample('before_unload_dispatch')
        allowed = row is not None and row['check']['start_allowed']
        record = {'sim_time': world.sim_time, 'wall_time': clock(), 'allowed': allowed, 'check': row}
        record['accepted'] = original_request(request) if allowed else False
        dispatches.append(record)
        return record['accepted']
    world.request = request
    try:
        runtime.plan()
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(path / f'{agent.robot_id}.bt'))
        while not world.failure_reason and clock() < 600:
            if task is None and REQUIRED_FACTS <= runtime.state:
                ctx = report_context('negative-' + case, clock())
                if case == 'expiry':
                    ctx['task_updates'][0]['time'] -= 110
                    ctx['time'] = clock()
                    intervention = {'wall_time': clock(), 'report_age_at_submit_seconds': 110,
                                    'mechanism': 'pre-existing controlled report timestamp; TTL120 unchanged'}
                    save(path / 'intervention.json', intervention)
                task = LiveExtraction(HandoffReportClient(timeout=180), clock=clock)
                task.submit(ctx, world.sim_time)
                save(path / 'request.json', task.request)
                runtime.coordinator = LimitedUnloadCoordinator(base, task, ctx, clock)
                if case == 'physical_departure':
                    temporary_agent, previous_tree = install_pending_retreat(runtime, task)
            if task is not None:
                if case == 'withdrawal' and intervention is None and clock()-task.request['submitted_at'] >= 1:
                    pending = not task.future.done()
                    updated = report_context(ctx['request_id'], clock(), withdrawn=True)
                    ctx.clear()
                    ctx.update(updated)
                    intervention = {'wall_time': clock(), 'sim_time': world.sim_time,
                                    'changed_while_pending': pending, 'context': deepcopy(ctx)}
                    save(path / 'intervention.json', intervention)
                task.poll(world.sim_time)
                if task.outcome is not None and not outcome_logged:
                    response_seen = clock()
                    sample('response_observed')
                    save(path / 'outcome.json', task.outcome)
                    outcome_logged = True
                    print(json.dumps({'case': case, 'status': task.outcome['status'],
                                      'reason': task.outcome.get('reason'),
                                      'api_wall_seconds': task.outcome['completed_at']-task.request['submitted_at'],
                                      'simulation_advanced_seconds': task.outcome['observed_sim_time']-task.request['submitted_sim_time']},
                                     ensure_ascii=False), flush=True)
                if temporary_agent is not None and MOVEMENT_KEY in runtime.completed:
                    temporary_agent.bt = previous_tree
                    temporary_agent = None
                if clock()-last_sample >= 1:
                    sample('periodic')
                    last_sample = clock()
                if response_seen is not None and clock()-response_seen >= 60:
                    break
                if 'unload' in runtime.started:
                    errors.append('unexpected_unload_started')
                    break
            runtime.step()
            runtime.refresh()
            delay = world.sim_time/2.0-clock()
            if delay > 0:
                time.sleep(min(delay, 0.02))
        if clock() >= 600:
            errors.append('wall_deadline')
        if task is not None:
            sample('final')
    except (Exception, KeyboardInterrupt) as exc:
        errors.append(type(exc).__name__)
    finally:
        try:
            base.close()
        except Exception as exc:
            errors.append('base_cleanup:' + type(exc).__name__)
        if task is not None:
            try:
                task.close()
                task.poll(world.sim_time)
            except Exception as exc:
                errors.append('task_cleanup:' + type(exc).__name__)
                if task.outcome is None:
                    task.outcome = {'status': 'error', 'reason': 'cleanup:' + type(exc).__name__,
                                    'completed_at': clock(), 'observed_at': clock(),
                                    'observed_sim_time': world.sim_time, 'submitted_at': task.request['submitted_at'],
                                    'submitted_sim_time': task.request['submitted_sim_time']}
                    task.history.append({'event': 'response_observed', **task.outcome})
            save(path / 'outcome.json', task.outcome)
            save(path / 'request_ledger.json', {'request': task.request, 'history': task.history,
                                               'observed_during_loop': outcome_logged})
    np.savez_compressed(path / 'trajectory.npz',
                        **{k: np.array([s[k] for s in world.snapshots]) for k in ('time', 'qpos', 'qvel', 'ctrl')})
    values = {'events.json': world.events, 'bt_trace.json': runtime.trace, 'samples.json': samples,
              'dispatches.json': dispatches, 'scenario.json': scenario.result(),
              'gate_trace.json': runtime.coordinator.records if task else [], 'base_trace.json': base.records}
    for name, value in values.items():
        save(path / name, value)
    applicable = [s for s in samples if task is not None and negative_check(
        case, s, task.request, task.outcome, intervention)]
    continuous = [s for s in samples if response_seen is not None and s['check']['checked_at'] >= response_seen]
    no_unload = not any(e['event'] == 'start' and e['action'] == ACTION for e in world.events)
    passed = (task is not None and outcome_logged and no_unload and not errors and not world.failure_reason
              and applicable and continuous and continuous[-1]['check']['checked_at']-response_seen >= 59
              and all(not s['check']['start_allowed'] for s in continuous))
    result = {'case': case, 'negative_passed': bool(passed), 'no_unload_start': no_unload,
              'negative_cause_samples': len(applicable), 'continuous_post_response_samples': len(continuous),
              'errors': errors, 'failure_reason': world.failure_reason, 'model_attempts': int(task is not None),
              'completed_skills': sorted(runtime.completed), 'started_skills': sorted(runtime.started),
              'wall_seconds': clock(), 'sim_time': world.sim_time, 'metrics': world.metrics,
              'qpos_readonly': not world.data.qpos.flags.writeable, 'qvel_readonly': not world.data.qvel.flags.writeable,
              'final_context': ctx, 'intervention': intervention,
              'artifact_sha256': {n: digest(path/n) for n in (*values, 'trajectory.npz', 'request.json',
                                           'outcome.json', 'request_ledger.json') if (path/n).exists()},
              'limits': ['Negative success means unload was blocked, not delivery completed.',
                         'Controlled reports and ground-truth physical localization; no receiver sensor/vision.',
                         'Physical departure uses additional BT-authorized Retreat action; original backend unchanged.',
                         'No automatic recovery, no running-skill cancellation, no general safety guarantee.']}
    save(path / 'result.json', result)
    print(json.dumps({'case': case, 'passed': bool(passed), 'no_unload_start': no_unload,
                      'cause_samples': len(applicable), 'errors': errors, 'world_failure': world.failure_reason}), flush=True)
    return result


def run(output):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT/'outputs/reorganized').resolve()):
        raise ValueError('Output must stay in workspace')
    freeze = json.loads(FREEZE.read_text())
    check_freeze(freeze)
    sources = {str(p.relative_to(WORKSPACE)): digest(p) for p in Path(__file__).parent.glob('*.py')}
    history = {str(p.relative_to(WORKSPACE)): digest(p) for p in PREVIOUS.rglob('*') if p.suffix in ('.json', '.jsonl')}
    output.mkdir(parents=True, exist_ok=False)
    protocol = {'phase': 'finite_unload_admission_negative_controls', 'sources': sources, 'history': history,
                'freeze_path': str(FREEZE), 'freeze_sha256': digest(FREEZE), 'cases': list(CASES),
                'max_model_requests': 3, 'retries': 0, 'workers': 1, 'http_timeout_seconds': 180,
                'policy_ttl_seconds': 120, 'expiry_report_age_at_submit_seconds': 110,
                'withdrawal_update_after_submit_seconds': 1, 'observation_after_response_seconds': 60,
                'max_simulation_rate_vs_wall': 2, 'limited_scope': 'unload start, original BT gate retained',
                'physical_intervention': 'BT-authorized RetreatPending(fetch1) with actual base movement',
                'real_api_calls': True, 'report_truth_source': 'controlled offboard peer scenario',
                'physical_truth_source': 'MuJoCo state, no direct runtime qpos/qvel writes',
                'unfavorable_outcomes_retained_no_retries': True,
                'limits': ['Three controlled single trials, not population safety evaluation.',
                           'Fast returns before expiry or departure count as unsuccessful coverage, not delayed artificially.',
                           'Old/new report binding failure is not a new model interpretation of the withdrawal.']}
    save(output/'protocol.json', protocol)
    results = []
    for case in CASES:
        try:
            results.append(rollout(output/case, case))
        except Exception as exc:
            directory = output/case
            directory.mkdir(exist_ok=True)
            failure = {'case': case, 'negative_passed': False, 'no_unload_start': None,
                       'negative_cause_samples': 0, 'model_attempts': int((directory/'request.json').exists()),
                       'errors': ['incomplete_evidence:' + type(exc).__name__],
                       'failure_reason': 'runner_initialization_or_persistence_failure',
                       'evidence_incomplete': True}
            save(directory/'runner_failure.json', failure)
            save(directory/'result.json', failure)
            results.append(failure)
    check_freeze(freeze)
    assert sources == {n:digest(WORKSPACE/n) for n in sources}
    assert history == {n:digest(WORKSPACE/n) for n in history}
    summary = {'results': [{k:r[k] for k in ('case','negative_passed','no_unload_start','negative_cause_samples',
                                            'model_attempts','errors','failure_reason')} for r in results],
               'model_attempts': sum(r['model_attempts'] for r in results),
               'all_negative_controls_passed': all(r['negative_passed'] for r in results),
               'frozen_sources_history_unchanged': True,
               'result_sha256': {r['case']:digest(output/r['case']/'result.json') for r in results},
               'limits': protocol['limits']}
    save(output/'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    run(args.output)
