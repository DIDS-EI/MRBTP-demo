"""渲染多区域协作搬运场景（俯视 + 透视），用于检查布局。"""
import argparse
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "outputs" / "limo_multi_region"


def make_option():
    opt = mujoco.MjvOption()
    mujoco.mjv_defaultOption(opt)
    opt.geomgroup[:] = 0
    opt.geomgroup[0:3] = 1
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
    parser.add_argument("--settle", type=float, default=1.0)
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    model = mujoco.MjModel.from_xml_path(str(HERE / "multi_region_transport.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    for _ in range(int(args.settle / model.opt.timestep)):
        mujoco.mj_step(model, data)
    print(f"nq={model.nq} nu={model.nu} nbody={model.nbody} mass={np.sum(model.body_mass):.2f} kg")

    renderer = mujoco.Renderer(model, height=720, width=1080)
    opt = make_option()
    tiles = [
        label(shoot(renderer, data, -90.0, -89.0, 3.6, (0, 0, 0), opt), "top view"),
        label(shoot(renderer, data, -55.0, -35.0, 3.6, (0, 0, 0.1), opt), "perspective"),
    ]
    sheet = Image.new("RGB", (1080 * 2, 720))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, (i * 1080, 0))
    sheet.save(OUT / "scene_views.png")

    # 区域标注：把 A/B/C 标签按俯视相机投影画到图上
    top = tiles[0]
    draw = ImageDraw.Draw(top)
    fovy = np.deg2rad(model.vis.global_.fovy)
    scale = (top.height / 2) / (3.6 * np.tan(fovy / 2))      # px per meter
    try:
        font = ImageFont.load_default(size=44)
    except TypeError:                                        # 旧版 Pillow
        font = ImageFont.load_default()
    # az=-90 俯视时：屏幕右 = -x，屏幕上 = -y
    for text, wx, wy in (("A", -1.0, -1.0), ("B", 1.0, 1.0), ("C", 0.0, 0.6)):
        px = top.width / 2 - wx * scale
        py = top.height / 2 + wy * scale
        draw.text((px - 14, py - 24), text, fill=(20, 30, 40), font=font)
    top.save(OUT / "scene_top_labeled.png")
    renderer.close()
    print(f"saved -> {OUT}")


if __name__ == "__main__":
    main()
