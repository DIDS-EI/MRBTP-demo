"""Open heterogeneous workcells, preserving original robot identity/dynamics."""
from pathlib import Path
import json
import math
import xml.etree.ElementTree as ET
import numpy as np
import mujoco
from .fetch import append_fetch, ARM_JOINTS, FINGER_JOINTS, HOME
from .legged import append_legged, HOME_LEGS, ARM_HOME
from .drone import append_drone

ROOT = Path(__file__).resolve().parents[2]


def load_spec(name):
    return json.loads((ROOT / 'scenes/mujoco_hetero' / f'{name}.json').read_text()) if isinstance(name, str) else name


def values(a):
    return ' '.join(str(float(x)) for x in a)


def build(spec):
    root = ET.Element('mujoco', model=spec['id'])
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(root, 'option', timestep='.002', gravity='0 0 -9.81', integrator='implicitfast', cone='elliptic', iterations='80')
    visual = ET.SubElement(root, 'visual')
    ET.SubElement(visual, 'global', offwidth='1280', offheight='800')
    ET.SubElement(visual, 'quality', shadowsize='2048', offsamples='2')
    ET.SubElement(visual, 'headlight', ambient='.35 .35 .35', diffuse='.65 .65 .65')
    asset = ET.SubElement(root, 'asset')
    ET.SubElement(asset, 'texture', name='ground_checker', type='2d', builtin='checker', width='512', height='512', rgb1='.21 .25 .29', rgb2='.27 .31 .35')
    ET.SubElement(asset, 'material', name='ground_mat', texture='ground_checker', texrepeat='4 4')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'light', pos='0 -1 4', dir='.1 .2 -1', diffuse='.7 .7 .7')
    ET.SubElement(world, 'geom', name='ground', type='plane', size='5 4 .1', material='ground_mat', friction='.9 .005 .0001')
    def box(name, pos, half, color='.4 .5 .55 1'):
        return ET.SubElement(world, 'geom', name=name, type='box', pos=values(pos), size=values(half), rgba=color,
                             friction='.9 .005 .0001', solref='.008 1', solimp='.95 .99 .001')
    if 'lane' in spec:
        box('walkway', spec['lane']['center'], spec['lane']['half'], '.42 .46 .5 1')
    for name, p in spec['stations'].items():
        box('station_' + name, [p[0], p[1], p[2]-.014], [.095, .085, .014], '.55 .4 .27 1')
        top = p[2]-.028
        for dx in (-.075, .075):
            for dy in (-.065, .065):
                box('leg_'+name+str(dx)+str(dy), [p[0]+dx,p[1]+dy,top/2], [.012,.012,top/2], '.22 .27 .32 1')
        ET.SubElement(world, 'site', name='marker_'+name, type='box', pos=values([p[0],p[1],p[2]+.0005]), size='.035 .035 .0005', rgba='.22 .8 .67 .7')
    if spec['kind'] == 'drone':
        for name, pos in spec['docks'].items():
            z = spec['pad_top']
            box('pad_' + name, [pos[0],pos[1],z/2], [.29,.28,z/2], '.23 .31 .36 1')
    for obstacle in spec.get('obstacles', []):
        box('obstacle_'+obstacle['name'], obstacle['pos'], obstacle['half'], '.73 .41 .16 1')
    for robot in spec['robots']:
        prefix = robot['id'] + '_'
        if robot['kind'] == 'fetch':
            append_fetch(root, prefix, robot['base'], robot['yaw'])
        elif robot['kind'] == 'drone':
            append_drone(root, prefix, robot['base'], robot['yaw'])
            # Lower removable rims so Fetch fingers can descend without touching
            # walls. The original narrow test tray is unchanged on disk.
            tray = next(b for b in root.iter('body') if b.get('name') == prefix+'tray')
            for g in tray.findall('geom'):
                n = g.get('name')
                if n.endswith('tray_floor'):
                    g.set('size', '.085 .085 .004')
                elif 'tray_wall_' in n:
                    axis = n[-2]
                    sign = 1 if n[-1] == 'p' else -1
                    pos = [0,0,.118]
                    pos[0 if axis=='x' else 1] = sign*.082
                    g.set('pos',values(pos))
                    g.set('size', '.003 .085 .002' if axis=='x' else '.079 .003 .002')
        else:
            append_legged(root, robot['kind'], prefix, robot['base'], robot['yaw'])
            labels=('FL','FR','RL','RR') if robot['kind']=='go2' else ('FL','FR','HL','HR')
            for g in root.iter('geom'):
                if g.get('name') in [prefix+x for x in labels]:
                    # The source rubber-foot solimp permits centimetre sinkage.
                    # Use an explicit firmer sole, with contact still solved.
                    g.set('solimp','.9 .95 .002')
                    g.set('solref','.006 1')
            if robot['kind']=='spot':
                # Keep the manipulator folded; rear-deck tray avoids its elbow.
                tray=next(b for b in root.iter('body') if b.get('name')==prefix+'tray')
                tray.set('pos','-.24 0 .12')
    for obj in spec['objects']:
        if obj['initial'] == 'carrier':
            c = next(r for r in spec['robots'] if r['id']==spec['carrier'])
            topoff = .126 if c['kind']=='spot' else .081
            pos = np.array(c['base']) + [-.24 if c['kind']=='spot' else -.07,0,topoff + obj['half'][2]]
        else:
            pos = np.array(spec['stations'][obj['initial']]) + [0,0,obj['half'][2]]
        b = ET.SubElement(world, 'body', name='object_'+obj['id'], pos=values(pos))
        ET.SubElement(b, 'freejoint', name='object_'+obj['id']+'_free')
        ET.SubElement(b, 'geom', name='object_'+obj['id']+'_geom', type='box', size=values(obj['half']),
                      mass=str(obj['mass']), rgba=values(obj['rgba']), friction='1.2 .005 .0001', condim='4', solref='.008 1', solimp='.95 .99 .001')
    # Workcell context is outside the robots' path, not removed from physics.
    for i, x in enumerate((-.55,1.95)):
        box(f'supply_bin_{i}', [x,.65,.18], [.12,.12,.18], '.22 .42 .48 1')
        box(f'supply_box_{i}', [x,.65,.4], [.075,.075,.04], '.75 .62 .37 1')
    return ET.tostring(root, encoding='unicode')


