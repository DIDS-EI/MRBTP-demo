"""Compile/static-preview restaurant drafts. Does not execute task physics."""
from pathlib import Path
import sys, json, copy, math, argparse, subprocess, hashlib
import xml.etree.ElementTree as ET
from html import escape

HERE=Path(__file__).resolve().parent
BASE=HERE/'baseline'
sys.path.insert(0,str(BASE));sys.dont_write_bytecode=True
import mujoco
import numpy as np
from backends.mujoco_hetero.scene import build as baseline_scene, initialize
from backends.mujoco_hetero.backend import HeteroBackend
from core.envs.mujoco_hetero.models import models
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.btp import MRBTP


def config():return json.loads((HERE/'scenes/restaurant.json').read_text())
def vec(v):return ' '.join(str(float(x)) for x in v)


def restaurant_geometry(root,layout):
    world=root.find('worldbody')
    def geom(name,kind,pos,size,color,**kw):
        return ET.SubElement(world,'geom',name='restaurant_'+name,type=kind,pos=vec(pos),size=vec(size),rgba=vec(color),
                             contype='1',conaffinity='1',friction='.8 .005 .0001',**kw)
    wood=[.42,.24,.12,1];cream=[.83,.77,.65,1];green=[.21,.39,.3,1]
    ground=world.find("geom[@name='ground']")
    ground.set('type','box');ground.set('pos','.5 .6 -.04');ground.set('size','4 3 .04')
    ground.attrib.pop('material',None);ground.set('rgba','.58 .53 .45 1')
    geom('back_wall','box',[.5,3.6,1.1],[4,.045,1.1],cream)
    geom('left_wall','box',[-3.5,.6,.65],[.045,3,.65],cream)
    for table in layout['tables']:
        name=table['id'];x,y=table['xy']
        geom(name+'_top','box',[x,y,.735],[.42,.3,.025],wood)
        geom(name+'_pedestal','cylinder',[x,y,.355],[.06,.355],[.2,.2,.19,1])
        geom(name+'_foot','cylinder',[x,y,.035],[.24,.035],[.23,.24,.23,1])
        for k,dx in enumerate((-.62,.62)):
            geom(name+f'_seat{k}','box',[x+dx,y,.44],[.16,.18,.025],green)
            geom(name+f'_chairback{k}','box',[x+dx+math.copysign(.14,dx),y,.64],[.025,.18,.18],green)
            for j,(a,b) in enumerate(((-.12,-.13),(-.12,.13),(.12,-.13),(.12,.13))):
                geom(name+f'_chairleg{k}_{j}','box',[x+dx+a,y+b,.21],[.012,.012,.21],[.22,.23,.21,1])
        for k,dx in enumerate((-.18,.18)):
            geom(name+f'_plate{k}','cylinder',[x+dx,y,.768],[.09,.007],[.94,.92,.84,1])
            geom(name+f'_cup{k}','cylinder',[x+dx,y+.19,.799],[.031,.039],[.91,.89,.79,1])
        ET.SubElement(world,'site',name=name,pos=vec([x,y,.81]),size='.01',rgba='0 0 0 0')
    for item in layout['furniture']:
        name=item['id'];p=item['pos'];h=item['half'];kind=item['kind']
        if kind=='shelf':
            for z in (.08,.56,1.04,1.5):
                geom(name+str(z),'box',[p[0],p[1],z],[h[0],h[1],.025],wood)
            for dx in (-h[0]+.025,h[0]-.025):
                geom(name+str(dx),'box',[p[0]+dx,p[1],.78],[.025,h[1],.78],wood)
            for k,z in enumerate((.18,.66,1.14)):
                geom(name+'box'+str(k),'box',[p[0],p[1],z],[.23,.17,.07],[.72,.56,.29,1])
        elif kind=='plant':
            geom(name+'_pot','cylinder',p,[.18,.28],[.43,.25,.17,1])
            geom(name+'_leaves','ellipsoid',[p[0],p[1],.78],[.28,.25,.38],green)
        else:
            geom(name,'box',p,h,wood if kind=='counter' else [.54,.6,.6,1])
            if kind=='counter':geom(name+'_top','box',[p[0],p[1],p[2]+h[2]+.02],[h[0]+.03,h[1]+.03,.02],cream)
    geom('coffee_machine','box',[-2.3,-.5,1.22],[.22,.19,.18],[.15,.19,.2,1])
    for i in range(4):geom('bar_cup'+str(i),'cylinder',[-1.85+i*.14,-.42,1.085],[.04,.044],cream)
    # No ceilings/front wall: geometry stays visible without deleting colliders.


