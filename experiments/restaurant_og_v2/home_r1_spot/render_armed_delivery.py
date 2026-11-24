"""只读轨迹离屏回放；仅写所选目录的 video.mp4、video_metadata.json、preview.png。"""
from contextlib import ExitStack
from pathlib import Path
import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("MUJOCO_GL", "glfw" if sys.platform == "darwin" else "egl")

import imageio_ffmpeg
import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = "/System/Library/Fonts/STHeiti Medium.ttc"
FPS, WIDTH, HEIGHT = 12, 1280, 720
SOURCES = {
    "spot": ("spot_controller_test", 2, "passed"),
    "r1": ("r1_handle_test", 1, "success"),
    # 3560 s of continuous physics; 8x keeps the replay at a watchable length.
    "relay": ("armed_delivery", 8, "success"),
}
PHASE_ZH = {
    "stand": "站立稳定", "settle": "初始稳定", "unfold": "展开机械臂",
    "pregrasp_high": "高位预抓取", "pregrasp_low": "降低预抓取位",
    "approach": "接近提杆", "insert": "夹爪对准提杆", "align": "对齐提杆",
    "descend": "下降接近", "close": "闭爪接触", "lift": "夹持抬升",
    "hold": "离台保持", "forward_loaded": "持物前进", "turn_loaded": "持物转向",
    "forward_turned_loaded": "转向后持物前进", "hold_mobile": "移动后保持",
    "transfer": "转移至放置位", "place_lower": "下降放置", "release": "张爪释放",
    "jaw_clear_down": "下移脱离提杆", "retreat": "夹爪撤离",
    "final_support": "桌面稳定支撑", "turn": "原地转向", "forward": "朝向前进",
    "transport_hold": "运输后保持", "place_align": "对齐放置位",
    "place_settle": "放置稳定", "released_support": "释放后桌面支撑",
}


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            digest.update(block)
    return digest.hexdigest()


def uniform_samples(times, speed):
    """只选均匀时间网格的最近原始样本，不插值、不追加非网格末帧。"""
    count = int(math.floor((times[-1] - times[0]) * FPS / speed + 1e-9)) + 1
    targets = times[0] + np.arange(count, dtype=float) * speed / FPS
    right = np.clip(np.searchsorted(times, targets, side="left"), 0, len(times) - 1)
    left = np.maximum(right - 1, 0)
    indices = np.where(abs(times[left] - targets) <= abs(times[right] - targets), left, right)
    return targets, indices


def load_source(source, preview):
    folder, speed, gate = SOURCES[source]
    out = HERE / folder
    paths = {key: out / name for key, name in (
        ("scene", "scene.xml"), ("trajectory", "trajectory.npz"), ("result", "result.json"))}
    if source == "relay":
        paths["bt_trace"] = out / "bt_trace.json"
    if not paths["result"].is_file() and preview:
        result_bytes, report = None, {}
    else:
        result_bytes = paths["result"].read_bytes()
        report = json.loads(result_bytes)
    verified = report.get(gate) is True
    if not verified and not preview:
        raise RuntimeError(f"{source}: {gate} 不为 true，禁止录制成功视频；仅允许 --preview 未验证预览")
    hashes = {key: sha256(path) for key, path in paths.items() if key != "result" and path.is_file()}
    if result_bytes is not None:
        hashes["result"] = hashlib.sha256(result_bytes).hexdigest()
    with np.load(paths["trajectory"], allow_pickle=False) as archive:
        keys = ["time", "qpos", "qvel", "ctrl"]
        if source != "relay":
            keys.append("phase")
        trace = {key: archive[key].copy() for key in keys}
    times = trace["time"]
    if times.ndim != 1 or not len(times) or not np.isfinite(times).all() or np.any(np.diff(times) < 0):
        raise ValueError("轨迹 time 必须非空、有限且非递减")
    bt = None
    if source == "relay":
        bt = json.loads(paths["bt_trace"].read_text())
        if not isinstance(bt, list) or len(bt) != len(times):
            raise ValueError("bt_trace 必须与轨迹逐样本同索引")
        for i, state in enumerate(bt):
            if not math.isclose(float(state["t"]), float(times[i]), abs_tol=1e-7, rel_tol=0):
                raise ValueError(f"bt_trace 样本 {i} 时间不匹配")
            for key in ("node", "status", "phase"):
                for robot in ("spot", "r1"):
                    if not isinstance(state[key][robot], str):
                        raise ValueError(f"bt_trace 样本 {i} 缺少 {key}/{robot}")
    elif trace["phase"].shape != times.shape or trace["phase"].dtype.kind not in "US":
        raise ValueError("phase 必须与 time 同形的字符串数组")
    for array in trace.values():
        array.setflags(write=False)
    return out, speed, gate, paths, hashes, report, verified, trace, bt


