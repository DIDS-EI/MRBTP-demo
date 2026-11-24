"""Render only a validated shared-clock R1/Spot MuJoCo trajectory; no mj_step."""
from pathlib import Path
import hashlib
import json
import math
import mujoco
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import imageio.v2 as imageio

HERE=Path(__file__).resolve().parent
FPS=20

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def run():
    result=json.loads((HERE/'result.json').read_text())
    if result.get('label')!='PHYSICS PASS' or not result.get('success'):
        raise RuntimeError('Home task not physically validated; refusing success video')
    with np.load(HERE/'trajectory.npz') as archive:
        z={key:archive[key].copy() for key in ('qpos','qvel','ctrl','time')}
    model=mujoco.MjModel.from_xml_path(str(HERE/'house.xml'))
    model.vis.global_.offwidth=960
    model.vis.global_.offheight=540
    data=mujoco.MjData(model)
    count=len(z['time'])
    assert all(z[k].shape==(count,n) for k,n in (('qpos',model.nq),('qvel',model.nv),('ctrl',model.nu)))
    assert abs(float(z['time'][-1])-result['simulated_seconds'])<.06
    assert np.allclose(np.diff(z['time']),.05,atol=.001)
    opt=mujoco.MjvOption();opt.geomgroup[3]=0;opt.sitegroup[:]=0
    path=HERE/'video.mp4'
    with mujoco.Renderer(model,width=960,height=540) as renderer:
        writer=imageio.get_writer(str(path),fps=FPS,codec='libx264',quality=8,macro_block_size=1,
            output_params=['-pix_fmt','yuv420p','-movflags','+faststart'])
        try:
            for i in range(count):
                data.qpos[:]=z['qpos'][i];data.qvel[:]=z['qvel'][i];data.ctrl[:]=z['ctrl'][i]
                data.time=float(z['time'][i])
                mujoco.mj_forward(model,data)
                renderer.update_scene(data,camera='house_overhead',scene_option=opt)
                frame=Image.fromarray(renderer.render())
                draw=ImageDraw.Draw(frame)
                draw.rectangle((0,0,960,39),fill=(19,37,46))
                draw.text((16,13),f'ROOFLESS HOME  |  R1 Pro + Spot  |  {data.time:.1f}s / {z["time"][-1]:.1f}s',fill='white')
                writer.append_data(np.asarray(frame))
                if i==count//2:frame.save(HERE/'preview.png')
        finally:writer.close()
    reader=imageio.get_reader(str(path))
    try:
        decoded=reader.count_frames();meta=reader.get_meta_data()
    finally:reader.close()
    if decoded!=count or abs(meta['fps']-FPS)>.01:
        raise RuntimeError('video verification failed')
    manifest={'result_success':True,'frames':decoded,'fps':FPS,'duration_s':decoded/FPS,
              'scene_sha256':sha(HERE/'house.xml'),'trajectory_sha256':sha(HERE/'trajectory.npz'),
              'result_sha256':sha(HERE/'result.json'),'video_sha256':sha(path)}
    (HERE/'video_metadata.json').write_text(json.dumps(manifest,indent=2))
    print(json.dumps(manifest,indent=2))

if __name__=='__main__':run()
