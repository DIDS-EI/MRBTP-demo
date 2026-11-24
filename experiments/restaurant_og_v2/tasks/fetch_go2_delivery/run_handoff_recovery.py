"""Blocked-to-renewed admission in three real MuJoCo trials; two distinct attempts at most each."""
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
from tasks.fetch_go2_delivery.handoff_recovery import RETURN_KEY, RETURN_NAME, install_return_to_work, renewed_context
from tasks.fetch_go2_delivery.run_negative_handoff import base_permission_probe
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator
from tasks.fetch_go2_delivery.run_handoff_holdout import check_freeze
from tasks.fetch_go2_delivery.run_heldout import digest
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene

CASES = ('withdrawal', 'expiry', 'physical_departure')
FREEZE = ROOT / 'outputs/reorganized/handoff_new_holdout_freeze_20261112.json'
HISTORY = ROOT / 'outputs/reorganized/handoff_negative_admission_20261112_01'


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def rollout(path, case):
    import numpy as np
    from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld
    path.mkdir(exist_ok=False)
    start = time.monotonic()
    clock = lambda: time.monotonic() - start
    scene = RestaurantBrunchScene('og_fetch_go2')
    spec = scene.build()
    spec.spec['max_sim_time'] = 2000
    world = RestaurantWorld(spec, scene=scene)
    runtime = FetchGo2Runtime(world, scenario=PeerVerificationScenario(ready_initially=True))
    base = QueryRuleCoordinator()
    runtime.coordinator = base
    tasks, samples, dispatches, outcomes, transitions, errors = [], [], [], [], [], []
    coordinators = []
    task, context, intervention = None, None, None
    old_task, old_context, previous_tree, moving_agent = None, None, None, None
    stage = 'approach'
    blocked_at, first_cause_at = None, None
    observed = set()
    stable = 0
    last_sample = -1.0
    original_request = world.request

    def submit(ctx, phase):
        nonlocal task, context
        context = ctx
        task = LiveExtraction(HandoffReportClient(timeout=180), clock=clock)
        task.submit(context, world.sim_time)
        tasks.append((phase, task))
        save(path / (phase + '_request.json'), task.request)
        runtime.coordinator = LimitedUnloadCoordinator(base, task, context, clock)
        coordinators.append((phase, runtime.coordinator))

    def transition(name, **fields):
        row = {'event': name, 'wall_time': clock(), 'sim_time': world.sim_time, **fields}
        transitions.append(row)
        save(path / 'transitions.json', transitions)
        return row

    def sample(event):
        nonlocal intervention
        if task is None:
            return None
        before = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                  frozenset(runtime.state), dict(runtime.permissions))
        check = live_start_check(runtime, context, task, now=clock())
        xy = np.array(world.robot_pos('fetch1')[:2])
        work = np.array(world.task['robots_by_id']['fetch1']['work'][:2])
        retreat = np.array(world.task['robots_by_id']['fetch1']['retreat'][:2])
        row = {'event': event, 'stage': stage, 'active_phase': tasks[-1][0], 'check': check,
               'fetch1_xy': xy.tolist(), 'work_distance_m': float(np.linalg.norm(xy-work)),
               'retreat_distance_m': float(np.linalg.norm(xy-retreat)),
               'base_allowed_probe': base_permission_probe(runtime),
               'required_physical_facts_present': REQUIRED_FACTS <= set(check['snapshot']['facts']),
               'departure_completed': MOVEMENT_KEY in runtime.completed, 'return_completed': RETURN_KEY in runtime.completed,
               'future_pending': not task.future.done(), 'started': sorted(runtime.started),
               'permissions': dict(runtime.permissions)}
        if stage == 'blocked' and task.outcome is not None and task.outcome['status'] == 'valid' and case != 'physical_departure':
            original = deepcopy(task.request['context'])
            if case == 'expiry':
                original['task_updates'][0]['time'] = check['checked_at']
            s = check['snapshot']
            snapshot = PhysicalSnapshot(s['observed_at'], frozenset(s['facts']), s['robot_idle'], s['resource_free'])
            cf = authorize_handoff_start(original, task.outcome['extraction'], snapshot, now=check['checked_at'])
            row['counterfactual'] = {'context': original, 'result': cf, 'controls_execution': False}
        if case == 'physical_departure' and stage == 'blocked' and not task.future.done() and row['work_distance_m'] > 0.2 and intervention is None:
            intervention = transition('physical_departure', departed_while_pending=True, work_distance_m=row['work_distance_m'])
        if old_task is not None:
            row['old_against_current'] = live_start_check(runtime, context, old_task, now=clock())
            row['old_original'] = live_start_check(runtime, old_context, old_task, now=clock())
        after = (world.data.qpos.tobytes(), world.data.qvel.tobytes(), world.data.ctrl.tobytes(),
                 frozenset(runtime.state), dict(runtime.permissions))
        if before != after:
            errors.append('read_check_modified_execution')
        samples.append(row)
        return row

    def request(definition):
        if definition['name'] != ACTION:
            return original_request(definition)
        row = sample('before_unload_dispatch')
        allowed = stage == 'renewed' and row is not None and row['check']['start_allowed']
        accepted = original_request(definition) if allowed else False
        dispatches.append({'sim_time': world.sim_time, 'wall_time': clock(), 'stage': stage,
                           'allowed': allowed, 'accepted': accepted, 'sample': row})
        return accepted
    world.request = request
    try:
        runtime.plan()
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(path / f'{agent.robot_id}.bt'))
        while not world.failure_reason and clock() < 800:
            if stage == 'approach' and REQUIRED_FACTS <= runtime.state:
                stage = 'blocked'
                ctx = report_context('recovery-' + case + '-v1', clock())
                if case == 'expiry':
                    ctx['task_updates'][0]['time'] -= 110
                    intervention = transition('aged_report', report_age_at_submit_seconds=110)
                submit(ctx, 'old')
                transition('old_request_submitted', request_id=context['request_id'])
                if case == 'physical_departure':
                    moving_agent, previous_tree = install_pending_retreat(runtime, task)
            if task is not None:
                if case == 'withdrawal' and stage == 'blocked' and intervention is None and clock()-task.request['submitted_at'] >= 1:
                    update = report_context(context['request_id'], clock(), withdrawn=True)
                    context.clear()
                    context.update(update)
                    intervention = transition('withdrawal', changed_while_pending=not task.future.done(), context=deepcopy(context))
                task.poll(world.sim_time)
                phase = tasks[-1][0]
                if task.outcome is not None and phase not in observed:
                    row = sample('response_observed')
                    outcome = {'phase': phase, 'request': deepcopy(task.request), 'outcome': deepcopy(task.outcome), 'sample': row}
                    outcomes.append(outcome)
                    save(path / (phase + '_outcome.json'), outcome)
                    observed.add(phase)
                    print(json.dumps({'case': case, 'phase': phase, 'status': task.outcome['status'],
                                      'reason': task.outcome.get('reason'),
                                      'api_seconds': task.outcome['completed_at']-task.request['submitted_at'],
                                      'sim_advanced': task.outcome['observed_sim_time']-task.request['submitted_sim_time']}, ensure_ascii=False), flush=True)
                    if task.outcome['status'] != 'valid':
                        errors.append(phase + ':extraction_error')
                        break
                    if phase == 'old':
                        blocked_at = clock()
                    elif row['check'].get('result', {}).get('report_decision') != 'proceed':
                        errors.append('renewed:not_current_confirmed')
                        break
                if clock()-last_sample >= 1:
                    row = sample('periodic')
                    last_sample = clock()
                    if stage == 'blocked' and negative_check(case, row, task.request, task.outcome, intervention):
                        if first_cause_at is None:
                            first_cause_at = transition('block_verified', sample_index=len(samples)-1)['wall_time']
                if stage == 'blocked' and blocked_at is not None:
                    if first_cause_at is None and clock()-blocked_at > 65:
                        errors.append('initial_negative_cause_not_verified')
                        break
                    if first_cause_at is not None:
                        row = sample('block_window_check')
                        if not negative_check(case, row, task.request, task.outcome, intervention):
                            errors.append('initial_block_cause_not_continuous')
                            break
                    if first_cause_at is not None and row['check']['checked_at']-first_cause_at >= 5:
                        if 'unload' in runtime.started:
                            errors.append('unload_started_before_recovery')
                            break
                        old_task, old_context = task, deepcopy(context)
                        if case == 'physical_departure':
                            stage = 'returning'
                            context = renewed_context(case, clock())
                            runtime.coordinator.context = context
                            install_return_to_work(runtime)
                            transition('return_started', old_request_id=old_task.request['context']['request_id'],
                                       invalidated_context=deepcopy(context))
                        else:
                            stage = 'renewed'
                            submit(renewed_context(case, clock()), 'new')
                            transition('renewed_report_issued', old_request_id=old_task.request['context']['request_id'],
                                       new_request_id=context['request_id'])
                if stage == 'returning' and RETURN_KEY in runtime.completed:
                    row = sample('return_completed')
                    if row['work_distance_m'] >= 0.05 or not row['check']['snapshot']['robot_idle']:
                        errors.append('return_receipt_position_mismatch')
                        break
                    stage = 'renewed'
                    submit(renewed_context(case, clock()), 'new')
                    transition('renewed_report_issued', old_request_id=old_task.request['context']['request_id'],
                               new_request_id=context['request_id'], return_completed=True)
                    moving_agent.bt = previous_tree
                if stage == 'renewed' and 'unload' not in runtime.started and task.outcome is not None:
                    if clock()-context['task_updates'][0]['time'] > 120:
                        errors.append('renewed_expired_before_start')
                        break
            runtime.step()
            runtime.refresh()
            stable = stable+1 if runtime.success() else 0
            if stable >= 50:
                stage = 'complete'
                transition('delivery_complete')
                break
            if 'unload' in runtime.started and stage not in ('renewed', 'complete'):
                errors.append('unexpected_unload_start')
                break
            delay = world.sim_time/2.0-clock()
            if delay > 0:
                time.sleep(min(delay, 0.02))
        if clock() >= 800:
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
        for phase, started_task in tasks:
            try:
                started_task.close()
                started_task.poll(world.sim_time)
            except Exception as exc:
                errors.append(phase + ':cleanup:' + type(exc).__name__)
                if started_task.outcome is None:
                    started_task.outcome = {'status':'error', 'reason':'cleanup:'+type(exc).__name__,
                                            'completed_at':clock(), 'observed_at':clock(),
                                            'observed_sim_time':world.sim_time,
                                            'submitted_at':started_task.request['submitted_at'],
                                            'submitted_sim_time':started_task.request['submitted_sim_time']}
                    started_task.history.append({'event':'response_observed', **started_task.outcome})
            if not any(r['phase'] == phase for r in outcomes):
                outcomes.append({'phase': phase, 'request': deepcopy(started_task.request),
                                 'outcome': deepcopy(started_task.outcome), 'observed_after_loop': True})
    np.savez_compressed(path / 'trajectory.npz',
                        **{k:np.array([s[k] for s in world.snapshots]) for k in ('time','qpos','qvel','ctrl')})
    values = {'events.json':world.events, 'bt_trace.json':runtime.trace, 'samples.json':samples,
              'outcomes.json':outcomes, 'dispatches.json':dispatches, 'transitions.json':transitions,
              'scenario.json':runtime.scenario.result(), 'base_trace.json':base.records,
              'gate_trace.json':[{'phase':p, 'records':c.records} for p,c in coordinators],
              'ledger.json':[{'phase':p,'request':t.request,'history':t.history} for p,t in tasks]}
    for name,value in values.items():
        save(path/name,value)
    accepted = [d for d in dispatches if d['accepted']]
    renewed_samples = [r for r in samples if r['active_phase']=='new' and r['old_against_current']['start_allowed']]
    success = (runtime.success() and stable>=50 and not errors and first_cause_at is not None
               and len(tasks)==2 and len(accepted)==1 and not renewed_samples)
    result = {'case':case, 'recovery_success':success, 'physical_success':runtime.success() and stable>=50,
              'initial_negative_cause_verified':first_cause_at is not None, 'block_verified_at':first_cause_at,
              'errors':errors, 'failure_reason':world.failure_reason, 'model_attempts':len(tasks),
              'completed_skills':sorted(runtime.completed), 'started_skills':sorted(runtime.started),
              'intervention':intervention, 'sim_time':world.sim_time, 'wall_seconds':clock(), 'metrics':world.metrics,
              'qpos_readonly':not world.data.qpos.flags.writeable, 'qvel_readonly':not world.data.qvel.flags.writeable,
              'artifact_sha256':{n:digest(path/n) for n in (*values,'trajectory.npz')},
              'limits':['Renewal is a newly issued controlled report with a new request identity, not a retry.',
                        'All movement uses BT-authorized native jobs; localization is MuJoCo ground truth.',
                        'No current-action cancellation or autonomous recovery policy learned from data.']}
    save(path/'result.json',result)
    print(json.dumps({'case':case,'success':success,'attempts':len(tasks),'errors':errors}, ensure_ascii=False),flush=True)
    return result


