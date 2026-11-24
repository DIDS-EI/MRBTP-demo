"""Distributed per-robot BT contracts and non-conflicting resource grants.
Only scheduler unit tests are executable. No new motion controller is connected.
"""
from dataclasses import dataclass
from typing import Protocol, FrozenSet, Mapping

@dataclass(frozen=True)
class Intent:
    robot: str
    action_id: str
    resources: FrozenSet[str]
    swept_aabb: tuple[float,float,float,float,float,float]


def overlap(a,b):
    return all(a[i]<b[i+3] and b[i]<a[i+3] for i in range(3))


class ResourceCoordinator:
    """A dictionary of concurrent robot intents, NOT a single global job.
    Conservative AABB gate; must receive true whole-motion swept volumes from
    an approved planner. Test volumes alone are not physical safety evidence.
    """
    def __init__(self):self.active={}
    def request(self,intent:Intent)->bool:
        if intent.robot in self.active:return self.active[intent.robot]==intent
        if any(intent.resources & x.resources or overlap(intent.swept_aabb,x.swept_aabb) for x in self.active.values()):return False
        self.active[intent.robot]=intent;return True
    def release(self,robot,action_id):
        if robot in self.active:
            if self.active[robot].action_id!=action_id:raise ValueError('wrong action identity')
            del self.active[robot]
    def revoke_unrequested(self,requested:Mapping[str,str]):
        revoked=[]
        for robot,intent in list(self.active.items()):
            if requested.get(robot)!=intent.action_id:revoked.append(intent);del self.active[robot]
        return revoked


class PhysicalAdapter(Protocol):
    def observe(self)->FrozenSet[str]: ...
    def swept_volume(self,robot,action)->tuple[float,float,float,float,float,float]: ...
    def start(self,intent:Intent,parameters:dict)->None: ...
    def write_controls(self,robot:str,dt:float)->None:
        """Only ctrl; forbid actual qpos/qvel/xfrc/mocap writes."""
        ...
    def verify_effects(self,intent:Intent)->bool:
        """Measured contacts/pose/velocity, never apply symbolic add/del."""
        ...
    def stop(self,robot:str)->None: ...
    def integrate_once(self,dt:float)->None:
        """Exactly one shared MuJoCo step after every robot has written ctrl."""
        ...


class RobotTree(Protocol):
    def tick(self,observation:FrozenSet[str])->Intent|None: ...


def one_control_cycle(trees,adapter:PhysicalAdapter,coordinator:ResourceCoordinator,parameters:Mapping[str,dict],dt=.002):
    """Interface reference, not wired to MuJoCo. Fresh snapshot each cycle.
    Revocations precede grants. Unrelated robots may run concurrently; handoff
    exclusion remains strict. Process/network-distributed execution is future.
    """
    observation=adapter.observe()
    intents={robot:tree.tick(observation) for robot,tree in trees.items()}
    requested={r:i.action_id for r,i in intents.items() if i is not None}
    for intent in coordinator.revoke_unrequested(requested):adapter.stop(intent.robot)
    for robot,intent in intents.items():
        if intent is None:continue
        if intent.robot!=robot:raise ValueError('Tree cannot issue another robot\'s intent')
        active=robot in coordinator.active
        if coordinator.request(intent):
            try:
                if not active:adapter.start(intent,parameters[robot])
                adapter.write_controls(robot,dt)
            except Exception:
                adapter.stop(robot);coordinator.release(robot,intent.action_id)
                raise
    adapter.integrate_once(dt)
    completed=[]
    for robot,intent in list(coordinator.active.items()):
        if adapter.verify_effects(intent):
            coordinator.release(robot,intent.action_id);completed.append(intent)
    return completed


class RestaurantRuntime:
    def run(self,*args,**kwargs):
        raise NotImplementedError('OG v2 is STATIC+BT DESIGN ONLY. Implement mobile Fetch, waypoint legged control and guarded concurrent adapters before executing.')