def task_spec(task_id):
    layout=config();task=next(t for t in layout['tasks'] if t['id']==task_id)
    spec=json.loads((BASE/'scenes/mujoco_hetero'/f"{task['baseline']}.json").read_text())
    spec['id']=task_id;spec['title']=task['name'];spec['goal']=task['goal']
    spec['restaurant_task']=task;spec['validation_status']=layout['status']
    return spec


def restaurant_xml(spec):
    root=ET.fromstring(baseline_scene(spec));restaurant_geometry(root,config())
    return ET.tostring(root,encoding='unicode')


def build_task(task_id,render=True):
    layout=config();task=next(t for t in layout['tasks'] if t['id']==task_id)
    spec=task_spec(task_id)
    out=HERE/'outputs'/task_id;out.mkdir(parents=True,exist_ok=True)
    xml=restaurant_xml(spec);(out/'scene.xml').write_text(xml)
    m=mujoco.MjModel.from_xml_string(xml);d=initialize(m,spec)
    # Symbolic plan only; never call the copied HeteroWorld or step().
    action_pairs=models(spec)
    action_lists=[[a for definition,a in action_pairs if definition['robot']==r['id']] for r in spec['robots']]
    planner_env=HeteroBackend.__new__(HeteroBackend)
    planner=MRBTP(planner_env,set(spec['goal']),set(spec['initial']),action_lists,num_agent=len(spec['robots']),max_time_limit=5)
    planner.planning()
    library=BehaviorLibrary(BASE/'core/envs/mujoco_hetero/behavior_lib')
    planner.get_btml_and_bt_ls(behavior_lib=[library.clone() for _ in spec['robots']])
    for r,bt in zip(spec['robots'],planner.bt_ls):bt.save_btml(str(out/(r['id']+'.bt')))
    (out/'task.json').write_text(json.dumps({'scenario':spec,'declared_initial':spec['initial'],
        'initial_measured':False,'goal':spec['goal'],'action_models':{r['id']:[a.to_dict() for a in acts] for r,acts in zip(spec['robots'],action_lists)},
        'tree_status':'generated, not executed; memory/cancel adapter must be bound before runtime'},ensure_ascii=False,indent=2))
    report={'task':task_id,'status':'COMPILED_AND_SYMBOLIC_PLANNED_ONLY','robots':len(spec['robots']),
        'trees':len(planner.bt_ls),'bodies':m.nbody,'geoms':m.ngeom,'actuators':m.nu,
        'initial_contacts':d.ncon,'dynamics_steps':0,'rollout_success':None,
        'largest_initial_penetration':max([max(0.,-float(c.dist)) for c in d.contact]+[0.]),
        'new_furniture_contact_pairs':[{'geom1':m.geom(int(c.geom1)).name,'geom2':m.geom(int(c.geom2)).name,'distance':float(c.dist)} for c in d.contact
            if (m.geom(int(c.geom1)).name.startswith('restaurant_') or m.geom(int(c.geom2)).name.startswith('restaurant_')) and c.dist<-.001],
        'notes':['家具/餐具固定背景；可操作物仍为40g餐盒代理','服务台标签代表配送目的地，不等于已经走到原编号餐桌','仅MuJoCo编译、FK和声明初态的符号规划，未验证接触行走或任务成功']}
    if render:
        from PIL import Image,ImageDraw,ImageFont
        opt=mujoco.MjvOption();opt.geomgroup[3]=0;opt.sitegroup[:]=0
        try:font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',20)
        except OSError:font=ImageFont.load_default()
        with mujoco.Renderer(m,width=960,height=640) as renderer:
            for mode in ('overview','action'):
                camera=mujoco.MjvCamera();p=layout['camera'][mode]
                camera.lookat[:]=p['lookat'];camera.distance=p['distance'];camera.azimuth=p['azimuth'];camera.elevation=p['elevation']
                renderer.update_scene(d,camera=camera,scene_option=opt)
                im=Image.fromarray(renderer.render());draw=ImageDraw.Draw(im)
                draw.rectangle([0,0,960,44],fill=(17,26,34));draw.text((16,11),task_id+' / STATIC DRAFT - NOT EXECUTED',font=font,fill=(225,238,242))
                im.save(out/(mode+'.png'))
    (out/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False),flush=True)


