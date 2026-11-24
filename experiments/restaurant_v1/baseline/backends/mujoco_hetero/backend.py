"""MRBTP integration for original heterogeneous robot task identities."""
from types import SimpleNamespace
import re
import py_trees
from core.btp import MRBTP
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.interfaces import register_backend
from core.envs.mujoco_hetero.models import models
from .scene import ROOT
from .world import HeteroWorld


class HeteroBackend:
    def __init__(self,scene='fetch_go2',**kwargs):
        self.world=HeteroWorld(scene);self.spec=self.world.spec
        self.goal=set(self.spec['goal']);self.print_ticks=False
        self.agents=[SimpleNamespace(id=i,robot_id=r['id'],env=self,bt=None,ticks=0) for i,r in enumerate(self.spec['robots'])]
        self.permissions={};self.planner=None
    @property
    def state(self):return self.world.observe()
    @property
    def width(self):return 400
    @property
    def height(self):return 300
    def get_room_index(self,pos):return 0
    def reset(self,*,seed=None):
        self.__init__(self.spec);return self.state
    def get_initial_state(self):return self.world.initial.copy()
    def create_action_model(self):
        self.models={a['name']:(a,m) for a,m in models(self.spec)}
        self.action_lists=[[m for a,m in self.models.values() if a['robot']==agent.robot_id] for agent in self.agents]
        return self.action_lists
    def check_conflict(self,state):
        locations={};docks={}
        for fact in state:
            m=re.fullmatch(r'(At|On)\(([^,]+),([^,]+)\)',fact)
            if m:
                kind,obj,loc=m.groups()
                if obj in locations and locations[obj]!=(kind,loc):return True
                locations[obj]=(kind,loc)
                if kind=='At' and f'Clear({loc})' in state:return True
                if kind=='On' and f'TrayEmpty({loc})' in state:return True
            m=re.fullmatch(r'Docked\(([^,]+),([^,]+)\)',fact)
            if m:
                robot,dock=m.groups()
                if robot in docks and docks[robot]!=dock:return True
                docks[robot]=dock
        return False
    def plan(self):
        if self.world.failure_reason:raise RuntimeError(self.world.failure_reason)
        actions=self.create_action_model()
        lib=BehaviorLibrary(ROOT/'core/envs/mujoco_hetero/behavior_lib')
        p=MRBTP(self,self.goal,self.get_initial_state(),actions,num_agent=len(self.agents),max_time_limit=10)
        p.planning();p.get_btml_and_bt_ls(behavior_lib=[lib.clone() for _ in self.agents])
        for agent,bt in zip(self.agents,p.bt_ls):
            for node in bt.root.iterate():
                if isinstance(node,py_trees.composites.Sequence) and any(type(n).__name__ in ('Load','Unload','WalkLoaded','FlyLoaded') for n in node.children):node.memory=True
            bt.bind_agent(agent);agent.bt=bt
        self.planner=p;return p
    def step(self):
        if self.planner is None:raise RuntimeError('Must bind one MRBTP tree per robot')
        if self.world.failure_reason:return
        self.permissions.clear()
        for a in self.agents:
            a.bt.tick();a.ticks+=1
        j=self.world.job
        if j and j['status']=='running' and self.permissions.get(j['robot'])!=j['key']:
            self.world.fail('Active action no longer requested by its own tree')
        self.world.step()
        self.world.snapshot({a.robot_id:a.bt.root.status.name for a in self.agents})
    def success(self):return not self.world.failure_reason and self.goal<=self.state and not(self.world.job and self.world.job['status']=='running')


register_backend('mujoco_hetero',lambda scene,**kwargs:HeteroBackend(scene,**kwargs))
