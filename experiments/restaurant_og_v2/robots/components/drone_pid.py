"""Cascaded PID controllers for a quadrotor.

The control stack is:

    desired (x,y,z,yaw)
        │      ┌──────────────────────────────────┐
        ▼      │ PositionPID                       │
              {│   xy error → desired roll/pitch   │
               │   z error  → total thrust         │
               └──────────────────────────────────┘
                       │
                       ▼
              ┌──────────────────────────────────┐
              │ AttitudePID                      │
              │   (roll, pitch, yaw) error → τxyz│
              └──────────────────────────────────┘
                       │
                       ▼
                   mix_motors(...)

All maths are world-frame for the position loop and body-frame for the
attitude loop. Small-angle approximation is used to convert horizontal
acceleration commands into roll/pitch setpoints — this is fine for the
gentle delivery profile we ask for.
"""


from __future__ import annotations


import numpy as np


def quat_to_euler_zyx(q):
    """MuJoCo quat (w,x,y,z) -> (roll, pitch, yaw) intrinsic ZYX."""
    w, x, y, z = q
    # roll (x)
    sinr_cosp = 2.0 * (w * x + y * z)
    cosr_cosp = 1.0 - 2.0 * (x * x + y * y)
    roll = np.arctan2(sinr_cosp, cosr_cosp)
    # pitch (y)
    sinp = 2.0 * (w * y - z * x)
    sinp = np.clip(sinp, -1.0, 1.0)
    pitch = np.arcsin(sinp)
    # yaw (z)
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    yaw = np.arctan2(siny_cosp, cosy_cosp)
    return np.array([roll, pitch, yaw])


def wrap_pi(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


class PositionPID:
    """Outer loop: world-frame position → (thrust, roll_des, pitch_des).

    Vertical channel uses gravity feed-forward, so the integral term only
    has to compensate for cargo mass mismatch. The horizontal channels
    output desired body tilts.
    """

    def __init__(
        self,
        total_mass: float,
        gravity: float = 9.81,
        # gentler xy gains -> smoother cruise, smaller tilt commands
        kp_xy: float = 0.8,
        kd_xy: float = 1.4,
        kp_z: float = 6.0,
        kd_z: float = 4.0,
        ki_z: float = 1.0,
        max_tilt_deg: float = 15.0,
        max_thrust: float = 13.0 * 4,   # 4 motors × ctrlrange 13
        min_thrust: float = 0.0,
    ):
        self.m = total_mass
        self.g = gravity
        self.kp_xy = kp_xy
        self.kd_xy = kd_xy
        self.kp_z = kp_z
        self.kd_z = kd_z
        self.ki_z = ki_z
        self.max_tilt = np.deg2rad(max_tilt_deg)
        self.max_thrust = max_thrust
        self.min_thrust = min_thrust
        self.iz = 0.0

    def reset(self):
        self.iz = 0.0

    def update_mass(self, m):
        self.m = m

    def step(self, pos, vel, target_pos, target_yaw, dt):
        """Return (total_thrust, roll_des, pitch_des)."""
        ex, ey, ez = target_pos - pos
        vx, vy, vz = vel

        # --- vertical: thrust ------------------------------------------------
        # Desired vertical acceleration command
        az_cmd = self.kp_z * ez - self.kd_z * vz
        # Integral on z error (mass / battery mismatch)
        self.iz += ez * dt
        self.iz = float(np.clip(self.iz, -2.0, 2.0))
        # Thrust = m * (g + az_cmd) + integral
        thrust = self.m * (self.g + az_cmd) + self.ki_z * self.iz
        thrust = float(np.clip(thrust, self.min_thrust, self.max_thrust))

        # --- horizontal: desired tilt ---------------------------------------
        ax_cmd = self.kp_xy * ex - self.kd_xy * vx
        ay_cmd = self.kp_xy * ey - self.kd_xy * vy

        # Convert world-frame accel command into body-frame tilt angles,
        # accounting for yaw. Small-angle: a_x_world ≈ g * (cos(yaw)*pitch -
        # sin(yaw)*(-roll))  ; we invert that.
        cy, sy = np.cos(target_yaw), np.sin(target_yaw)
        # body-frame horizontal accel command
        ax_b =  cy * ax_cmd + sy * ay_cmd
        ay_b = -sy * ax_cmd + cy * ay_cmd
        # Tilt to produce: pitch forward → +x accel (in body), roll right
        # (−y body) → +y world depending on yaw. Standard convention:
        #   ax_body = g * pitch    → pitch_des =  ax_b / g
        #   ay_body = -g * roll    → roll_des  = -ay_b / g
        pitch_des =  ax_b / self.g
        roll_des  = -ay_b / self.g
        pitch_des = float(np.clip(pitch_des, -self.max_tilt, self.max_tilt))
        roll_des  = float(np.clip(roll_des,  -self.max_tilt, self.max_tilt))

        return thrust, roll_des, pitch_des


class AttitudePID:
    """Inner loop: (roll, pitch, yaw) error + body rates → body torques."""

    def __init__(
        self,
        # X2 is small (~1.3 kg, ~0.18 m arm). Roll/pitch loop needs to be
        # very stiff or the drone tips over while accelerating; values were
        # tuned by stepping the closed-loop sim until the takeoff phase
        # held attitude < 2 deg throughout.
        kp_rp: float = 4.0,
        kd_rp: float = 0.6,
        kp_y: float = 1.5,
        kd_y: float = 0.3,
        max_torque: float = 1.5,
    ):
        self.kp_rp = kp_rp
        self.kd_rp = kd_rp
        self.kp_y = kp_y
        self.kd_y = kd_y
        self.max_torque = max_torque

    def step(self, euler, omega_body, euler_des):
        """euler/euler_des = (roll, pitch, yaw).  omega_body = (wx,wy,wz)."""
        e_roll  = wrap_pi(euler_des[0] - euler[0])
        e_pitch = wrap_pi(euler_des[1] - euler[1])
        e_yaw   = wrap_pi(euler_des[2] - euler[2])

        tx = self.kp_rp * e_roll  - self.kd_rp * omega_body[0]
        ty = self.kp_rp * e_pitch - self.kd_rp * omega_body[1]
        tz = self.kp_y  * e_yaw   - self.kd_y  * omega_body[2]

        return np.clip(
            np.array([tx, ty, tz]), -self.max_torque, self.max_torque
        )

