"""独立、只读的仿真时钟录像；不推进物理，不 tick 行为树。"""
from pathlib import Path
import math
import warnings

import imageio.v2 as imageio
import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont


class PhysicsRecorder:
    """用 capture() 观察当前状态，用 close() 结束流式 MP4。

    输出为 1600x900。首个 capture 的 sim_time 是录像原点，此后按
    origin + n/fps 采样；正常每 0.02 秒调用时，25 fps 精确对齐。
    漏调用时以前一张已观察的画面补足时间，不插值、不快进；时钟回退报错。
    尾帧有一个帧周期以内的常规视频量化误差。必须在仿真线程步进之间调用。

    video_path 是 Path，frame_count 是已写帧数。keyframes 是元数据字典列表，
    含 frame_index、sample_time、sim_time、robot、phase、object、src、dst、
    bt_status；不含视频像素。内部仅保留每机器人每重点阶段的一张缩略图。
    支持 with；close 可重复调用。没有 capture 时 close 仅释放资源。
    """

    WIDTH, HEIGHT = 1600, 900
    OVERVIEW_SIZE = (1008, 720)
    DETAIL_SIZE = (528, 300)
    PHASES = ("open", "close", "lift", "travel", "open_release", "home")
    BG = (17, 24, 34)
    PANEL = (28, 38, 51)
    WHITE = (237, 242, 247)
    MUTED = (161, 180, 198)
    ACCENT = (96, 210, 210)
    STATUS_COLORS = {
        "RUNNING": (250, 199, 90), "SUCCESS": (111, 218, 162),
        "FAILURE": (255, 127, 127), "INVALID": (161, 180, 198),
        "UNBOUND": (161, 180, 198),
    }

    def __init__(self, env, out_dir, fps=25):
        fps = float(fps)
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("fps 必须是有限正数")
        self.env, self.world, self.fps = env, env.world, fps
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.video_path = self.out_dir / "video.mp4"
        self.preview_path = self.out_dir / "preview.png"
        self.contact_sheet_path = self.out_dir / "contact_sheet.jpg"
        self.frame_count = 0
        self.keyframes = []
        self.start_time = None
        self._last_time = None
        self._last_frame = None
        self._rendered_time = None
        self._writer = None
        self._overview_renderer = None
        self._detail_renderer = None
        self._closed = False
        self._gap_warned = False
        self._thumbnails = {}
        self._preview_rank = -1
        self._fonts = {size: self._font(size) for size in (17, 18, 20, 22, 24, 30)}
        self._option = mujoco.MjvOption()
        self._option.geomgroup[:] = 1
        self.hidden_geom_groups = self._collision_proxy_groups()
        for group in self.hidden_geom_groups:
            self._option.geomgroup[group] = 0
        self._overview_camera = self._camera(270, -55)
        self._detail_camera = self._camera(270, -55)
        try:
            self._overview_renderer = mujoco.Renderer(
                self.world.model, width=self.OVERVIEW_SIZE[0], height=self.OVERVIEW_SIZE[1])
            self._detail_renderer = mujoco.Renderer(
                self.world.model, width=self.DETAIL_SIZE[0], height=self.DETAIL_SIZE[1])
            points = self._overview_points()
            self._overview_camera.lookat[:] = (points.min(axis=0) + points.max(axis=0)) / 2
            self._fit_camera(self._overview_renderer, self._overview_camera, points,
                             self.OVERVIEW_SIZE, margin=1.10)
            self.camera_report = {
                "resolution": [self.WIDTH, self.HEIGHT],
                "overview": self._camera_info(self._overview_camera, fixed=True),
                "detail": self._camera_info(self._detail_camera, fixed=False),
                "hidden_geom_groups": list(self.hidden_geom_groups),
                "visibility": "Only Panda collision proxies with same-body visuals are hidden",
                "physics_modified": False,
            }
        except BaseException:
            self._closed = True
            self._release_resources()
            raise

    @staticmethod
    def _font(size):
        for path in ("/System/Library/Fonts/Supplemental/Arial.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                     "C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)

    @staticmethod
    def _ascii(value):
        return str(value).encode("ascii", "replace").decode("ascii")

    @staticmethod
    def _camera(azimuth, elevation):
        camera = mujoco.MjvCamera()
        camera.type = mujoco.mjtCamera.mjCAMERA_FREE
        camera.azimuth, camera.elevation, camera.distance = azimuth, elevation, 1.0
        return camera

    @staticmethod
    def _camera_info(camera, fixed):
        return {"azimuth": float(camera.azimuth), "elevation": float(camera.elevation),
                "distance": float(camera.distance), "lookat": camera.lookat.tolist(),
                "fixed": fixed}

    def _collision_proxy_groups(self):
        # 只关闭已核实有同 body 外观的 Panda 碰撞代理；不隐藏任务碰撞几何。
        model = self.world.model
        proxies = np.flatnonzero(model.geom_group == 3)
        visuals = set(model.geom_bodyid[(model.geom_group == 2) & (model.geom_rgba[:, 3] > 0)])
        prefixes = tuple(str(r["id"]) + "_" for r in self.world.spec["robots"])
        if len(proxies) and all(
            int(model.geom_bodyid[g]) in visuals
            and (mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY,
                                  int(model.geom_bodyid[g])) or "").startswith(prefixes)
            for g in proxies
        ):
            return (3,)
        return ()

    @staticmethod
    def _corners(center, half):
        signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
        return np.asarray(center) + signs * np.asarray(half)

    def _overview_points(self):
        model, data, spec = self.world.model, self.world.data, self.world.spec
        points = []
        for geom in range(model.ngeom):
            if (model.geom_type[geom] == mujoco.mjtGeom.mjGEOM_PLANE
                    or model.geom_group[geom] in self.hidden_geom_groups
                    or model.geom_rgba[geom, 3] <= 0):
                continue
            bounds = model.geom_aabb[geom]
            corners = self._corners(bounds[:3], bounds[3:])
            points.extend(corners @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom])
        table = spec["table"]
        top = table["center"][2] + table["half_size"][2]
        # 为桌面转运和起臂预留空间；全景只在初始化拟合一次，运动中不追焦。
        center = np.array(table["center"], dtype=float)
        center[2] = top + .50
        points.extend(self._corners(center, [table["half_size"][0] + .12,
                                             table["half_size"][1] + .12, .65]))
        return np.asarray(points)

    def _fit_camera(self, renderer, camera, points, size, margin=1.12):
        # 从 MuJoCo 实际投影取视轴和视锥，不修改 model.vis 的视场角或缓冲尺寸。
        renderer.update_scene(self.world.data, camera=camera, scene_option=self._option)
        gl = renderer.scene.camera[0]
        forward, up = np.array(gl.forward), np.array(gl.up)
        right = np.cross(forward, up)
        relative = np.asarray(points) - camera.lookat
        tan_y = (gl.frustum_top - gl.frustum_bottom) / (2 * gl.frustum_near)
        tan_x = tan_y * size[0] / size[1]
        depth = relative @ forward
        camera.distance = float(max(.35, np.max(np.abs(relative @ right) * margin / tan_x - depth),
                                    np.max(np.abs(relative @ up) * margin / tan_y - depth)))

    @staticmethod
    def _status(node):
        status = getattr(node, "status", None)
        return getattr(status, "name", str(status) if status is not None else "UNKNOWN")

    def _bt_snapshot(self, agent):
        root = getattr(getattr(agent, "bt", None), "root", None)
        if root is None:
            return {"bt_status": "UNBOUND", "root": "No tree bound", "node": "-",
                    "node_status": "UNBOUND", "ticks": agent.ticks}
        stack, running, observed = [(root, 0)], [], []
        while stack:
            node, depth = stack.pop()
            status = self._status(node)
            if status == "RUNNING":
                running.append((depth, node))
            if status != "INVALID":
                observed.append((depth, node))
            stack.extend((child, depth + 1) for child in reversed(getattr(node, "children", [])))
        candidates = running or observed or [(0, root)]
        node = max(candidates, key=lambda item: item[0])[1]
        return {"bt_status": self._status(root), "root": getattr(root, "name", type(root).__name__),
                "node": getattr(node, "name", type(node).__name__), "node_status": self._status(node),
                "ticks": agent.ticks}

    def _snapshot(self):
        result = []
        for agent in self.env.agents:
            job = self.world.jobs.get(agent.robot_id, {})
            result.append({"robot": agent.robot_id, "phase": job.get("phase", "idle"),
                           "object": job.get("object", "-"), "src": job.get("src", "-"),
                           "dst": job.get("dst", "-"), "job_status": job.get("status", "idle"),
                           **self._bt_snapshot(agent)})
        return result

    def _detail_focus(self, snapshots):
        active = next((s for s in snapshots if s["job_status"] == "running"), None)
        if active is None:
            active = next((s for s in snapshots if s["object"] != "-"), None)
        objects = self.world.spec["objects"]
        obj = active["object"] if active else (objects[0]["id"] if objects else None)
        if obj is not None:
            position = np.asarray(self.world.object_position(obj))
        else:
            position = np.array(self.world.spec["table"]["center"], dtype=float)
        robot = active["robot"] if active else min(
            self.world.controllers,
            key=lambda rid: np.linalg.norm(self.world.tcp_position(rid) - position))
        tcp = np.asarray(self.world.tcp_position(robot))
        # 同时容纳物体和夹爪；回家时镜头自然拉宽，不以隐藏其他连杆消除遮挡。
        points = np.vstack([self._corners(position, [.085, .085, .065]),
                            self._corners(tcp + [0, 0, .045], [.105, .105, .12])])
        self._detail_camera.lookat[:] = (points.min(axis=0) + points.max(axis=0)) / 2
        self._fit_camera(self._detail_renderer, self._detail_camera, points, self.DETAIL_SIZE, margin=1.16)
        self._detail_camera.distance = max(.62, self._detail_camera.distance)
        self.camera_report["detail"] = self._camera_info(self._detail_camera, fixed=False)
        return f"{robot} / {obj or 'workspace'}"

    def _text(self, draw, xy, text, size=20, color=None, width=None):
        text, font = self._ascii(text), self._fonts[size]
        if width is not None and draw.textlength(text, font=font) > width:
            while text and draw.textlength(text + "...", font=font) > width:
                text = text[:-1]
            text += "..."
        draw.text(xy, text, font=font, fill=color or self.WHITE)

    def _render(self, sim_time, snapshots):
        focus = self._detail_focus(snapshots)
        self._overview_renderer.update_scene(self.world.data, camera=self._overview_camera,
                                             scene_option=self._option)
        overview = self._overview_renderer.render()
        self._detail_renderer.update_scene(self.world.data, camera=self._detail_camera,
                                           scene_option=self._option)
        detail = self._detail_renderer.render()
        image = Image.new("RGB", (self.WIDTH, self.HEIGHT), self.BG)
        image.paste(Image.fromarray(overview), (16, 120))
        image.paste(Image.fromarray(detail), (1056, 120))
        draw = ImageDraw.Draw(image)
        self._text(draw, (16, 15), "PANDA  /  PHYSICS OBSERVER", size=30)
        self._text(draw, (16, 54), f"{self.world.spec.get('id', 'MuJoCo')}  |  "
                   f"{len(snapshots)} robots  |  {self.world.spec.get('physics_mode', 'MuJoCo')}",
                   size=18, color=self.MUTED, width=1008)
        self._text(draw, (1056, 22), f"SIM {sim_time:8.2f} s   |   1x   |   {self.fps:g} fps", size=24)
        self._text(draw, (1056, 57), "Read-only capture / no simulation steps", size=18, color=self.MUTED)
        self._text(draw, (16, 89), "01  FIXED OVERVIEW  /  table + all arms", size=20, color=self.ACCENT)
        self._text(draw, (1056, 89), f"02  GRIPPER + OBJECT  /  {focus}", size=20,
                   color=self.ACCENT, width=528)
        count = max(1, len(snapshots))
        card_height = min(202, 424 // count)
        for index, snapshot in enumerate(snapshots):
            y = 436 + index * card_height
            draw.rounded_rectangle((1056, y, 1584, y + card_height - 8), radius=10, fill=self.PANEL)
            status = snapshot["bt_status"]
            color = self.STATUS_COLORS.get(status, self.MUTED)
            self._text(draw, (1070, y + 8), snapshot["robot"], size=24, color=self.ACCENT, width=145)
            self._text(draw, (1230, y + 10), f"BT {status}  |  ticks {snapshot['ticks']}",
                       size=20, color=color, width=340)
            self._text(draw, (1070, y + 39), ("Waiting for physical preconditions" if status == "FAILURE" and snapshot["job_status"] == "idle" and not self.world.failure_reason
                        else f"Phase: {snapshot['phase']}  [{snapshot['job_status']}]"),
                       size=22, width=496)
            self._text(draw, (1070, y + 68),
                       f"{snapshot['object']}: {snapshot['src']} -> {snapshot['dst']}", size=20, width=496)
            self._text(draw, (1070, y + 96), f"{snapshot['node_status']}: {snapshot['node']}",
                       size=18, color=self.MUTED, width=496)
            if card_height >= 174:
                self._text(draw, (1070, y + 124), f"Root: {snapshot['root']}", size=18,
                           color=self.MUTED, width=496)
        groups = ",".join(map(str, self.hidden_geom_groups)) or "none"
        self._text(draw, (16, 859), f"Simulation-time sampling  |  Collision proxy groups hidden: {groups}"
                   "  |  Physics and visual meshes unchanged", size=18, color=self.MUTED, width=1568)
        return np.asarray(image)

    def _remember(self, key, metadata, frame):
        if key not in self._thumbnails:
            self.keyframes.append(metadata)
        else:
            old, _ = self._thumbnails[key]
            old.clear()
            old.update(metadata)
            metadata = old
        thumbnail = Image.fromarray(frame).resize((480, 270), Image.Resampling.LANCZOS)
        self._thumbnails[key] = (metadata, thumbnail)

    def _select_keyframes(self, frame, sim_time, snapshots):
        common = {"frame_index": self.frame_count - 1,
                  "sample_time": self.start_time + (self.frame_count - 1) / self.fps,
                  "sim_time": sim_time}
        if ("initial",) not in self._thumbnails:
            self._remember(("initial",), {**common, "robot": "all", "phase": "initial",
                           "object": "-", "src": "-", "dst": "-", "bt_status": "SEE_FRAME"}, frame)
        ranks = {"open": 1, "close": 3, "lift": 5, "travel": 4, "open_release": 2, "home": 0}
        rank = 0
        for snapshot in snapshots:
            if snapshot["phase"] in self.PHASES:
                self._remember((snapshot["robot"], snapshot["phase"]), {**common, **snapshot}, frame)
                rank = max(rank, ranks[snapshot["phase"]])
        # 只写少量代表图；不逐帧落 PNG，也不在内存积攒视频。
        if rank > self._preview_rank:
            Image.fromarray(frame).save(self.preview_path)
            self._preview_rank = rank

    def capture(self):
        """观察当前 sim_time；返回此次写入的帧数（通常为 0 或 1）。"""
        if self._closed:
            raise RuntimeError("录制器已经关闭")
        now = float(self.world.sim_time)
        if not math.isfinite(now):
            raise ValueError("sim_time 必须是有限值")
        if self._last_time is not None and now < self._last_time - 1e-9:
            raise ValueError("sim_time 回退：reset 后请创建新的录制器")
        self._last_time = now
        if self.start_time is None:
            self.start_time = now
        due = int(math.floor((now - self.start_time) * self.fps + 1e-8)) + 1
        count = due - self.frame_count
        if count <= 0:
            return 0
        try:
            snapshots = self._snapshot()
            frame = self._render(now, snapshots)
            if self._writer is None:
                self._writer = imageio.get_writer(str(self.video_path), format="FFMPEG", mode="I",
                    fps=self.fps, codec="libx264", quality=8, pixelformat="yuv420p",
                    macro_block_size=1, ffmpeg_log_level="error", output_params=["-movflags", "+faststart"])
            if count > 1 and self._last_frame is not None:
                if not self._gap_warned:
                    warnings.warn("capture 漏过采样点：重复上一观察帧补齐时长，不快进", RuntimeWarning,
                                  stacklevel=2)
                    self._gap_warned = True
                for _ in range(count - 1):
                    self._writer.append_data(self._last_frame)
                    self.frame_count += 1
            self._writer.append_data(frame)
            self.frame_count += 1
            self._last_frame, self._rendered_time = frame, now
            self._select_keyframes(frame, now, snapshots)
            return count
        except BaseException:
            self._closed = True
            self._release_resources()
            raise

    def _save_contact_sheet(self):
        items = sorted(self._thumbnails.values(), key=lambda item: item[0]["frame_index"])
        columns = min(3, len(items))
        rows = math.ceil(len(items) / columns)
        sheet = Image.new("RGB", (columns * 496 + 16, 66 + rows * 328), self.BG)
        draw = ImageDraw.Draw(sheet)
        self._text(draw, (16, 15), "PHASE CONTACT SHEET / observed frames only", size=24)
        for index, (metadata, thumbnail) in enumerate(items):
            x, y = 16 + (index % columns) * 496, 58 + (index // columns) * 328
            sheet.paste(thumbnail, (x, y))
            self._text(draw, (x, y + 276),
                       f"{metadata['robot']} / {metadata['phase']}  |  SIM {metadata['sim_time']:.2f} s",
                       size=20, width=480)
            self._text(draw, (x, y + 302),
                       f"frame {metadata['frame_index']}  |  BT {metadata['bt_status']}",
                       size=17, color=self.MUTED, width=480)
        sheet.save(self.contact_sheet_path, quality=94)

    def _release_resources(self):
        error = None
        for name in ("_writer", "_overview_renderer", "_detail_renderer"):
            resource = getattr(self, name, None)
            setattr(self, name, None)
            if resource is not None:
                try:
                    resource.close()
                except BaseException as exc:
                    if error is None:
                        error = exc
        self._last_frame = None
        self._rendered_time = None
        return error

    def close(self):
        """写阶段拼图并完成 MP4；即使文件写入失败，也关闭全部渲染资源。"""
        if self._closed:
            return
        self._closed = True
        try:
            if self._last_frame is not None:
                self._remember(("final",), {
                    "frame_index": self.frame_count - 1,
                    "sample_time": self.start_time + (self.frame_count - 1) / self.fps,
                    "sim_time": self._rendered_time,
                    "robot": "all", "phase": "final", "object": "-", "src": "-", "dst": "-",
                    "bt_status": "SEE_FRAME"}, self._last_frame)
                self._save_contact_sheet()
        finally:
            error = self._release_resources()
            self._thumbnails.clear()
            if error is not None:
                raise error

    def __enter__(self):
        if self._closed:
            raise RuntimeError("录制器已经关闭")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def __del__(self):
        # 构造异常和忘记 close 的兜底；正常路径必须显式 close/with。
        self._release_resources()
