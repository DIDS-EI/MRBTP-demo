"""Compile OG-material task scenes and optional static design artifacts.
Physical success is produced only by runtime.py; avoid build --all after publication.
"""
from pathlib import Path
import sys,json,math,hashlib,subprocess,argparse
from copy import deepcopy
import xml.etree.ElementTree as ET
from html import escape

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'baseline'));sys.dont_write_bytecode=True
import mujoco,numpy as np
from PIL import Image,ImageDraw,ImageFont
from og_assets import append as append_og, SOURCE, vec
from behavior_lib.actions import design
from backends.mujoco_hetero.scene import build as hetero_scene, initialize as init_hetero
from backends.mujoco.scene_builder import build_scene as panda_scene


def config():return json.loads((HERE/'scenes/tasks.json').read_text())

def make_spec(task):
    folder='mujoco' if task['kind']=='panda' else 'mujoco_hetero'
    spec=json.loads((HERE/'baseline/scenes'/folder/(task['baseline']+'.json')).read_text())
    spec.update(id=task['id'],title=task['title'],stations=task['stations'],kind=task['kind'])
    spec['robots']=[dict(id=r['id'],kind=r['kind'],base=r['initial'],yaw=r['yaw']) for r in task['robots']]
    if task['kind']=='panda':
        # Wide enough for three separated stations (source/handoff0/handoff1/goal).
        half_x=1.5 if len(task['robots'])>=3 else 1.1
        spec['table']={'center':[0,-.12,.68],'half_size':[half_x,.65,.04]}
    else:
        spec['docks']=task['docks'];spec['obstacles']=[]
        spec['max_sim_time']=0
        if task['kind']=='go2':
            # Longer, slightly narrower walkway so the Go2 has a real multi-stop
            # lane (start -> pickup -> delivery -> retreat) at one consistent
            # height, with lateral clearance for the Fetch bases below.
            if 'lane' in spec:
                spec['lane']['half'][0] = 2.2
                spec['lane']['half'][1] = .26
            spec['ground_z']=spec.get('ground_z',.12)
        if task['kind']=='spot':
            spec['obstacles']=[{'name':'threshold','pos':task['threshold']['center'],'half':task['threshold']['half']}]
        if task['kind']=='drone':spec['pad_top']=.36;spec['cruise_z']=1.15
    return spec