def camera(lookat, distance, azimuth, elevation):
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = lookat
    cam.distance, cam.azimuth, cam.elevation = distance, azimuth, elevation
    return cam


def cameras_for(source, data):
    if source == "relay":
        spot = data.body("spot_body").xpos.copy()
        r1 = data.body("base_link").xpos.copy()
        # 总览随两机范围的中心和跨度移动，不使用旧场景的固定中心。
        centre = (np.minimum(spot, r1) + np.maximum(spot, r1)) / 2
        centre[2] = .5
        span = float(np.linalg.norm(spot[:2] - r1[:2]))
        return [camera(centre, max(9., (span + 4.) * 1.6), 133, -62),
                camera([spot[0], spot[1], spot[2] + .08], 2.8, 118, -35),
                camera([r1[0], r1[1], r1[2] + .78], 3.5, 122, -72)]
    body = data.body("spot_body" if source == "spot" else "base_link")
    base = body.xpos.copy()
    cargo = data.body("parcel").xpos.copy()
    tcp = data.site("spot_gripper_tcp" if source == "spot" else "left_gripper_tcp").xpos.copy()
    handle = data.site("parcel_handle").xpos.copy()
    yaw = math.degrees(math.atan2(body.xmat[3], body.xmat[0]))
    centre = (base + cargo) / 2
    centre[2] = .50 if source == "spot" else .70
    overview = camera(centre, 2.9 if source == "spot" else 3.15, 125 if source == "spot" else 235, -27)
    target = (tcp + handle) / 2
    target[2] -= .035
    distance = max(.70, .60 + 1.25 * float(np.linalg.norm(tcp - handle)))
    closeup = camera(target, distance, yaw + (105 if source == "spot" else 235), -25)
    return [overview, closeup]


def fit_text(draw, xy, text, font, fill, max_width):
    if draw.textlength(text, font=font) > max_width:
        while text and draw.textlength(text + "…", font=font) > max_width:
            text = text[:-1]
        text += "…"
    draw.text(xy, text, font=font, fill=fill)


