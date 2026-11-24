"""Isolated report-policy physical entrypoint; historical frozen runner is unchanged."""
from dataclasses import asdict
from pathlib import Path
import argparse
import getpass
import json
import math
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[1]
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime
from tasks.fetch_go2_delivery.report_client import ReportClient
from tasks.fetch_go2_delivery.report_coordination import ReportCoordinator
from tasks.fetch_go2_delivery.peer_verification import PeerVerificationScenario, QueryRuleCoordinator, validate_verification
from tasks.fetch_go2_delivery.run_neuro import hashes
from tasks.fetch_go2_delivery.intent_client import IntentError, ENDPOINT, MODEL
from experiments.restaurant_og_v2.scenes.base import safe_output, sha256
from experiments.restaurant_og_v2.scenes.restaurant_brunch import RestaurantBrunchScene
from experiments.restaurant_og_v2.sim.restaurant_world import RestaurantWorld


def run(output, *, mode='report', peer_state='pending', api_key=None, timeout=180,
        max_calls=6, seconds=800, ready_after=300):
    if mode not in ('report', 'rule') or peer_state not in ('ready', 'pending'):
        raise ValueError('Invalid controller or receiver state')
    if not math.isfinite(seconds) or seconds <= 5 or max_calls < 1:
        raise ValueError('Invalid duration or call budget')
    scenario = PeerVerificationScenario(ready_initially=peer_state == 'ready', ready_after=ready_after)
    client = ReportClient(api_key, timeout=timeout) if mode == 'report' else None
    out = safe_output(output)
    if not out.is_relative_to((ROOT / 'outputs/reorganized').resolve()):
        raise ValueError('Output must stay inside outputs/reorganized')
    out.mkdir(parents=True, exist_ok=False)
    import mujoco
    import numpy as np
    before = hashes()
    started = time.monotonic()
    protocol = {'phase': 'development_report_policy_physical_loop', 'mode': mode, 'peer_state': peer_state,
                'ready_after_seconds': ready_after, 'max_calls': max_calls, 'http_timeout_seconds': timeout,
                'model': MODEL if client else None, 'input_modality': 'text_reports_only' if client else 'none',
                'trust_policy': asdict(client.policy) if client else None, 'source_groups_sha256': before,
                'scene': 'og_fetch_go2', 'no_physical_fault_or_new_skill': True,
                'not_heldout_or_architecture_advantage_evidence': True}
    (out / 'protocol.json').write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    print(json.dumps({'stage': 'build_scene', 'mode': mode, 'peer_state': peer_state}), flush=True)
    scene = RestaurantBrunchScene('og_fetch_go2')
    spec = scene.build()
    spec.spec['max_sim_time'] = min(seconds, float(spec.spec['max_sim_time']))
    world = RestaurantWorld(spec, scene=scene)
    runtime = FetchGo2Runtime(world, scenario=scenario)
    coordinator = (ReportCoordinator(client, max_calls=max_calls, max_attempts=max_calls)
                   if client else QueryRuleCoordinator())
    runtime.coordinator = coordinator
    stable_ticks = 0
    exception_type = None
    try:
        print(json.dumps({'stage': 'plan_real_behavior_trees'}), flush=True)
        runtime.plan()
        for agent in runtime.agents:
            agent.generated_tree.save_btml(str(out / f'{agent.robot_id}.bt'))
        (out / 'action_models.json').write_text(json.dumps(
            [{'key': s.key, 'request': s.request, 'model': s.model.to_dict()} for s in runtime.models.values()],
            ensure_ascii=False, indent=2))
        (out / 'trees.json').write_text(json.dumps(
            {a.robot_id: runtime.nodes(a.bt.root) for a in runtime.agents}, ensure_ascii=False, indent=2))
        steps = 0
        while not world.failure_reason and stable_ticks < 50:
            runtime.step()
            runtime.refresh()
            stable_ticks = stable_ticks + 1 if runtime.success() else 0
            coordinator.pace_pending()
            steps += 1
            if steps % 1000 == 0:
                print(json.dumps({'progress_sim_time': round(world.sim_time, 2),
                                  'completed': sorted(runtime.completed), 'model_calls': coordinator.calls}), flush=True)
    except (Exception, KeyboardInterrupt) as exc:
        exception_type = type(exc).__name__
        world.fail('Report prototype stopped: ' + exception_type)
    finally:
        try:
            coordinator.close()
        except (Exception, KeyboardInterrupt) as exc:
            coordinator.records.append({'event': 'cleanup_error', 'type': type(exc).__name__,
                                        'time': world.sim_time})
            exception_type = exception_type or type(exc).__name__
            world.fail('Report prototype cleanup failed')
    unchanged = before == hashes()
    if not unchanged:
        world.fail('Execution source changed during run')
    success = runtime.success() and stable_ticks >= 50 and unchanged
    verification = validate_verification(coordinator.records, scenario)
    responses = [r for r in coordinator.records if r['event'] == 'response']
    neural_ok = success and verification['model_verification_validated'] and not coordinator.degraded
    status = ('REPORT_POLICY_PHYSICS_VALIDATED' if mode == 'report' and neural_ok else
              'RULE_PHYSICS_VALIDATED' if mode == 'rule' and success else
              'PHYSICS_ONLY_VERIFICATION_UNCONFIRMED' if success else 'FAILED')
    (out / 'scene.xml').write_text(spec.xml)
    (out / 'events.json').write_text(json.dumps(world.events, ensure_ascii=False, indent=2))
    (out / 'task_updates.json').write_text(json.dumps(scenario.result(), ensure_ascii=False, indent=2))
    (out / 'intent_trace.json').write_text(json.dumps(coordinator.records, ensure_ascii=False, indent=2))
    (out / 'bt_trace.json').write_text(json.dumps(runtime.trace, ensure_ascii=False))
    np.savez_compressed(out / 'trajectory.npz',
                        **{k: np.array([s[k] for s in world.snapshots]) for k in ('time', 'qpos', 'qvel', 'ctrl')})
    evidence = ['protocol.json', 'scene.xml', 'events.json', 'task_updates.json', 'intent_trace.json',
                'bt_trace.json', 'trajectory.npz', 'action_models.json', 'trees.json',
                'fetch0.bt', 'go2.bt', 'fetch1.bt']
    result = {'task': 'fetch_go2_delivery', 'mode': mode, 'scenario': scenario.name, 'status': status,
              'success': success, 'peer_state': peer_state, 'failure_reason': world.failure_reason,
              'exception_type': exception_type, 'sim_time': world.sim_time,
              'wall_seconds': time.monotonic() - started, 'goal_stable_seconds': stable_ticks * .02,
              'goal': sorted(runtime.goal), 'final': sorted(world.observe()),
              'completed_skills': sorted(runtime.completed), 'task_update_validation': scenario.result(),
              'model_adaptation_validation': verification,
              'input_modality': 'text' if client else 'none', 'model': MODEL if client else None,
              'endpoint': ENDPOINT if client else None, 'model_calls': coordinator.calls,
              'valid_model_responses': {r: sum(x['decision']['robot'] == r for x in responses)
                                        for r in ('fetch0', 'go2', 'fetch1')},
              'degraded': coordinator.degraded, 'image_requests_accepted': 0,
              'per_robot_ticks': {a.robot_id: a.ticks for a in runtime.agents},
              'trust_policy': asdict(client.policy) if client else None,
              'metrics': world.metrics, 'mujoco_version': mujoco.__version__,
              'runtime_qpos_readonly': not world.data.qpos.flags.writeable,
              'runtime_qvel_readonly': not world.data.qvel.flags.writeable,
              'source_groups_sha256': before, 'sources_unchanged_during_run': unchanged,
              'model_xml_sha256': sha256(out / 'scene.xml'),
              'evidence_sha256': {name: sha256(out / name) for name in evidence if (out / name).exists()},
              'limitations': ['One development rollout per state/controller',
                              'Controlled offboard receiver state, not a physical fault',
                              'Text-only neural report extraction with conditional symbolic reliance',
                              'No new recovery skills or general deadlock guarantee',
                              'Quote validation is not independent semantic or world-truth verification',
                              'No heldout generalization or causal architecture advantage claim']}
    (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ('status', 'success', 'failure_reason', 'sim_time',
                                           'wall_seconds', 'model_calls', 'valid_model_responses')}, ensure_ascii=False), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('report', 'rule'), default='report')
    parser.add_argument('--peer-state', choices=('ready', 'pending'), default='pending')
    parser.add_argument('--ready-after', type=float, default=300)
    parser.add_argument('--seconds', type=float, default=800)
    parser.add_argument('--max-calls', type=int, default=6)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--prompt-api-key', action='store_true')
    args = parser.parse_args()
    if args.prompt_api_key and not sys.stdin.isatty():
        parser.error('Hidden credential prompt requires an interactive terminal')
    key = getpass.getpass('TokenLink API key (hidden): ') if args.prompt_api_key else None
    try:
        result = run(args.output, mode=args.mode, peer_state=args.peer_state, api_key=key,
                     timeout=args.timeout, max_calls=args.max_calls, seconds=args.seconds, ready_after=args.ready_after)
    except (IntentError, ValueError, FileExistsError) as exc:
        print(json.dumps({'status': 'CONFIGURATION_ERROR', 'reason': str(exc)}), file=sys.stderr)
        return 2
    return 0 if result['status'] in ('REPORT_POLICY_PHYSICS_VALIDATED', 'RULE_PHYSICS_VALIDATED') else 1


if __name__ == '__main__':
    raise SystemExit(main())
