"""三车协作搬运任务：把红、绿、蓝三个方块集中到 A 区的目标点。

任务分工（带臂车不能出区，搬运车可穿梭三区）：
  1. armA 抓 A 区的红方块 → 放到目标点
  2. armA 抓 A 区的绿方块 → 放到目标点
  3. carrier 从 C 区开到 B 区，armB 抓蓝方块 → 放到 carrier 车顶
  4. carrier 载着蓝方块穿过 C 区开到 A 区
  5. armA 从 carrier 车顶取下蓝方块 → 放到目标点
最终三个方块都集中在 A 区目标点（goal site 附近）。

用法：
    python mission.py            # 跑完整任务并输出日志与关键帧
    python mission.py --no-render
"""
import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from control import World                                          # noqa: E402

OUT = HERE.parents[1] / "outputs" / "limo_multi_region"

# 目标点：A 区左下，三个方块紧凑排列（armA 放置位 base 在 (-1.15,-0.87) 时全部可达）
GOAL_SLOTS = [(-1.15, -1.00), (-1.115, -1.00), (-1.15, -0.965)]
BLOCK_Z = 0.010
CARRIER_TOP_Z = 0.218            # carrier 货盘顶面 0.208 + 方块半高

# 车辆停靠位姿（x, y, yaw 度，仅用于日志）；机械臂 base 在车中心后 2 cm，
# 抓取/放置时方块位于车侧 0.14 m（base 到方块 0.14 m）
ARM_A_PLACE = (-1.13, -0.86, 0.0)        # armA 放方块到目标点（目标点在车右侧）
ARM_A_PICK_RED = (-0.85, -0.39, 0.0)     # 红方块在车左侧 0.14 m
ARM_A_PICK_GREEN = (-0.85, -0.61, 0.0)   # 绿方块在车右侧 0.14 m
ARM_B_PICK_BLUE = (0.83, 0.81, 180.0)    # 蓝方块 (0.85,0.95) 在车侧 0.14 m    # 蓝方块在车侧 0.14 m
ARM_B_LOAD = (0.73, 0.55, 180.0)         # armB 把蓝方块放到 carrier 车顶
CARRIER_IN_B = (0.75, 0.40, 0.0)      # 沿 B–C 门洞中心线（y=0.40）直行到位
CARRIER_IN_A = (-0.75, -0.40, 0.0)    # 沿 A–C 门洞中心线（y=-0.40）直行到位
ARM_A_UNLOAD = (-0.73, -0.45, 0.0)       # armA 从 carrier 车顶取货
ARM_A_SAFE = (-1.25, 0.00, 0.0)          # armA 放完方块后撤离到 A 区左上（让出 carrier 通道）
ARM_B_RETREAT = (1.10, 0.90, 180.0)      # armB 装车后撤离，给 carrier 让路

# carrier 车顶放置点（相对 carrier 中心，偏向取放方的一侧）
LOAD_OFFSET_B = np.array([0.0, 0.11])    # 朝 armB（+y）
LOAD_OFFSET_A = np.array([0.0, -0.11])   # 朝 armA（-y）


def log(msg, w):
    print(f"[t={w.data.time:6.2f}s] {msg}", flush=True)


def tray_point(w, carrier, arm, reach=0.14, lo=0.04, hi=0.13):
    """货盘上离机械臂 base 水平距离为 reach 的点（沿 carrier 中心指向 base 的方向）。"""
    c = w.pos(f"{carrier}_base_link")[:2]
    b = w.pos(f"{arm}_arm_g_base")[:2]
    d = b - c
    dist = float(np.linalg.norm(d))
    off = float(np.clip(dist - reach, lo, hi))
    return c + d / max(dist, 1e-6) * off


def backoff(w, car, dist=0.35, v=-0.12):
    """沿车头反方向倒车退开一段距离。

    两车并排时轮子外接半径有 0.18 m，中心距 0.25 m 时原地转向会互相顶翻，
    所以交接完成后先直线退开，再做后续导航。
    """
    dt = w.model.opt.timestep
    start = w.pos(f"{car}_base_link")[:2].copy()
    for _ in range(int(8.0 / dt)):
        if float(np.linalg.norm(w.pos(f"{car}_base_link")[:2] - start)) >= dist:
            break
        w.set_wheels(car, v, 0.0)
        w.step(1)
    w.stop(car)
    log(f"{car} 倒车退开 {dist:.2f} m", w)


