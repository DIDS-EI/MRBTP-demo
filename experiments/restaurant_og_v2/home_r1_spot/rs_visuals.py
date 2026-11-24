"""Selected genuine rs_garden mesh+texture prefabs, scaled inside collision proxies.

The roofless house does not import the source garden's walls or floor. These
render-only meshes remain inside independent real box colliders in house.xml.
"""
from pathlib import Path
import copy
import xml.etree.ElementTree as ET
import numpy as np
import mujoco

SOURCE=Path('/Users/yishuaicai/mywork/OmniEmbodiedAgent/mujoco_workspace/rs_garden_mujoco/rs_garden.xml')
PREFABS={'living_sofa':'sofa_mnfbbh_0',
         'living_coffee_table':'coffee_table_fqluyq_0',
         'entry_bench':'ottoman_ycfbsd_0',
         'entry_cabinet':'shelf_njwsoa_0'}

def _text(a):return ' '.join(f'{float(x):.8g}' for x in a)

def append(root, obstacles):
    src=ET.parse(SOURCE).getroot()
    assets={e.get('name'):e for e in src.find('asset')}
    bodies={e.get('name'):e for e in src.findall('./worldbody/body')}
    output=[]
    for label,x,y,hx,hy,hz,_color in obstacles:
        if label not in PREFABS:continue
        body=bodies[PREFABS[label]]
        original=body.find('geom')
        mesh=copy.deepcopy(assets[original.get('mesh')]); material=copy.deepcopy(assets[original.get('material')])
        texture=copy.deepcopy(assets[material.get('texture')])
        texture.set('name','home_'+label+'_texture')
        material.set('name','home_'+label+'_material');material.set('texture',texture.get('name'))
        mesh.set('name','home_'+label+'_mesh')
        p=Path(mesh.get('file'))
        if not p.is_absolute():p=SOURCE.parent/src.find('compiler').get('meshdir')/p
        if not p.exists() or not Path(texture.get('file')).exists():raise FileNotFoundError((p,texture.get('file')))
        mesh.set('file',str(p.resolve()))
        # Measure the mesh's local AABB under its actual OG asset scale.
        probe=ET.Element('mujoco',model='home_mesh_probe')
        ET.SubElement(probe,'asset').append(copy.deepcopy(mesh))
        w=ET.SubElement(probe,'worldbody')
        ET.SubElement(w,'geom',name='probe',type='mesh',mesh=mesh.get('name'))
        model=mujoco.MjModel.from_xml_string(ET.tostring(probe,encoding='unicode'))
        center=np.asarray(model.geom_aabb[0,:3]);half=np.asarray(model.geom_aabb[0,3:])
        # Source body quaternion encodes the original furniture orientation.
        quat=np.fromstring(body.get('quat','1 0 0 0'),sep=' ')
        rot=np.zeros(9);mujoco.mju_quat2Mat(rot,quat)
        world_half=np.abs(rot.reshape(3,3))@half
        desired=np.array([hx,hy,hz])*.96
        scale=min(1.,float(np.min(desired/np.maximum(world_half,1e-5))))
        old=np.fromstring(mesh.get('scale','1 1 1'),sep=' ')
        mesh.set('scale',_text(old*scale))
        root.find('asset').extend((texture,material,mesh))
        deco=ET.SubElement(root.find('worldbody'),'body',name='rs_'+label,
                           pos=_text((x,y,hz)),quat=body.get('quat','1 0 0 0'))
        ET.SubElement(deco,'geom',name='rs_'+label+'_visual',type='mesh',mesh=mesh.get('name'),
                      material=material.get('name'),pos=_text(-center*scale),
                      contype='0',conaffinity='0',group='2',mass='0')
        output.append({'instance':label,'source_body':body.get('name'),'source_xml':str(SOURCE),
                       'source_mesh':str(p.resolve()),'scale':scale,
                       'fits_collision_box_half':desired.tolist()})
    return output
