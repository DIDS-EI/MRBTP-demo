"""Short isolated physics calibration for the modified Spot tray at the door.

This resets both dog and package to a door-aligned INITIAL TEST STATE only;
results are not an end-to-end logistics success claim.
"""
import mujoco
import numpy as np
import doorstep_delivery_scene as scene
import house_demo as h


def main():
    scene.build()
    model=mujoco.MjModel.from_xml_path(str(scene.SCENE))
    data=mujoco.MjData(model)
    leg=h._legged_module()
    for name,q in zip([f'spot_{side}_{joint}' for side in ('fl','fr','hl','hr')
                       for joint in ('hx','hy','kn')],leg.HOME_LEGS['spot']):
        data.qpos[model.jnt_qposadr[model.joint(name).id]]=q
    # Include measured long-walk ±10cm station error in the isolated reset.
    offset=(.043,-.106)
    for name,xyz in (('spot_freejoint',(scene.SPOT_DOCK[0]+offset[0],scene.SPOT_DOCK[1]+offset[1],.46)),
                     ('spot_delivery_free',(scene.SPOT_DOCK[0]+offset[0]+.60,scene.SPOT_DOCK[1]+offset[1],.721))):
        joint=model.joint(name).id;start=model.jnt_qposadr[joint]
        data.qpos[start:start+3]=xyz
    mujoco.mj_forward(model,data)
    controller=leg.LeggedController(model,data,'spot_','spot')
    actuator=model.actuator('servo_spot_payload_slide').id
    joint=model.joint('spot_payload_slide').id
    package=model.geom('spot_delivery_geom').id
    table=model.geom('doorstep_platform').id
    for i in range(25000):
        if i==16500:controller.command((scene.SPOT_DOCK[0],scene.SPOT_DOCK[1]-1.4),0.)
        data.ctrl[model.actuator('servo_doorstep_lift').id]=0.  # lift only after full physical retreat
        dt=data.time
        data.ctrl[actuator]=min(.80,(dt-2.)*.04) if 2.<=dt<28. else 0.
        controller.update(data,.002)
        before=data.time
        mujoco.mj_step(model,data)
        if data.time<=before:raise RuntimeError(f'unstable at {before}')
        if i%1000==0 or 7000<=i<=8200 and i%100==0 or i==24999:
            supports=[(model.geom(c.geom1).name,model.geom(c.geom2).name)
                      for c in data.contact if package in (int(c.geom1),int(c.geom2))]
            print(round(data.time,2),'package',data.body('spot_delivery_box').xpos.round(3),
                  'slide',round(float(data.qpos[model.jnt_qposadr[joint]]),3),
                  'lift',round(float(data.qpos[model.jnt_qposadr[model.joint('doorstep_lift_joint').id]]),3),
                  'platform-contact',any({int(c.geom1),int(c.geom2)}=={package,table} for c in data.contact),
                  'pusher_xyz',data.geom('spot_payload_pusher_face').xpos.round(3),
                  'pairs',supports[:8],
                  'unnamed-body',[model.body(model.geom_bodyid[int(c.geom1 if c.geom2==package else c.geom2)]).name
                      for c in data.contact if package in (int(c.geom1),int(c.geom2)) and
                      not model.geom(int(c.geom1 if c.geom2==package else c.geom2)).name][:3])

if __name__=='__main__':main()
