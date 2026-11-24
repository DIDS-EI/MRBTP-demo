"""已执行轨迹的只读可视化；不运行控制器，不推进物理仿真。"""
from pathlib import Path
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import math
import sys
import textwrap

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
BASE = ROOT / "baseline"
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(ROOT))

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

TASKS = ("og_fetch_go2", "og_spot_fetch", "og_fetch_x2", "og_triple_franka")
FPS = 25
SAMPLE_DT = .02
SIZE = (1280, 720)
MAIN = (872, 552)
DETAIL = (372, 278)
BG = (15, 23, 33)
FG = (229, 236, 243)
MUTED = (151, 168, 184)
ACCENT = (78, 209, 184)
CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


@contextmanager
def render_lock(out):
    # 不删除锁文件，避免另一个进程锁住旧 inode 后形成并发写入。
    with (out / ".render.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"已有渲染进程持锁：{out / '.render.lock'}") from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def frame_indices(count):
    indices = list(range(0, count, 2))
    # 末态即使落在奇数采样点也保留，尤其不能丢失 failure 末帧。
    if indices and indices[-1] != count - 1:
        indices.append(count - 1)
    return indices


def representative_indices(times, trace, count):
    n = len(times)
    selected = {0, n - 1}
    if count == 3:
        carrier = [entry["time"] for entry in trace
                   if str(entry.get("action", "")).startswith(("WalkLoaded", "FlyLoaded"))]
        middle = carrier[len(carrier) // 2] if carrier else times[n // 2]
        selected.add(int(np.clip(np.searchsorted(times, middle), 0, n - 1)))
    else:
        # 优先保留动作转换；剩余位置均匀取样，同时始终保留首尾。
        previous = None
        changes = []
        for entry in trace:
            action = entry.get("action")
            if action and action != previous:
                changes.append(int(np.clip(np.searchsorted(times, entry["time"]), 0, n - 1)))
            previous = action
        for index in changes:
            if len(selected) < count:
                selected.add(index)
    for index in np.linspace(0, n - 1, min(n, count), dtype=int):
        if len(selected) < count:
            selected.add(int(index))
    return sorted(selected)


def load_recording(out, model):
    names = ("scene.xml", "trajectory.npz", "bt_trace.json", "result.json")
    paths = [out / name for name in names]
    if not all(path.is_file() for path in paths):
        raise RuntimeError("轨迹文件组尚未写完；请等待 scene/trajectory/bt_trace/result 全部就绪")
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in paths}
    hashes = {p.name: sha256(p) for p in paths}
    with np.load(out / "trajectory.npz", allow_pickle=False) as archive:
        arrays = {name: np.array(archive[name], copy=True) for name in ("time", "qpos", "qvel", "ctrl")}
    trace = json.loads((out / "bt_trace.json").read_text())
    result = json.loads((out / "result.json").read_text())
    if before != {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in paths}:
        raise RuntimeError("源文件仍在更新；拒绝混合不同次仿真的轨迹")
    times = arrays["time"]
    if times.ndim != 1 or not len(times):
        raise ValueError("trajectory.time 必须为非空一维数组")
    for name, width in (("qpos", model.nq), ("qvel", model.nv), ("ctrl", model.nu)):
        if arrays[name].shape != (len(times), width):
            raise ValueError(f"trajectory.{name} 与 scene.xml 维度不一致")
    if not all(np.isfinite(array).all() for array in arrays.values()):
        raise ValueError("轨迹存在非有限值")
    intervals = np.diff(times)
    # 失败可以发生在最后一个控制周期内部：保留不足 20ms 的末采样。
    # 正常区间仍严格要求 20ms，不能把缺帧或不规则轨迹快进成 25fps。
    if len(intervals) and (not np.allclose(intervals[:-1], SAMPLE_DT, rtol=0, atol=2e-6)
                           or not 0. <= intervals[-1] <= SAMPLE_DT + 2e-6):
        raise ValueError("轨迹除终止采样外不是 0.02s 等间隔；拒绝以 25fps 产生错误播放速度")
    if not isinstance(trace, list) or not trace:
        raise ValueError("BT trace 必须为非空列表")
    trace_times = np.array([float(entry["time"]) for entry in trace])
    if not np.isfinite(trace_times).all() or np.any(np.diff(trace_times) < 0):
        raise ValueError("BT trace 时间无效或未排序")
    if not all(isinstance(entry.get("trees", {}), dict) for entry in trace):
        raise ValueError("BT trace trees 必须为 robot:status 字典")
    if trace_times[0] > times[0] + 1e-6 or trace_times[-1] < times[-1] - SAMPLE_DT - 1e-6:
        raise ValueError("BT trace 与轨迹时间范围不一致")
    if abs(float(result["sim_time"]) - times[-1]) > SAMPLE_DT + 1e-6:
        raise ValueError("result.sim_time 与轨迹末态不一致")
    for array in arrays.values():
        array.flags.writeable = False
    return arrays, trace, result, hashes


def font(size):
    for name in ("/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def ascii_text(value):
    return str(value if value is not None else "--").encode("ascii", "replace").decode("ascii")


class ReplayView:
    def __init__(self, model, data, spec, arrays, trace, result):
        self.model, self.data, self.spec = model, data, spec
        self.arrays, self.trace, self.result = arrays, trace, result
        self.static = arrays is None
        self.trace_times = np.array([entry["time"] for entry in trace])
        self.robot_kinds = {robot["id"]: robot["kind"] for robot in spec["robots"]}
        self.hidden = set()
        self.robot_geoms = {}
        for robot, kind in self.robot_kinds.items():
            ids = [g for g in range(model.ngeom)
                   if (model.body(int(model.geom_bodyid[g])).name or "").startswith(robot + "_")]
            if kind == "fetch":
                visual_bodies = {int(model.geom_bodyid[g]) for g in ids
                                 if "_visual" in (model.geom(g).name or "")
                                 and model.geom_contype[g] == 0 and model.geom_conaffinity[g] == 0
                                 and model.geom_rgba[g, 3] > 0}
                self.hidden.update(g for g in ids if model.geom_group[g] == 3
                                   and int(model.geom_bodyid[g]) in visual_bodies
                                   and "collision" in (model.geom(g).name or "")
                                   and (model.geom_contype[g] or model.geom_conaffinity[g]))
            elif kind in ('go2','spot','drone'):
                # Standard Menagerie visual/collision layers overlap. Suppress
                # only proxies whose body has an actual visible mesh; retain
                # every visual, tray and any body without a visual counterpart.
                visual_bodies={int(model.geom_bodyid[g]) for g in ids
                               if model.geom_group[g]==2 and model.geom_rgba[g,3]>0
                               and model.geom_contype[g]==0 and model.geom_conaffinity[g]==0}
                self.hidden.update(g for g in ids if model.geom_group[g]==3
                                   and int(model.geom_bodyid[g]) in visual_bodies)
            elif kind == 'panda':
                # Menagerie panda collision meshes are group 3 proxies; the
                # visible meshes are group 2. Hide every group-3 proxy.
                self.hidden.update(g for g in ids if model.geom_group[g] == 3)
            self.robot_geoms[robot] = [g for g in ids if g not in self.hidden]
        self.scene_geoms = sorted(set(g for ids in self.robot_geoms.values() for g in ids)
                                  | {g for g in range(model.ngeom)
                                     if (model.geom(g).name or "").startswith(("object_", "station_", "pad_", "obstacle_", "walkway", "restaurant_"))})
        self.options = mujoco.MjvOption()
        self.options.geomgroup[:] = 1
        self.options.sitegroup[:] = 0
        self.fonts = {s: font(s) for s in (13, 15, 16, 18, 24, 28)}
        self.main_camera = mujoco.MjvCamera()
        self.close_camera = mujoco.MjvCamera()
        self._resources = ExitStack()
        try:
            self.main_renderer = mujoco.Renderer(model, height=MAIN[1], width=MAIN[0])
            self._resources.callback(self.main_renderer.close)
            self.detail_renderer = mujoco.Renderer(model, height=DETAIL[1], width=DETAIL[0])
            self._resources.callback(self.detail_renderer.close)
            states = [0] if self.static else representative_indices(arrays["time"], trace, 3)
            clouds = []
            for index in states:
                self.set_state(index)
                clouds.append(self.vertices(self.scene_geoms))
            points = np.concatenate(clouds)
            low, high = points.min(axis=0), points.max(axis=0)
            low[2] = min(0., low[2])
            # 相机拟合完整原尺寸机器人和地面，不缩放模型，不裁掉足部。
            bounds = (low + high) / 2 + CORNERS * (high - low) / 2
            self.fit(self.main_camera, bounds.mean(axis=0), bounds, MAIN,
                     270. if spec["kind"] == "panda" else 90.,
                     -48. if spec["kind"] == "panda" else -58. if spec["kind"] == "drone" else -55., .90)
            self.main_bounds = (low, high)
        except BaseException:
            self.close()
            raise

    def close(self):
        self._resources.close()

    def set_state(self, index):
        if not self.static:
            # 仅写独立的渲染 MjData。ctrl 仅复现记录，不用于闭环控制。
            mujoco.mj_resetData(self.model, self.data)
            self.data.qpos[:] = self.arrays["qpos"][index]
            self.data.qvel[:] = self.arrays["qvel"][index]
            self.data.ctrl[:] = self.arrays["ctrl"][index]
            self.data.time = float(self.arrays["time"][index])
        # 只更新渲染所需派生量；没有 mj_step、控制器或物理积分。
        mujoco.mj_forward(self.model, self.data)

    def entry(self):
        if self.static:
            return {"action": "STATIC INITIALIZATION", "phase": "not executed", "robot": None, "trees": {}}
        index = int(np.searchsorted(self.trace_times, self.data.time + 1e-9, side="right")) - 1
        return self.trace[index] if index >= 0 else {"trees": {}}

    def vertices(self, ids):
        points = []
        for g in ids:
            if self.model.geom_type[g] == mujoco.mjtGeom.mjGEOM_PLANE:
                continue
            box = self.model.geom_aabb[g]
            local = box[:3] + CORNERS * box[3:]
            points.append(local @ self.data.geom_xmat[g].reshape(3, 3).T + self.data.geom_xpos[g])
        return np.concatenate(points)

    @staticmethod
    def fit(camera, center, points, size, azimuth, elevation, fill=.86):
        camera.type = mujoco.mjtCamera.mjCAMERA_FREE
        camera.lookat[:] = center
        camera.azimuth, camera.elevation = azimuth, elevation
        az, el = np.radians([azimuth, elevation])
        forward = np.array([np.cos(az) * np.cos(el), np.sin(az) * np.cos(el), np.sin(el)])
        right = np.array([np.sin(az), -np.cos(az), 0.])
        up = np.cross(right, forward)
        delta = points - center
        # 默认 MuJoCo 自由相机垂直 FOV 为 45 度；调用方保证匹配 model.vis。
        tan_y = math.tan(math.radians(45.) / 2) * fill
        tan_x = tan_y * size[0] / size[1]
        needed = np.maximum(np.abs(delta @ right) / tan_x, np.abs(delta @ up) / tan_y) - delta @ forward
        camera.distance = max(.45, float(needed.max()) + .06)
        return center - forward * camera.distance

    def focus(self, entry):
        active = entry.get("robot")
        if active not in self.robot_kinds:
            active = (self.spec["robots"][0]["id"] if self.static else self.spec.get("carrier", self.spec["robots"][0]["id"]))
        kind = self.robot_kinds[active]
        obj = self.spec["objects"][0]["id"]
        cargo = self.data.xpos[self.model.body("object_" + obj).id].copy()
        if kind in ("fetch", "panda"):
            tcp = self.data.site_xpos[self.model.site(active + "_tcp").id].copy()
            center = (tcp + cargo) / 2
            points = np.concatenate([tcp + CORNERS * .14, cargo + CORNERS * .12])
            elevation = -55. if self.spec["kind"] == "drone" else -45.
        else:
            site_name = active + ("_tray_center" if kind == "drone" else "_tray_top")
            tray = self.data.site_xpos[self.model.site(site_name).id].copy()
            center = (tray + cargo) / 2 if np.linalg.norm(tray - cargo) < .4 else tray
            points = self.vertices(self.robot_geoms[active])
            # 行走近景包含全部腿和足底，不把身体裁成只见托盘的特写。
            floor = points.copy()
            floor[:, 2] = min(0., float(points[:, 2].min()))
            points = np.concatenate([points, floor, center + CORNERS * .10])
            elevation = -55. if kind == "drone" else -32.
        best = None
        for azimuth in ((270., 250., 290., 230., 310.) if kind == 'panda'
                        else (90., 70., 110., 50., 130.)):
            eye = self.fit(self.close_camera, center, points, DETAIL, azimuth, elevation, .84)
            direction = center - eye
            blocked = 0
            # 只改变相机，用其他机器人的可视包围盒检查视线遮挡。
            for other, ids in self.robot_geoms.items():
                if other == active:
                    continue
                vertices = self.vertices(ids)
                low, high = vertices.min(axis=0), vertices.max(axis=0)
                start, end = 0., .96
                for axis in range(3):
                    if abs(direction[axis]) < 1e-9:
                        if not low[axis] <= eye[axis] <= high[axis]:
                            end = -1.
                            break
                    else:
                        near, far = sorted(((low[axis] - eye[axis]) / direction[axis],
                                            (high[axis] - eye[axis]) / direction[axis]))
                        start, end = max(start, near), min(end, far)
                blocked += int(start <= end)
            score = blocked * 100 + abs(azimuth - (270. if kind == 'panda' else 90.)) / 100
            if best is None or score < best[0]:
                best = (score, azimuth)
        self.fit(self.close_camera, center, points, DETAIL, best[1], elevation, .84)
        return active

    def render_camera(self, renderer, camera):
        renderer.update_scene(self.data, camera=camera, scene_option=self.options)
        # 仅隐藏 mjvScene 中有对应外观的碰撞调试代理；model、物理碰撞均不修改。
        for geom in renderer.scene.geoms[:renderer.scene.ngeom]:
            if geom.objtype == mujoco.mjtObj.mjOBJ_GEOM and geom.objid in self.hidden:
                geom.rgba[3] = 0.
        return Image.fromarray(renderer.render())

    def image(self, index):
        self.set_state(index)
        entry = self.entry()
        active = self.focus(entry)
        # 末态跌倒或移出初始包围盒也不能被裁掉；只允许适度扩大总览。
        points = self.vertices(self.scene_geoms)
        low = np.minimum(self.main_bounds[0], points.min(axis=0))
        high = np.maximum(self.main_bounds[1], points.max(axis=0))
        bounds = (low + high) / 2 + CORNERS * (high - low) / 2
        self.fit(self.main_camera, bounds.mean(axis=0), bounds, MAIN,
                 270. if self.spec['kind'] == 'panda' else 90.,
                 -48. if self.spec['kind'] == 'panda' else -58. if self.spec['kind'] == 'drone' else -55., .90)
        image = Image.new("RGB", SIZE, BG)
        image.paste(self.render_camera(self.main_renderer, self.main_camera), (12, 106))
        image.paste(self.render_camera(self.detail_renderer, self.close_camera), (896, 106))
        draw = ImageDraw.Draw(image)

        def text(x, y, value, size=16, color=FG):
            draw.text((x, y), ascii_text(value), font=self.fonts[size], fill=color)

        def wrapped(value, width, rows):
            lines = textwrap.wrap(ascii_text(value), width=width, break_long_words=True) or ["--"]
            if len(lines) > rows:
                lines = lines[:rows]
                lines[-1] = lines[-1][:-3] + "..."
            return lines

        text(16, 12, self.spec["id"], 28)
        text(285, 17, "PHYSICS TRAJECTORY", 24, ACCENT)
        text(1010, 16, f"SIM {self.data.time:8.2f} s", 24)
        subtitle = "STATIC PREVIEW / NOT EXECUTED" if self.static else "RECORDED STATES / 1x REAL TIME / 25 FPS"
        text(17, 51, subtitle, 15, MUTED)
        text(16, 82, "OVERVIEW / ORIGINAL ROBOT SCALE", 15, MUTED)
        text(902, 82, "DETAIL / " + active.upper(), 15, MUTED)
        text(902, 397, "RECORDED CONTROL + BT", 18, ACCENT)
        # FAILURE while idle means physical preconditions are not ready.
        # Preserve actual tree status; explain it instead of renaming to SUCCESS.
        text(902, 428, "ACTIVE  " + (entry.get("robot") or "--"), 16)
        for row, line in enumerate(wrapped(entry.get("action"), 43, 2)):
            text(902, 454 + row * 19, line, 15)
        for row, line in enumerate(wrapped("PHASE  " + ascii_text(entry.get("phase")), 43, 2)):
            text(902, 498 + row * 18, line, 15, MUTED)
        draw.line((902, 541, 1260, 541), fill=(51, 67, 81))
        for row, robot in enumerate(self.robot_kinds):
            status = ascii_text(entry.get("trees", {}).get(robot, "NOT RECORDED"))
            color = (244, 126, 118) if "FAIL" in status.upper() else ACCENT if "SUCCESS" in status.upper() else FG
            text(902, 552 + row * 28, robot, 16)
            text(1044, 552 + row * 28, (status+' (waiting)' if status=='FAILURE' and self.result.get('success') else status)[:26], 15, color)
        if self.static:
            text(902, 649, "NO TRAJECTORY / NO RESULT", 15, MUTED)
        else:
            end = index == len(self.arrays["time"]) - 1
            outcome = "SUCCESS" if self.result.get("success") else "FAILURE"
            color = ACCENT if self.result.get("success") else (244, 126, 118)
            text(902, 649, ("FINAL " if end else "RECORDED RUN: ") + outcome, 16, color)
            if end and not self.result.get("success"):
                draw.rectangle((22, 594, 874, 648), fill=BG)
                for row, line in enumerate(wrapped("FAILURE: " + ascii_text(self.result.get("failure_reason")), 104, 2)):
                    text(30, 601 + row * 20, line, 15, color)
        text(16, 680, "Visualization only: recorded qpos/qvel/ctrl + mj_forward; no control, no physics stepping.", 15, MUTED)
        return image


def contact_sheet(images, path, repeat_to_six=False):
    cells = list(images)
    if repeat_to_six and len(cells) < 6:
        cells = (cells * math.ceil(6 / len(cells)))[:6]
    columns = min(3, len(cells))
    rows = math.ceil(len(cells) / columns)
    sheet = Image.new("RGB", (640 * columns, 360 * rows), BG)
    for index, image in enumerate(cells):
        sheet.paste(image.resize((640, 360), Image.Resampling.LANCZOS),
                    ((index % columns) * 640, (index // columns) * 360))
    sheet.save(path, quality=94)


def run(task, video=False):
    out = ROOT / "outputs" / task
    out.mkdir(parents=True, exist_ok=True)
    with render_lock(out), ExitStack() as resources:
        from backends.mujoco_hetero.scene import initialize
        from runtime import assemble, load_task
        spec, _xml, _prov = assemble(load_task(task))
        trajectory = out / "trajectory.npz"
        static = not trajectory.is_file()
        if video and static:
            raise RuntimeError("没有已执行 trajectory.npz；禁止以初始化场景冒充真实轨迹视频")
        # 若已有旧轨迹但真实仿真正在重写，拒绝录制混合源文件。
        run_lock = out / ".run.lock"
        if not static and run_lock.exists():
            source_lock = resources.enter_context(run_lock.open("r"))
            try:
                fcntl.flock(source_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("真实仿真仍持有 .run.lock；等待结束后再回放已有轨迹") from exc
        if static:
            model = mujoco.MjModel.from_xml_string(_xml)
            data = initialize(model, spec)
            arrays, trace, result, hashes = None, [], {}, {}
        else:
            model = mujoco.MjModel.from_xml_path(str(out / "scene.xml"))
            data = mujoco.MjData(model)
            arrays, trace, result, hashes = load_recording(out, model)
            if result.get("task") != task:
                raise ValueError("result.task 与 --task 不一致")
            plan_path=out/'task_and_actions.json'
            if plan_path.is_file():
                spec=json.loads(plan_path.read_text())['scenario']
            mismatches=[name for name,digest in result.get('source_sha256',{}).items()
                        if sha256(ROOT/name)!=digest]
            if mismatches:
                raise RuntimeError('源代码已经改变，必须先重跑真实仿真：'+repr(mismatches))
        if not math.isclose(float(model.vis.global_.fovy), 45., abs_tol=1e-6):
            raise ValueError("本渲染相机要求场景默认 45 度垂直 FOV")
        view = ReplayView(model, data, spec, arrays, trace, result)
        resources.callback(view.close)
        if not video:
            picks = [0] if static else representative_indices(arrays["time"], trace, 3)
            images = [view.image(index) for index in picks]
            # preview.png 只展示一张原分辨率画面；contact_sheet 保留三个代表态。
            images[len(images) // 2].save(out / "preview.png")
            contact_sheet(images, out / "contact_sheet.jpg")
            view.close()
            print(json.dumps({"task": task, "mode": "static_preview_not_executed" if static else "trajectory_preview",
                              "rendered_states": len(picks), "indices": picks,
                              "hidden_visualized_collision_proxies": len(view.hidden), "preview": str(out / "preview.png")}, ensure_ascii=False))
            return
        import imageio.v2 as imageio
        indices = frame_indices(len(arrays["time"]))
        picks = representative_indices(arrays["time"][indices], trace, min(9, len(indices)))
        pick_frames = set(picks)
        images = []
        writer = imageio.get_writer(str(out / "video.mp4"), format="FFMPEG", mode="I", fps=FPS,
                                    codec="libx264", quality=8, macro_block_size=1,
                                    ffmpeg_log_level="error", output_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"])
        try:
            for number, index in enumerate(indices):
                image = view.image(index)
                writer.append_data(np.asarray(image))
                if number % 250 == 0:
                    print(f'{task}: rendered {number}/{len(indices)} frames', flush=True)
                if number in pick_frames:
                    images.append(image)
                if number == picks[len(picks) // 2]:
                    image.save(out / "preview.png")
        finally:
            try:
                view.close()
            finally:
                writer.close()
        # 必须关闭 renderer 和 ffmpeg，再完整解码计数，而非只相信容器声明。
        reader = imageio.get_reader(str(out / "video.mp4"), format="FFMPEG")
        try:
            decoded = reader.count_frames()
            encoded_info = reader.get_meta_data()
        finally:
            reader.close()
        if decoded != len(indices) or not math.isclose(float(encoded_info["fps"]), FPS, abs_tol=.01):
            raise RuntimeError(f"视频核对失败：decoded={decoded}, expected={len(indices)}, fps={encoded_info.get('fps')}")
        if tuple(encoded_info["size"]) != SIZE:
            raise RuntimeError(f"视频分辨率错误：{encoded_info['size']}")
        if hashes != {name: sha256(out / name) for name in hashes}:
            raise RuntimeError("源轨迹文件在渲染期间改变；不签发完成元数据")
        contact_sheet(images, out / "contact_sheet.jpg", repeat_to_six=True)
        duration = len(indices) / FPS
        metadata = {
            "task": task, "mode": "recorded_physics_trajectory_visualization", "frames": int(decoded),
            "duration": duration, "fps": FPS, "width": SIZE[0], "height": SIZE[1],
            "source": str(trajectory), "trajectory_sha256": hashes["trajectory.npz"], "source_sha256": hashes,
            "source_samples": len(arrays["time"]), "source_sample_period": SAMPLE_DT,
            "source_start_time": float(arrays["time"][0]), "source_end_time": float(arrays["time"][-1]),
            "source_duration": float(arrays["time"][-1] - arrays["time"][0]),
            "sampling_stride": 2, "playback_speed": 1.0, "last_sample_included": True,
            "terminal_frame_appended": len(arrays["time"]) % 2 == 0,
            "duration_note": "CFR 25fps; every second 20ms sample, with the final state always retained; terminal hold/rounding <= 40ms.",
            "physics_stepping": False, "controller_execution": False,
            "replay_method": "Independent MjData: restore recorded time/qpos/qvel/ctrl; mj_forward for rendering only.",
            "contacts_note": "Contact geometry is visualized; forward-derived forces are not claimed to reproduce recorded solver forces.",
            "contact_sheet_source_indices": [indices[index] for index in picks],
            "contact_sheet_repeated_if_fewer_than_six": len(picks) < 6,
            "hidden_collision_proxy_ids": sorted(view.hidden),
            "visibility_policy": "Only collision proxies with same-body visual counterparts hidden in mjvScene; no physics or visual meshes removed", 
            "result_success": result.get("success"), "failure_reason": result.get("failure_reason"),
            "verification": {"decoded_count_frames": int(decoded), "encoded_duration": encoded_info.get("duration"),
                             "source_hashes_unchanged": True, "renderer_and_encoder_closed_before_decode": True},
        }
        (out / "video_metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps({"task": task, "frames": decoded, "duration": duration, "video": str(out / "video.mp4")}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="只读可视化已执行物理轨迹；不控制机器人、不推进仿真")
    parser.add_argument("--task", required=True, choices=TASKS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview-only", action="store_true", help="已有轨迹只渲三个代表态，否则只渲一帧静态初始化")
    mode.add_argument("--video", action="store_true", help="完整轨迹，间隔两采样帧，25fps，不跳过失败")
    args = parser.parse_args()
    try:
        run(args.task, video=args.video)
    except (RuntimeError, ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"渲染失败：{exc}\n")


if __name__ == "__main__":
    main()