def create(task):
    spec=make_spec(task)
    xml=panda_scene(spec) if task['kind']=='panda' else hetero_scene(spec)
    root=ET.fromstring(xml);world=root.find('worldbody')
    logistics=task['kind']=='drone'
    # Bright, diffuse daylit restaurant; cooler teal and warm safety accents
    # distinguish the drone's logistics warehouse. No physics proxy is hidden.
    for light in world.findall('light'):
        local=('top' in light.get('name','') or light.get('mode')=='trackcom')
        light.set('diffuse',('.14 .14 .14' if local else '.34 .35 .36') if logistics else
                  ('.13 .12 .11' if local else '.38 .35 .31'))
        light.set('specular','.014 .014 .014' if local else '.030 .030 .030')
    root.find('visual/headlight').set('diffuse','.26 .26 .26')
    root.find('visual/headlight').set('specular','.025 .025 .025')
    ET.SubElement(world,'light',name='daylight_fill',pos='-3 -3 4',dir='.32 .32 -1',
                  diffuse='.26 .29 .32' if logistics else '.29 .27 .24',specular='.012 .012 .012')
    ground=world.find("geom[@name='floor']") if task['kind']=='panda' else world.find("geom[@name='ground']")
    ground.set('type','box');ground.set('size','6.4 5.2 .04');ground.set('pos','0 .1 -.04')
    ground.attrib.pop('material',None)
    ground.set('rgba','.78 .84 .85 1' if logistics else '.88 .79 .66 1')
    ET.SubElement(world,'geom',name='rear_wall',type='box',pos='0 5.3 1.2',size='6.4 .045 1.2',
                  rgba='.79 .87 .88 1' if logistics else '.94 .88 .76 1')
    # Visual-only wayfinding marks do not change route clearance or support.
    for i in range(-5,6):
        ET.SubElement(world,'geom',name=f'floor_guide_{i}',type='box',
                      pos=f'{i} -3.35 .005',size='.012 1.1 .002',
                      rgba='.35 .67 .71 .55' if logistics else '.68 .52 .34 .24',
                      contype='0',conaffinity='0',mass='0')
    if logistics:
        for i,x in enumerate((-5.3,-4.55,4.55,5.3)):
            ET.SubElement(world,'geom',name=f'warehouse_rack_{i}',type='box',pos=f'{x} -3.5 .6',
                          size='.12 .6 .6',rgba='.26 .47 .53 1')
            for j in range(3):
                ET.SubElement(world,'geom',name=f'warehouse_parcel_{i}_{j}',type='box',
                              pos=f'{x} {-3.85+j*.35:.6g} 1.27',size='.14 .13 .065',
                              rgba='.91 .65 .36 1' if j%2 else '.52 .72 .76 1')
        ET.SubElement(world,'geom',name='dispatch_header',type='box',pos='0 5.22 1.88',
                      size='2.2 .012 .26',rgba='.13 .45 .51 1',contype='0',conaffinity='0',mass='0')
    for name in ('supply_bin_0','supply_bin_1','supply_box_0','supply_box_1'):
        g=world.find(f"geom[@name='{name}']")
        if g is not None:world.remove(g)
    if task['kind']=='drone':
        # Narrow pads in y: the X2 landing gear is a compact center footprint,
        # and this keeps clear lateral separation from the mobile Fetch bases.
        for g in world.findall("geom[@name]"):
            if (g.get('name') or '').startswith('pad_'):
                g.set('size','.30 .16 ' + g.get('size').split()[-1])
        # The four rotor swept volumes must remain collision-enabled: task
        # geometry and loading stand-offs, rather than collision masks, provide
        # clearance. The original X2 mesh and the modified physical tray stay.
        for g in root.iter('geom'):
            if (g.get('name') or '').startswith('drone_rotor'):
                g.set('contype','1'); g.set('conaffinity','1')
    # Differential-wheel mobile base. The base keeps planar slide/slide/hinge
    # degrees of freedom but carries no direct actuator; MuJoCo moves them only
    # through elliptic wheel-ground friction, so this is a genuine differential
    # drivetrain rather than a holonomic planar servo. The wheels pre-load 5 mm
    # into the ground so they carry the weight and hold a stable normal force,
    # while the base skirt is frictionless (a caster pad, not a brake).
    for robot in task['robots']:
        if robot['kind']!='fetch':continue
        rid=robot['id'];b=world.find(f"body[@name='{rid}_base_link']");act=root.find('actuator')
        for axis,jtype,vector,ctrlrange in [('x','slide','1 0 0','-8 8'),('y','slide','0 1 0','-8 8'),('yaw','hinge','0 0 1','-9.4248 9.4248')]:
            ET.SubElement(b,'joint',name=rid+'_nav_'+axis,type=jtype,axis=vector,
                          damping='.5',armature='0',limited='true',range=ctrlrange)
        g=root.find(f".//geom[@name='{rid}_base_link_collision']")
        if g is not None:g.set('friction','.001 .005 .0001')
        for side,sgn in (('l',1),('r',-1)):
            wheel=ET.SubElement(b,'body',name=rid+'_wheel_'+side,pos=f'0 {sgn*.18:.6g} .070')
            ET.SubElement(wheel,'joint',name=rid+'_wheel_'+side+'_joint',type='hinge',axis='0 1 0',limited='false')
            # Explicit contype/conaffinity/group override the base_link childclass
            # (fetch_robot) that would otherwise mark the wheel visual-only.
            ET.SubElement(wheel,'geom',name=rid+'_wheel_'+side+'_geom',type='sphere',
                          size='.075',mass='.25',
                          contype='1',conaffinity='1',group='0',
                          friction='2 .01 .001',condim='3',solref='.005 1',solimp='.95 .99 .001',
                          rgba='.07 .08 .10 1')
            ET.SubElement(act,'motor',name=rid+'_wheel_'+side+'_motor',joint=rid+'_wheel_'+side+'_joint',
                          ctrllimited='true',ctrlrange='-40 40',forcelimited='true',forcerange='-120 120')
    if logistics:
        warehouse=[{'kind':'shelf','id':'shelf_north','xy':[-4.9,3.7],'yaw':1.5707963268},
                   {'kind':'shelf','id':'shelf_south','xy':[4.9,3.7],'yaw':1.5707963268},
                   {'kind':'serving_cart','id':'dispatch_cart','xy':[-5.35,-.5],'yaw':0},
                   {'kind':'fridge','id':'cold_chain','xy':[5.4,-.5],'yaw':0}]
        furniture=warehouse
    else:
        furniture=config()['furniture']
    provenance=[append_og(root,f['kind'],f['id'],f['xy'],f['yaw']) for f in furniture]
    # Station/docking markers are transparent sites, not invisible colliders.
    palette={'start':'0.35 .65 1 .35','work':'1 .7 .15 .35','goal':'.15 .85 .58 .35','retreat':'.7 .5 1 .35'}
    for r in task['robots']:
        for key in ('initial','work','retreat'):
            if key not in r:continue
            pos=r[key]
            ET.SubElement(world,'site',name=r['id']+'_'+key+'_marker',type='cylinder',pos=vec([pos[0],pos[1],.012]),
                          size='.21 .004',rgba=palette['start' if key=='initial' else key])
    for name,pos in task['stations'].items():
        ET.SubElement(world,'site',name='planned_'+name,type='sphere',pos=vec(np.array(pos)+[0,0,.03]),size='.025',rgba='.25 .95 .55 .75')
    return spec,ET.tostring(root,encoding='unicode'),provenance


