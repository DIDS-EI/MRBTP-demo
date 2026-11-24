"""桌面 Panda 场景；保留 Menagerie 的碰撞、腱和手指等式约束。"""
from copy import deepcopy
from pathlib import Path
import os
import math
import xml.etree.ElementTree as ET

PANDA_XML = Path(os.environ.get('MRBTP_PANDA_XML', str(Path.home() / 'mywork/mjlab_demo/franka_demos/assets/mujoco_menagerie/franka_emika_panda/panda.xml'))).expanduser()


def _s(values):
    return ' '.join(f'{float(v):.9g}' for v in values)


def build_scene(spec):
    root = ET.Element('mujoco', model=str(spec.get('id', 'panda_relay')))
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true')
    ET.SubElement(root, 'option', timestep='0.002', integrator='implicitfast',
                  gravity='0 0 -9.81', cone='elliptic', iterations='80', tolerance='1e-9')
    ET.SubElement(root, 'size', njmax='4000', nconmax='1000')
    visual = ET.SubElement(root, 'visual')
    ET.SubElement(visual, 'quality', shadowsize='2048', offsamples='2')
    ET.SubElement(visual, 'global', offwidth='1280', offheight='960', azimuth='120', elevation='-25')
    ET.SubElement(visual, 'headlight', diffuse='.65 .65 .65', ambient='.3 .3 .3', specular='.2 .2 .2')
    defaults = ET.SubElement(root, 'default')
    ET.SubElement(defaults, 'geom', friction='1.2 .005 .0001', solref='.006 1', solimp='.95 .99 .001')
    asset = ET.SubElement(root, 'asset')
    ET.SubElement(asset, 'texture', name='floor_tex', type='2d', builtin='checker',
                  width='512', height='512', rgb1='.21 .25 .29', rgb2='.25 .29 .33')
    ET.SubElement(asset, 'material', name='floor_mat', texture='floor_tex', texrepeat='6 6', reflectance='.06')
    world = ET.SubElement(root, 'worldbody')
    ET.SubElement(world, 'light', name='key_light', pos='0 -1 3.8', dir='0 .25 -1', diffuse='.85 .85 .85')
    ET.SubElement(world, 'geom', name='floor', type='plane', size='4 3 .1', material='floor_mat')
    table = spec.get('table', {'center': [0, -.12, .68], 'half_size': [1, .55, .04]})
    center, half = table['center'], table['half_size']
    ET.SubElement(world, 'geom', name='table_top', type='box', pos=_s(center), size=_s(half),
                  rgba='.71 .60 .46 1')
    ET.SubElement(world, 'geom', name='table_edge', type='box',
                  pos=_s([center[0], center[1], center[2] - half[2] - .02]),
                  size=_s([half[0] - .005, half[1] - .005, .02]), rgba='.19 .23 .28 1')
    leg_top = center[2] - half[2] - .04
    for i, (sx, sy) in enumerate(((-1, -1), (-1, 1), (1, -1), (1, 1))):
        ET.SubElement(world, 'geom', name=f'table_leg_{i}', type='box',
                      pos=_s([center[0] + sx * (half[0] - .09), center[1] + sy * (half[1] - .09), leg_top / 2]),
                      size=_s([.035, .035, leg_top / 2]), rgba='.18 .22 .26 1')
    palette = [(0.12, .64, .73), (.9, .61, .18), (.36, .63, .45), (.63, .46, .81)]
    offset = 1 if spec.get('obstacles') else (2 if len(spec['robots']) == 3 else 0)
    for i, (name, pos) in enumerate(spec['stations'].items()):
        color = palette[(i + offset) % len(palette)]
        ET.SubElement(world, 'site', name=f'station_{name}', type='cylinder',
                      pos=_s([pos[0], pos[1], pos[2] + .0003]), size='.065 .0002', rgba=_s([*color, .25]))
        for k in range(32):
            a, b = 2 * math.pi * k / 32, 2 * math.pi * (k + 1) / 32
            ET.SubElement(world, 'site', name=f'station_{name}_ring_{k}', type='capsule',
                          fromto=_s([pos[0] + .067 * math.cos(a), pos[1] + .067 * math.sin(a), pos[2] + .001,
                                     pos[0] + .067 * math.cos(b), pos[1] + .067 * math.sin(b), pos[2] + .001]),
                          size='.0015', rgba=_s([*color, 1]))
    for obstacle in spec.get('obstacles', []):
        ET.SubElement(world, 'geom', name=f"obstacle_{obstacle['name']}", type='box',
                      pos=_s(obstacle['pos']), size=_s(obstacle['half_size']), rgba=_s(obstacle.get('rgba', [.30, .36, .43, 1])))
    # 台面后沿的固定料盒与器具在工作路径外；均有真实碰撞。
    tray_y, top = center[1] + half[1] - .085, center[2] + half[2]
    for i, x in enumerate((center[0] - half[0] + .18, center[0] + half[0] - .18)):
        ET.SubElement(world, 'geom', name=f'tray_{i}_floor', type='box', pos=_s([x, tray_y, top + .006]),
                      size='.11 .065 .006', rgba='.22 .29 .35 1')
        for j, (dx, dy, size) in enumerate(((0, -.065, [.115, .005, .028]), (0, .065, [.115, .005, .028]),
                                           (-.11, 0, [.005, .065, .028]), (.11, 0, [.005, .065, .028]))):
            ET.SubElement(world, 'geom', name=f'tray_{i}_wall_{j}', type='box',
                          pos=_s([x + dx, tray_y + dy, top + .028]), size=_s(size), rgba='.30 .38 .45 1')
        ET.SubElement(world, 'geom', name=f'tool_{i}', type='capsule', pos=_s([x, tray_y, top + .021]),
                      size='.009 .065', euler='0 1.57079633 0', rgba='.65 .69 .72 1')
    sections = {name: ET.SubElement(root, name) for name in ('contact', 'tendon', 'equality', 'actuator')}
    template = ET.parse(PANDA_XML).getroot()
    references = {'class', 'childclass', 'mesh', 'material', 'texture', 'joint', 'joint1', 'joint2',
                  'body', 'body1', 'body2', 'site', 'site1', 'site2', 'geom', 'geom1', 'geom2',
                  'tendon', 'tendon1', 'tendon2', 'actuator', 'target'}
    for robot in spec['robots']:
        prefix = f"{robot['id']}_"
        panda = deepcopy(template)
        # 隐式 mesh 名来自文件名，先显式命名再统一加前缀。
        for elem in panda.findall('asset/*'):
            if 'file' in elem.attrib:
                elem.set('name', elem.get('name', Path(elem.get('file')).stem))
                elem.set('file', str((PANDA_XML.parent / 'assets' / elem.get('file')).resolve()))
        for i, elem in enumerate(panda.iter()):
            if elem.tag in {'body', 'geom', 'joint', 'site', 'light', 'camera', 'exclude'} and 'name' not in elem.attrib:
                # default 的模板元素、腱引用不是模型实例，不能随意添加 name。
                if any(elem is child for section in ('worldbody', 'contact', 'equality')
                       for child in panda.find(section).iter()):
                    elem.set('name', f'{elem.tag}_{i}')
            for attr in ('name', *references):
                if attr in elem.attrib:
                    elem.set(attr, prefix + elem.get(attr))
        for child in panda.find('default'):
            defaults.append(child)
        for child in panda.find('asset'):
            asset.append(child)
        for child in panda.find('worldbody'):
            if child.tag == 'body':
                child.set('pos', _s(robot['base']))
                child.set('euler', _s([0, 0, robot.get('yaw', math.pi / 2)]))
                for body in child.iter('body'):
                    body.set('gravcomp', '1')
                hand = next(b for b in child.iter('body') if b.get('name') == prefix + 'hand')
                ET.SubElement(hand, 'site', name=prefix + 'tcp', pos='0 0 .103', size='.004', rgba='0 0 0 0')
            world.append(child)
        for section, output in sections.items():
            for child in panda.find(section):
                output.append(child)
    for obj in spec['objects']:
        shape = obj.get('shape', 'box')
        if shape != 'box':
            raise ValueError(f'目前严格抓取仅支持 box，收到 {shape!r}')
        size = obj.get('half_size', [.023] * 3)
        pos = list(spec['stations'][obj['station']])
        pos[2] += size[2]
        pos = [a + b for a, b in zip(pos, obj.get('spawn_offset', [0, 0, 0]))]
        body = ET.SubElement(world, 'body', name=f"object_{obj['id']}", pos=_s(pos))
        ET.SubElement(body, 'freejoint', name=f"object_{obj['id']}_free")
        ET.SubElement(body, 'geom', name=f"object_{obj['id']}_geom", type='box', size=_s(size),
                      mass=str(obj.get('mass', .07)), rgba=_s(obj.get('rgba', [.9, .3, .1, 1])), condim='4')
    return ET.tostring(root, encoding='unicode')