def initialize(model, spec):
    d = mujoco.MjData(model)
    for robot in spec['robots']:
        p = robot['id']+'_'
        if robot['kind']=='fetch':
            for name,v in zip(ARM_JOINTS, HOME):
                d.qpos[model.jnt_qposadr[model.joint(p+name).id]] = v
            for name in FINGER_JOINTS:
                d.qpos[model.jnt_qposadr[model.joint(p+name).id]] = .05
        elif robot['kind'] in ('go2','spot'):
            labels = ['FL','FR','RL','RR'] if robot['kind']=='go2' else ['fl','fr','hl','hr']
            names = ([f'{l}_{j}_joint' for l in labels for j in ('hip','thigh','calf')] if robot['kind']=='go2'
                     else [f'{l}_{j}' for l in labels for j in ('hx','hy','kn')])
            for name,v in zip(names, HOME_LEGS[robot['kind']]):
                d.qpos[model.jnt_qposadr[model.joint(p+name).id]] = v
            if robot['kind']=='spot':
                for name,v in zip(('arm_sh0','arm_sh1','arm_el0','arm_el1','arm_wr0','arm_wr1','arm_f1x'),ARM_HOME):
                    d.qpos[model.jnt_qposadr[model.joint(p+name).id]] = v
    mujoco.mj_forward(model,d)
    # Source keyframe root heights are not exact sole clearance. Calibrate only
    # the reset pose so a model never starts with feet sunk in the ground.
    for robot in spec['robots']:
        if robot['kind'] not in ('go2','spot'):continue
        p=robot['id']+'_'
        names=('FL','FR','RL','RR') if robot['kind']=='go2' else ('FL','FR','HL','HR')
        feet=[model.geom(p+n).id for n in names]
        low=min(d.geom_xpos[g,2]-model.geom_size[g,0] for g in feet)
        dz=max(0.,spec.get('ground_z',0)-low)
        b=model.body(p+('base' if robot['kind']=='go2' else 'body')).id
        qa=model.jnt_qposadr[model.body_jntadr[b]]
        d.qpos[qa+2]+=dz
        for obj in spec['objects']:
            if obj['initial']=='carrier' and robot['id']==spec['carrier']:
                q=model.jnt_qposadr[model.joint('object_'+obj['id']+'_free').id]
                d.qpos[q+2]+=dz
    mujoco.mj_forward(model,d)
    return d