def approach(w, arm, target_xy, dist=0.14, tries=3):
    """把带臂车挪到「机械臂 base 距 target_xy 约 dist」的位置（抓取/放置的可达距离）。"""
    target_xy = np.asarray(target_xy, dtype=float)[:2]
    for _ in range(tries):
        base = w.pos(f"{arm}_arm_g_base")[:2]
        d = target_xy - base
        length = float(np.linalg.norm(d))
        if abs(length - dist) < 0.008:
            return
        step = d / max(length, 1e-6) * (length - dist)
        go(w, arm, (*(w.pos(f"{arm}_base_link")[:2] + step), 0.0), True)


def pick_at(w, arm, block, dist=0.14):
    """抓取方块；够不到时先挪车靠近再试。"""
    for attempt in range(3):
        ok = w.pick(arm, block)
        if ok:
            return True
        log(f"{arm} 抓 {block} 第 {attempt + 1} 次失败，靠近后重试", w)
        approach(w, arm, w.pos(block), dist)
    return False


def place_at(w, arm, block, target, dist=0.14):
    """放置方块；够不到时先挪车靠近再试。"""
    for attempt in range(3):
        ok = w.place(arm, block, target)
        if ok:
            return True
        log(f"{arm} 放 {block} 第 {attempt + 1} 次失败，靠近后重试", w)
        approach(w, arm, target, dist)
    return False


def go(w, car, pose, arm_car, align_yaw=False, verbose=False):
    """导航到停靠位。

    默认只精修位置（机械臂 base 就在车中心附近，朝向影响很小）；
    两车并排交接时用 align_yaw=True 固定车头朝向，保证车体平行、间隙可控。
    """
    x, y, yaw = pose
    err, _ = w.navigate(car, np.array([x, y]), arm_car=arm_car,
                        final_yaw=np.deg2rad(yaw) if align_yaw else None, verbose=verbose)
    log(f"{car} -> ({x:+.2f},{y:+.2f})  到位误差 {err * 1000:.0f} mm, "
        f"yaw={np.degrees(w.yaw(car)):.0f}°", w)
    return err


