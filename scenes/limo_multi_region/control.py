"""多区域协作搬运场景的导航、抓取与任务控制。

模块内容：
  * World：对 MuJoCo 场景的薄封装（索引、执行器、位姿查询、渲染）
  * 导航：栅格 A*（含车辆半径膨胀）+ 纯追踪路径跟踪 + 差速车速度换算
  * 机械臂：阻尼最小二乘逆运动学（TCP = 两指尖碰撞体中点）+ 夹爪开合
  * 抓取/放置：悬停 → 下降 → 闭合/张开 → 抬起
任务编排在 mission.py。
"""
import heapq
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
XML = HERE / "multi_region_transport.xml"

WHEEL_R = 0.0481          # 车轮半径（m）
HALF_TRACK = 0.065        # 轮心到车体中心（横向，m）
WHEELBASE_HALF = 0.10     # 轮心到车体中心（纵向，m）
ARM_JOINTS = [
    "joint2_to_joint1", "joint3_to_joint2", "joint4_to_joint3",
    "joint5_to_joint4", "joint6_to_joint5", "joint6output_to_joint6",
]
GRIP_OPEN, GRIP_CLOSE = 0.5, -0.74      # gripper_controller：正值张开（指尖间距 73 mm），负值闭合（21 mm）
ARM_PREP = np.array([0.0, 1.5, 0.0, 0.0, 0.0, 0.0])   # 抓取预备构型：joint2 取正分支

# 栅格地图
RES = 0.05
X_MIN, X_MAX, Y_MIN, Y_MAX = -1.5, 1.5, -1.2, 1.2
CAR_RADIUS = 0.16         # 车辆外接半径（用于障碍膨胀）


def local(tag):
    return tag.split("}")[-1]


