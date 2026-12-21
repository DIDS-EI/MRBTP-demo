"""LIMO PRO / LIMO COBOT MuJoCo 模型的离屏渲染。

用法：
    PY=$HOME/.workbuddy/binaries/python/envs/mujoco/bin/python
    $PY real_robots/limo_mujoco/render.py                      # 默认 limo_pro 四视图
    $PY real_robots/limo_mujoco/render.py --model limo_cobot   # 带 myCobot 280 机械臂
    $PY real_robots/limo_mujoco/render.py --model limo_cobot --drive
"""
import argparse
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parents[1] / "outputs" / "limo_pro"

# 每个模型：xml、输出前缀、相机 lookat 高度、相机距离
MODELS = {
    "limo_pro": ("limo_pro.xml", "limo_pro", 0.12, 0.68),
    "limo_cobot": ("limo_cobot.xml", "limo_cobot", 0.22, 0.95),
}

VIEWS = [
    ("front_right_3q", -40.0, -22.0, 1.0),
    ("side", -90.0, -4.0, 1.0),
    ("top", -90.0, -89.0, 1.0),
    ("rear_left_3q", 140.0, -25.0, 1.0),
]


def make_option(show_collision):
    opt = mujoco.MjvOption()
    mujoco.mjv_defaultOption(opt)
    opt.geomgroup[:] = 0
    opt.geomgroup[0:3] = 1
    if show_collision:
        opt.geomgroup[3] = 1
    # 关闭测距射线等传感器可视化，避免画面里的黄线
    opt.flags[mujoco.mjtVisFlag.mjVIS_RANGEFINDER] = False
    return opt


def shoot(renderer, data, azimuth, elevation, distance, lookat, opt):
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(renderer.model, cam)
    cam.lookat[:] = lookat
    cam.distance = distance
    cam.azimuth = azimuth
    cam.elevation = elevation
    renderer.update_scene(data, camera=cam, scene_option=opt)
    return Image.fromarray(renderer.render().copy())


def label(img, text):
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 8 + 7 * len(text), 22], fill=(15, 23, 33))
    draw.text((6, 5), text, fill=(240, 244, 248))
    return img


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=sorted(MODELS), default="limo_pro")
    parser.add_argument("--drive", action="store_true", help="渲染一段差速行驶序列")
    parser.add_argument("--settle", type=float, default=1.0, help="落地稳定时间(s)")
    args = parser.parse_args()

    xml_name, prefix, look_z, dist = MODELS[args.model]
    OUT.mkdir(parents=True, exist_ok=True)
    model = mujoco.MjModel.from_xml_path(str(ROOT / xml_name))
    data = mujoco.MjData(model)
    if model.nkey > 0:
        mujoco.mj_resetDataKeyframe(model, data, 0)
    print(f"{args.model}: nq={model.nq} nv={model.nv} nu={model.nu} "
          f"nmesh={model.nmesh} total_mass={np.sum(model.body_mass):.3f} kg")

    for _ in range(int(args.settle / model.opt.timestep)):
        mujoco.mj_step(model, data)
    base_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "base_link")
    print(f"settled base z={data.xpos[base_id][2]:.4f} m, "
          f"x={data.xpos[base_id][0]:.4f}, y={data.xpos[base_id][1]:.4f}")

    renderer = mujoco.Renderer(model, height=540, width=810)
    visual = make_option(show_collision=False)
    lookat = (0.0, 0.0, look_z)

    tiles = [label(shoot(renderer, data, az, el, dist * scale, lookat, visual), name)
             for name, az, el, scale in VIEWS]
    sheet = Image.new("RGB", (810 * 2, 540 * 2))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % 2) * 810, (i // 2) * 540))
    sheet.save(OUT / f"{prefix}_views.png")

    col = label(shoot(renderer, data, -40.0, -22.0, dist, lookat,
                      make_option(show_collision=True)), "collision geoms (group 3)")
    col.save(OUT / f"{prefix}_collision.png")

    if args.drive:
        frames = []
        wheel_ctrl = np.array([20.0, 20.0, 20.0, 20.0])
        steps = int(4.0 / model.opt.timestep)
        for step in range(steps):
            t = step * model.opt.timestep
            if t > 2.0:  # 2 s 后右轮减速 -> 差速转向
                wheel_ctrl = np.array([20.0, 8.0, 20.0, 8.0])
            data.ctrl[:4] = wheel_ctrl
            mujoco.mj_step(model, data)
            if step % int(0.25 / model.opt.timestep) == 0:
                pos = data.xpos[base_id]
                frames.append(label(
                    shoot(renderer, data, -60.0, -30.0, dist * 1.5,
                          (pos[0], pos[1], look_z), visual),
                    f"t={t:.2f}s x={pos[0]:.2f} y={pos[1]:.2f}"))
        cols = 4
        rows = (len(frames) + cols - 1) // cols
        strip = Image.new("RGB", (810 * cols, 540 * rows))
        for i, frame in enumerate(frames):
            strip.paste(frame, ((i % cols) * 810, (i // cols) * 540))
        strip.save(OUT / f"{prefix}_drive.png")
        print(f"drive end: x={data.xpos[base_id][0]:.3f} y={data.xpos[base_id][1]:.3f}")

    renderer.close()
    print(f"saved -> {OUT}")


if __name__ == "__main__":
    main()
