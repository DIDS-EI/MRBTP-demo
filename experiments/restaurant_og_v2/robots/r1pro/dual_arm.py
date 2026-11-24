"""R1 dual-arm controller for the preserved 05 laboratory configuration.
The historical timeline is a selectable controller profile, not a second clock.
Targets and feedback operate on a shadow MjData; ControlWorld integrates.
"""
import json
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation
from robots.base import ShadowController
from robots.components.r1_dual_arm import SIDES, TIMELINE, BASE_GOAL, phase_at, blend, target, plan_waypoints

class R1DualArmController(ShadowController):
    target_methods = {'trajectory':'select_trajectory'}

    def __init__(self,model,data,control_map,robot_id='r1'):
        super().__init__(model,data,'',robot_id)
        self.groups=control_map
        self.actuators={n:model.actuator('servo_'+n).id for names in control_map.values() for n in names}
        self.joints={s:[model.joint(f'{s}_arm_joint{i}').id for i in range(1,8)] for s in SIDES}
        self.sites={s:model.site(s+'_gripper_tcp').id for s in SIDES}
        self.waypoints,self.ik_errors=plan_waypoints(model,self.joints,self.sites)
        self.starts=[s for s,_ in TIMELINE]
        self._set_owned(list(self.actuators.values()))
        self.phase='settle'
        self.target_generation=1
        self.enabled=True

    def select_trajectory(self,name='dual_pick_place'):
        if name!='dual_pick_place':raise ValueError(name)
        self.enabled=True
        self.target_generation+=1

    def _update_impl(self,dt):
        m,d=self.model,self.shadow
        self.phase=phase_at(d.time)
        if self.generation%5 or not self.enabled:return
        phase=self.phase
        d.ctrl[self.actuators['base_x']]=BASE_GOAL*blend(d.time,.6,2.)
        for n in ('base_y','base_rz',*self.groups['torso']):d.ctrl[self.actuators[n]]=0.
        pi=next(i for i,start in enumerate(self.starts) if start>d.time)-1 if d.time<self.starts[-1] else len(self.starts)-1
        next_phase=TIMELINE[min(pi+1,len(TIMELINE)-1)][1]
        end=self.starts[min(pi+1,len(self.starts)-1)]
        alpha=blend(d.time,self.starts[pi],end) if end>self.starts[pi] else 1.
        for side in SIDES:
            ids=self.joints[side];site=self.sites[side]
            q=(1-alpha)*self.waypoints[side][phase]+alpha*self.waypoints[side][next_phase]
            if phase not in ('settle','base_move'):
                xyz=(1-alpha)*target(side,phase)+alpha*target(side,next_phase)
                jp,jr=np.zeros((3,m.nv)),np.zeros((3,m.nv))
                mujoco.mj_jacSite(m,d,jp,jr,site)
                dofs=m.jnt_dofadr[ids]
                jac=np.vstack((jp[:,dofs],.18*jr[:,dofs]))
                rotation=d.site_xmat[site].reshape(3,3)
                # Preserve the verified 05 profile; general world-frame IK is
                # implemented separately by R1ProController.
                error=np.r_[xyz-d.site_xpos[site],.18*Rotation.from_matrix(rotation.T).as_rotvec()]
                q+=np.clip(jac.T@np.linalg.solve(jac@jac.T+np.eye(6)*.012,error),-.025,.025)
            for jid,value in zip(ids,q):
                n=mujoco.mj_id2name(m,mujoco.mjtObj.mjOBJ_JOINT,jid)
                d.ctrl[self.actuators[n]]=np.clip(value,*m.jnt_range[jid])
            opening=.033 if phase not in ('close','lift','carry','lower') else 0.
            for i,value in ((1,opening),(2,-opening)):
                d.ctrl[self.actuators[f'{side}_gripper_finger_joint{i}']]=value

    def _feedback(self):
        return self.phase=='done',{'phase':self.phase,'profile':'historical_05_dual_arm','boundary':'Legacy laboratory finger profile is preserved; garden uses corrected gripper travel.'}