def run(output):
    output=Path(output).resolve()
    if not output.is_relative_to((ROOT/'outputs/reorganized').resolve()):
        raise ValueError('Output must stay in workspace')
    frozen=json.loads(FREEZE.read_text())
    check_freeze(frozen)
    sources={str(p.relative_to(WORKSPACE)):digest(p) for p in Path(__file__).parent.glob('*.py')}
    history={str(p.relative_to(WORKSPACE)):digest(p) for p in HISTORY.rglob('*') if p.suffix in ('.json','.jsonl')}
    output.mkdir(parents=True,exist_ok=False)
    protocol={'phase':'blocked_to_renewed_unload_admission','sources':sources,'history':history,
              'freeze_path':str(FREEZE),'freeze_sha256':digest(FREEZE),'cases':list(CASES),
              'max_calls':6,'max_calls_per_case':2,'retries':0,'workers':1,'http_timeout_seconds':180,
              'report_ttl_seconds':120,'block_cause_hold_seconds':5,'initial_expiry_report_age_seconds':110,
              'simulation_max_rate_vs_wall':2,'position_source':'MuJoCo ground truth',
              'new_request_condition':'verified block then explicitly newer positive report; for physical case only after real return',
              'limits':['Three controlled recovery trials, not external validation or safety guarantee.',
                        'Failed old request/cause prevents renewal; failed new request remains failure, never retried.',
                        'Current-version binding invalidates old result even when physical position is restored.',
                        'Limited to unloading start; running-action revocation is not implemented.']}
    save(output/'protocol.json',protocol)
    results=[]
    for case in CASES:
        try:
            results.append(rollout(output/case,case))
        except Exception as exc:
            p=output/case
            p.mkdir(exist_ok=True)
            result={'case':case,'recovery_success':False,'physical_success':False,'model_attempts':len(list(p.glob('*_request.json'))),
                    'errors':['incomplete_evidence:'+type(exc).__name__],'evidence_incomplete':True}
            save(p/'runner_failure.json',result)
            save(p/'result.json',result)
            results.append(result)
    check_freeze(frozen)
    assert sources=={n:digest(WORKSPACE/n) for n in sources}
    assert history=={n:digest(WORKSPACE/n) for n in history}
    summary={'results':[{k:r[k] for k in ('case','recovery_success','physical_success','model_attempts','errors')} for r in results],
             'all_recoveries_passed':all(r['recovery_success'] for r in results),
             'model_attempts':sum(r['model_attempts'] for r in results),'sources_history_unchanged':True,
             'result_sha256':{r['case']:digest(output/r['case']/'result.json') for r in results},'limits':protocol['limits']}
    save(output/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    run(args.output)
