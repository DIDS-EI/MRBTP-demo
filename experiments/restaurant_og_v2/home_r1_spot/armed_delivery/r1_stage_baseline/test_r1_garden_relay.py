"""Isolated R1 garden leg, reset at doorway. NOT end-to-end evidence."""
import math
import traceback
import mujoco
import numpy as np
from armed_delivery import Relay
import armed_delivery_scene as s
from spot_mobile_controller import SpotMobileController
from r1_mobile_controller import R1MobileController

r=Relay(s.OUT/'r1_stage_test',700)
m,d=r.model,r.data
# Explicit initial fixture only, before either controller starts moving.
q=m.jnt_qposadr[m.joint('parcel_free').id]
d.qpos[q:q+7]=[*s.DOOR_TABLE,.685,math.cos(math.pi/4),0,0,math.sin(math.pi/4)]
q=m.jnt_qposadr[m.joint('spot_freejoint').id]
d.qpos[q:q+3]=[*s.SPOT_PARK,.46]
mujoco.mj_forward(m,d)
r.spot=SpotMobileController(m,d);r.r1=R1MobileController(m,d)
r.indices={'spot':4,'r1':1}
r.result['scope']='Isolated reset-at-door R1 validation, not full relay'
try:r.execute_r1()
except Exception as e:r.result['errors'].append(str(e));traceback.print_exc()
finally:r.save()