def initialize(m,spec,kind):
    if kind!='panda':return init_hetero(m,spec)
    d=mujoco.MjData(m)
    for r in spec['robots']:
        home=[0,-.4,0,-2.1,0,1.7,math.pi/4]
        for i,v in enumerate(home,1):d.qpos[m.jnt_qposadr[m.joint(r['id']+f'_joint{i}').id]]=v
        for i in (1,2):d.qpos[m.jnt_qposadr[m.joint(r['id']+f'_finger_joint{i}').id]]=.04
    mujoco.mj_forward(m,d);return d


def _font(size):
    try:return ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',size)
    except OSError:return ImageFont.load_default()


def render(m,d,out,task):
    opt=mujoco.MjvOption();opt.geomgroup[3]=0
    with mujoco.Renderer(m,width=1100,height=720) as renderer:
        for name,lookat,distance,elev in [('overview',[0,0,0.7],13.7,-58),('workcell',[0,-.1,.65],6.6 if task['kind']!='panda' else 3.5,-46)]:
            c=mujoco.MjvCamera();c.lookat[:]=lookat;c.distance=distance;c.azimuth=90;c.elevation=elev
            renderer.update_scene(d,camera=c,scene_option=opt)
            im=Image.fromarray(renderer.render());dr=ImageDraw.Draw(im)
            dr.rectangle([0,0,1100,46],fill=(18,28,38));dr.text((16,11),task['id']+' / OG ASSETS / STATIC DESIGN - NOT EXECUTED',font=_font(21),fill=(232,244,250))
            im.save(out/(name+'.png'))