def make_recorder(w, path, every_s=0.4, fps=20):
    """按固定仿真间隔渲染并写入 mp4。返回 (renderer, writer, 每步回调)。"""
    import imageio
    import mujoco
    from PIL import Image, ImageDraw

    renderer = mujoco.Renderer(w.model, height=720, width=1080)
    opt = mujoco.MjvOption()
    mujoco.mjv_defaultOption(opt)
    opt.geomgroup[:] = 0
    opt.geomgroup[0:3] = 1
    opt.flags[mujoco.mjtVisFlag.mjVIS_RANGEFINDER] = False
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(w.model, cam)
    cam.lookat[:] = (0.0, 0.0, 0.1)
    cam.distance = 3.6
    cam.azimuth = -55.0
    cam.elevation = -35.0
    stride = max(1, int(round(every_s / w.model.opt.timestep)))
    writer = imageio.get_writer(str(path), fps=fps)
    count = [0]

    def hook():
        if w.step_count % stride:
            return
        renderer.update_scene(w.data, camera=cam, scene_option=opt)
        img = Image.fromarray(renderer.render().copy())
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 250, 24], fill=(15, 23, 33))
        draw.text((8, 6), f"t = {w.data.time:6.1f} s", fill=(240, 244, 248))
        writer.append_data(np.asarray(img))
        count[0] += 1

    return renderer, writer, hook, count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--video", action="store_true", help="录制任务全过程 mp4")
    parser.add_argument("--video-every", type=float, default=0.4, help="视频帧间隔（仿真秒）")
    args = parser.parse_args()

    w = World()
    frames = []
    recorder = None
    if args.video:
        OUT.mkdir(parents=True, exist_ok=True)
        recorder = make_recorder(w, OUT / "mission.mp4", args.video_every)
        w.on_step = recorder[2]

    def snap(tag):
        if args.no_render:
            return
        frames.append((tag, w.data.time))

    # ---------- 1) armA：红方块 → 目标点 ----------
    go(w, "armA", ARM_A_PICK_RED, True)
    ok = pick_at(w, "armA", "block_red")
    log(f"armA 抓红方块: {'成功' if ok else '失败'}  方块 z={w.pos('block_red')[2]:.3f}", w)
    if not ok:
        raise RuntimeError("armA 抓红方块失败")
    snap("1_armA_pick_red")
    go(w, "armA", ARM_A_PLACE, True)
    ok = place_at(w, "armA", "block_red", (*GOAL_SLOTS[0], BLOCK_Z))
    log(f"armA 放红方块: {'成功' if ok else '失败'}  位置 {np.round(w.pos('block_red'), 3)}", w)
    snap("2_armA_place_red")
    go(w, "armA", ARM_A_SAFE, True)            # 撤离，避免贴着目标区方块无法规划

    # ---------- 2) armA：绿方块 → 目标点 ----------
    go(w, "armA", ARM_A_PICK_GREEN, True)
    ok = pick_at(w, "armA", "block_green")
    log(f"armA 抓绿方块: {'成功' if ok else '失败'}  方块 z={w.pos('block_green')[2]:.3f}", w)
    if not ok:
        raise RuntimeError("armA 抓绿方块失败")
    go(w, "armA", ARM_A_PLACE, True)
    ok = place_at(w, "armA", "block_green", (*GOAL_SLOTS[1], BLOCK_Z))
    log(f"armA 放绿方块: {'成功' if ok else '失败'}  位置 {np.round(w.pos('block_green'), 3)}", w)
    snap("3_armA_place_green")
    go(w, "armA", ARM_A_SAFE, True)

    # ---------- 3) armB 先抓蓝方块，carrier 再开进 B 区 ----------
    # （armB 初始位 (1.0,0.5) 就在 carrier 停靠位旁边，所以先让 armB 抓走方块）
    go(w, "armB", ARM_B_PICK_BLUE, True)
    ok = pick_at(w, "armB", "block_blue")
    log(f"armB 抓蓝方块: {'成功' if ok else '失败'}  方块 z={w.pos('block_blue')[2]:.3f}", w)
    if not ok:
        raise RuntimeError("armB 抓蓝方块失败")
    snap("4_armB_pick_blue")
    go(w, "carrier", CARRIER_IN_B, False, align_yaw=True)
    # 装车位按 carrier 实际位置推算；放置点取货盘上离机械臂 base 0.14 m 的位置，
    # 这样即使停靠有 1~3 cm 误差，base 到放置点的距离仍落在可达范围内
    go(w, "armB", (*(w.pos("carrier_base_link")[:2] + np.array([-0.02, 0.25])), 180.0), True, align_yaw=True)
    load_pt = tray_point(w, "carrier", "armB")
    ok = place_at(w, "armB", "block_blue", (*load_pt, CARRIER_TOP_Z))
    log(f"armB 放蓝方块到 carrier 车顶: {'成功' if ok else '失败'}  "
        f"位置 {np.round(w.pos('block_blue'), 3)}", w)
    if not ok:
        raise RuntimeError("armB 装车失败")
    snap("5_armB_load_carrier")
    go(w, "armB", ARM_B_RETREAT, True)        # 撤离，给 carrier 让出通道
    w.set_gentle("carrier", True)             # 载货平稳模式：航点直线跟踪，限速限加速度

    # ---------- 4) carrier 运到 A 区 ----------
    go(w, "carrier", CARRIER_IN_A, False, align_yaw=True)
    w.step(500)
    log(f"carrier 到达 A 区，蓝方块在车顶 z={w.pos('block_blue')[2]:.3f}", w)
    snap("6_carrier_in_A")

    # ---------- 5) armA 卸货并放到目标点 ----------
    # armA 也停在 carrier 的 +y 侧（与 armB 放货同侧），这样 base 到方块的距离同样在可达范围内
    go(w, "armA", (*(w.pos("carrier_base_link")[:2] + np.array([0.02, 0.25])), 0.0), True, align_yaw=True)
    log(f"carrier 实际位置 {np.round(w.pos('carrier_base_link')[:2], 3)}，"
        f"蓝方块 {np.round(w.pos('block_blue'), 3)}", w)
    ok = pick_at(w, "armA", "block_blue")
    w.set_gentle("carrier", False)
    backoff(w, "armA")                      # 先退开，避免轮子蹭到 carrier
    log(f"armA 从 carrier 取蓝方块: {'成功' if ok else '失败'}  方块 z={w.pos('block_blue')[2]:.3f}", w)
    if not ok:
        raise RuntimeError("armA 卸货失败")
    snap("7_armA_unload")
    go(w, "armA", ARM_A_PLACE, True)
    ok = place_at(w, "armA", "block_blue", (*GOAL_SLOTS[2], BLOCK_Z))
    log(f"armA 放蓝方块: {'成功' if ok else '失败'}  位置 {np.round(w.pos('block_blue'), 3)}", w)
    w.step(800)
    snap("8_done")

    # ---------- 验收 ----------
    print("\n===== 验收 =====")
    ok_all = True
    for name in ("block_red", "block_green", "block_blue"):
        p = w.pos(name)
        d = float(np.linalg.norm(p[:2] - np.array(GOAL_SLOTS[0])))
        in_goal = d < 0.12 and p[2] < 0.03
        ok_all &= in_goal
        print(f"  {name}: pos={np.round(p, 3).tolist()} 距目标区中心 {d * 1000:.0f} mm "
              f"{'OK' if in_goal else 'FAIL'}")
    print(f"  任务{'完成' if ok_all else '未完成'}，仿真时长 {w.data.time:.1f} s")
    print(f"  机械臂 IK 后端: {w.ik}（mink 够不到时回退 DLS {w.ik_fallbacks} 次）")

    if frames:
        render_frames(w, frames)
    if recorder:
        renderer, writer, _, count = recorder
        writer.close()
        renderer.close()
        print(f"视频帧数 {count[0]}，已保存 -> {OUT / 'mission.mp4'}")
    return 0 if ok_all else 1


