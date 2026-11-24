"""Read-only MuJoCo replay of successful R1 Pro physical states at 20 fps."""
from pathlib import Path
import json
import hashlib
import argparse
import mujoco
import numpy as np
from PIL import Image, ImageDraw
import imageio.v2 as imageio

HERE = Path(__file__).resolve().parent

def run(preview=False):
    result=json.loads((HERE/'result.json').read_text())
    if not result['success']:
        raise RuntimeError('R1 Pro two-handed task was not physically validated')
    path=HERE/'trajectory.npz'
    z=np.load(path)
    model=mujoco.MjModel.from_xml_path(str(HERE/'r1pro_scene.xml'))
    model.vis.global_.offwidth=960
    model.vis.global_.offheight=540
    data=mujoco.MjData(model)
    assert len(z['time'])==len(result['trace']) and len(z['time'])>400
    assert np.max(np.abs(np.diff(z['time'])-.05))<.005
    camera=mujoco.MjvCamera();camera.lookat[:]=[.12,0,.85]
    camera.distance=2.45;camera.azimuth=155;camera.elevation=-22
    opt=mujoco.MjvOption();opt.geomgroup[3]=0
    output=HERE/('preview.png' if preview else 'video.mp4')
    with mujoco.Renderer(model,width=960,height=540) as renderer:
        def image(k):
            data.qpos[:]=z['qpos'][k];data.qvel[:]=z['qvel'][k];data.ctrl[:]=z['ctrl'][k]
            mujoco.mj_forward(model,data)
            renderer.update_scene(data,camera=camera,scene_option=opt)
            frame=Image.fromarray(renderer.render())
            draw=ImageDraw.Draw(frame)
            draw.rectangle((0,0,960,34),fill=(23,45,54))
            draw.text((14,10),f'R1 Pro  |  physical replay  |  t={z["time"][k]:05.2f}s',fill=(246,248,244))
            return frame
        if preview:
            image(int(len(z['time'])*.55)).save(output)
            return output
        writer=imageio.get_writer(str(output),fps=20,codec='libx264',quality=7,
                                  macro_block_size=1,output_params=['-pix_fmt','yuv420p','-movflags','+faststart'])
        try:
            for k in range(len(z['time'])):writer.append_data(np.asarray(image(k)))
        finally:writer.close()
    reader=imageio.get_reader(str(output))
    try:frames=reader.count_frames();meta=reader.get_meta_data()
    finally:reader.close()
    if frames!=len(z['time']) or abs(meta['fps']-20)>.01:
        raise RuntimeError('R1 Pro video frame verification failed')
    record={'frames':frames,'fps':20,'duration_s':frames/20,
            'video_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
            'trajectory_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'result_success':result['success']}
    (HERE/'video_metadata.json').write_text(json.dumps(record,indent=2))
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preview',action='store_true');args=p.parse_args()
    print(run(args.preview))
