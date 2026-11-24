"""Triple-view READ-ONLY MuJoCo replay; refuses to publish partial physics."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import mujoco
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import imageio.v2 as imageio
import doorstep_delivery_scene as scene

OUT=scene.OUT
FPS=12
PHYSICS_SECONDS_PER_VIDEO_SECOND=4  # accelerated replay, physical timestamps shown in frames
FONT='/System/Library/Fonts/STHeiti Medium.ttc'

def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda:stream.read(2**20),b''):digest.update(part)
    return digest.hexdigest()

def run(preview=False):
    report=json.loads((OUT/'result.json').read_text())
    if not report['success'] or report['label']!='PHYSICS PASS':
        raise RuntimeError('refusing to publish a partial doorstep transfer')
    assert report['bt_status']=={'r1':'SUCCESS','spot':'SUCCESS'}
    assert all(report['bt_index'][r]==len(report['behavior_trees'][r]) for r in ('r1','spot'))
    assert all(report['support_samples'][x]>5 for x in ('on_tray_initial','on_door','on_living_table','two_pad_lift'))
    with np.load(OUT/'trajectory.npz') as z:
        trace={k:z[k].copy() for k in ('time','qpos','qvel','ctrl')}
    bt=json.loads((OUT/'bt_trace.json').read_text())
    assert len(bt)==len(trace['time'])
    model=mujoco.MjModel.from_xml_path(str(scene.SCENE));data=mujoco.MjData(model)
    assert trace['qpos'].shape[1]==model.nq
    model.vis.global_.offwidth=800;model.vis.global_.offheight=526
    opts=mujoco.MjvOption();opts.geomgroup[3]=0;opts.sitegroup[:]=0
    try:headline=ImageFont.truetype(FONT,18);small=ImageFont.truetype(FONT,14)
    except OSError:headline=ImageFont.load_default();small=headline
    events={e['event']:e['t'] for e in report['events']}
    duration=float(trace['time'][-1]);count=math.ceil(duration*FPS/PHYSICS_SECONDS_PER_VIDEO_SECOND)+1
    indices=np.minimum(np.searchsorted(trace['time'],
        np.arange(count)*PHYSICS_SECONDS_PER_VIDEO_SECOND/FPS),len(bt)-1)
    def render_at(frame_index,wide,dog,r1):
        i=int(indices[frame_index]);t=float(trace['time'][i])
        data.qpos[:]=trace['qpos'][i];data.qvel[:]=trace['qvel'][i]
        data.ctrl[:]=trace['ctrl'][i];data.time=t
        mujoco.mj_forward(model,data)
        w=mujoco.MjvCamera();spos=data.body('spot_body').xpos
        rpos=data.body('base_link').xpos
        w.lookat[:]=[-1.7,float(np.clip((spos[1]+rpos[1])/2.,-8.5,-5.8)),.35]
        w.azimuth=133;w.elevation=-62
        w.distance=float(np.clip(17.+.65*abs(spos[1]-rpos[1]),18.,27.))
        wide.update_scene(data,camera=w,scene_option=opts)
        left=Image.fromarray(wide.render())
        def follow(renderer,body,distance,azimuth):
            c=mujoco.MjvCamera();p=data.body(body).xpos
            c.lookat[:]=[p[0],p[1],.78 if body=='base_link' else .51]
            c.distance=distance;c.azimuth=azimuth
            c.elevation=-72 if body=='base_link' else -32
            renderer.update_scene(data,camera=c,scene_option=opts)
            return Image.fromarray(renderer.render())
        top=follow(dog,'spot_body',2.6,118)
        bottom=follow(r1,'base_link',3.5,122)
        image=Image.new('RGB',(1280,720),'#14212c')
        image.paste(left,(0,78));image.paste(top,(800,78));image.paste(bottom,(800,341))
        draw=ImageDraw.Draw(image)
        draw.rectangle((0,0,1279,77),fill='#172a37')
        draw.text((16,12),'场景 6 · 花园门 → 门口物理卸载 → R1 送入客厅',font=headline,fill='#eff6f5')
        draw.text((16,49),f'物理时间 {t:06.1f}s / {duration:.1f}s · 视频 4× 快放   左：全景    右上：Spot    右下：R1',font=small,fill='#bcd6dd')
        draw.rectangle((801,78,1279,105),fill='#223d4b');draw.text((812,81),'SPOT / 机械狗跟随',font=small,fill='#91c7e6')
        draw.rectangle((801,341,1279,367),fill='#223d4b');draw.text((812,344),'R1 PRO / 机器人跟随',font=small,fill='#f7cf94')
        draw.rectangle((0,605,1279,719),fill='#142836')
        state=bt[i]
        draw.text((16,616),f'Spot: {state["node"]["spot"]} [{state["status"]["spot"]}]',font=small,fill='#9dd6f3')
        draw.text((16,648),f'R1 Pro: {state["node"]["r1"]} [{state["status"]["r1"]}]',font=small,fill='#f7cf94')
        draw.text((16,680),'同一自由箱：托盘 → 电动门口台 → 改装接触吸附指垫 → 客厅桌（无瞬移/焊接）',font=small,fill='#bad8ce')
        def timeof(event):return f'{events[event]:.1f}s' if event in events else '未发生'
        draw.text((827,618),'Spot门口到达 '+timeof('spot_garden_gate_to_house_door_arrived'),font=small,fill='#e5f0f2')
        draw.text((827,649),'屋门实体支撑 '+timeof('spot_package_unloaded_and_lifted'),font=small,fill='#e5f0f2')
        draw.text((827,680),'客厅桌面稳定 '+timeof('same_package_sustained_on_living_table'),font=small,fill='#e5f0f2')
        return image
    with mujoco.Renderer(model,width=800,height=526) as wide, \
         mujoco.Renderer(model,width=480,height=263) as dog, \
         mujoco.Renderer(model,width=480,height=263) as r1:
        if preview:
            for fraction,label in ((.05,'preview_start.png'),(.5,'preview_mid.png'),(.85,'preview_transfer.png')):
                render_at(round((count-1)*fraction),wide,dog,r1).save(OUT/label)
            return
        video=OUT/'video.mp4'
        writer=imageio.get_writer(str(video),fps=FPS,codec='libx264',quality=7,
            macro_block_size=1,output_params=['-pix_fmt','yuv420p','-movflags','+faststart'])
        try:
            for frame_index in range(count):
                image=render_at(frame_index,wide,dog,r1)
                if frame_index==int(.87*count):image.save(OUT/'preview.png')
                writer.append_data(np.asarray(image))
                if frame_index%250==0:print('triple view',frame_index,'/',count,flush=True)
        finally:writer.close()
    decoder=imageio.get_reader(str(video))
    try:frames=decoder.count_frames();fps=decoder.get_meta_data()['fps']
    finally:decoder.close()
    assert frames==count and abs(fps-FPS)<.01
    metadata={'mode':'read_only_same_package_replay','frames':frames,'fps':FPS,
        'duration_s':frames/FPS,'physics_seconds_per_video_second':PHYSICS_SECONDS_PER_VIDEO_SECOND,
        'scene_sha256':sha(scene.SCENE),
        'result_sha256':sha(OUT/'result.json'),'trajectory_sha256':sha(OUT/'trajectory.npz'),
        'bt_trace_sha256':sha(OUT/'bt_trace.json'),'video_sha256':sha(video),
        'result_success':True,'view_layout':'overview left, Spot upper right, R1 lower right'}
    (OUT/'video_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2))
    print(json.dumps(metadata,ensure_ascii=False,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview',action='store_true')
    a=parser.parse_args();run(a.preview)
