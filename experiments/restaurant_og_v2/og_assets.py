"""Read-only selection of real restaurant_brunch meshes and materials.
Original scene is kinematic; add explicit approximate collision primitives,
never advertise source OG meshes as prevalidated dynamic collision shapes.
"""
from pathlib import Path
from copy import deepcopy
from functools import lru_cache
import xml.etree.ElementTree as ET
import hashlib, math
import numpy as np
import mujoco

SOURCE=Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/scene_editor_web/scene_library/xml/restaurant_brunch.xml')
KINDS=('breakfast_table','armchair','bar','shelf','fridge','serving_cart')


def vec(x):return ' '.join(f'{v:.8g}' for v in x)


@lru_cache(None)
def selected(kind):
    root=ET.parse(SOURCE).getroot()
    b=deepcopy(next(x for x in root.findall('worldbody/body') if x.get('name','').startswith(kind+'_')))
    original=b.get('name');b.set('pos','0 0 0');b.set('quat','1 0 0 0')
    for body in b.iter('body'):
        for e in list(body):
            if e.tag in ('joint','freejoint','inertial'):body.remove(e)
    assets={e.get('name'):e for e in root.find('asset')}
    needed=set()
    def collect(e):
        for key in ('mesh','material','texture'):
            name=e.get(key)
            if name and name not in needed:
                needed.add(name);collect(assets[name])
    for e in b.iter():collect(e)
    copied=[]
    for e in root.find('asset'):
        if e.get('name') not in needed:continue
        e=deepcopy(e)
        if e.get('file'):
            folder=Path(root.find('compiler').get('meshdir','')) if e.tag=='mesh' else SOURCE.parent
            p=Path(e.get('file'));p=p if p.is_absolute() else folder/p
            if not p.is_file():raise FileNotFoundError(p)
            e.set('file',str(p))
        copied.append(e)
    for e in b.iter('geom'):
        e.set('contype','0');e.set('conaffinity','0');e.set('group','2')
    r=ET.Element('mujoco');ET.SubElement(r,'compiler',angle='radian')
    a=ET.SubElement(r,'asset');a.extend(deepcopy(copied));ET.SubElement(r,'worldbody').append(deepcopy(b))
    m=mujoco.MjModel.from_xml_string(ET.tostring(r,encoding='unicode'));d=mujoco.MjData(m);mujoco.mj_forward(m,d)
    points=[]
    signs=np.array([[x,y,z] for x in (-1,1) for y in (-1,1) for z in (-1,1)])
    for g in range(m.ngeom):
        local=m.geom_aabb[g,:3]+signs*m.geom_aabb[g,3:]
        points.extend(local@d.geom_xmat[g].reshape(3,3).T+d.geom_xpos[g])
    lo=np.min(points,axis=0);hi=np.max(points,axis=0)
    return b,copied,lo,hi,original


def append(root,kind,name,xy,yaw=0):
    body,assets,lo,hi,original=selected(kind)
    asset=root.find('asset');existing={e.get('name') for e in asset}
    for e in assets:
        if e.get('name') not in existing:asset.append(deepcopy(e));existing.add(e.get('name'))
    world=root.find('worldbody');h=(hi-lo)/2
    outer=ET.SubElement(world,'body',name='og_'+name,pos=vec([*xy,0]),euler=vec([0,0,yaw]))
    b=deepcopy(body);b.set('name','og_'+name+'_visual');b.set('pos',vec([-((hi+lo)/2)[0],-((hi+lo)/2)[1],-lo[2]]))
    for i,e in enumerate(b.iter()):
        if e is not b and e.get('name'):e.set('name','og_'+name+'_'+str(i))
    outer.append(b)
    def box(label,p,size):
        ET.SubElement(outer,'geom',name='og_'+name+'_'+label,type='box',pos=vec(p),size=vec(size),
                      group='3',contype='1',conaffinity='1',friction='.8 .01 .001',rgba='.5 .4 .3 .2')
    H=2*h[2]
    if kind=='breakfast_table':
        box('top',[0,0,H-.022],[h[0],h[1],.022])
        box('stem',[0,0,(H-.044)/2],[.055,.055,(H-.044)/2])
        box('base',[0,0,.02],[h[0]*.55,h[1]*.55,.02])
    elif kind=='armchair':
        seat=H*.47
        box('seat',[0,0,seat],[h[0]*.92,h[1]*.88,.035])
        box('back',[0,h[1]*.88,(seat+H)/2],[h[0],.04,(H-seat)/2])
        for i,(x,y) in enumerate(((-1,-1),(-1,1),(1,-1),(1,1))):
            box('leg'+str(i),[x*h[0]*.72,y*h[1]*.68,seat/2],[.022,.022,seat/2])
    else:box('solid_proxy',[0,0,h[2]],h)
    c,s=math.cos(yaw),math.sin(yaw);ex=abs(c)*h[0]+abs(s)*h[1];ey=abs(s)*h[0]+abs(c)*h[1]
    return {'instance':name,'kind':kind,'source_body':original,'position':xy,'yaw':yaw,
            'size_m':(hi-lo).tolist(),'aabb':[xy[0]-ex,xy[1]-ey,xy[0]+ex,xy[1]+ey],
            'collision':'primitive approximation; source visual meshes/materials retained',
            'source_xml':str(SOURCE),'assets':[e.get('file') for e in assets if e.get('file')]}
