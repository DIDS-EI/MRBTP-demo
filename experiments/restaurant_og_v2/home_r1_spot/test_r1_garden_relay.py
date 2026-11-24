"""隔离 R1 后半程：包裹初始化在门口，不是 Spot→R1 全链路证据。"""
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path
import shutil
import traceback

import mujoco
import numpy as np
from armed_delivery import Relay
import armed_delivery_scene as s
from spot_mobile_controller import SpotMobileController
from r1_mobile_controller import R1MobileController


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class R1StageRelay(Relay):
    def phase(self, robot, name, duration, command=None, done=None, minimum=0):
        def guarded_command():
            keys=('qpos','qvel','qacc','qacc_warmstart','act','qfrc_applied','xfrc_applied')
            before={k:getattr(self.data,k).copy() for k in keys}
            old_time=self.data.time
            command()
            assert self.data.time==old_time, '控制命令推进物理时间'
            for k in keys:
                assert np.array_equal(getattr(self.data,k),before[k]), '控制命令改写主状态 '+k
        return super().phase(robot,name,duration,guarded_command if command else None,done,minimum)

    def tick(self):
        super().tick()
        d, m = self.data, self.model
        audit = self.result['r1_audit']
        # 主循环的逐步状态守卫仍生效；此处只读取真实状态与接触。
        cargo = self.contacts()
        phase = self.phases['r1']
        carried = phase in ('face_and_carry','living_final_approach')
        if carried:
            audit['carry_steps'] += 1
            bilateral = bool(np.all(cargo['r1'] > .2))
            audit['carry_bilateral_steps'] += int(bilateral)
            audit['carry_min_pad_N'] = np.minimum(audit['carry_min_pad_N'], cargo['r1']).tolist()
            audit['carry_min_parcel_z'] = min(audit['carry_min_parcel_z'], float(d.body('parcel').xpos[2]))
            audit['carry_max_other_N'] = max(audit['carry_max_other_N'],cargo['other'])
            audit['carry_max_table_support_N'] = max(audit['carry_max_table_support_N'],sum(cargo['tables'].values()))
            if not bilateral:
                self.lost_contact += self.dt
                if self.lost_contact > .1:
                    raise AssertionError('运输期间双侧接触中断超过0.1s')
            else:
                self.lost_contact = 0.
        if phase == 'living_support_check':
            audit['release_steps'] += 1
            audit['release_min_support_N'] = min(audit['release_min_support_N'], cargo['tables']['living'])
            audit['release_max_pad_N'] = max(audit['release_max_pad_N'], float(max(cargo['r1'])))
            audit['release_max_other_N'] = max(audit['release_max_other_N'], cargo['other'])
        for con in d.contact:
            a, b = int(con.geom1), int(con.geom2)
            ra, rb = m.body_rootid[m.geom_bodyid[[a,b]]]
            if self.r1_root not in (ra, rb):
                continue
            other = b if ra == self.r1_root else a
            if m.body_rootid[m.geom_bodyid[other]] == 0:
                depth = max(0., -float(con.dist))
                if depth > audit['max_r1_static_penetration_m']:
                    audit['max_r1_static_penetration_m'] = depth
                    audit['worst_static_contact'] = [m.geom(a).name, m.geom(b).name, float(d.time)]
                assert depth < .012, f'R1静态碰撞深度超12mm：{m.geom(other).name} {depth}'
        if self.step % 25 == 0:
            self.evidence.append([float(d.time), *cargo['r1'], cargo['tables']['door'],
                                  cargo['tables']['living'], cargo['other'],
                                  *d.body('parcel').xpos, *self.r1.world_xy, self.r1.yaw])
            self.evidence_phase.append(phase)
        status = self.r1.status()['base']
        if status['state'] == 'active' and phase in ('face_and_approach', 'face_and_carry'):
            if status['speed'] < .001 and status['yaw_rate'] < .001:
                self.stall_time += self.dt
            else:
                self.stall_time = 0.
            if self.stall_time > 6.:
                self.result['stalled_status'] = status
                self.result['stalled_ctrl'] = d.ctrl[self.r1._base_a].tolist()
                raise AssertionError('R1连续6s无进展，保存现场停止有限试验')
        else:
            self.stall_time = 0.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', default='r1_stage_test')
    parser.add_argument('--seconds', type=float, default=700.)
    args = parser.parse_args()
    assert Path(args.attempt).name == args.attempt
    out = s.OUT / args.attempt
    out.mkdir(exist_ok=True)
    if (out / 'result.json').exists():
        prior = out / ('prior_' + sha(out / 'result.json')[:10])
        if not prior.exists():
            prior.mkdir()
            for f in out.iterdir():
                if f.is_file():
                    shutil.copy2(f, prior / f.name)
    s.OUT = out
    s.SCENE = out / 'scene.xml'
    watched = [s.HERE / name for name in ('expanded_garden.xml', 'spot_mobile_controller.py',
                                         'spot_controller_test/scene.xml', 'house.xml')]
    before = {str(p): sha(p) for p in watched}
    r = R1StageRelay(out, args.seconds)
    m, d = r.model, r.data
    # 仅初始化夹具；从屋内原始R1起点开始，绝不写R1初始姿态。
    q = m.jnt_qposadr[m.joint('parcel_free').id]
    d.qpos[q:q+7] = [*s.DOOR_TABLE, .685, math.cos(math.pi/4), 0, 0, math.sin(math.pi/4)]
    q = m.jnt_qposadr[m.joint('spot_freejoint').id]
    d.qpos[q:q+3] = [*s.SPOT_PARK, .46]
    mujoco.mj_forward(m, d)
    r.spot = SpotMobileController(m,d)
    r.r1 = R1MobileController(m,d)
    r.indices = {'spot':4, 'r1':1}
    r.evidence, r.evidence_phase = [], []
    r.lost_contact = r.stall_time = 0.
    r.result.update(scope='隔离 reset-at-door R1 验证；包裹起始在门口，不是整条双机任务通过',
                    initialized_fixture=dict(parcel_xyz=[*s.DOOR_TABLE,.685], parcel_yaw_deg=90,
                                             r1_start=s.START_R1.tolist(), spot_park=s.SPOT_PARK.tolist()),
                    protected_source_sha256=before,
                    r1_audit=dict(carry_steps=0,carry_bilateral_steps=0,carry_min_pad_N=[1e9,1e9],
                                  carry_min_parcel_z=1e9,carry_max_other_N=0.,carry_max_table_support_N=0.,
                                  release_steps=0,release_min_support_N=1e9,
                                  release_max_pad_N=0.,release_max_other_N=0.,max_r1_static_penetration_m=0.))
    sources = ('test_r1_garden_relay.py','r1_mobile_controller.py','armed_delivery.py','armed_delivery_scene.py')
    for name in sources:
        shutil.copy2(s.HERE/name, out/name)
    try:
        r.execute_r1()
        a = r.result['r1_audit']
        assert a['carry_steps'] > 0 and a['carry_bilateral_steps']/a['carry_steps'] > .99
        assert a['carry_max_other_N'] < .1 and a['carry_max_table_support_N'] < .1
        assert a['release_steps'] * r.dt >= 2.
        assert a['release_min_support_N'] > 1.8 and a['release_max_pad_N'] < .05
        assert a['release_max_other_N'] < .05
        assert np.linalg.norm(d.body('parcel').xpos[:2]-s.LIVING_TABLE) < .025
        r.result['label'] = '隔离 R1 后半程 PHYSICS PASS，非双机全程'
    except Exception as error:
        r.result['success'] = False
        r.result['errors'].append(str(error))
        r.result['failure_status'] = r.r1.status()
        traceback.print_exc()
    finally:
        r.result['protected_sources_unchanged'] = all(sha(p)==digest for p,digest in before.items())
        r.result['success'] &= r.result['protected_sources_unchanged']
        r.result['scene_manifest'] = json.loads((out/'scene_manifest.json').read_text())
        r.result['no_assistance_verified'] = bool(m.neq==0 and m.body_gravcomp[r.cargo]==0
            and not np.any(m.actuator_trntype == mujoco.mjtTrn.mjTRN_BODY))
        r.result['evidence_columns'] = ['time','pad1_N','pad2_N','door_support_N','living_support_N',
                                       'other_cargo_N','parcel_x','parcel_y','parcel_z','base_x','base_y','base_yaw']
        np.savez_compressed(out/'contact_evidence.npz', values=np.asarray(r.evidence),phase=np.asarray(r.evidence_phase))
        r.save()
    return 0 if r.result['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