def plan_diagram(task,out):
    im=Image.new('RGB',(1100,800),(18,28,38));dr=ImageDraw.Draw(im)
    def xy(p):return (550+float(p[0])*90,390-float(p[1])*78)
    for f in config()['furniture']:
        x,y=xy(f['xy']);dr.rounded_rectangle([x-36,y-30,x+36,y+30],8,fill=(52,68,73));dr.text((x-30,y-7),f['id'],font=_font(12),fill=(183,198,201))
    colors=[(110,186,244),(241,191,95),(134,212,175)]
    for r,color in zip(task['robots'],colors):
        start=xy(r['initial']);work=xy(r['work']);dr.line([start,work],fill=color,width=3)
        for p,label,rad in [(start,r['id']+' start',7),(work,r['id']+' work',10)]:
            dr.ellipse([p[0]-rad,p[1]-rad,p[0]+rad,p[1]+rad],fill=color);dr.text((p[0]+12,p[1]-20),label,font=_font(15),fill=color)
    if task['kind']!='panda':
        a=xy(task['docks']['pickup']);b=xy(task['docks']['delivery']);dr.line([a,b],fill=(224,159,91),width=4)
        dr.text(((a[0]+b[0])/2-45,a[1]+12),f'{np.linalg.norm(np.array(task["docks"]["delivery"])[:2]-np.array(task["docks"]["pickup"])[:2]):.2f}m carry',font=_font(15),fill=(224,159,91))
    for name,p in task['stations'].items():
        q=xy(p);dr.rectangle([q[0]-7,q[1]-7,q[0]+7,q[1]+7],fill=(121,241,178));dr.text((q[0]-26,q[1]-29),name,font=_font(16),fill=(121,241,178))
    dr.text((22,18),task['id']+' / PLANNED POSITIONS - NOT A NAVIGATION SOLUTION',font=_font(22),fill=(230,240,247))
    dr.text((22,744),'Arrows = separated start/work intentions. Concurrent execution and swept-path safety remain unimplemented.',font=_font(17),fill=(181,198,209))
    im.save(out/'layout.png')


def check_symbolic(task,groups):
    state=set(task['initial']);heads={r:0 for r in groups};rounds=[]
    while any(heads[r]<len(groups[r]) for r in groups):
        ready=[(r,groups[r][heads[r]]) for r in groups if heads[r]<len(groups[r]) and set(groups[r][heads[r]]['pre'])<=state]
        if not ready:break
        rounds.append([a['name'] for r,a in ready])
        for r,a in ready:state-=set(a['del']);state|=set(a['add']);heads[r]+=1
    return {'mode':'offline symbolic design consistency only, no BT execution or physical success',
            'all_actions_reachable':all(heads[r]==len(groups[r]) for r in groups),'goal_reachable':set(task['goal'])<=state,'rounds':rounds,
            'missing_goal':sorted(set(task['goal'])-state)}