def make_frame(source, frame_no, indices, trace, bt, verified, preview, model, scratch, renderers, fonts):
    i = int(indices[frame_no])
    for key in ("qpos", "qvel", "ctrl"):
        getattr(scratch, key)[:] = trace[key][i]
    scratch.time = float(trace["time"][i])
    # 独立 scratch data；只恢复已记录状态并做前向计算，不运行控制器或积分。
    mujoco.mj_forward(model, scratch)
    options = mujoco.MjvOption()
    options.geomgroup[3] = 0
    options.sitegroup[:] = 0
    panels = []
    for renderer, cam in zip(renderers, cameras_for(source, scratch)):
        renderer.update_scene(scratch, camera=cam, scene_option=options)
        panels.append(Image.fromarray(renderer.render()))
    image = Image.new("RGB", (WIDTH, HEIGHT), "#10202e")
    positions = [(0, 78), (800, 78), (800, 341)] if source == "relay" else [(0, 78), (640, 78)]
    for panel, pos in zip(panels, positions):
        image.paste(panel, pos)
    draw = ImageDraw.Draw(image)
    title, medium, small = fonts
    speed = SOURCES[source][1]
    name = {"spot": "Spot 独立实验", "r1": "R1 Pro 独立实验", "relay": "Spot → R1 接力配送"}[source]
    heading = name + "  |  原夹爪 · 无吸附接触 · 前向导航"
    draw.text((18, 11), heading, font=title, fill="#f4f8fc")
    status = "未验证 · 仅预览" if not verified else ("结果已通过 · 仅预览" if preview else "既有结果 PASS · 只读回放")
    fit_text(draw, (933, 17), status, small, "#ffbf80" if preview else "#83d7ba", 330)
    t, end = float(trace["time"][i]), float(trace["time"][-1])
    draw.text((18, 48), f"真实物理时间 {t:07.3f} / {end:.3f} s    视频 {frame_no/FPS:06.2f} s    {speed}× 播放    样本 #{i}", font=small, fill="#c4d7e5")
    labels = ["总览 / 两机范围动态中心", "Spot 跟随 / 2.8 m", "R1 跟随 / 3.5 m"] if source == "relay" else ["全景 / 机器人与工作台", "近景 / 原夹爪与实体提杆"]
    for (x, y), label, panel in zip(positions, labels, panels):
        draw.rectangle((x, y, x + panel.width - 1, y + 29), fill="#243b4c")
        draw.text((x + 14, y + 5), label, font=small, fill="#eff6fc")
    split = 800 if source == "relay" else 640
    draw.line((split, 78, split, 604), fill="#486074", width=2)
    draw.rectangle((0, 604, 1279, 719), fill="#142938")
    if source == "relay":
        state = bt[i]
        for robot, y, colour in (("spot", 617, "#a7d8fb"), ("r1", 645, "#f6cd9c")):
            fit_text(draw, (18, y), f'{robot.upper()}  {state["node"][robot]} [{state["status"][robot]}]  |  phase: {state["phase"][robot]}', medium, colour, 1240)
        note = "R1 原夹爪行程方向已修正；底座为位置伺服。仅回放已有物理轨迹，不替代接触审计。"
    else:
        phase = str(trace["phase"][i])
        fit_text(draw, (18, 617), f"phase: {phase}  /  {PHASE_ZH.get(phase, phase)}", medium, "#a7d8fb", 1238)
        draw.text((18, 648), "原始轨迹逐样本恢复  ·  均匀物理时间采样  ·  无状态插值  ·  未重新推进仿真", font=small, fill="#c4d7e5")
        note = "R1 原夹爪行程方向已修正；底座为位置伺服，非轮式动力学验证。" if source == "r1" else "原夹爪夹持实体提杆；无吸附、无焊接。成功标记来自独立实验 result.json。"
    draw.text((18, 684), note, font=small, fill="#b3c7d5")
    if not verified:
        draw.rectangle((410, 305, 870, 363), fill="#7a342b")
        draw.text((449, 318), "未验证 / NOT VALIDATED", font=title, fill="white")
    return image


def preview_index(indices, trace, bt):
    if bt is None:
        phases = trace["phase"][indices]
        for name in ("hold", "transport_hold", "hold_mobile", "lift"):
            candidates = np.flatnonzero(phases == name)
            if len(candidates):
                return int(candidates[len(candidates) // 2])
    return len(indices) // 2


def mp4_faststart(path):
    positions = {}
    size = path.stat().st_size
    with path.open("rb") as stream:
        while stream.tell() + 8 <= size:
            offset = stream.tell()
            length, kind = struct.unpack(">I4s", stream.read(8))
            header = 8
            if length == 1:
                length = struct.unpack(">Q", stream.read(8))[0]
                header = 16
            if length == 0:
                length = size - offset
            if length < header or offset + length > size:
                raise RuntimeError("MP4 box 结构不完整")
            positions.setdefault(kind.decode("ascii", errors="replace"), offset)
            stream.seek(offset + length)
    return "moov" in positions and "mdat" in positions and positions["moov"] < positions["mdat"]


def image_metrics(rgb, detail_x):
    gray = np.asarray(Image.fromarray(rgb).convert("L"), dtype=float)[113:600, detail_x+6:1274]
    laplace = gray[1:-1, :-2] + gray[1:-1, 2:] + gray[:-2, 1:-1] + gray[2:, 1:-1] - 4 * gray[1:-1, 1:-1]
    return {"detail_laplacian_variance": float(laplace.var()), "detail_luminance_std": float(gray.std())}


def decode_and_verify(video, count, chosen, reference, source, ffmpeg, ffprobe):
    probe = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)], check=True, capture_output=True, text=True)
    info = json.loads(probe.stdout)
    stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = map(int, stream["avg_frame_rate"].split("/"))
    if (stream["codec_name"] != "h264" or "baseline" not in stream["profile"].lower()
            or stream["pix_fmt"] != "yuv420p" or (stream["width"], stream["height"]) != (WIDTH, HEIGHT)
            or abs(num / den - FPS) > 1e-9 or not mp4_faststart(video)):
        raise RuntimeError("编码格式、帧率、尺寸或 faststart 验收失败")
    command = [ffmpeg, "-v", "error", "-xerror", "-threads", "2", "-i", str(video),
               "-map", "0:v:0", "-vsync", "0", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    decoder = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    decoded, extracted, metrics = 0, None, []
    inspect = {0, count-1, chosen, *(int((count-1)*f) for f in (.1, .25, .5, .75, .9))}
    frame_bytes = WIDTH * HEIGHT * 3
    try:
        while True:
            raw = decoder.stdout.read(frame_bytes)
            if not raw:
                break
            if len(raw) != frame_bytes:
                raise RuntimeError("完整解码得到截断帧")
            if decoded in inspect:
                rgb = np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)
                metrics.append({"frame": decoded, **image_metrics(rgb, 800 if source == "relay" else 640)})
                if decoded == chosen:
                    extracted = rgb.copy()
            decoded += 1
        error = decoder.stderr.read().decode(errors="replace")
        code = decoder.wait()
    finally:
        decoder.stdout.close()
        decoder.stderr.close()
        if decoder.poll() is None:
            decoder.terminate()
            decoder.wait()
    if code or error.strip() or decoded != count or extracted is None:
        raise RuntimeError(f"完整解码失败：{decoded}/{count} 帧，退出码 {code}，{error}")
    duration = float(info["format"]["duration"])
    if abs(duration - count / FPS) > .002:
        raise RuntimeError("封装时长与解码帧数不一致")
    mse = float(np.mean((reference.astype(float) - extracted.astype(float))**2))
    psnr = float(10 * math.log10(255**2 / max(mse, 1e-12)))
    return extracted, {"decoded_frames": decoded, "full_decode": True, "decode_errors": [],
        "codec": stream["codec_name"], "profile": stream["profile"], "pix_fmt": stream["pix_fmt"],
        "faststart": True, "container_duration_s": duration, "preview_psnr_db": psnr,
        "sampled_frame_metrics": metrics}


