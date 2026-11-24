"""Motor mixer for the Skydio X2 quadrotor.

X2 rotor layout (top view, +X = nose, +Y = left, +Z = up):

        rotor3 (+x,+y, CCW)     rotor2 (-x,+y, CW)
        rotor4 (+x,-y, CW)      rotor1 (-x,-y, CCW)

Yaw gears from x2.xml::

    rotor1: gear="0 0 1 0 0 -0.0201"   (negative yaw torque per N of thrust)
    rotor2: gear="0 0 1 0 0 +0.0201"
    rotor3: gear="0 0 1 0 0 -0.0201"
    rotor4: gear="0 0 1 0 0 +0.0201"

So to generate +Z body torque (yaw left, CCW seen from above):
    rotor1, rotor3 thrust ↑   (their yaw gear is negative, contributing −τz
                              when positive thrust)   wait — flipped.

Let τz_i = gear_yaw_i * thrust_i, total τz = Σ τz_i.
gear_yaw = (-, +, -, +) for (1,2,3,4).
To produce +τz, we need rotor2,4 thrust ↑ and rotor1,3 thrust ↓.
"""


from __future__ import annotations


import numpy as np


ROTOR_X = np.array([-0.14, -0.14, +0.14, +0.14])


ROTOR_Y = np.array([-0.18, +0.18, +0.18, -0.18])


GEAR_YAW = np.array([-0.0201, +0.0201, -0.0201, +0.0201])


MOTOR_MIN = 0.0


MOTOR_MAX = 13.0


def mix_motors(total_thrust: float, torque_xyz):
    """Distribute a total thrust + body torque command into 4 motor thrusts.

    Each rotor produces a body-frame force F_i = (0, 0, T_i) at position
    r_i = (x_i, y_i, z_i). The induced torque about the COM is
        τ_i = r_i × F_i = ( y_i T_i, -x_i T_i, 0 ).
    Plus a direct yaw torque from the motor's reaction:
        τ_z,i = gear_yaw_i * T_i.

    So the mapping from motor thrusts to (T_total, τx, τy, τz) is

        [ 1,    1,    1,    1   ]   [t1]   [ T  ]
        [ y1,   y2,   y3,   y4  ] · [t2] = [τx]
        [-x1,  -x2,  -x3,  -x4  ]   [t3]   [τy]
        [ g1,   g2,   g3,   g4  ]   [t4]   [τz]
    """
    tx, ty, tz = torque_xyz
    A = np.array([
        [1.0, 1.0, 1.0, 1.0],
        [+ROTOR_Y[0], +ROTOR_Y[1], +ROTOR_Y[2], +ROTOR_Y[3]],
        [-ROTOR_X[0], -ROTOR_X[1], -ROTOR_X[2], -ROTOR_X[3]],
        [GEAR_YAW[0], GEAR_YAW[1], GEAR_YAW[2], GEAR_YAW[3]],
    ])
    b = np.array([total_thrust, tx, ty, tz])
    # 4×4 invertible (geometry is non-degenerate)
    thrusts = np.linalg.solve(A, b)
    return np.clip(thrusts, MOTOR_MIN, MOTOR_MAX)

