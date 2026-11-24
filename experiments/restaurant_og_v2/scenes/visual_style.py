"""Optional architectural dressing; never alters existing collision or joint models."""
from copy import deepcopy
from pathlib import Path
import hashlib
import math
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
STYLE_VERSION = 'daylit_studio_v1'


def v(values):
    return ' '.join(f'{x:.7g}' for x in values)


def texture_assets(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(74)
    size = 1024
    y, x = np.mgrid[:size, :size]
    grain = np.sin(y * .075 + np.sin(x * .01) * 2) * 3 + rng.normal(0, 1.2, (size, size))
    planks = (x // 128)
    offset = rng.normal(0, 5, 8)[planks]
    shade = grain + offset
    wood = np.clip(np.array([163, 122, 80]) + shade[..., None], 0, 255).astype(np.uint8)
    seams = (x % 128 < 2) | ((y + (planks % 2) * 240) % 480 < 2)
    wood[seams] = [112, 86, 61]
    noise = rng.normal(0, 1.5, (size, size, 1))
    stone = np.clip(np.array([208, 207, 196]) + noise, 0, 255).astype(np.uint8)
    for _ in range(800):
        cx, cy = rng.integers(0, size, 2)
        radius = rng.integers(1, 5)
        colour = ([151, 155, 150], [182, 167, 147], [225, 225, 215])[rng.integers(3)]
        stone[max(0, cy-radius):cy+radius, max(0, cx-radius):cx+radius] = colour
    tile = (x % 512 < 2) | (y % 512 < 2)
    stone[tile] = [184, 185, 177]
    files = {}
    for name, pixels in [('oak', wood), ('terrazzo', stone)]:
        path = directory / (name + '.png')
        if not path.exists():
            Image.fromarray(pixels).save(path)
        files[name] = str(path.resolve())
    return files


def named_geometry_xml(xml):
    root = ET.fromstring(xml)
    for index, element in enumerate(root.findall('.//worldbody//geom')):
        if not element.get('name'):
            element.set('name', f'recorded_geom_{index}')
    return ET.tostring(root, encoding='unicode')


def dress(xml, task, asset_directory, *, width=2560, height=1440):
    root = ET.fromstring(named_geometry_xml(xml))
    world, asset = root.find('worldbody'), root.find('asset')
    if asset is None:
        asset = ET.SubElement(root, 'asset')
    visual = root.find('visual')
    if visual is None:
        visual = ET.SubElement(root, 'visual')
    for tag, attrs in [('global', {'offwidth': str(width), 'offheight': str(height)}),
                       ('quality', {'shadowsize': '4096', 'offsamples': '4'}),
                       ('headlight', {'ambient': '.25 .25 .25', 'diffuse': '.24 .24 .24', 'specular': '.06 .06 .06'}),
                       ('rgba', {'haze': '.79 .84 .87 1'})]:
        element = visual.find(tag)
        if element is None:
            element = ET.SubElement(visual, tag)
        element.attrib.update(attrs)
    files = texture_assets(asset_directory)
    materials = {
        'oak': dict(texture='presentation_oak_tex', texrepeat='3 3', texuniform='true', reflectance='.04', shininess='.18', specular='.14'),
        'floor': dict(texture='presentation_terrazzo_tex', texrepeat='10 8', texuniform='true', reflectance='.012', shininess='.12', specular='.10'),
        'plaster': dict(rgba='.91 .91 .86 1', specular='.04', shininess='.08'),
        'teal': dict(rgba='.15 .31 .30 1', specular='.15', shininess='.23'),
        'metal': dict(rgba='.28 .32 .33 1', specular='.45', shininess='.5'),
        'paper': dict(rgba='.84 .76 .60 1', specular='.06', shininess='.1'),
        'ceramic': dict(rgba='.94 .94 .88 1', specular='.4', shininess='.55'),
        'leaf': dict(rgba='.16 .30 .13 1', specular='.2', shininess='.22'),
        'glass': dict(rgba='.65 .80 .87 .32', specular='.6', shininess='.7'),
        'daylight': dict(rgba='.68 .81 .87 1', emission='.3', specular='.1'),
        'brass': dict(rgba='.55 .40 .21 1', specular='.5', shininess='.5'),
    }
    for name, path in files.items():
        ET.SubElement(asset, 'texture', name=f'presentation_{name}_tex', type='2d', file=path)
    for existing in list(asset.findall("texture[@type='skybox']")):
        asset.remove(existing)
    ET.SubElement(asset, 'texture', name='presentation_sky', type='skybox', builtin='gradient',
                  rgb1='.73 .82 .88', rgb2='.91 .92 .91', width='512', height='3072')
    for name, attrs in materials.items():
        ET.SubElement(asset, 'material', name='presentation_' + name, **attrs)
    for light in world.findall('light'):
        light.set('diffuse', '0 0 0')
        light.set('specular', '0 0 0')
        light.set('castshadow', 'false')
    ET.SubElement(world, 'light', name='presentation_window_key', directional='true',
                  pos='-4 3 6', dir='.5 -.35 -1', diffuse='.46 .45 .42',
                  specular='.13 .13 .12', castshadow='true')
    ET.SubElement(world, 'light', name='presentation_front_fill', directional='true',
                  pos='1 -5 4', dir='-.15 .45 -1', diffuse='.17 .19 .21', castshadow='false')
    ET.SubElement(world, 'light', name='presentation_back_fill', directional='true',
                  pos='4 5 4', dir='-.4 -.3 -1', diffuse='.09 .10 .10', castshadow='false')
    logistics = task['kind'] == 'drone'
    additions = []

    def geom(name, pos, size, material, kind='box', **kw):
        attrs = dict(name='presentation_' + name, type=kind, pos=v(pos), size=v(size),
                     material='presentation_' + material, contype='0', conaffinity='0', mass='0', group='2')
        attrs.update(kw)
        ET.SubElement(world, 'geom', **attrs)
        additions.append(attrs['name'])

    for geom_element in root.iter('geom'):
        name = geom_element.get('name', '')
        if name in ('ground', 'floor'):
            geom_element.set('material', 'presentation_floor')
            geom_element.set('rgba', '1 1 1 1')
        elif name == 'rear_wall':
            geom_element.set('material', 'presentation_plaster')
            geom_element.set('rgba', '1 1 1 1')
        elif name == 'walkway':
            geom_element.set('rgba', '.47 .50 .49 1')
        elif name.startswith(('station_', 'table_top')):
            geom_element.set('material', 'presentation_oak')
            geom_element.set('rgba', '1 1 1 1')
        elif name.startswith('warehouse_parcel_') or name == 'object_parcel_geom':
            geom_element.set('material', 'presentation_paper')
            geom_element.set('rgba', '1 1 1 1')
        elif name.startswith('floor_guide_'):
            geom_element.set('rgba', '.56 .60 .58 .10')

    geom('rear_upper', [0, 5.34, 2.65], [6.4, .04, .45], 'plaster')
    geom('rear_wainscot', [0, 5.245, .46], [6.38, .014, .46], 'metal' if logistics else 'teal')
    geom('rear_cap', [0, 5.22, .94], [6.38, .025, .024], 'oak')
    geom('rear_skirt', [0, 5.205, .065], [6.38, .018, .065], 'metal')
    for i, cx in enumerate((-4.0, -1.3, 1.4, 4.1)):
        geom(f'window_{i}_view', [cx, 5.238, 1.85], [1.02, .006, .70], 'daylight')
        for j, px in enumerate((cx - 1.07, cx, cx + 1.07)):
            geom(f'window_{i}_mullion_{j}', [px, 5.205, 1.85], [.027, .024, .75], 'oak')
        for j, z in enumerate((1.10, 2.60)):
            geom(f'window_{i}_horizontal_{j}', [cx, 5.205, z], [1.10, .025, .028], 'oak')
        geom(f'window_{i}_sill', [cx, 5.16, 1.075], [1.12, .12, .035], 'ceramic')
    for i, cx in enumerate((-4.9, 4.9)):
        geom(f'column_{i}', [cx, 4.85, 1.55], [.07, .07, 1.55], 'oak')
    geom('rear_beam', [0, 4.85, 3.0], [6.30, .08, .08], 'oak')

    def plant(name, cx, cy, z=0., scale=1.):
        geom(name + '_pot', [cx, cy, z+.18*scale], [.15*scale, .18*scale], 'ceramic', 'cylinder')
        geom(name + '_soil', [cx, cy, z+.365*scale], [.137*scale, .005], 'paper', 'cylinder')
        for branch in range(9):
            a = branch * 2.399
            high = z + (.48 + (branch % 4)*.105)*scale
            dx, dy = math.cos(a)*.12*scale, math.sin(a)*.12*scale
            geom(name + f'_stem_{branch}', [cx+dx*.5, cy+dy*.5, high-.10*scale],
                 [.008*scale, .14*scale], 'leaf', 'capsule', euler=v([.35*math.cos(a), .35*math.sin(a), a]))
            geom(name + f'_leaf_{branch}', [cx+dx, cy+dy, high],
                 [.16*scale, .065*scale, .016*scale], 'leaf', 'ellipsoid', euler=v([.3, .4, a]))

    def furniture(kind, name, xy, yaw=0.):
        from og_assets import selected
        body, assets, lo, hi, source_name = selected(kind)
        existing = {element.get('name') for element in asset}
        for element in assets:
            if element.get('name') not in existing:
                asset.append(deepcopy(element))
        outer = ET.SubElement(world, 'body', name='presentation_' + name,
                              pos=v([*xy, 0]), euler=v([0, 0, yaw]))
        body = deepcopy(body)
        body.set('pos', v([-((hi+lo)/2)[0], -((hi+lo)/2)[1], -lo[2]]))
        for index, element in enumerate(body.iter()):
            if element.get('name'):
                element.set('name', f'presentation_{name}_{index}')
            if element.tag == 'geom':
                element.set('contype', '0')
                element.set('conaffinity', '0')
                element.set('mass', '0')
                additions.append(element.get('name'))
        outer.append(body)

    for i, xy in enumerate(((-5.6, 2.9), (5.65, 2.8), (-5.5, -.1), (5.65, -1.7))):
        plant(f'plant_{i}', *xy, scale=1.25)
    geom('east_wall', [6.40, .1, 1.55], [.045, 5.2, 1.55], 'plaster')
    geom('east_wainscot', [6.34, .1, .46], [.014, 5.2, .46], 'metal' if logistics else 'teal')
    if not logistics:
        for i, xy in enumerate(((-3.6, -.22), (-3.6, 2.78), (3.6, -.22), (3.6, 2.78))):
            furniture('armchair', f'dining_chair_{i}', xy, math.pi)
        furniture('hanging_plant', 'hanging_plant_left', (-4.8, 4.8))
        original = mujoco.MjModel.from_xml_string(xml)
        data = mujoco.MjData(original)
        mujoco.mj_forward(original, data)
        for i, xy in enumerate(((-3.6, -1.1), (-3.6, 1.9), (3.6, -1.1), (3.6, 1.9))):
            prefix = f'og_table{(1, 2, 4, 7)[i]}_'
            body = world.find(f"body[@name='{prefix[:-1]}']")
            if body is None:
                continue
            ids = [j for j in range(original.ngeom) if original.geom(j).name and original.geom(j).name.startswith(prefix)]
            z = max(data.geom_xpos[j, 2] + original.geom_aabb[j, 5] for j in ids) if ids else .75
            z = min(z, 1.05)
            for j, offset in enumerate((-.36, .36)):
                geom(f'table_{i}_plate_{j}', [xy[0]+offset, xy[1], z+.018], [.115, .014], 'ceramic', 'cylinder')
                geom(f'table_{i}_cup_{j}', [xy[0]+offset, xy[1]+.22, z+.062], [.040, .050], 'ceramic', 'cylinder')
                geom(f'table_{i}_coffee_{j}', [xy[0]+offset, xy[1]+.22, z+.114], [.034, .003], 'oak', 'cylinder')
                geom(f'table_{i}_cutlery_{j}', [xy[0]+offset+.15, xy[1], z+.014], [.012, .10, .004], 'metal')
            plant(f'table_{i}_vase', xy[0], xy[1], z=z, scale=.30)
    else:
        for i, cx in enumerate((-4.9, 4.9)):
            for level in range(3):
                z = .45 + level*.50
                geom(f'shelf_{i}_{level}', [cx, 3.7, z], [.62, .38, .018], 'oak')
                for j in range(3):
                    px = cx + (j-1)*.36
                    geom(f'package_{i}_{level}_{j}', [px, 3.7, z+.13], [.15, .20, .11], 'paper')
                    geom(f'tape_{i}_{level}_{j}', [px, 3.7, z+.243], [.025, .201, .002], 'ceramic')
        for i, cx in enumerate((-4.9, 4.9)):
            for s in (-1, 1):
                geom(f'rack_{i}_{s}', [cx+s*.67, 3.7, .85], [.025, .40, .85], 'metal')
    styled = ET.tostring(root, encoding='unicode')
    manifest = {'version': STYLE_VERSION, 'visual_only': True, 'new_collision_geometry': 0,
                'added_visual_geoms': len(additions), 'decorative_geometry_names': additions,
                'texture_files': files, 'style': 'daylit oak and terrazzo cafe' if not logistics else 'daylit dispatch studio',
                'description': 'Architectural windows, wall panels, soft lighting and peripheral props; original robots, task cargo and collision shapes unchanged.',
                'xml_sha256': hashlib.sha256(styled.encode()).hexdigest()}
    return styled, manifest


def verify_physics(original, styled):
    if (original.nq, original.nv, original.nu) != (styled.nq, styled.nv, styled.nu):
        raise AssertionError('Visual dressing changed trajectory dimensions')
    checks = {
        'body': ('body_pos', 'body_quat', 'body_mass', 'body_inertia', 'body_ipos', 'body_iquat'),
        'joint': ('jnt_type', 'jnt_qposadr', 'jnt_dofadr', 'jnt_pos', 'jnt_axis', 'jnt_range', 'jnt_limited'),
        'geom': ('geom_type', 'geom_size', 'geom_pos', 'geom_quat', 'geom_contype', 'geom_conaffinity',
                 'geom_friction', 'geom_solref', 'geom_solimp', 'geom_margin', 'geom_gap'),
        'actuator': ('actuator_ctrlrange', 'actuator_gainprm', 'actuator_biasprm', 'actuator_gear'),
    }
    counts = {'body': original.nbody, 'joint': original.njnt, 'geom': original.ngeom, 'actuator': original.nu}
    for kind, fields in checks.items():
        for index in range(counts[kind]):
            view = getattr(original, kind)(index)
            name = view.name
            if name:
                other = getattr(styled, kind)(name).id
            else:
                other = index
            for field in fields:
                np.testing.assert_array_equal(getattr(original, field)[index], getattr(styled, field)[other],
                                              err_msg=f'Visual dressing changed {field}/{name}')
    added = [i for i in range(styled.ngeom) if (styled.geom(i).name or '').startswith('presentation_')]
    assert np.all(styled.geom_contype[added] == 0) and np.all(styled.geom_conaffinity[added] == 0)
    np.testing.assert_array_equal(original.dof_damping, styled.dof_damping)
    np.testing.assert_array_equal(original.dof_armature, styled.dof_armature)
    np.testing.assert_array_equal(original.opt.gravity, styled.opt.gravity)
    assert original.opt.timestep == styled.opt.timestep
    return {'passed': True, 'original_geometries_checked': original.ngeom,
            'original_bodies_checked': original.nbody, 'qpos_dimension': original.nq,
            'new_noncolliding_visual_geometries': len(added), 'physics_steps': 0,
            'note': 'Parameter identity audit, not a new physical rollout of the visually dressed room.'}