def run(source, preview=False):
    out, speed, gate, paths, hashes, report, verified, trace, bt = load_source(source, preview)
    targets, indices = uniform_samples(trace["time"], speed)
    model = mujoco.MjModel.from_xml_path(str(paths["scene"]))
    for key, width in (("qpos", model.nq), ("qvel", model.nv), ("ctrl", model.nu)):
        if trace[key].shape != (len(trace["time"]), width) or not np.isfinite(trace[key]).all():
            raise ValueError(f"{key} 维度或数值与场景不匹配")
    scratch = mujoco.MjData(model)
    # 仅改内存中的离屏缓冲区尺寸，不写模型或 XML。
    model.vis.global_.offwidth = max(int(model.vis.global_.offwidth), 800)
    model.vis.global_.offheight = max(int(model.vis.global_.offheight), 526)
    fonts = [ImageFont.truetype(FONT, size) for size in (24, 20, 17)]
    sizes = [(800, 526), (480, 263), (480, 263)] if source == "relay" else [(640, 526), (640, 526)]
    chosen = preview_index(indices, trace, bt)
    ffmpeg, ffprobe = imageio_ffmpeg.get_ffmpeg_exe(), shutil.which("ffprobe")
    if not preview and not ffprobe:
        raise RuntimeError("缺少 ffprobe，无法验收编码格式")
    count, reference = len(indices), None
    video = out / "video.mp4"
    with ExitStack() as stack:
        renderers = [stack.enter_context(mujoco.Renderer(model, width=w, height=h)) for w, h in sizes]
        def frame(k):
            return make_frame(source, k, indices, trace, bt, verified, preview, model, scratch, renderers, fonts)
        if preview:
            image = frame(chosen)
            if any(sha256(paths[k]) != v for k, v in hashes.items()):
                raise RuntimeError("预览期间输入文件改变，拒绝输出")
            image.save(out / "preview.png")
            print(json.dumps({"source": source, "preview_only": True, "result_verified": verified,
                              "sample": int(indices[chosen]), "path": str(out / "preview.png")}, ensure_ascii=False), flush=True)
            return
        command = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s:v", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "pipe:0", "-an",
                   "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-threads", "2",
                   "-profile:v", "baseline", "-level:v", "3.1", "-pix_fmt", "yuv420p",
                   "-movflags", "+faststart", str(video)]
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for k in range(count):
                rgb = np.asarray(frame(k))
                if k == chosen:
                    reference = rgb.copy()
                encoder.stdin.write(rgb.tobytes())
                if k % 120 == 0 or k == count - 1:
                    print(f"{source}: 渲染 {k+1}/{count}，物理时间 {trace['time'][indices[k]]:.3f}s", flush=True)
            encoder.stdin.close()
            error = encoder.stderr.read().decode(errors="replace")
            code = encoder.wait()
            if code:
                raise RuntimeError(f"视频编码失败：{error}")
        finally:
            if not encoder.stdin.closed:
                encoder.stdin.close()
            encoder.stderr.close()
            if encoder.poll() is None:
                encoder.terminate()
                encoder.wait()
    print(f"{source}: 编码结束，逐帧完整解码验收", flush=True)
    extracted, validation = decode_and_verify(video, count, chosen, reference, source, ffmpeg, ffprobe)
    after = {key: sha256(paths[key]) for key in hashes}
    if after != hashes:
        raise RuntimeError("渲染期间输入文件发生变化，拒绝发布验收元数据")
    Image.fromarray(extracted).save(out / "preview.png")
    layout = "左总览；右上 Spot 跟随；右下 R1 跟随" if source == "relay" else "左全景；右原夹爪及提杆近景"
    metadata = {
        "source": source, "mode": "read_only_scratch_trajectory_replay", "result_success": verified,
        "result_gate": gate, "result_gate_value": report.get(gate),
        "source_files": {key: str(path) for key, path in paths.items()},
        **{key + "_sha256": value for key, value in hashes.items()}, "video_sha256": sha256(video),
        "renderer_sha256": sha256(Path(__file__)), "input_hashes_unchanged": True,
        "speed": speed, "physics_seconds_per_video_second": speed, "fps": FPS, "frames": count,
        "duration": count / FPS, "duration_s": count / FPS, "width": WIDTH, "height": HEIGHT,
        "video_bytes": video.stat().st_size, "view_layout": layout,
        "view_rectangles_xywh": [[0,78,800,526],[800,78,480,263],[800,341,480,263]] if source == "relay" else [[0,78,640,526],[640,78,640,526]],
        "camera_policy": {"overview": "两机范围的逐帧动态中心与跨度", "spot": {"distance":2.8,"azimuth":118,"elevation":-35}, "r1": {"distance":3.5,"azimuth":122,"elevation":-72}} if source == "relay" else {"overview":"工作区全景", "detail":"TCP 与提杆中点跟随；视角随底座朝向旋转"},
        "font": FONT, "mujoco_version": mujoco.__version__, "offscreen_backend": os.environ["MUJOCO_GL"],
        "scratch_data_only": True, "integration_steps": 0, "interpolation": False,
        "trajectory_samples": len(trace["time"]), "physics_start_s": float(trace["time"][0]),
        "physics_end_s": float(trace["time"][-1]), "physics_span_s": float(np.ptp(trace["time"])),
        "sampling": {"method":"均匀目标时间网格对应最近原始样本；不追加非网格末帧",
            "target_start_s":float(targets[0]), "target_step_s":speed/FPS,
            "target_end_s":float(targets[-1]), "sample_indices":indices.tolist(),
            "max_time_error_s":float(np.max(abs(trace["time"][indices]-targets))),
            "last_sample_time_s":float(trace["time"][indices[-1]]),
            "tail_not_sampled_s":float(trace["time"][-1]-trace["time"][indices[-1]])},
        "preview": {"from_decoded_video":True, "frame":chosen, "sample_index":int(indices[chosen]),
            "physics_time_s":float(trace["time"][indices[chosen]]),
            "phase":bt[int(indices[chosen])]["phase"] if bt else str(trace["phase"][indices[chosen]]),
            "sha256":sha256(out / "preview.png")},
        "validation": validation,
        "limitations": ["只读回放已有实验；视频不替代原始接触与成功判据审计。"] +
            (["R1 原夹爪行程方向已修正；底座为位置伺服，非轮式动力学验证。"] if source != "spot" else []),
    }
    (out / "video_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"source":source,"frames":count,"duration_s":count/FPS,"video_bytes":video.stat().st_size,
        "full_decode":validation["full_decode"],"preview_psnr_db":validation["preview_psnr_db"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读 MuJoCo 轨迹离屏录制；不运行控制器或推进仿真")
    parser.add_argument("--source", required=True, choices=tuple(SOURCES))
    parser.add_argument("--preview", action="store_true", help="只写 preview.png；未成功轨迹显式标记未验证，不输出视频")
    args = parser.parse_args()
    run(args.source, args.preview)
