"""Close-up EXCERPT of the validated home trajectory, never a success substitute."""
from pathlib import Path
import json
import hashlib
import argparse
import mujoco
import numpy as np
from PIL import Image,ImageDraw
import imageio.v2 as imageio

HERE=Path(__file__).resolve().parent

def run(preview=False):
    result=json.loads((HERE/'result.json').read_text())
    metadata=json.loads((HERE/'video_metadata.json').read_text())
    if not result['success'] or not metadata['result_success']:
        raise RuntimeError('full 155-second task must succeed first')
    if hashlib.sha256((HERE/'trajectory.npz').read_bytes()).hexdigest()!=metadata['trajectory_sha256']:
        raise RuntimeError('recorded physics changed since full replay')
    m=mujoco.MjModel.from_xml_path(str(HERE/'house.xml'))
    m.vis.global_.offwidth=960;m.vis.global_.offheight=540
    m.vis.global_.fovy=58  # wider in-room lens; eye remains inside real wall
    d=mujoco.MjData(m)
    with np.load(HERE/'trajectory.npz') as z:
        times=z['time'].copy();q=z['qpos'].copy();v=z['qvel'].copy();c=z['ctrl'].copy()
    indices=[i for i,t in enumerate(times) if (0<=t<35 or 93<t<=138)]
    option=mujoco.MjvOption();option.geomgroup[3]=0;option.sitegroup[:]=0
    camera=mujoco.MjvCamera();camera.type=mujoco.mjtCamera.mjCAMERA_FREE
    def image(renderer,k):
        d.qpos[:]=q[k];d.qvel[:]=v[k];d.ctrl[:]=c[k];d.time=float(times[k]);mujoco.mj_forward(m,d)
        is_r1=d.time<35
        if is_r1:
            # Stay inside the living room: the old opposite-room camera looked
            # through an actual partition, hiding half of the R1 body.
            camera.lookat[:]=[.08,0,1.02];camera.distance=1.72
            camera.azimuth=105;camera.elevation=-18
        else:
            camera.lookat[:]=[1.56,-.1,.58];camera.distance=1.65
            camera.azimuth=112;camera.elevation=-30
        renderer.update_scene(d,camera=camera,scene_option=option)
        frame=Image.fromarray(renderer.render());draw=ImageDraw.Draw(frame)
        draw.rectangle((0,0,960,45),fill=(20,36,44))
        draw.text((16,9),f'R1 Pro + Spot  |  {"R1 NAV + DUAL GRASP" if is_r1 else "SPOT LOADED NAV"}  |  sim {d.time:.2f}s',fill='white')
        draw.text((16,27),'CLOSE-UP EXCERPT / see full continuous overview for complete timeline',fill=(195,224,220))
        return frame
    with mujoco.Renderer(m,width=960,height=540) as renderer:
        if preview:
            for t,name in ((22,'detail_r1.png'),(125,'detail_spot.png')):
                k=int(np.searchsorted(times,t));image(renderer,k).save(HERE/name)
            return
        output=HERE/'detail_excerpt.mp4'
        writer=imageio.get_writer(str(output),fps=20,codec='libx264',quality=7,macro_block_size=1,
                                   output_params=['-pix_fmt','yuv420p','-movflags','+faststart'])
        try:
            for k in indices:writer.append_data(np.asarray(image(renderer,k)))
        finally:writer.close()
    reader=imageio.get_reader(str(output))
    try:frames=reader.count_frames();fps=reader.get_meta_data()['fps']
    finally:reader.close()
    if frames!=len(indices) or abs(fps-20)>.01:raise RuntimeError('detail excerpt verification failed')
    (HERE/'detail_metadata.json').write_text(json.dumps({
        'label':'EXCERPT not full timeline','source_full_video':str(HERE/'video.mp4'),
        'source_trajectory_sha256':metadata['trajectory_sha256'],
        'source_result_sha256':metadata['result_sha256'],
        'windows_s':[[0,35],[93,138]],'decoded_frames':frames,'fps':20,
        'video_sha256':hashlib.sha256(output.read_bytes()).hexdigest()},indent=2))
    print(output,frames)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preview',action='store_true');a=p.parse_args()
    run(a.preview)
