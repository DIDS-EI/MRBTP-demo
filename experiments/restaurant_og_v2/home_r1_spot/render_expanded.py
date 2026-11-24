"""Read-only two-camera replay of physically signed full garden cooperation."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import mujoco
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import imageio.v2 as imageio

HERE=Path(__file__).resolve().parent
OUT=HERE/'expanded'
SCENE=HERE/'expanded_garden.xml'
FPS=12
FONT='/System/Library/Fonts/STHeiti Medium.ttc'

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def run(preview=False):
    result=json.loads((OUT/'result.json').read_text())
    manifest=json.loads((OUT/'scene_manifest.json').read_text())
    assert result['success'] and result['label']=='PHYSICS PASS'
    assert result['causal_delivery_gate'] and result['bt_status']=={'r1':'SUCCESS','spot':'SUCCESS'}
    assert manifest['retained_every_nonroof_original_body'] and manifest['retained_original_bodies']>=175
    assert result['r1_lift_contact_samples']['left']>4
    with np.load(OUT/'trajectory.npz') as z:
        trace={k:z[k].copy() for k in ('time','qpos','qvel','ctrl')}
    bt=json.loads((OUT/'bt_trace.json').read_text())
    assert len(trace['time'])==len(bt)
    model=mujoco.MjModel.from_xml_path(str(SCENE))
    data=mujoco.MjData(model)
    assert trace['qpos'].shape[1]==model.nq
    opt=mujoco.MjvOption();opt.geomgroup[3]=0;opt.sitegroup[:]=0
    events={e['event']:e['t'] for e in result['events']}
    r1_arrive=events['r1_navigation_arrived']
    spot_arrive=events['spot_inspect_and_deliver_arrived']
    grasp_start=events['r1_grasp_start']
    completed_at=events['physical_delivery_and_r1_meal_prepared_satisfied']
    try:
        font=ImageFont.truetype(FONT,19);tiny=ImageFont.truetype(FONT,15)
    except OSError:font=ImageFont.load_default();tiny=font
    frames=math.ceil(float(trace['time'][-1])*FPS)+1
    ids=np.minimum(np.searchsorted(trace['time'],np.arange(frames)/FPS),len(bt)-1)
    def frame(i,overview,close):
        k=int(ids[i]);t=float(trace['time'][k]);state=bt[k]
        data.qpos[:]=trace['qpos'][k];data.qvel[:]=trace['qvel'][k];data.ctrl[:]=trace['ctrl'][k]
        data.time=t;mujoco.mj_forward(model,data)
        # First camera: preserve the recognizable indoor + courtyard layout.
        wide=mujoco.MjvCamera();wide.lookat[:]=[-1.9,-7.6,.3]
        wide.azimuth=133;wide.elevation=-64;wide.distance=17.5
        overview.update_scene(data,camera=wide,scene_option=opt)
        left=Image.fromarray(overview.render())
        # Second camera: follow BOTH robots as they meet in the actual yard.
        near=mujoco.MjvCamera();r=data.body('base_link').xpos;s=data.body('spot_body').xpos
        middle=.55*r+.45*s
        near.lookat[:]=[middle[0],middle[1],.75]
        sep=np.linalg.norm(r[:2]-s[:2]);near.distance=float(np.clip(3.4+sep*.8,3.8,8.3))
        near.azimuth=118;near.elevation=-35
        close.update_scene(data,camera=near,scene_option=opt)
        right=Image.fromarray(close.render())
        image=Image.new('RGB',(1280,720),'#101b25')
        image.paste(left,(0,80));image.paste(right,(800,80))
        dr=ImageDraw.Draw(image)
        dr.rectangle((0,0,1279,79),fill='#142535')
        dr.text((18,14),'完整花园 · 室内出门 → 庭院会合 → 接触整理',font=font,fill='#e7f1f5')
        dr.text((20,51),f'MuJoCo 实际时钟 {t:05.1f}s / {result["simulated_seconds"]:.1f}s   |   左：场地全景   右：双机同框近景',font=tiny,fill='#b0c9d4')
        dr.rectangle((0,606,1279,719),fill='#132634')
        stage=('01  两机分别导航 · R1 从原花园室内穿实际外门' if t<r1_arrive else
               '02  R1 庭院等待 Spot 实际携箱到达' if t<grasp_start else
               '03  Spot 到达后 R1 才抓取/抬举左侧物体' if t<completed_at else
               '04  真正验收：左物体回到货架，箱体仍在托盘')
        dr.text((18,621),stage,font=font,fill='#8ee0cb')
        dr.text((18,659),f'R1 行为树：{state["node"]["r1"]}  [{state["status"]["r1"]}]',font=tiny,fill='#f4d390')
        dr.text((18,685),f'Spot 行为树：{state["node"]["spot"]}  [{state["status"]["spot"]}]',font=tiny,fill='#91c7e6')
        dr.text((824,622),f'到达先后：R1 {r1_arrive:.2f}s  →  Spot {spot_arrive:.2f}s',font=tiny,fill='#d6e8f1')
        dr.text((824,655),f'R1 开始抓取 {grasp_start:.2f}s · 左侧接触抬举 {result["r1_lift_contact_samples"]["left"]} 样本',font=tiny,fill='#d6e8f1')
        dr.text((824,685),'边界：Spot 初始已载货，无主动抓取/实物交接',font=tiny,fill='#d6e8f1')
        return image
    model.vis.global_.offwidth=800;model.vis.global_.offheight=526
    with mujoco.Renderer(model,width=800,height=526) as overview, \
         mujoco.Renderer(model,width=480,height=526) as close:
        if preview:
            for t,label in ((5,'expanded_preview_indoor.png'),(45,'expanded_preview_wait.png'),
                            (89,'expanded_preview_meet.png'),(105,'expanded_preview_grasp.png')):
                i=min(frames-1,round(t*FPS))
                frame(i,overview,close).save(OUT/label)
            return
        target=OUT/'video.mp4'
        writer=imageio.get_writer(str(target),fps=FPS,codec='libx264',quality=7,
            macro_block_size=1,output_params=['-pix_fmt','yuv420p','-movflags','+faststart'])
        try:
            for i in range(frames):
                shot=frame(i,overview,close)
                if i==min(frames-1,105*FPS):shot.save(OUT/'preview.png')
                writer.append_data(np.asarray(shot))
                if i%240==0:print(f'expanded garden replay {i}/{frames}',flush=True)
        finally:writer.close()
    reader=imageio.get_reader(str(target))
    try:decoded=reader.count_frames();actual_fps=reader.get_meta_data()['fps']
    finally:reader.close()
    assert decoded==frames and abs(actual_fps-FPS)<.01
    metadata={'mode':'read_only_physics_replay','frames':decoded,'fps':FPS,
        'duration_s':decoded/FPS,'scene_sha256':digest(SCENE),
        'trajectory_sha256':digest(OUT/'trajectory.npz'),
        'result_sha256':digest(OUT/'result.json'),
        'bt_trace_sha256':digest(OUT/'bt_trace.json'),
        'video_sha256':digest(target),'result_success':True,
        'scene_retains_full_original_nonroof':True}
    (OUT/'video_metadata.json').write_text(json.dumps(metadata,indent=2))
    print(json.dumps(metadata,indent=2))

if __name__=='__main__':
    arg=argparse.ArgumentParser();arg.add_argument('--preview',action='store_true');a=arg.parse_args()
    run(a.preview)