class World:
    def __init__(self, xml=XML, ik="dls"):
        """ik: "dls"（阻尼最小二乘 IK，默认）或 "mink"（速度级 QP IK）。

        mink 的最小范数解在这个几何下总是收敛到 joint2 负分支（顶限位、TCP 差
        3~4 cm），因此默认用 DLS；mink 仍可用 World(ik="mink") 切换。
        """
        self.model = mujoco.MjModel.from_xml_path(str(xml))
        self.data = mujoco.MjData(self.model)
        mujoco.mj_resetDataKeyframe(self.model, self.data, 0)
        m = self.model
        self.act = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_ACTUATOR, i): i for i in range(m.nu)}
        self.body = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, i): i for i in range(m.nbody)}
        self.geom = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, i): i for i in range(m.ngeom)}
        self.jnt = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, i): i for i in range(m.njnt)}
        self.eq = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_EQUALITY, i): i
                   for i in range(m.neq)}
        self._cmd = {}                 # prefix -> (v, w, vy) 当前轮速指令（用于加速度限制）
        self.mecanum = {p for p in ("carrier", "armA", "armB")             # 麦克纳姆轮车
                        if any(n.startswith(f"{p}_") and "_roller_" in n for n in self.geom)}
        self.step_count = 0            # 累计仿真步数
        self.on_step = None            # 可选回调：每步调用（录制视频用）
        self.gentle = set()            # 载货平稳模式下的车辆前缀
        if ik == "auto":
            try:
                import mink  # noqa: F401
                ik = "mink"
            except ImportError:
                ik = "dls"
        self.ik = ik
        self.ik_fallbacks = 0          # mink 够不到目标时回退到 DLS 的次数
        self._mink = {}                # prefix -> mink 求解器缓存
        self._down_quat = {}           # prefix -> 手指朝下的 TCP 姿态
        mujoco.mj_forward(self.model, self.data)      # 初始化运动学（xpos/xquat）
        self.fence_boxes = []
        self.gate_boxes = []
        for name, gid in self.geom.items():
            if name.startswith("fence_"):
                self.fence_boxes.append((self.model.geom_pos[gid][:2].copy(),
                                         self.model.geom_size[gid][:2].copy()))
            elif name.startswith("gate_"):
                self.gate_boxes.append((self.model.geom_pos[gid][:2].copy(),
                                        self.model.geom_size[gid][:2].copy()))

    # ---------------- 基础 ----------------
    def step(self, n=1):
        for _ in range(n):
            mujoco.mj_step(self.model, self.data)
            self.step_count += 1
            if self.on_step is not None:
                self.on_step()

    def pos(self, name):
        return self.data.xpos[self.body[name]].copy()

    def yaw(self, prefix):
        q = self.data.qpos[self.model.jnt_qposadr[self.jnt[f"{prefix}_base_free"]] + 3:
                           self.model.jnt_qposadr[self.jnt[f"{prefix}_base_free"]] + 7]
        return np.arctan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))

    def set_gentle(self, prefix, on=True):
        """载货平稳模式：限制线速度/角速度与加速度，避免车顶货盘上的方块滑落。"""
        if on:
            self.gentle.add(prefix)
        else:
            self.gentle.discard(prefix)

    def set_wheels(self, prefix, v, w, max_acc=0.35, max_alpha=2.0, vy=0.0):
        """轮速指令：前进速度 v (m/s)、角速度 w (rad/s)、横移速度 vy (m/s)。

        带臂车是麦克纳姆轮（四轮独立，可横移与原地转向），搬运车是四轮差速。
        指令带加速度限制（max_acc / max_alpha），避免速度阶跃把车顶货盘上的
        方块甩出去；stop() 走同样的斜坡。载货车（gentle）使用更严格的限幅。
        """
        if prefix in self.gentle:
            v = float(np.clip(v, -0.22, 0.22))
            w = float(np.clip(w, -1.6, 1.6))
            vy = float(np.clip(vy, -0.15, 0.15))
            max_acc, max_alpha = 0.20, 1.2
        dt = self.model.opt.timestep
        prev_v, prev_w, prev_vy = self._cmd.get(prefix, (0.0, 0.0, 0.0))
        v = float(np.clip(v, prev_v - max_acc * dt, prev_v + max_acc * dt))
        w = float(np.clip(w, prev_w - max_alpha * dt, prev_w + max_alpha * dt))
        vy = float(np.clip(vy, prev_vy - max_acc * dt, prev_vy + max_acc * dt))
        self._cmd[prefix] = (v, w, vy)
        if prefix in self.mecanum:
            # 麦克纳姆轮：45° 滚子把轮面速度分解出侧向分量，四个轮子独立解算
            k = WHEELBASE_HALF + HALF_TRACK
            # 滚子旋向（左前/右后同向）与教科书图示一致，但仿真里接触点速度的
            # 方向与推导相反，因此横移与转向项整体取反（已实测标定）
            for (axle, side), val in (
                    (("front", "left"), (v + vy + w * k) / WHEEL_R),
                    (("front", "right"), (v - vy - w * k) / WHEEL_R),
                    (("rear", "left"), (v - vy + w * k) / WHEEL_R),
                    (("rear", "right"), (v + vy - w * k) / WHEEL_R)):
                self.data.ctrl[self.act[f"{prefix}_{axle}_{side}_motor"]] = val
            return
        # 四轮差速（搬运车）。实测原地转向只有约 11°/s：驱动力臂（轮距/2 = 0.065 m）
        # 小于轮胎滑动摩擦的力臂（轮心到车心 0.119 m），原地转向时轮子必然打滑，
        # 因此搬运车导航不原地掉头，而是前进/倒车行驶中转向（见 follow_waypoints）。
        vl = (v - w * HALF_TRACK) / WHEEL_R
        vr = (v + w * HALF_TRACK) / WHEEL_R
        for side, val in (("left", vl), ("right", vr)):
            for axle in ("front", "rear"):
                self.data.ctrl[self.act[f"{prefix}_{axle}_{side}_motor"]] = val

    def stop(self, prefix, settle=1.0):
        """制动到完全静止。

        轮速指令带加速度限制（set_wheels），而 ctrl 只在调用时更新，
        因此必须逐步调用 set_wheels 走完斜坡，最后再把 ctrl 精确写零，
        否则车会以残余指令持续缓慢漂移。
        """
        dt = self.model.opt.timestep
        for _ in range(int(settle / dt)):
            v, w, vy = self._cmd.get(prefix, (0.0, 0.0, 0.0))
            if abs(v) < 1e-3 and abs(w) < 1e-2 and abs(vy) < 1e-3:
                break
            self.set_wheels(prefix, 0.0, 0.0)
            self.step(1)
        for axle in ("front", "rear"):
            for side in ("left", "right"):
                self.data.ctrl[self.act[f"{prefix}_{axle}_{side}_motor"]] = 0.0
        self._cmd[prefix] = (0.0, 0.0, 0.0)

    # ---------------- 机械臂 ----------------
    def arm_qpos_adr(self, prefix):
        return [self.model.jnt_qposadr[self.jnt[f"{prefix}_arm_{n}"]] for n in ARM_JOINTS]

    def arm_dof_adr(self, prefix):
        return [self.model.jnt_dofadr[self.jnt[f"{prefix}_arm_{n}"]] for n in ARM_JOINTS]

    def arm_q(self, prefix):
        return np.array([self.data.qpos[a] for a in self.arm_qpos_adr(prefix)])

    def arm_ctrl(self, prefix, q):
        for n, val in zip(ARM_JOINTS, q):
            self.data.ctrl[self.act[f"{prefix}_arm_{n}"]] = val

    def gripper(self, prefix, value):
        self.data.ctrl[self.act[f"{prefix}_arm_gripper_controller"]] = value

    def tcp(self, prefix):
        gl = self.geom[f"{prefix}_arm_gripper_left1_collision"]
        gr = self.geom[f"{prefix}_arm_gripper_right1_collision"]
        return 0.5 * (self.data.geom_xpos[gl] + self.data.geom_xpos[gr])

    def grip_down_quat(self, prefix):
        """手指竖直朝下的 TCP 姿态（四元数 wxyz）。

        初始构型下机械臂竖直向上、手指朝上（gripper_base 局部 +z = 世界 +z）。
        抓地面/货盘上的方块必须让手指朝下，否则指尖只会从上方把方块压走。
        这里把初始姿态绕世界 x 轴转 180° 得到目标姿态。
        """
        if prefix not in self._down_quat:
            gl = self.geom[f"{prefix}_arm_gripper_left1_collision"]
            rot = self.data.geom_xmat[gl].reshape(3, 3).copy()
            flip = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]])
            quat = np.zeros(4)
            mujoco.mju_mat2Quat(quat, (flip @ rot).flatten())
            self._down_quat[prefix] = quat
        return self._down_quat[prefix]

    def tcp_quat(self, prefix):
        gl = self.geom[f"{prefix}_arm_gripper_left1_collision"]
        mat = self.data.geom_xmat[gl].reshape(3, 3)
        quat = np.zeros(4)
        mujoco.mju_mat2Quat(quat, mat.flatten())
        return quat

    def arm_ik(self, prefix, target_pos, target_quat=None, iters=40, gain=0.5, damping=1e-4,
               level=False, open_dir=None):
        """阻尼最小二乘 IK：返回目标关节角（不直接写入 qpos）。

        未指定 target_quat 时只约束 TCP 位置（3×6 伪逆，最小范数解，姿态自然保持）；
        指定姿态时做 6 维约束。level=True 时额外约束「两指尖等高」，让夹爪开口
        方向保持水平——手指方向可以任意（斜向上/向下都行），这样既能从两侧夹住
        地面上的方块，又不会像「手指竖直朝下」那样超出 joint2 的 ±140° 限位。
        """
        m, d = self.model, self.data
        qadr, dofs = self.arm_qpos_adr(prefix), self.arm_dof_adr(prefix)
        lo = np.array([m.jnt_range[self.jnt[f"{prefix}_arm_{n}"]][0] for n in ARM_JOINTS])
        hi = np.array([m.jnt_range[self.jnt[f"{prefix}_arm_{n}"]][1] for n in ARM_JOINTS])
        gl = self.geom[f"{prefix}_arm_gripper_left1_collision"]
        gr = self.geom[f"{prefix}_arm_gripper_right1_collision"]
        jacp, jacr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        jp2, jr2 = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        q0 = self.arm_q(prefix)
        q = q0.copy()
        for _ in range(iters):
            d.qpos[qadr] = q
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            tcp = 0.5 * (d.geom_xpos[gl] + d.geom_xpos[gr])
            err = np.zeros(6)
            err[:3] = target_pos - tcp
            if target_quat is not None:
                cur = np.zeros(4)
                mujoco.mju_mat2Quat(cur, d.geom_xmat[gl])
                mujoco.mju_subQuat(err[3:], target_quat, cur)
            mujoco.mj_jacGeom(m, d, jacp, jacr, gl)
            mujoco.mj_jacGeom(m, d, jp2, jr2, gr)
            if target_quat is not None:
                J = np.vstack([(jacp + jp2) / 2, (jacr + jr2) / 2])[:, dofs]
            elif level:
                # 夹爪开口方向：两指尖连线。默认只约束等高（开口水平），
                # 给定 open_dir 时同时约束开口方向对齐方块的某个面，避免两指尖
                # 正对方块的棱把方块挤出去
                gap = d.geom_xpos[gl] - d.geom_xpos[gr]
                if open_dir is None:
                    err = np.concatenate([err[:3], [-(gap[2])]])
                    J = np.vstack([(jacp + jp2) / 2, jacp[2] - jp2[2]])[:, dofs]
                else:
                    # 线性约束：两指尖连线在水平面内垂直于 open_dir 的分量为 0
                    # （等价于开口方向对齐 open_dir），外加等高约束
                    want = np.asarray(open_dir, dtype=float)[:2]
                    want = want / np.linalg.norm(want)
                    perp = np.array([-want[1], want[0]])
                    err = np.concatenate([err[:3], [-(gap[2]), -(gap[:2] @ perp)]])
                    J = np.vstack([(jacp + jp2) / 2,
                                   jacp[2] - jp2[2],
                                   perp @ (jacp - jp2)[:2]])[:, dofs]
            else:
                J = ((jacp + jp2) / 2)[:, dofs]
                err = err[:3]
            dq = J.T @ np.linalg.solve(J @ J.T + damping * np.eye(len(err)), err)
            q = np.clip(q + gain * dq, lo, hi)
            if np.linalg.norm(err[:3]) < 1e-3:
                break
        d.qpos[qadr] = q0                      # 只返回目标关节角，不改仿真状态
        mujoco.mj_forward(m, d)
        return q

    def _arm_collision_pairs(self, prefix):
        """机械臂自碰撞 / 臂-车体碰撞的 geom 组对（相邻连杆必然贴近，排除）。"""
        m = self.model
        chain = [f"{prefix}_arm_{n}" for n in
                 ("g_base", "joint1", "joint2", "joint3", "joint4", "joint5", "joint6")]

        def geoms(body):
            return [g for g in range(m.ngeom) if m.geom_bodyid[g] == body]

        bodies = [self.body[n] for n in chain]
        pairs = []
        for i, b1 in enumerate(bodies):
            for b2 in bodies[i + 2:]:              # 跳过相邻连杆
                pairs.append((geoms(b1), geoms(b2)))
        grip = [b for b in range(m.nbody)
                if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "").startswith(f"{prefix}_arm_gripper")]
        grip_geoms = [g for b in grip for g in geoms(b)]
        base = [self.geom[f"{prefix}_base_collision"]]
        for b in bodies[:5]:                        # 夹爪 vs 靠近车体的连杆
            pairs.append((grip_geoms, geoms(b)))
        pairs.append((grip_geoms, base))            # 夹爪 vs 车体
        for b in bodies[2:]:
            pairs.append((geoms(b), base))          # 连杆 vs 车体
        return pairs

    def _mink_solver(self, prefix):
        """按需创建并缓存某台车机械臂的 mink 求解器。"""
        if prefix not in self._mink:
            import mink
            dofs = self.arm_dof_adr(prefix)
            frozen = [i for i in range(self.model.nv) if i not in dofs]
            gl = self.geom[f"{prefix}_arm_gripper_left1_collision"]
            self._mink[prefix] = dict(
                cfg=mink.Configuration(self.model),
                task=mink.FrameTask(frame_name=gl, frame_type="geom",
                                    position_cost=1.0, orientation_cost=0.0),
                freeze=mink.DofFreezingTask(self.model, dof_indices=frozen),
                # 关节活动范围（留 0.03 rad 余量）+ 自碰撞/臂-车体碰撞
                limits=[mink.ConfigurationLimit(self.model, min_distance_from_limits=0.03),
                        mink.CollisionAvoidanceLimit(
                            self.model, geom_pairs=self._arm_collision_pairs(prefix),
                            minimum_distance_from_collisions=0.01,
                            collision_detection_distance=0.05)],
                modes=["limits", "free"],
                gl=gl, qadr=self.arm_qpos_adr(prefix))
        return self._mink[prefix]

    def arm_ik_mink(self, prefix, target_pos, target_quat=None, dt=0.1, iters=4):
        """mink 速度级 IK：QP 求解 + 积分，返回目标关节角（写入 qpos）。

        只放开 6 个臂关节，其余 dof 用 DofFreezingTask 作为等式约束冻结（否则
        最小范数解会把大部分运动分给底盘 freejoint）；关节限位由
        ConfigurationLimit 保证。位置任务挂在指尖碰撞体上，目标加上
        「指尖 → TCP 中点」的偏移，因此实际约束的是 TCP 中点。

        单次 QP 只在当前构型处线性化一次，关节顶到限位时容易卡住，
        因此每步迭代 iters 次（每次重新线性化，等价于带限位约束的牛顿法）。
        """
        import mink
        s = self._mink_solver(prefix)
        target_pos = np.asarray(target_pos, dtype=float)
        q0 = self.arm_q(prefix).copy()
        q_cur = q0
        for _ in range(iters):
            s["cfg"].update(self.data.qpos)
            offset = self.data.geom_xpos[s["gl"]] - self.tcp(prefix)
            if target_quat is None:
                s["task"].set_target(mink.SE3.from_translation(target_pos + offset))
            else:
                s["task"].set_target(mink.SE3(target_pos + offset,
                                              mink.SO3(np.asarray(target_quat))))
            # daqp 偶发不可行（关节限位区间与冻结约束冲突），逐级放宽后重试，
            # 仍不可行时回退到阻尼最小二乘 IK
            vel = None
            for mode in s["modes"]:
                try:
                    vel = mink.solve_ik(s["cfg"], [s["task"]], dt, solver="daqp",
                                        limits=s["limits"] if mode == "limits" else None,
                                        constraints=[s["freeze"]], damping=1e-4)
                except Exception:
                    continue
                if mode != s["modes"][0]:          # 把可行的模式提到最前，避免每次都失败一次
                    s["modes"].remove(mode)
                    s["modes"].insert(0, mode)
                break
            if vel is None:
                return self.arm_ik(prefix, target_pos, target_quat, iters=25)
            q = s["cfg"].integrate(vel, dt)
            q_cur = q[s["qadr"]].copy()
            self.data.qpos[s["qadr"]] = q_cur          # 临时用于重新线性化
            mujoco.mj_forward(self.model, self.data)
            if float(np.linalg.norm(self.tcp(prefix) - target_pos)) < 1e-3:
                break
        self.data.qpos[s["qadr"]] = q0                 # 恢复真实状态，不绕过动力学
        mujoco.mj_forward(self.model, self.data)
        return q_cur

    def arm_move(self, prefix, q, timeout=4.0, tol=0.05):
        """关节空间移动：直接给位置伺服目标，等关节实际到位。"""
        dt = self.model.opt.timestep
        q = np.asarray(q, dtype=float)
        for _ in range(int(timeout / dt)):
            self.arm_ctrl(prefix, q)
            self.step(1)
            if float(np.max(np.abs(self.arm_q(prefix) - q))) < tol:
                return True
        return False

    def arm_reach(self, prefix, target_pos, target_quat=None, timeout=8.0, tol=0.02,
                  max_rate=3.0, level=False, seeds="auto", open_dir=None):
        """闭环移动 TCP 到目标点：IK 给出目标关节角，位置伺服驱动机械臂。

        关节只通过执行器驱动（不再直接写 qpos），目标关节角的变化率限制在
        max_rate (rad/s)，避免伺服力矩饱和、夹着的方块被甩飞。

        位置 IK 有多个分支（joint2 正/负），从当前构型出发常常收敛到够不到目标
        的那一支（joint2 顶到限位，TCP 差 3~4 cm）。因此依次从「当前构型 →
        抓取预备构型 → 初始构型」出发重试；目标超出可达范围时 2 s 内无改善即
        提前放弃当前分支。
        """
        dt = self.model.opt.timestep
        step_max = max_rate * dt
        qadr = self.arm_qpos_adr(prefix)
        seed_list = (None, ARM_PREP, self.model.qpos0[qadr]) if seeds == "auto" else tuple(seeds)
        for seed in seed_list:
            if seed is not None:
                self.arm_move(prefix, seed)
            q_cmd = self.arm_q(prefix).copy()
            best, stale = np.inf, 0
            for _ in range(int(timeout / dt)):
                if self.ik == "mink" and not level:
                    q_ik = self.arm_ik_mink(prefix, target_pos, target_quat)
                else:
                    q_ik = self.arm_ik(prefix, target_pos, target_quat, iters=25,
                                       level=level, open_dir=open_dir)
                q_cmd = q_cmd + np.clip(q_ik - q_cmd, -step_max, step_max)
                self.arm_ctrl(prefix, q_cmd)
                self.step(1)
                dist = float(np.linalg.norm(self.tcp(prefix) - target_pos))
                if dist < tol:
                    return True
                if dist < best - 2e-4:
                    best, stale = dist, 0
                else:
                    stale += 1
                    if stale > int(2.0 / dt):
                        break
            self.ik_fallbacks += 1
        return False

    def arm_straight(self, prefix, target_pos, tol=0.006, level=False, step=0.01,
                     open_dir=None):
        """笛卡尔直线运动：从当前 TCP 沿直线移动到 target_pos。

        下探/抬起必须走直线：直接给一个更低的目标点时 IK 可能跳到另一个构型分支，
        机械臂会横扫过去把方块推走。沿直线逐段给路点可以保持构型连续。
        """
        target_pos = np.asarray(target_pos, dtype=float)
        start = self.tcp(prefix).copy()
        dist = float(np.linalg.norm(target_pos - start))
        n = max(1, int(np.ceil(dist / step)))
        for k in range(1, n + 1):
            wp = start + (target_pos - start) * (k / n)
            last = k == n
            if not self.arm_reach(prefix, wp, tol=tol if last else max(tol, 0.01),
                                  level=level, timeout=4.0 if not last else 8.0,
                                  seeds=(None,), open_dir=open_dir):
                return False
        return True

    def block_axis(self, block):
        """方块的水平棱边方向（夹爪开口方向应对齐它，避免正对棱把方块挤出去）。"""
        rot = self.data.xmat[self.body[block]].reshape(3, 3)
        axis = rot[:, 0] if abs(rot[2, 0]) < 0.5 else rot[:, 1]
        return axis[:2] / max(float(np.linalg.norm(axis[:2])), 1e-9)

    # ---------------- 抓取 / 放置 ----------------
    def pick(self, prefix, block, hover=0.10, down_offset=0.008, lift=0.07):
        """抓取：张开 → 悬停 → 下降 → 闭合夹爪 → 抬起。

        全程真实物理：方块靠指尖摩擦力夹住（指尖碰撞体与方块碰撞，摩擦 1.6），
        没有运动学跟随，也没有强制摆位。抬起后检查方块是否真的被带起来。
        """
        target = self.pos(block)
        open_dir = self.block_axis(block)
        self.gripper(prefix, GRIP_OPEN)
        self.step(300)
        # 悬停时把开口方向对齐方块棱边（5 维约束），下探只约束等高（4 维）——
        # 5 维约束下 IK 在低位够不到目标
        if not self.arm_reach(prefix, target + np.array([0, 0, hover]), level=True,
                              open_dir=open_dir):
            return False
        if not self.arm_straight(prefix, target + np.array([0, 0, down_offset]), tol=0.006,
                                 level=True):
            return False
        self.gripper(prefix, GRIP_CLOSE)
        self.step(600)
        if not self.arm_straight(prefix, target + np.array([0, 0, down_offset + lift]),
                                 level=True, open_dir=open_dir):
            return False
        self.step(200)
        lifted = self.pos(block)
        return bool(lifted[2] > target[2] + 0.03
                    and np.linalg.norm(lifted[:2] - target[:2]) < 0.04)

    def place(self, prefix, block, target_pos, hover=0.06, retries=2):
        """放置：把方块送到目标点上方 3 mm，松开夹爪让它自然落下。"""
        target_pos = np.asarray(target_pos, dtype=float)
        offset = self.tcp(prefix) - self.pos(block)       # 当前夹持偏移
        for _ in range(retries + 1):
            tcp_target = target_pos + offset
            open_dir = self.block_axis(block)
            ok_hover = self.arm_reach(prefix, tcp_target + np.array([0, 0, hover]),
                                      level=True, open_dir=open_dir)
            ok_down = ok_hover and self.arm_straight(prefix, tcp_target + np.array([0, 0, 0.003]),
                                                     tol=0.006, level=True)
            if ok_down:
                self.gripper(prefix, GRIP_OPEN)
                self.step(500)
                self.arm_straight(prefix, tcp_target + np.array([0, 0, hover]), level=True,
                                  open_dir=open_dir)
                self.step(200)
                return bool(np.linalg.norm(self.pos(block) - target_pos) < 0.04)
            self.arm_reach(prefix, self.tcp(prefix) + np.array([0, 0, 0.04]), level=True)
            offset = self.tcp(prefix) - self.pos(block)
        return False

    # ---------------- 导航 ----------------
    def _grid(self, blocked_circles, arm_car):
        nx = int(round((X_MAX - X_MIN) / RES))
        ny = int(round((Y_MAX - Y_MIN) / RES))
        free = np.ones((nx, ny), dtype=bool)
        xs = X_MIN + (np.arange(nx) + 0.5) * RES
        ys = Y_MIN + (np.arange(ny) + 0.5) * RES
        GX, GY = np.meshgrid(xs, ys, indexing="ij")
        boxes = list(self.fence_boxes) + (self.gate_boxes if arm_car else [])
        for centre, half in boxes:
            free &= ~((np.abs(GX - centre[0]) < half[0] + CAR_RADIUS) &
                      (np.abs(GY - centre[1]) < half[1] + CAR_RADIUS))
        for item in blocked_circles:
            c, r = item[0], item[1]
            # 第三个元素可指定该障碍的膨胀半径（方块在车侧时用半宽而不是外接圆）
            inflate = item[2] if len(item) > 2 else CAR_RADIUS
            free &= (GX - c[0]) ** 2 + (GY - c[1]) ** 2 > (r + inflate) ** 2
        return free, nx, ny

    def _to_cell(self, p):
        return (int(np.clip((p[0] - X_MIN) / RES, 0, 1e6)),
                int(np.clip((p[1] - Y_MIN) / RES, 0, 1e6)))

    def _to_world(self, cell):
        return np.array([X_MIN + (cell[0] + 0.5) * RES, Y_MIN + (cell[1] + 0.5) * RES])

    def plan(self, start, goal, blocked_circles=(), arm_car=False):
        """栅格 A*，返回世界坐标路径点（含终点）。"""
        free, nx, ny = self._grid(blocked_circles, arm_car)
        s, g = self._to_cell(start), self._to_cell(goal)
        free[s] = True
        for di in (-1, 0, 1):                  # 起点邻域也放开，允许车辆从膨胀区内驶出
            for dj in (-1, 0, 1):
                ci, cj = s[0] + di, s[1] + dj
                if 0 <= ci < nx and 0 <= cj < ny:
                    free[ci, cj] = True
        free[g] = True
        open_heap = [(0.0, s)]
        cost, came = {s: 0.0}, {s: None}
        nbrs = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
        while open_heap:
            _, cur = heapq.heappop(open_heap)
            if cur == g:
                break
            for dx, dy in nbrs:
                nxt = (cur[0] + dx, cur[1] + dy)
                if not (0 <= nxt[0] < nx and 0 <= nxt[1] < ny) or not free[nxt]:
                    continue
                step = np.hypot(dx, dy)
                new = cost[cur] + step
                if nxt not in cost or new < cost[nxt]:
                    cost[nxt] = new
                    came[nxt] = cur
                    h = np.hypot(nxt[0] - g[0], nxt[1] - g[1])
                    heapq.heappush(open_heap, (new + h, nxt))
        if g not in came:
            return None
        cells, cur = [], g
        while cur is not None:
            cells.append(cur)
            cur = came[cur]
        path = [self._to_world(c) for c in reversed(cells)]
        path[0] = np.asarray(start)[:2]
        path.append(np.asarray(goal)[:2])
        return self._smooth(path, free)

    def _line_free(self, free, p, q):
        n = max(2, int(np.linalg.norm(q - p) / (RES * 0.5)) + 1)
        for t in np.linspace(0.0, 1.0, n):
            i, j = self._to_cell(p + t * (q - p))
            if not free[i, j]:
                return False
        return True

    def _smooth(self, path, free):
        """视线简化（string pulling）：去掉 A* 栅格锯齿，只保留必须绕行的拐点。"""
        pts = [np.asarray(p, dtype=float)[:2] for p in path]
        out, i = [pts[0]], 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self._line_free(free, pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return out

    @staticmethod
    def _corners(path):
        """提取路径拐点（方向变化处），用于航点直线跟踪。"""
        pts = [np.asarray(p, dtype=float)[:2] for p in path]
        way = [pts[0]]
        for i in range(1, len(pts) - 1):
            d1, d2 = pts[i] - pts[i - 1], pts[i + 1] - pts[i]
            n1, n2 = float(np.linalg.norm(d1)), float(np.linalg.norm(d2))
            if n1 < 1e-6 or n2 < 1e-6:
                continue
            cross = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(cross) / (n1 * n2) > 0.05:
                way.append(pts[i])
        way.append(pts[-1])
        return way

    def _follow_mecanum(self, prefix, path, tol=0.04, v_max=0.30, w_max=1.6,
                        yaw_target=None):
        """麦克纳姆轮车的航点跟踪：保持朝向，把位置误差分解到车头/横向直接平移。

        带臂车不再需要原地掉头（差速车原地转向只有约 11°/s，还要反复精修），
        全程平移 + 缓慢对齐朝向。
        """
        dt = self.model.opt.timestep
        if yaw_target is None:
            yaw_target = self.yaw(prefix)
        for tgt in self._corners(path)[1:]:
            for _ in range(int(40.0 / dt)):
                pos = self.pos(f"{prefix}_base_link")[:2]
                err = tgt - pos
                dist = float(np.linalg.norm(err))
                if dist < tol:
                    break
                yaw = self.yaw(prefix)
                c, s = np.cos(yaw), np.sin(yaw)
                scale = min(1.0, max(0.15, dist / 0.15))
                v = float(np.clip(err[0] * c + err[1] * s, -v_max, v_max)) * scale
                vy = float(np.clip(-err[0] * s + err[1] * c, -v_max, v_max)) * scale
                d_yaw = (yaw_target - yaw + np.pi) % (2 * np.pi) - np.pi
                w = float(np.clip(2.0 * d_yaw, -w_max, w_max))
                self.set_wheels(prefix, v, w, vy=vy)
                self.step(1)
            self.stop(prefix)
            self.step(60)
        return float(np.linalg.norm(np.asarray(path[-1])[:2]
                                    - self.pos(f"{prefix}_base_link")[:2]))

    def refine_mecanum(self, prefix, goal, tol=0.015, rounds=3):
        """麦克纳姆轮车的位置精修：保持朝向平移逼近。"""
        dt = self.model.opt.timestep
        goal = np.asarray(goal, dtype=float)[:2]
        yaw_target = self.yaw(prefix)
        for _ in range(rounds):
            for _ in range(int(6.0 / dt)):
                pos = self.pos(f"{prefix}_base_link")[:2]
                err = goal - pos
                dist = float(np.linalg.norm(err))
                if dist < tol:
                    break
                yaw = self.yaw(prefix)
                c, s = np.cos(yaw), np.sin(yaw)
                self.set_wheels(prefix, float(np.clip(err[0] * c + err[1] * s, -0.06, 0.06)),
                                float(np.clip(2.0 * ((yaw_target - yaw + np.pi) % (2 * np.pi) - np.pi),
                                              -1.0, 1.0)),
                                vy=float(np.clip(-err[0] * s + err[1] * c, -0.06, 0.06)))
                self.step(1)
            self.stop(prefix)
            self.step(100)
            if float(np.linalg.norm(goal - self.pos(f"{prefix}_base_link")[:2])) < tol:
                break
        return float(np.linalg.norm(goal - self.pos(f"{prefix}_base_link")[:2]))

    def follow_waypoints(self, prefix, path, tol=0.04, v_max=0.20, w_max=1.6,
                         verbose=False):
        """航点跟踪：沿 A* 拐点逐段「原地对准 → 直线行驶」，不切弯。

        四轮差速车原地转向很慢（约 11°/s）且 pure pursuit 会切弯蹭围栏，
        因此这里对每个航点选择「前进」或「倒车」中夹角较小的一侧，
        避免不必要的 180° 掉头；直线段保持朝向，侧向误差用小幅转向补偿。
        """
        if prefix in self.mecanum:
            return self._follow_mecanum(prefix, path, tol=tol, v_max=max(v_max, 0.30),
                                        w_max=w_max)
        dt = self.model.opt.timestep
        for k, tgt in enumerate(self._corners(path)[1:]):
            t0 = self.data.time
            for _ in range(int(40.0 / dt)):
                pos = self.pos(f"{prefix}_base_link")[:2]
                err = tgt - pos
                dist = float(np.linalg.norm(err))
                if dist < tol:
                    break
                heading = np.arctan2(err[1], err[0])
                yaw = self.yaw(prefix)
                d_fwd = (heading - yaw + np.pi) % (2 * np.pi) - np.pi
                d_back = (heading + np.pi - yaw + np.pi) % (2 * np.pi) - np.pi
                if abs(d_fwd) <= abs(d_back):
                    sign, d_yaw = 1.0, d_fwd
                else:
                    sign, d_yaw = -1.0, d_back
                if abs(d_yaw) > 0.15:
                    self.set_wheels(prefix, 0.0, float(np.clip(2.5 * d_yaw, -w_max, w_max)))
                else:
                    self.set_wheels(prefix, sign * min(v_max, max(0.04, 1.0 * dist)),
                                    float(np.clip(2.0 * d_yaw, -0.6, 0.6)))
                self.step(1)
            self.stop(prefix)
            self.step(60)
            if verbose:
                print(f"    wp{k} -> {np.round(tgt, 3)}  {self.data.time - t0:.1f}s "
                      f"err={np.linalg.norm(tgt - self.pos(f'{prefix}_base_link')[:2]) * 1000:.0f}mm",
                      flush=True)
        return float(np.linalg.norm(np.asarray(path[-1])[:2]
                                    - self.pos(f"{prefix}_base_link")[:2]))

    def refine(self, prefix, goal, final_yaw=None, tol=0.015, rounds=6):
        """到位后精修：先原地对齐朝向，再慢速直线逼近目标点（交替进行）。"""
        dt = self.model.opt.timestep
        goal = np.asarray(goal, dtype=float)[:2]
        for _ in range(rounds):
            if final_yaw is not None:
                for _ in range(int(15.0 / dt)):
                    d_yaw = (final_yaw - self.yaw(prefix) + np.pi) % (2 * np.pi) - np.pi
                    if abs(d_yaw) < 0.04:
                        break
                    self.set_wheels(prefix, 0.0, float(np.clip(2.5 * d_yaw, -3.0, 3.0)))
                    self.step(1)
                self.stop(prefix)
                self.step(100)
            for _ in range(int(10.0 / dt)):
                pos = self.pos(f"{prefix}_base_link")[:2]
                err = goal - pos
                dist = float(np.linalg.norm(err))
                if dist < tol:
                    break
                heading = np.arctan2(err[1], err[0])
                d_yaw = (heading - self.yaw(prefix) + np.pi) % (2 * np.pi) - np.pi
                if abs(d_yaw) > 0.35:
                    self.set_wheels(prefix, 0.0, float(np.clip(2.5 * d_yaw, -3.0, 3.0)))
                else:
                    self.set_wheels(prefix, min(0.05, 0.8 * dist),
                                    float(np.clip(1.5 * d_yaw, -1.0, 1.0)))
                self.step(1)
            self.stop(prefix)
            self.step(100)
            if float(np.linalg.norm(goal - self.pos(f"{prefix}_base_link")[:2])) < tol:
                break
        return float(np.linalg.norm(goal - self.pos(f"{prefix}_base_link")[:2]))

    def _align(self, prefix, final_yaw, timeout=25.0, tol=0.03):
        """纯原地转向对齐朝向。"""
        dt = self.model.opt.timestep
        for _ in range(int(timeout / dt)):
            d_yaw = (final_yaw - self.yaw(prefix) + np.pi) % (2 * np.pi) - np.pi
            if abs(d_yaw) < tol:
                break
            self.set_wheels(prefix, 0.0, float(np.clip(2.5 * d_yaw, -3.0, 3.0)))
            self.step(1)
        self.stop(prefix)
        self.step(150)

    def _straight(self, prefix, goal, final_yaw, tol=0.015, timeout=20.0):
        """保持朝向沿车头方向前进/后退逼近目标点，侧向误差用小幅转向补偿。"""
        dt = self.model.opt.timestep
        goal = np.asarray(goal, dtype=float)[:2]
        for _ in range(int(timeout / dt)):
            pos = self.pos(f"{prefix}_base_link")[:2]
            err = goal - pos
            if float(np.linalg.norm(err)) < tol:
                break
            yaw = self.yaw(prefix)
            fwd = np.array([np.cos(yaw), np.sin(yaw)])
            left = np.array([-np.sin(yaw), np.cos(yaw)])
            along = float(err @ fwd)
            lateral = float(err @ left)
            d_yaw = (final_yaw - yaw + np.pi) % (2 * np.pi) - np.pi
            v = float(np.clip(0.8 * along, -0.05, 0.05))
            w = float(np.clip(2.0 * d_yaw + np.clip(3.0 * lateral, -0.4, 0.4), -1.5, 1.5))
            self.set_wheels(prefix, v, w)
            self.step(1)
        self.stop(prefix)
        self.step(200)
        return float(np.linalg.norm(goal - self.pos(f"{prefix}_base_link")[:2]))

    def navigate(self, prefix, goal_xy, arm_car=False, blocked_circles=(), final_yaw=None,
                 tol=0.015, avoid_blocks=True, verbose=False):
        """规划并跟踪到目标点。默认把方块与另外两辆车当作障碍。

        跟踪统一用航点直线跟踪（follow_waypoints）：四轮差速车原地转向只有约
        11°/s，pure pursuit 切弯时容易蹭围栏。指定 final_yaw 时采用「预备位 →
        对齐朝向 → 保持朝向直线逼近」；否则用 refine 做位置精修。
        """
        obstacles = list(blocked_circles)
        start = self.pos(f"{prefix}_base_link")[:2]
        if avoid_blocks:
            for b in ("block_red", "block_green", "block_blue"):
                bp = self.pos(b)
                # 已经装在本车货盘上的方块不作为障碍
                if bp[2] > 0.15 and np.linalg.norm(bp[:2] - start) < 0.25:
                    continue
                # 方块在车侧抓取/放置，膨胀取 0.11 m（车体半宽）而不是外接圆 0.16 m
                obstacles.append((bp[:2], 0.02, 0.11))
            for other in ("carrier", "armA", "armB"):
                if other != prefix:
                    # 车体碰撞盒半宽 0.07 m；交接时两车并排（中心距约 0.22 m），
                    # 膨胀取 0.13 m（合计 0.20 m）而不是外接圆 0.16 m，停靠位才不会被判为障碍
                    obstacles.append((self.pos(f"{other}_base_link")[:2], 0.07, 0.13))
        # 停靠位通常紧贴方块（抓取/放置需要），因此忽略目标点附近的方块障碍；
        # 其它车辆始终作为障碍，避免穿车
        goal = np.asarray(goal_xy, dtype=float)[:2]
        obstacles = [o for o in obstacles
                     if not (o[1] < 0.05 and np.linalg.norm(o[0] - goal) < 0.45)]

        v_max = 0.20 if prefix in self.gentle else 0.30
        if prefix in self.mecanum:
            # 麦克纳姆轮车：全程平移，朝向单独对齐（不需要预备位 + 直线逼近）
            path = self.plan(start, goal, obstacles, arm_car)
            if path is None:
                raise RuntimeError(f"no path for {prefix} -> {goal_xy}")
            self._follow_mecanum(prefix, path, v_max=max(v_max, 0.30), yaw_target=final_yaw)
            err = self.refine_mecanum(prefix, goal, tol)
            return err, path
        if final_yaw is not None:
            # 「预备位 → 对齐朝向 → 保持朝向直线逼近」：两车并排交接时轮子外接半径
            # 有 0.18 m，必须先在远处把车体摆平行再贴近，否则轮子会互相顶翻。
            direction = np.array([np.cos(final_yaw), np.sin(final_yaw)])
            err = float("inf")
            for ap in (0.30, 0.22):
                pre = goal - ap * direction
                path = self.plan(start, pre, obstacles, arm_car)
                if path is None:
                    if verbose:
                        print(f"    ap={ap}: pre={np.round(pre, 3)} 无路径", flush=True)
                    continue
                self.follow_waypoints(prefix, path, v_max=v_max)
                if verbose:
                    print(f"    ap={ap}: 航点后 pos={np.round(self.pos(f'{prefix}_base_link')[:2], 3)} "
                          f"yaw={np.degrees(self.yaw(prefix)):.0f}°", flush=True)
                self._align(prefix, final_yaw, tol=0.10)
                if verbose:
                    print(f"    ap={ap}: 对齐后 pos={np.round(self.pos(f'{prefix}_base_link')[:2], 3)} "
                          f"yaw={np.degrees(self.yaw(prefix)):.0f}°", flush=True)
                err = self._straight(prefix, goal, final_yaw, tol)
                if verbose:
                    print(f"    ap={ap}: 直线后 err={err * 1000:.0f} mm "
                          f"pos={np.round(self.pos(f'{prefix}_base_link')[:2], 3)} "
                          f"yaw={np.degrees(self.yaw(prefix)):.0f}°", flush=True)
                if err < max(tol, 0.03):
                    return err, path
            return err, path
        path = self.plan(start, goal, obstacles, arm_car)
        if path is None:
            raise RuntimeError(f"no path for {prefix} -> {goal_xy}")
        self.follow_waypoints(prefix, path, v_max=v_max)
        err = self.refine(prefix, goal, None, tol=tol)
        return err, path
