"""Isolated grip feasibility probe, NOT an end-to-end handoff proof.

The reset state puts the very same freely jointed package on an already
raised doorstep lift, R1 at a pre-dock; the task runner never uses this reset.
"""
import mujoco
import numpy as np
import house_demo as h
import doorstep_delivery_scene as s
import doorstep_delivery as task

def main():
    m=mujoco.MjModel.from_xml_path(str(s.SCENE));d=mujoco.MjData(m)
    def set_xyz(joint,p):
        adr=m.jnt_qposadr[m.joint(joint).id];d.qpos[adr:adr+3]=p
    observed=np.array([-1.478,-7.706])  # measured after the long loaded walk
    stand=observed-np.array([.255,.37]);dock=stand-np.array([.10,0.])
    set_xyz('spot_delivery_free',(*observed,.750))
    d.qpos[m.jnt_qposadr[m.joint('doorstep_lift_joint').id]]=.090
    for axis,v in zip(('x','y'),dock-s.START_R1):
        j=m.joint('base_'+axis).id;d.qpos[m.jnt_qposadr[j]]=v
        d.ctrl[m.actuator('servo_base_'+axis).id]=v
    for idx,v in ((1,.033),(2,-.033)):
        d.ctrl[m.actuator(f'servo_left_gripper_finger_joint{idx}').id]=v
    h.R1_START=s.START_R1;h.R1_GOAL=dock;h.R1_FINAL=stand
    h.WORK_ORIGIN=stand;h.ACTIVE_SIDES=('left',);h.IK_TOLERANCE=.025
    h.GRIP_CLOSED_OPENING=.021;h.GRIP_HOLD_OPENING=.009
    h.TRACK_GRASP_OBJECT='spot_delivery_box'
    h.PHASES=[(0,'settle'),(.6,'base_move'),(2,'approach'),(5,'descend'),
              (8,'close'),(10.5,'close'),(13.5,'lift'),(16,'carry'),(1e6,'carry')]
    h.TARGETS=dict(h.TARGETS)
    h.TARGETS.update({'approach':(.25,.85),'descend':(.255,.75),
         'close':(.255,.75),'lift':(.255,.88),'carry':(.255,.88),
         'lower':(.255,.76),'release':(.255,.76),'retreat':(.255,.85)})
    arm=task.Grasp();ctx={'model':m,'data':d,'resources':{},'events':[],
                          'lift_samples':0}
    mujoco.mj_forward(m,d)
    for i in range(14000):
        if i%10==0:status=arm.tick(ctx)
        d.ctrl[m.actuator('servo_doorstep_lift').id]=.090
        old=d.time;mujoco.mj_step(m,d)
        if d.time<old+.001:raise RuntimeError(f'unstable at {old}')
        if i%1000==0 or 4000<=i<=5500 and i%250==0 or i==13999:
            print(round(d.time,1),'status',status,'box',d.body('spot_delivery_box').xpos.round(3),
                  'tcp',d.site('left_gripper_tcp').xpos.round(3),
                  'contacts',task.box_contacts(ctx),'lift_samples',ctx['lift_samples'],
                  'adhesion',round(float(d.ctrl[m.actuator('adhere_r1_left_finger1').id]),2),
                  'pads_xyz',[d.geom(f'left_gripper_finger_link{k}_pad').xpos.round(3).tolist() for k in (1,2)])
        if status=='SUCCESS':break
    print('IK error',arm.arm.errors,'events',ctx['events'])
    if status=='SUCCESS':
        for i in range(15000):
            d.ctrl[m.actuator('servo_base_y').id]=stand[1]-s.START_R1[1]+min(i*.00003,.35)
            mujoco.mj_step(m,d)
            if i%2500==0 or i==14999:
                info=task.box_contacts(ctx)
                print('carry probe',round(d.time,2),'base',d.body('base_link').xpos.round(3),
                      'box',d.body('spot_delivery_box').xpos.round(3),
                      'pads',info['pads'],'door',info['door'],
                      'tcp_delta',round(float(np.linalg.norm(d.body('spot_delivery_box').xpos-
                            d.site('left_gripper_tcp').xpos)),3))

if __name__=='__main__':main()
