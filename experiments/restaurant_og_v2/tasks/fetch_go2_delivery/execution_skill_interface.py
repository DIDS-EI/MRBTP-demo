"""Local job API behind existing BT checks; no visual localization is implemented."""
from copy import deepcopy


class ExecutionSkillInterface:
    def __init__(self, world, allowed_requests):
        self.world = world
        self.allowed = {r['name']: deepcopy(r) for r in allowed_requests}
        self._request = world.request
        self.records = []
        self.before_dispatch = None

    def dispatch(self, request):
        if self.allowed.get(request.get('name')) != request:
            raise ValueError('Only unchanged BT skill requests are supported')
        record = {'time': self.world.sim_time, 'request': deepcopy(request),
                  'backend': 'local_restaurant_world_job_api',
                  'target_source': 'configured_station_or_dock',
                  'localization_source': 'mujoco_state_not_vision',
                  'bt_gate_external': True}
        if request['type'] in ('NavigateDock', 'Retreat'):
            point = 'work' if request['type'] == 'NavigateDock' else 'retreat'
            record['target_xy'] = list(self.world.task['robots_by_id'][request['robot']][point][:2])
        elif request['type'] in ('WalkEmpty', 'WalkLoaded'):
            record['target_xy'] = list(self.world.spec['docks'][request['dock']][:2])
        if self.before_dispatch is not None:
            try:
                self.before_dispatch(deepcopy(request))
            except Exception as exc:
                record['observer_error'] = type(exc).__name__
        accepted = self._request(request)
        record['accepted'] = accepted
        self.records.append(record)
        return accepted

    @staticmethod
    def capabilities():
        return {'implemented': ['named BT skill dispatch', 'local static path planning',
                                'job receipt and physical arrival verification'],
                'vision_localization': False, 'arbitrary_move_to_job': False,
                'external_motion_service': False,
                'future_vision_boundary': ['calibrated target pose with frame, time and uncertainty',
                                           'reachable approach pose, not object center',
                                           'path and resource validation before dispatch',
                                           'stable arrival or explicit failure, not teleportation'],
                'motion_research_required': False,
                'guard_boundary': 'Dispatch must stay behind existing BT preconditions and authorization.'}
