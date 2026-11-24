"""Isolated Fetch+Go2 BT/VLM entrypoint; historical runners remain unchanged."""
from pathlib import Path
import argparse
import getpass
import hashlib
import json
import math
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime
from tasks.fetch_go2_delivery.intent_client import IntentError, TokenLinkClient, ENDPOINT, MODEL
from tasks.fetch_go2_delivery.coordination import IntentCoordinator, RobotViews
from tasks.fetch_go2_delivery.task_updates import HandoffScenario, RuleCoordinator, validate_adaptation
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator, validate_verification
from experiments.restaurant_og_v2.tasks.restaurant_runner import source_hashes
from experiments.restaurant_og_v2.scenes.base import safe_output, sha256
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene
from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld


def hashes():
    groups, _ = source_hashes()
    paths = list(Path(__file__).parent.glob('*.py'))
    for folder in ('core/btp', 'core/behavior_tree', 'core/utils'):
        paths.extend((WORKSPACE / folder).rglob('*.py'))
    paths.append(WORKSPACE / 'core/envs/mujoco/planning_action.py')
    groups['neurosymbolic_and_planner'] = {str(p.relative_to(WORKSPACE)): sha256(p) for p in sorted(set(paths))}
    return groups


def run(output, *, mode='vlm', seconds=800.0, text_only=False, model=MODEL,
        api_key=None, timeout=180.0, max_calls=15, on_model_error='stop', plan_only=False,
        scenario='nominal', hold_seconds=180.0, model_scope='all-actions', peer_state='pending'):
    import mujoco
    import numpy as np
    if mode not in ('bt', 'rule', 'vlm') or not math.isfinite(seconds) or seconds <= 5:
        raise ValueError('mode must be bt/rule/vlm; seconds must be finite and exceed the 5s initialization')
    if model_scope not in ('all-actions', 'task-updates'):
        raise ValueError('Invalid model scope')
    if peer_state not in ('ready', 'pending'):
        raise ValueError('Invalid peer state')
    task_scenario = (PeerVerificationScenario(ready_initially=peer_state == 'ready', ready_after=hold_seconds)
                     if scenario == 'peer_verification' else HandoffScenario(scenario, hold_seconds))
    client = TokenLinkClient(api_key, model=model, timeout=timeout) if mode == 'vlm' and not plan_only else None
    out = safe_output(output)
    if not out.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('This prototype writes only inside outputs/reorganized')
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    print(json.dumps({'stage': 'source_fingerprint'}), flush=True)
    before = hashes()
    scene = RestaurantBrunchScene('og_fetch_go2')
    print(json.dumps({'stage': 'build_scene'}), flush=True)
    scene_spec = scene.build()
    scene_spec.spec['max_sim_time'] = min(seconds, float(scene_spec.spec['max_sim_time']))
    print(json.dumps({'stage': 'initialize_and_settle_physics'}), flush=True)
    world = RestaurantWorld(scene_spec, scene=scene)
    print(json.dumps({'stage': 'plan_real_behavior_trees'}), flush=True)
    runtime = FetchGo2Runtime(world, scenario=task_scenario)
    coordinator = None
    stable_ticks = 0
    plan_ready = False
    error = None
    try:
        runtime.plan()
        plan_ready = True
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(out / f'{agent.robot_id}.bt'))
        (out / 'action_models.json').write_text(json.dumps(
            [{'key': s.key, 'request': s.request, 'model': s.model.to_dict()} for s in runtime.models.values()],
            ensure_ascii=False, indent=2))
        (out / 'trees.json').write_text(json.dumps(
            {a.robot_id: runtime.nodes(a.bt.root) for a in runtime.agents}, ensure_ascii=False, indent=2))
        if not plan_only:
            if client is not None:
                views = None if text_only else RobotViews(world, out / 'images')
                coordinator = IntentCoordinator(client, views=views, max_calls=max_calls,
                                                max_attempts=max_calls if scenario == 'peer_verification' else 3,
                                                on_error=on_model_error, scope=model_scope)
            elif mode == 'rule':
                coordinator = QueryRuleCoordinator() if scenario == 'peer_verification' else RuleCoordinator()
            runtime.coordinator = coordinator
            steps = 0
            while not world.failure_reason and stable_ticks < 50:
                runtime.step()
                runtime.refresh()
                stable_ticks = stable_ticks + 1 if runtime.success() else 0
                if coordinator is not None:
                    coordinator.pace_pending()
                steps += 1
                if steps % 1000 == 0:
                    print(json.dumps({'progress_sim_time': round(world.sim_time, 2),
                                      'completed': sorted(runtime.completed),
                                      'model_calls': coordinator.calls if coordinator else 0}), flush=True)
    except (KeyboardInterrupt, Exception) as exc:
        error = type(exc).__name__
        world.fail(f'Prototype stopped: {error}')
    finally:
        if coordinator is not None:
            coordinator.close()
    unchanged = before == hashes()
    if not unchanged:
        world.fail('Execution source changed during run')
    success = not plan_only and runtime.success() and stable_ticks >= 50 and unchanged
    responses = [r for r in coordinator.records if r['event'] == 'response'] if coordinator else []
    input_modality = 'none' if mode != 'vlm' else 'text' if text_only else 'text_and_image'
    by_robot = {r: sum(x['decision']['robot'] == r for x in responses) for r in ('fetch0', 'go2', 'fetch1')}
    records = coordinator.records if coordinator else []
    adaptation = (validate_verification(records, task_scenario) if isinstance(task_scenario, PeerVerificationScenario)
                  else validate_adaptation(records, task_scenario))
    required_responses = all(by_robot.values()) if model_scope == 'all-actions' else bool(responses)
    if scenario == 'handoff_hold':
        required_responses = required_responses and adaptation['model_wait_then_resume']
    elif scenario == 'peer_verification':
        required_responses = required_responses and adaptation['model_verification_validated']
    neural_verified = mode == 'vlm' and required_responses and not coordinator.degraded if coordinator else False
    status = ('PLAN_READY' if plan_only and plan_ready and not world.failure_reason else
              'MODEL_PEER_VERIFICATION_VALIDATED' if success and neural_verified and scenario == 'peer_verification' else
              'MODEL_TASK_UPDATE_PHYSICS_VALIDATED' if success and neural_verified and model_scope == 'task-updates' else
              'NEUROSYMBOLIC_PHYSICS_VALIDATED' if success and neural_verified else
              'RULE_PHYSICS_VALIDATED' if success and mode == 'rule' else
              'BT_PHYSICS_VALIDATED' if success and mode == 'bt' else
              'DEGRADED_BT_PHYSICS_VALIDATED' if success and coordinator is not None and coordinator.degraded else
              'PHYSICS_ONLY_MODEL_ADAPTATION_UNVERIFIED' if success else 'FAILED')
    evidence = ['scene.xml', 'events.json', 'trajectory.npz', 'bt_trace.json', 'intent_trace.json',
                'action_models.json', 'trees.json', 'task_updates.json']
    (out / 'task_updates.json').write_text(json.dumps(task_scenario.result(), ensure_ascii=False, indent=2))
    (out / 'scene.xml').write_text(scene_spec.xml)
    (out / 'events.json').write_text(json.dumps(world.events, ensure_ascii=False, indent=2))
    np.savez_compressed(out / 'trajectory.npz',
                        time=np.array([s['time'] for s in world.snapshots]),
                        qpos=np.array([s['qpos'] for s in world.snapshots]),
                        qvel=np.array([s['qvel'] for s in world.snapshots]),
                        ctrl=np.array([s['ctrl'] for s in world.snapshots]))
    (out / 'bt_trace.json').write_text(json.dumps(runtime.trace, ensure_ascii=False))
    (out / 'intent_trace.json').write_text(json.dumps(coordinator.records if coordinator else [], ensure_ascii=False, indent=2))
    result = {
        'task': 'fetch_go2_delivery', 'mode': mode, 'input_modality': input_modality,
        'status': status, 'success': success,
        'scenario': scenario, 'task_update_validation': task_scenario.result(),
        'model_adaptation_validation': adaptation,
        'model_scope': model_scope, 'request_timeout_seconds': timeout, 'request_budget': max_calls,
        'plan_ready': plan_ready, 'failure_reason': world.failure_reason, 'exception_type': error,
        'sim_time': world.sim_time, 'wall_seconds': time.monotonic() - started,
        'goal_stable_seconds': stable_ticks * .02, 'goal': sorted(runtime.goal),
        'final': sorted(world.observe()), 'completed_skills': sorted(runtime.completed),
        'per_robot_ticks': {a.robot_id: a.ticks for a in runtime.agents},
        'model': model if mode == 'vlm' else None, 'endpoint': ENDPOINT if mode == 'vlm' else None,
        'model_calls': coordinator.calls if coordinator else 0, 'valid_model_responses': by_robot,
        'degraded': coordinator.degraded if coordinator else False,
        'image_requests_accepted': sum(bool(r['metrics'].get('image_input_accepted')) for r in responses),
        'image_understanding_accuracy_verified': False,
        'observation_scope': 'shared_instrumented_symbolic_state_and_optional_robot_context_third_person_rgb',
        'planner': 'MRBTP/MABTP -> BTML -> per_robot_py_trees',
        'lifecycle': 'nonpreemptive_running_skill_wrapper; completion_receipts_from_physical_job_success',
        'model_authority': 'proceed/wait/ask_on_current_BT_candidate; estimates_never_override_physics',
        'limitations': ['No general deadlock recovery or new physical recovery skills',
                        'No decentralized partial-observation guarantee',
                        'VLM action admission prototype, not proof of research advantage',
                        'Wall time includes HTTP waits; pending calls pace physics near real time'],
        'metrics': world.metrics, 'mujoco_version': mujoco.__version__,
        'runtime_qpos_readonly': not world.data.qpos.flags.writeable,
        'runtime_qvel_readonly': not world.data.qvel.flags.writeable,
        'source_groups_sha256': before, 'sources_unchanged_during_run': unchanged,
        'scene_provenance': scene_spec.manifest.get('provenance'),
        'model_xml_sha256': hashlib.sha256(scene_spec.xml.encode()).hexdigest(),
        'evidence_sha256': {name: sha256(out / name) for name in evidence if (out / name).exists()},
    }
    (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ('status', 'success', 'failure_reason', 'sim_time',
                                           'model_calls', 'valid_model_responses')}, ensure_ascii=False), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('bt', 'rule', 'vlm'), default='vlm')
    parser.add_argument('--scenario', choices=('nominal', 'handoff_hold', 'peer_verification'), default='nominal')
    parser.add_argument('--peer-state', choices=('ready', 'pending'), default='pending')
    parser.add_argument('--hold-seconds', type=float, default=180)
    parser.add_argument('--model-scope', choices=('all-actions', 'task-updates'), default='all-actions')
    parser.add_argument('--seconds', type=float, default=800)
    parser.add_argument('--model', default=MODEL)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--max-calls', type=int, default=15)
    parser.add_argument('--on-model-error', choices=('stop', 'bt'), default='stop')
    parser.add_argument('--text-only', action='store_true', help='Explicitly disable images; this is an LLM run, not a VLM run')
    parser.add_argument('--plan-only', action='store_true')
    parser.add_argument('--prompt-api-key', action='store_true', help='Read credential invisibly; never pass the key as a CLI argument')
    args = parser.parse_args()
    key = None
    if args.prompt_api_key:
        if not sys.stdin.isatty():
            parser.error('--prompt-api-key requires an interactive terminal')
        key = getpass.getpass('TokenLink API key (hidden): ')
    try:
        result = run(args.output, mode=args.mode, seconds=args.seconds, text_only=args.text_only,
                     model=args.model, api_key=key, timeout=args.timeout, max_calls=args.max_calls,
                     on_model_error=args.on_model_error, plan_only=args.plan_only,
                     scenario=args.scenario, hold_seconds=args.hold_seconds, model_scope=args.model_scope,
                     peer_state=args.peer_state)
    except IntentError as exc:
        print(json.dumps({'status': 'CONFIGURATION_ERROR', 'reason': str(exc)}), file=sys.stderr)
        return 2
    except (ValueError, FileExistsError) as exc:
        print(json.dumps({'status': 'CONFIGURATION_ERROR', 'reason': str(exc)}), file=sys.stderr)
        return 2
    return 0 if result['success'] or (args.plan_only and result['status'] == 'PLAN_READY') else 1


if __name__ == '__main__':
    raise SystemExit(main())