def build(taskid):
    cfg=config();task=next(t for t in cfg['tasks'] if t['id']==taskid)
    out=HERE/'outputs'/taskid;out.mkdir(exist_ok=True,parents=True)
    spec,xml,assets=create(task)
    m=mujoco.MjModel.from_xml_string(xml);d=initialize(m,spec,task['kind'])
    (out/'scene.xml').write_text(xml)
    groups,trees=design(task)
    for r,tree in trees.items():(out/(r+'.bt.json')).write_text(json.dumps(tree,ensure_ascii=False,indent=2))
    (out/'actions.json').write_text(json.dumps(groups,ensure_ascii=False,indent=2))
    (out/'task.json').write_text(json.dumps(task,ensure_ascii=False,indent=2))
    (out/'og_assets.json').write_text(json.dumps(assets,ensure_ascii=False,indent=2))
    footprint=[]
    for c in d.contact:
        a,b=int(c.geom1),int(c.geom2)
        if c.dist < -.002:footprint.append({'geoms':[m.geom(a).name,m.geom(b).name],'depth':float(-c.dist)})
    separation={r['id']:float(np.linalg.norm(np.array(r['initial'])[:2]-np.array(r['work'])[:2])) for r in task['robots']}
    symbolic=check_symbolic(task,groups)
    summary={'task':taskid,'validation':'STATIC_COMPILE_AND_DESIGN_ONLY','physics_steps':0,'rollout_success':None,
             'robots':len(task['robots']),'tree_blueprints':len(trees),'og_instances':len(assets),'geoms':m.ngeom,'actuators':m.nu,
             'start_to_work_distance_m':separation,'initial_penetrations_gt_2mm':footprint,'symbolic_design_check':symbolic,
             'fetch_base':'not applicable; fixed Panda arms' if task['kind']=='panda' else 'two independently motor-driven contact wheels; x/y/yaw passive planar base',
             'asset_files_exist':True}
    if not symbolic['goal_reachable']:raise RuntimeError(symbolic)
    (out/'checks.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    render(m,d,out,task);plan_diagram(task,out)
    print(json.dumps(summary,ensure_ascii=False),flush=True)


def index():
    cfg=config();cards=[]
    for task in cfg['tasks']:
        t=task['id'];out=HERE/'outputs'/t;r=json.loads((out/'checks.json').read_text())
        trees=''.join(f'<details><summary>{escape(bot["id"])} 的独立BT草案</summary><pre>{escape((out/(bot["id"]+".bt.json")).read_text())}</pre></details>' for bot in task['robots'])
        concurrent=''.join('<li>'+' ∥ '.join(escape(x) for x in group)+'</li>' for group in task['concurrent_windows'])
        distances=' / '.join(f'{k}: {v:.2f}m' for k,v in r['start_to_work_distance_m'].items())
        cards.append(f'<section><h2>{escape(task["title"])}</h2><p>{r["robots"]} 机器人 / {r["tree_blueprints"]} 棵手工设计BT · 物理执行0步</p><img src="{t}/overview.png"><details open><summary>操作区 / 点位规划</summary><div class="cols"><img src="{t}/workcell.png"><img src="{t}/layout.png"></div></details><p>初始→操作位：{distances}。固定Franka以关节home→台面点位区分。</p><h3>计划并行窗口</h3><ul>{concurrent}</ul>{trees}<p><a href="{t}/scene.xml">完整场景MJCF</a> · <a href="{t}/task.json">点位与initial/goal</a> · <a href="{t}/actions.json">每机动作模型</a> · <a href="{t}/og_assets.json">OG素材来源</a> · <a href="{t}/checks.json">静态检查</a></p></section>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>OG餐厅v2 · 四任务协作草案</title><style>body{margin:0;background:#111c25;color:#e5edf4;font:16px/1.75 -apple-system,"PingFang SC",sans-serif}main{max-width:1240px;margin:auto;padding:38px 24px}h1{font-size:36px}h2{font-size:24px}p,li{color:#b2c4cf}a{color:#8bddca}section{margin:26px 0;padding:24px;background:#1b2b36;border:1px solid #344e5d;border-radius:15px}img{width:100%;border-radius:9px}.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}summary{cursor:pointer;padding:12px 0}pre{background:#0f1b24;white-space:pre-wrap;padding:15px;font-size:12px}.warn{padding:20px;border-left:4px solid #deb571;background:#283a45}code{color:#9cd7c9}@media(max-width:720px){.cols{grid-template-columns:1fr}main{padding:20px 12px}}</style><main><p>RESTAURANT BRUNCH ASSETS / V2 DESIGN ONLY</p><h1>真实OG餐厅素材，分开的任务点位。</h1><div class="warn"><b>仅场景和协作设计，不是新物理成功演示。</b>保留v1与原任务；四套新配置分别在共享餐厅模型中布置多机器人。每机BT、资源互斥和并行动作窗口是草案，未连接多机并发动力学。静态图不表示机器人已经移动到目标。</div><p>使用原 restaurant_brunch 中真实网格、纹理和材质：餐桌、扶手椅、主/侧吧台、冰箱、货架、餐车。重排家具而非照搬拥挤原布局；原OG模型关闭了碰撞，本草案补了显式近似碰撞体。桌高约0.83m、吧台约1.24m，操作继续用0.55/0.60m独立交接台。</p><p>初始待机位与装卸位拉开约1.8–2.3m，载运段约2.65–2.80m；双Franka基座相隔1.0m，源→中转→目标每段0.55m。不把固定臂伪装成移动机器人。</p><p><a href="../README.md">分阶段计划与运行说明</a> · <a href="../interfaces.py">并发与控制关键接口</a> · <a href="../scenes/tasks.json">四任务布局</a> · <a href="../COPY_MANIFEST.json">副本来源</a></p>'''+''.join(cards)+'</main></html>'
    (HERE/'outputs/index.html').write_text(page)


def verify():
    manifest=json.loads((HERE/'COPY_MANIFEST.json').read_text())
    for f in manifest['files']:
        assert hashlib.sha256(Path(f['source']).read_bytes()).hexdigest()==f['sha256']
        assert hashlib.sha256((HERE/f['copy']).read_bytes()).hexdigest()==f['sha256']
    from interfaces import ResourceCoordinator,Intent,RestaurantRuntime,one_control_cycle
    c=ResourceCoordinator();a=Intent('fetch0','A',frozenset({'left'}),(-3,-2,0,-1,0,2));b=Intent('fetch1','B',frozenset({'right'}),(1,-2,0,3,0,2))
    assert c.request(a) and c.request(b) and len(c.active)==2
    assert not c.request(Intent('go2','C',frozenset({'left'}),(4,0,0,5,1,1)))
    assert not c.request(Intent('go2','D',frozenset(),(-2,-1,0,2,1,1)))
    assert c.revoke_unrequested({'fetch1':'B'})==[a]
    class TestAdapter:
        def __init__(self):self.writes=[];self.steps=0;self.starts=[]
        def observe(self):return frozenset()
        def start(self,intent,parameters):self.starts.append(intent.robot)
        def stop(self,robot):pass
        def write_controls(self,robot,dt):self.writes.append(robot)
        def integrate_once(self,dt):self.steps+=1
        def verify_effects(self,intent):return False
    class TestTree:
        def __init__(self,intent):self.intent=intent
        def tick(self,observation):return self.intent
    adapter=TestAdapter();coord=ResourceCoordinator()
    one_control_cycle({'fetch0':TestTree(a),'fetch1':TestTree(b)},adapter,coord,{'fetch0':{},'fetch1':{}})
    assert adapter.steps==1 and set(adapter.writes)=={'fetch0','fetch1'} and len(adapter.starts)==2
    try:RestaurantRuntime().run()
    except NotImplementedError:pass
    else:raise AssertionError('Scaffold accidentally allowed rollout')
    from html.parser import HTMLParser
    class Links(HTMLParser):
        def handle_starttag(self,tag,attrs):
            for k,v in attrs:
                if k in ('src','href') and not v.startswith(('http','#')):assert (HERE/'outputs'/v).exists(),v
    Links().feed((HERE/'outputs/index.html').read_text())
    assets=sorted({Path(p) for t in config()['tasks'] for a in json.loads((HERE/'outputs'/t['id']/'og_assets.json').read_text()) for p in a['assets']})
    proof={'status':'STATIC_AND_INTERFACE_TESTS_PASS','rollout_validated':False,'original_files_unchanged':len(manifest['files']),
           'tasks':4,'og_asset_files':len(assets),'og_source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
           'asset_sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in assets},
           'scheduler_unit_tests':['two unrelated robots concurrently admitted','same zone denied','swept AABB overlap denied','stale action revoked','two controller intents and exactly one shared clock step (mock adapter)'],
           'caveat':'Interface unit tests do not certify collision avoidance or distributed physical execution.'}
    (HERE/'outputs/validation.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    print('Four static scenes and interface tests passed. Original snapshot unchanged:',len(manifest['files']))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--task');p.add_argument('--all',action='store_true');a=p.parse_args()
    if a.all:
        for task in config()['tasks']:subprocess.run([sys.executable,'-B',str(Path(__file__)),'--task',task['id']],check=True)
        index();verify()
    elif a.task:build(a.task)
    else:p.error('select --all or --task')
