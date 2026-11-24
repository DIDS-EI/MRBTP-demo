"""Per-robot advisory beliefs and event-triggered, bounded model coordination."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import hashlib
import json
import math
import time

from .intent_client import IntentError


class RobotViews:
    def __init__(self, world, output):
        import mujoco
        self.mujoco = mujoco
        self.world = world
        self.output = Path(output)
        self.output.mkdir()
        self.data = mujoco.MjData(world.model)
        self.renderer = mujoco.Renderer(world.model, height=360, width=640)

    def capture(self, robot, request_id):
        import numpy as np
        from PIL import Image
        world = self.world
        self.mujoco.mj_copyData(self.data, world.model, world.data)
        self.mujoco.mj_forward(world.model, self.data)
        camera = self.mujoco.MjvCamera()
        camera.type = self.mujoco.mjtCamera.mjCAMERA_FREE
        name = 'go2_base' if robot == 'go2' else robot + '_base_link'
        position = self.data.body(name).xpos.copy()
        cargo = self.data.body('object_parcel').xpos.copy()
        camera.lookat[:] = (position + cargo) / 2
        camera.lookat[2] = max(.5, camera.lookat[2])
        camera.distance = max(1.8, float(np.linalg.norm(position - cargo)) + 1.2)
        camera.azimuth = 110 if robot == 'fetch1' else -110
        camera.elevation = -30
        self.renderer.update_scene(self.data, camera=camera)
        image = self.renderer.render().copy()
        stream = BytesIO()
        Image.fromarray(image).save(stream, format='JPEG', quality=80)
        jpeg = stream.getvalue()
        path = self.output / f'{request_id}.jpg'
        with path.open('xb') as target:
            target.write(jpeg)
        return jpeg, {'path': str(path.name), 'sha256': hashlib.sha256(jpeg).hexdigest(),
                      'time': world.sim_time, 'view': 'robot_context_third_person',
                      'lookat': camera.lookat.tolist(), 'distance': camera.distance,
                      'azimuth': camera.azimuth, 'elevation': camera.elevation}

    def close(self):
        self.renderer.close()


class IntentCoordinator:
    def __init__(self, client, *, views=None, max_calls=30, max_attempts=3,
                 wait_seconds=2.0, max_age=120.0, on_error='stop', scope='all-actions'):
        if (max_calls < 1 or max_attempts < 1 or on_error not in ('stop', 'bt')
                or scope not in ('all-actions', 'task-updates')
                or not all(math.isfinite(x) and x > 0 for x in (wait_seconds, max_age))):
            raise ValueError('Invalid coordination limits')
        self.client = client
        self.views = views
        self.max_calls = max_calls
        self.max_attempts = max_attempts
        self.wait_seconds = wait_seconds
        self.max_age = max_age
        self.on_error = on_error
        self.scope = scope
        self.accepted_revision = {}
        self.waiting_revision = {}
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='robot-intent')
        self.pending = {}
        self.accepted = {}
        self.attempts = {}
        self.retry_at = {}
        self.beliefs = {r: {} for r in ('fetch0', 'fetch1', 'go2')}
        self.messages = []
        self.records = []
        self.calls = 0
        self.valid_responses = 0
        self.degraded = False

    def context(self, robot, skill, runtime, request_id):
        now = runtime.world.sim_time
        vocabulary = sorted({p for s in runtime.models.values()
                             for p in s.model.pre | s.model.add | s.model.del_set})
        jobs = {r: {'action': j['key'], 'status': j['status'], 'phase': j['phase']}
                for r, j in runtime.world.jobs.items()}
        recent = [m for m in self.messages if m['robot'] != robot][-8:]
        context = {
            'request_id': request_id, 'robot': robot, 'time': now,
            'task': 'fetch0装载parcel至go2，go2配送，fetch1卸载至goal；两台Fetch退回且托盘清空。',
            'candidate': {'name': skill.model.name, 'preconditions': sorted(skill.model.pre),
                          'resources': skill.request['resources']},
            'telemetry': {'id': 'telemetry', 'time': now, 'facts': sorted(runtime.state),
                          'scope': 'shared_instrumented_symbolic_observation'},
            'job_receipts': {'id': 'jobs', 'time': now, 'jobs': jobs},
            'peer_messages': recent, 'own_previous_estimates': self.beliefs[robot],
            'peers': [r for r in self.beliefs if r != robot],
            'condition_vocabulary': vocabulary,
            'evidence_ids': ['telemetry', 'jobs'] + [m['id'] for m in recent],
        }
        updates = runtime.scenario.messages(robot, skill)
        context['task_updates'] = updates
        context['task_revision'] = runtime.scenario.revision(robot, skill)
        context['evidence_ids'].extend(m['id'] for m in updates)
        fields = runtime.scenario.context_fields(robot, skill)
        context['condition_vocabulary'].extend(fields.pop('extra_condition_vocabulary', []))
        context.update(fields)
        return context

    def _error(self, runtime, robot, skill, reason):
        self.records.append({'event': 'model_error', 'robot': robot, 'action': skill.model.name,
                             'time': runtime.world.sim_time, 'reason': reason, 'policy': self.on_error})
        if self.on_error == 'bt':
            self.degraded = True
            self.accepted[(robot, skill.key)] = runtime.world.sim_time
            self.accepted_revision[(robot, skill.key)] = runtime.scenario.revision(robot, skill)
        else:
            runtime.world.fail(f'Intent coordinator rejected execution: {reason}')

    def permit(self, robot, skill, runtime):
        key = (robot, skill.key)
        now = runtime.world.sim_time
        revision = runtime.scenario.revision(robot, skill)
        if self.scope == 'task-updates' and revision == 0:
            return True
        if (key in self.accepted and now - self.accepted[key] <= self.max_age
                and self.accepted_revision.get(key, 0) == revision):
            return True
        self.accepted.pop(key, None)
        waiting = self.waiting_revision.get(key)
        if waiting is not None:
            if waiting[0] == revision and now < waiting[1]:
                return False
            del self.waiting_revision[key]
            self.retry_at.pop(key, None)
        if (robot in self.pending or now < self.retry_at.get(key, 0)
                or runtime.scenario.awaiting_reply(robot, skill)):
            return False
        if self.calls >= self.max_calls or self.attempts.get(key, 0) >= self.max_attempts:
            self._error(runtime, robot, skill, 'model_budget_exhausted')
            return key in self.accepted
        self.calls += 1
        self.attempts[key] = self.attempts.get(key, 0) + 1
        request_id = f'intent-{self.calls:04d}-{robot}'
        context = self.context(robot, skill, runtime, request_id)
        jpeg = None
        if self.views is not None:
            try:
                jpeg, image = self.views.capture(robot, request_id)
            except Exception:
                self._error(runtime, robot, skill, 'image_capture_failed')
                return False
            context['image'] = dict(id='image', **image)
            context['evidence_ids'].append('image')
        context = json.loads(json.dumps(context))
        self.records.append({'event': 'request', 'context': context})
        future = self.pool.submit(self.client.decide, context, jpeg)
        self.pending[robot] = (future, skill, context)
        return False

    def poll(self, runtime):
        for robot, (future, skill, context) in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[robot]
            now = runtime.world.sim_time
            key = (robot, skill.key)
            if (now - context['time'] > self.max_age or not skill.model.pre <= runtime.state
                    or context['task_revision'] != runtime.scenario.revision(robot, skill)):
                self.records.append({'event': 'stale_response', 'robot': robot,
                                     'request_id': context['request_id'], 'time': now})
                continue
            try:
                decision, metrics = future.result()
            except IntentError as exc:
                reason = str(exc)
                key = (robot, skill.key)
                transient = reason in ('transport_exit_28', 'request_deadline_exceeded',
                                       'http_status_429', 'http_status_502', 'http_status_503')
                if transient and self.attempts[key] < self.max_attempts and self.calls < self.max_calls:
                    self.records.append({'event': 'request_retry', 'time': runtime.world.sim_time,
                                         'robot': robot, 'request_id': context['request_id'], 'reason': reason})
                    self.retry_at[key] = runtime.world.sim_time + self.wait_seconds
                else:
                    self._error(runtime, robot, skill, reason)
                continue
            except Exception:
                self._error(runtime, robot, skill, 'unexpected_client_error')
                continue
            self.valid_responses += 1
            self.records.append({'event': 'response', 'time': now,
                                 'decision': decision.to_dict(), 'metrics': metrics})
            self.beliefs[robot] = {'time': now, 'request_id': decision.request_id,
                                  'estimates': list(decision.estimates), 'kind': 'unverified_model_estimates'}
            self.messages.append({'id': decision.request_id, 'robot': robot, 'time': now,
                                  'kind': 'model_intention_not_fact', 'message': decision.message,
                                  'action': decision.action, 'decision': decision.decision})
            if decision.decision == 'proceed':
                self.accepted[key] = context['time']
                self.accepted_revision[key] = context['task_revision']
            else:
                self.retry_at[key] = now + self.wait_seconds
                if context['task_updates'] and decision.decision == 'wait':
                    self.waiting_revision[key] = (context['task_revision'], now + 2 * self.max_age)
                if decision.decision == 'ask':
                    if runtime.scenario.on_ask(runtime, robot, skill, decision):
                        self.records.append({'event': 'environment_query', 'time': now,
                                             'request_id': decision.request_id, 'peer': decision.ask_peer})
                        continue
                    job = runtime.world.jobs.get(decision.ask_peer)
                    self.messages.append({'id': decision.request_id + '-receipt',
                                          'robot': decision.ask_peer, 'time': now,
                                          'kind': 'executor_status_reply',
                                          'message': 'idle' if not job else f"{job['key']}:{job['status']}:{job['phase']}"})

    def pace_pending(self):
        if self.pending:
            time.sleep(.02)

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
        if self.views is not None:
            self.views.close()