def render_frames(w, frames):
    """按记录的时间点重新渲染俯视 + 透视关键帧（状态已保存于快照时间点不可回放，
    因此这里只在最后渲染最终状态，并输出关键帧时间点列表）。"""
    import mujoco
    from PIL import Image, ImageDraw

    OUT.mkdir(parents=True, exist_ok=True)
    r = mujoco.Renderer(w.model, height=720, width=1080)
    opt = mujoco.MjvOption()
    mujoco.mjv_defaultOption(opt)
    opt.geomgroup[:] = 0
    opt.geomgroup[0:3] = 1
    opt.flags[mujoco.mjtVisFlag.mjVIS_RANGEFINDER] = False
    tiles = []
    for az, el, dist in ((-90.0, -89.0, 3.6), (-55.0, -35.0, 3.6)):
        cam = mujoco.MjvCamera()
        mujoco.mjv_defaultFreeCamera(w.model, cam)
        cam.lookat[:] = (0, 0, 0.1)
        cam.distance = dist
        cam.azimuth = az
        cam.elevation = el
        r.update_scene(w.data, camera=cam, scene_option=opt)
        tiles.append(Image.fromarray(r.render().copy()))
    r.close()
    sheet = Image.new("RGB", (1080 * 2, 720))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, (i * 1080, 0))
    draw = ImageDraw.Draw(sheet)
    draw.rectangle([0, 0, 420, 24], fill=(15, 23, 33))
    draw.text((8, 6), f"final state  t={w.data.time:.1f}s", fill=(240, 244, 248))
    sheet.save(OUT / "mission_final.png")
    print(f"关键帧时间点: {[(t, round(tm, 1)) for t, tm in frames]}")
    print(f"saved -> {OUT / 'mission_final.png'}")


if __name__ == "__main__":
    raise SystemExit(main())