def index():
    layout=config();cards=[]
    for task in layout['tasks']:
        tid=task['id'];out=HERE/'outputs'/tid
        report=json.loads((out/'checks.json').read_text());definition=json.loads((out/'task.json').read_text())
        trees=''.join('<details><summary>'+escape(r['id'])+' · 行为树草案</summary><pre>'+escape((out/(r['id']+'.bt')).read_text())+'</pre></details>' for r in definition['scenario']['robots'])
        cards.append(f"<section><h2>{escape(task['name'])}</h2><p>{task['robot_count']} 台机器人 / {report['trees']} 棵符号树 · 动力学执行 0 步</p><img src='{tid}/overview.png'><details><summary>操作区静态近景</summary><img src='{tid}/action.png'></details>{trees}<a href='{tid}/task.json'>initial / goal / 每机动作模型</a> · <a href='{tid}/scene.xml'>场景 MJCF</a> · <a href='{tid}/checks.json'>仅静态检查结果</a></section>")
    html='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>餐厅场景草案 v1</title><style>body{background:#111923;color:#e5edf5;font:16px/1.75 -apple-system,"PingFang SC",sans-serif;margin:0}main{max-width:1050px;margin:auto;padding:35px 24px}h1{font-size:36px}h2{font-size:22px}p,li{color:#adc0cb}a{color:#7dd6c2}section{background:#1b2935;border:1px solid #324855;border-radius:14px;padding:24px;margin:22px 0}img{width:100%;border-radius:8px}pre{white-space:pre-wrap;background:#101b25;padding:18px;font-size:12px}summary{cursor:pointer;padding:10px 0}.notice{border-left:4px solid #e0b26c;background:#26333c;padding:18px}code{color:#9fddca}</style><main><p>RESTAURANT V1 / INDEPENDENT COPY</p><h1>餐厅场景、任务与接口草案</h1><div class="notice">现有版本原样保留。此版本仅完成场景布置、任务配置、关键接口和后续计划。<b>未执行动力学任务，静态图片和符号树不是成功证明。</b></div><p>参考 restaurant_tasks 的主吧台、侧吧台与编号餐桌主题，新增8张餐桌、餐椅、吧台、咖啡机、餐具、储物架与植物。中央保留现有机器人工作单元；配送目的地先以低位服务台表示，不宣称完成全餐厅导航。无人机限定无顾客的隔离后厨。</p><p><a href="../README.md">后续实施计划</a> · <a href="../interfaces.py">关键接口</a> · <a href="../scenes/restaurant.json">餐厅布局与任务配置</a> · <a href="../COPY_MANIFEST.json">复制来源与哈希</a></p>'''+''.join(cards)+'''<section><h2>下一步按门槛推进</h2><ol><li>校准餐厅通道、装卸站点与台面高度；检查机械臂/负载/旋翼扫掠净空。</li><li>接入 observation / motion / safety 接口，按真实接触刷新谓词，不写符号假状态。</li><li>逐个验证 Load、WalkLoaded、FlyLoaded、Unload；先低速空载再轻载。</li><li>绑定每机一棵树，加入资源锁、动作取消、超时与故障反例。</li><li>确认全部轨迹与源代码一致后，再录无遮挡全景和动作近景视频。</li></ol></section></main></html>'''
    (HERE/'outputs/index.html').write_text(html)


def verify_snapshot():
    manifest=json.loads((HERE/'COPY_MANIFEST.json').read_text())
    changed=[i['source'] for i in manifest['items'] if hashlib.sha256(Path(i['source']).read_bytes()).hexdigest()!=i['sha256']]
    corrupt=[i['copy'] for i in manifest['items'] if hashlib.sha256((HERE/i['copy']).read_bytes()).hexdigest()!=i['sha256']]
    if changed or corrupt:raise RuntimeError({'changed_original':changed,'changed_snapshot':corrupt})
    print('Original and baseline snapshot hashes unchanged:',len(manifest['items']))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--task');p.add_argument('--all',action='store_true');p.add_argument('--no-render',action='store_true');a=p.parse_args()
    if a.all:
        for t in config()['tasks']:
            subprocess.run([sys.executable,'-B',str(Path(__file__)), '--task',t['id']]+(['--no-render'] if a.no_render else []),check=True)
        if not a.no_render:index()
        verify_snapshot()
    elif a.task:build_task(a.task,not a.no_render)
    else:p.error('Choose --all or --task TASK_ID')
