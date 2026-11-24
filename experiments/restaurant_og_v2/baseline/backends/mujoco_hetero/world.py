"""Shared-clock heterogeneous dynamics. No execution-state teleport or weld."""
import math
import numpy as np
import mujoco
from .scene import build, initialize, load_spec
from .fetch import FetchController
from .legged import LeggedController
from .drone import DroneController


class HeteroWorld:
    def __init__(self, spec):
        self.spec = load_spec(spec)
        self.xml = build(self.spec)
        self.model = mujoco.MjModel.from_xml_string(self.xml)
        self.data = initialize(self.model,self.spec)
        self.kind = {r['id']:r['kind'] for r in self.spec['robots']}
        self.carrier = self.spec['carrier']
        self.controllers = {}
        terrain = {'ground_z':self.spec.get('ground_z',0), 'boxes':[
            {'x0':o['pos'][0]-o['half'][0], 'x1':o['pos'][0]+o['half'][0],
             'y0':o['pos'][1]-o['half'][1], 'y1':o['pos'][1]+o['half'][1], 'height':o['pos'][2]+o['half'][2]} for o in self.spec['obstacles']]}
        for r in self.spec['robots']:
            rid,kind = r['id'],r['kind']
            if kind=='fetch': c=FetchController(self.model,self.data,rid+'_')
            elif kind=='drone':
                c=DroneController(self.model,self.data,rid+'_')
                # Stabilize at the actual spawn XY, never navigate before BTs exist.
                p=c.base_position(self.data);p[2]-=.002
                c.command(p,r.get('yaw',0))
            else: c=LeggedController(self.model,self.data,rid+'_',kind,terrain)
            self.controllers[rid]=c
        self.cctrl=self.controllers[self.carrier]
        self.base = self.cctrl.body_id if self.kind[self.carrier]=='drone' else self.cctrl.base
        self.tray_geom = self.model.geom(self.carrier+('_tray_floor' if self.kind[self.carrier]=='drone' else '_tray_plate')).id
        self.tray_site = self.model.site(self.carrier+('_tray_center' if self.kind[self.carrier]=='drone' else '_tray_top')).id
        self.objects={o['id']:o for o in self.spec['objects']}
        self.objs={o:self.model.body('object_'+o).id for o in self.objects}
        self.objgeoms={o:self.model.geom('object_'+o+'_geom').id for o in self.objects}
        self.stations={s:self.model.geom('station_'+s).id for s in self.spec['stations']}
        self.owner={}
        for g in range(self.model.ngeom):
            name=self.model.body(int(self.model.geom_bodyid[g])).name
            for r in self.kind:
                if name.startswith(r+'_'): self.owner[g]=r
        self.job=None
        self.jobs={}
        self.failure_reason=None
        self.events=[]
        self.tick_index=0
        from core.envs.mujoco_hetero.models import models
        self.contracts={a['name']:m for a,m in models(self.spec)}
        self._read_contacts()
        self.metrics={'mode':'heterogeneous_actuator_contact','object_welds':0,'runtime_pose_write_guard':True,
                      'max_contact_penetration_m':0.,'max_forbidden_penetration_m':0.,'forbidden_contacts':[],
                      'foot_distal_mesh_contacts':0,'max_distal_mesh_force_N':0.,'max_cargo_speed':0.,
                      'completed_actions':[], 'bilateral_grasp_samples':0,'max_grasp_slip_m':0.,
                      'max_carrier_roll_pitch_rad':0., 'max_cargo_tray_offset_m':0.,'physics_steps':0,
                      'max_loaded_contact_penetration_m':0.,'max_foot_penetration_m':0.,
                      'max_cargo_step_m':0.,'carrier_support_samples':0,'foot_liftoffs':{}}
        self.last_foot_contacts=None
        self.carrier_start_position=self.data.xpos[self.base].copy()
        self.last_positions={o:self.object_position(o) for o in self.objects}
        self.snapshots=[]
        self.settling=True
        for _ in range(250):
            self.step()
            if self.failure_reason: break
        self.settling=False
        self.data.qpos.flags.writeable=False
        self.data.qvel.flags.writeable=False
        self.initial=self.observe()
        if not self.failure_reason:
            missing=set(self.spec['initial'])-self.initial
            if missing:self.fail('Initial physical state is not satisfied: '+repr(sorted(missing)))
        self.snapshot()

    @property
    def sim_time(self):return float(self.data.time)

    def object_position(self,o):return self.data.xpos[self.objs[o]].copy()
    def tcp_position(self,r):return self.controllers[r].tcp_position(self.data)
    def tray_position(self):return self.data.site_xpos[self.tray_site].copy()

    def velocity(self,b):
        out=np.zeros(6);mujoco.mj_objectVelocity(self.model,self.data,mujoco.mjtObj.mjOBJ_BODY,b,out,0)
        return out

    def fail(self,reason):
        if self.failure_reason is None:
            self.failure_reason=reason
            self.events.append({'time':self.sim_time,'event':'failure','reason':reason})
        if self.job:self.job['status']='failure'

    def _read_contacts(self):
        self.support={o:{} for o in self.objs}
        self.hand={o:{} for o in self.objs}
        self.contacts=[]
        force=np.zeros(6)
        rev={g:o for o,g in self.objgeoms.items()}
        for i in range(self.data.ncon):
            c=self.data.contact[i];a,b=int(c.geom1),int(c.geom2)
            mujoco.mj_contactForce(self.model,self.data,i,force)
            f=float(max(0,force[0]));depth=max(0.,-float(c.dist))
            self.contacts.append((a,b,f,depth,np.array(c.pos)))
            for g,other,sign in ((a,b,-1),(b,a,1)):
                if g not in rev:continue
                obj=rev[g]
                vertical=float(sign*(c.frame.reshape(3,3).T@force[:3])[2])
                if vertical>.001:self.support[obj][other]=self.support[obj].get(other,0)+vertical
                owner=self.owner.get(other)
                if owner and self.kind[owner]=='fetch':
                    part=self.model.body(int(self.model.geom_bodyid[other])).name
                    if 'gripper_finger' in part:
                        side=0 if '_r_gripper_' in part else 1
                        self.hand[obj].setdefault(owner,[0.,0.])[side]+=f

    def supported(self,o,g):return self.support[o].get(g,0)>self.objects[o]['mass']*9.81*.45
    def held(self,o):return any(max(fs)>.02 for fs in self.hand[o].values())

    def at(self,o,s):
        p=self.object_position(o);t=np.array(self.spec['stations'][s]);h=np.array(self.objects[o]['half'])
        R=self.data.xmat[self.objs[o]].reshape(3,3)
        bottom=p[2]-np.abs(R[2])@h
        return (np.linalg.norm(p[:2]-t[:2])<.012 and abs(bottom-t[2])<.005
                and self.supported(o,self.stations[s]) and not self.held(o)
                and np.linalg.norm(self.velocity(self.objs[o]))<.05)

    def on(self,o):
        rel=self.data.xmat[self.base].reshape(3,3).T@(self.object_position(o)-self.tray_position())
        return bool(np.max(np.abs(rel[:2]))<.06 and abs(rel[2]-self.objects[o]['half'][2])<.008
                    and self.supported(o,self.tray_geom) and not self.held(o))

    def carrier_stable(self):
        if self.kind[self.carrier]=='drone':
            s=self.cctrl.state(self.data)
            return self.cctrl.at_target(self.data) and s['supported'] and s['mode']=='supported'
        return self.cctrl.at_target(self.data)

    def docked(self,dock):
        p=self.data.xpos[self.base];target=np.array(self.spec['docks'][dock])
        return np.linalg.norm(p[:2]-target[:2])<.03 and self.carrier_stable()

    def observe(self):
        state=set()
        for o in self.objs:
            for s in self.stations:
                if self.at(o,s):state.add(f'At({o},{s})')
            if self.on(o):state.add(f'On({o},{self.carrier})')
        for s in self.stations:
            if not any(np.linalg.norm((self.object_position(o)-np.array(self.spec['stations'][s]))[:2])<.09 for o in self.objs):
                state.add(f'Clear({s})')
        if not any(np.linalg.norm((self.object_position(o)-self.tray_position())[:2])<.09 and abs((self.object_position(o)-self.tray_position())[2])<.09 for o in self.objs):
            state.add(f'TrayEmpty({self.carrier})')
        for dock in self.spec['docks']:
            if self.docked(dock):state.add(f'Docked({self.carrier},{dock})')
        for r,c in self.controllers.items():
            busy=self.job and self.job['robot']==r and self.job['status']=='running'
            if not busy and (c.at_home(self.data) if self.kind[r]=='fetch' else self.carrier_stable()):
                state.add(f'Ready({r})')
        return state

    def start(self,action):
        if self.failure_reason:return False
        if self.job and self.job['status']=='running':return self.job['key']==action['name']
        o,r=action['object'],action['robot']
        self.job={'robot':r,'object':o,'key':action['name'],'status':'running','phase':'open',
                  'type':action['type'],'definition':action,'started':self.sim_time,'phase_started':self.sim_time,
                  'stable':0.,'gap':0.,'evidence':{'lift':0.,'dual_samples':0,'max_slip':0.,'max_force_gap':0.}}
        self.jobs[r]=self.job
        j=self.job
        if action['type'] in ('Load','Unload'):
            self.controllers[r].set_grip(False)
            j['origin']=self.object_position(o)
            dest=self.destination(j)
            j['height']=max(j['origin'][2],dest[2])+.16
        elif action['type']=='WalkLoaded':
            self.cctrl.command(self.spec['docks'][action['target']][:2],0)
            j['phase']='walk'
        elif action['type']=='FlyLoaded':
            p=self.data.xpos[self.base].copy();p[2]=self.spec['cruise_z']
            self.cctrl.command(p,0);j['phase']='ascend'
        self.events.append({'time':self.sim_time,'event':'start','action':j['key']})
        return True

    def destination(self,j):
        if j['type']=='Load':p=self.tray_position()
        else:p=np.array(self.spec['stations'][j['definition']['target']])
        return p+[0,0,self.objects[j['object']]['half'][2]]

    def phase(self,name):
        j=self.job;r=j['robot'];o=j['object'];c=self.controllers[r]
        j['phase']=name;j['phase_started']=self.sim_time;j['stable']=0.
        self.events.append({'time':self.sim_time,'event':'phase','robot':r,'phase':name})
        if name=='approach':
            p=self.object_position(o);p[2]=j['height'];c.move(self.data,p,.15)
        elif name in ('descend','align'):c.move(self.data,self.object_position(o),.08)
        elif name=='close':c.set_grip(True)
        elif name=='lift':
            j['offset']=self.object_position(o)-self.tcp_position(r)
            p=self.tcp_position(r);p[2]=j['height'];c.move(self.data,p,.10)
        elif name=='transfer':
            p=self.destination(j)-j['offset'];p[2]=j['height'];c.move(self.data,p,.12)
        elif name=='lower':
            p=self.destination(j)-(self.object_position(o)-self.tcp_position(r));p[2]-=.001
            c.move(self.data,p,.06)
        elif name=='release':c.set_grip(False)
        elif name=='retreat':
            p=self.tcp_position(r);p[2]=max(j['height'],self.tray_position()[2]+.3);c.move(self.data,p,.12)
        elif name=='home':c.go_home(self.data)

    def finish(self):
        j=self.job;j['status']='success'
        model=self.contracts[j['key']]
        observed=self.observe()
        required=(model.pre-model.del_set)|model.add
        if not required<=observed or model.del_set&observed:
            self.fail('Physical action contract failed: '+repr(sorted(required-observed)))
            return
        self.events.append({'time':self.sim_time,'event':'success','action':j['key'],'evidence':j['evidence'].copy()})
        self.metrics['completed_actions'].append({'name':j['key'],'seconds':self.sim_time-j['started'],**j['evidence']})

    def advance(self):
        j=self.job
        if not j or j['status']!='running':return
        phase=j['phase'];o=j['object'];r=j['robot'];c=self.controllers[r];age=self.sim_time-j['phase_started']
        if j['type'] in ('WalkLoaded','FlyLoaded'):
            if phase=='walk':
                ready=self.carrier_stable() and self.docked(j['definition']['target']) and self.on(o)
            else:
                ready=c.at_target(self.data)
                if ready and phase=='ascend':
                    p=np.array(self.spec['docks'][j['definition']['target']]);p[2]=self.spec['cruise_z'];c.command(p,0)
                    j['phase']='cruise';j['phase_started']=self.sim_time;ready=False
                elif ready and phase=='cruise':
                    c.command(self.spec['docks'][j['definition']['target']],0)
                    j['phase']='land';j['phase_started']=self.sim_time;ready=False
                elif phase=='land':ready=ready and self.carrier_stable() and self.on(o)
            j['stable']=j['stable']+.02 if ready else 0.
            if j['stable']>1.:self.finish()
            if age>200:self.fail(f'{r}/{phase} motion timeout')
            return
        if age>max(14.,c.duration+6):self.fail(f'{r}/{phase}: timeout; IK {c.ik_error}, tcp={self.tcp_position(r).round(3)}');return
        if phase=='open':
            if np.min(self.data.qpos[c.fingers])>.045 and age>.2:self.phase('approach')
        elif phase in ('approach','descend','align'):
            if c.arrived(self.data):
                if phase=='align':
                    if age>.2 and np.linalg.norm(self.tcp_position(r)-self.object_position(o))<.004:self.phase('close')
                else:self.phase('descend' if phase=='approach' else 'align')
        elif phase=='close':
            dual=min(self.hand[o].get(r,[0,0]))>.05
            j['stable']=j['stable']+.02 if dual else 0.
            if j['stable']>.25 and np.max(c.grip_cmd)<.005:self.phase('lift')
            elif age>3.5:self.fail(f'{r}: no stable bilateral grasp')
        elif phase=='lift':
            if c.arrived(self.data):
                if j['evidence']['lift']<.09:self.fail('Cargo did not lift')
                else:self.phase('transfer')
        elif phase=='transfer':
            if c.arrived(self.data):self.phase('lower')
        elif phase=='lower':
            support=self.tray_geom if j['type']=='Load' else self.stations[j['definition']['target']]
            ready=self.supported(o,support) and np.linalg.norm(self.object_position(o)[:2]-self.destination(j)[:2])<.012
            j['stable']=j['stable']+.02 if ready else 0
            if j['stable']>.12:self.phase('release')
        elif phase=='release':
            ok=self.on(o) if j['type']=='Load' else self.at(o,j['definition']['target'])
            ready=ok and np.min(self.data.qpos[c.fingers])>.045 and not self.held(o)
            j['stable']=j['stable']+.02 if ready else 0
            if j['stable']>.3:self.phase('retreat')
        elif phase=='retreat':
            if c.arrived(self.data):self.phase('home')
        elif phase=='home':
            if c.at_home(self.data):self.phase('verify')
        elif phase=='verify':
            ready=(self.on(o) if j['type']=='Load' else self.at(o,j['definition']['target'])) and c.at_home(self.data)
            j['stable']=j['stable']+.02 if ready else 0
            if j['stable']>.5:self.finish()

    def audit(self):
        self._read_contacts();m=self.metrics;m['physics_steps']+=1
        for a,b,force,depth,point in self.contacts:
            m['max_contact_penetration_m']=max(m['max_contact_penetration_m'],depth)
            if force<.05:continue
            ra,rb=self.owner.get(a),self.owner.get(b)
            forbidden=False
            if ra and rb:
                if ra!=rb:
                    # Fetch pads touching carrier is not an intentional load.
                    forbidden=True
                else:forbidden=depth>.003
            elif ra or rb:
                robot,own,other=(ra,a,b) if ra else (rb,b,a)
                othername=self.model.geom(other).name or ''
                if other in self.objgeoms.values():
                    obj=next(o for o,g in self.objgeoms.items() if g==other)
                    if robot==self.carrier:
                        forbidden=own!=self.tray_geom and 'tray' not in (self.model.geom(own).name or '')
                    else:
                        part=self.model.body(int(self.model.geom_bodyid[own])).name
                        forbidden=('gripper_finger' not in part or not self.job or self.job['robot']!=robot
                                   or self.job['object']!=obj or self.job['status']!='running'
                                   or self.job['phase'] not in ('align','close','lift','transfer','lower','release'))
                elif self.kind[robot]=='fetch':
                    part=self.model.body(int(self.model.geom_bodyid[own])).name
                    forbidden=not(part.endswith('base_link') and othername=='ground')
                elif self.kind[robot] in ('go2','spot'):
                    feet=self.cctrl.feet
                    ground=othername in ('ground','walkway') or othername.startswith('obstacle_')
                    allowed=own in feet and ground
                    if not allowed and self.kind[robot]=='spot' and ground:
                        body=self.model.geom_bodyid[own]
                        near=[i for i,g in enumerate(feet) if self.model.geom_bodyid[g]==body and np.linalg.norm(point-self.data.geom_xpos[g])<2*self.cctrl.radius[i]]
                        if near:
                            allowed=True;m['foot_distal_mesh_contacts']+=1
                            m['max_distal_mesh_force_N']=max(m['max_distal_mesh_force_N'],force)
                    forbidden=not allowed
                else:
                    forbidden=not(own in self.cctrl.landing_geom_ids and othername.startswith('pad_'))
            elif a in self.objgeoms.values() or b in self.objgeoms.values():
                other=b if a in self.objgeoms.values() else a
                forbidden=(self.model.geom(other).name or '').startswith('obstacle_')
            if forbidden:
                m['max_forbidden_penetration_m']=max(m['max_forbidden_penetration_m'],depth)
                record={'time':self.sim_time,'geoms':[self.model.geom(a).name,self.model.geom(b).name],'force':force,'depth':depth}
                if len(m['forbidden_contacts'])<30:m['forbidden_contacts'].append(record)
                if depth>.0002 or force>.5:
                    self.fail('Unexpected collision: '+repr(record))
        R=self.data.xmat[self.base].reshape(3,3)
        tilt=math.acos(float(np.clip(R[2,2],-1,1)));m['max_carrier_roll_pitch_rad']=max(m['max_carrier_roll_pitch_rad'],tilt)
        if tilt>.30:self.fail('Carrier lost stable attitude')
        foot_contacts=set()
        for a,b,f,depth,point in self.contacts:
            if f>.05 and (a in self.objgeoms.values() or b in self.objgeoms.values()):
                m['max_loaded_contact_penetration_m']=max(m['max_loaded_contact_penetration_m'],depth)
            if self.kind[self.carrier] in ('go2','spot') and f>.1:
                for foot in self.cctrl.feet:
                    if (a==foot and self.owner.get(b)!=self.carrier) or (b==foot and self.owner.get(a)!=self.carrier):
                        foot_contacts.add(int(foot));m['max_foot_penetration_m']=max(m['max_foot_penetration_m'],depth)
        if self.kind[self.carrier] in ('go2','spot'):
            if self.last_foot_contacts is not None:
                for foot in self.last_foot_contacts-foot_contacts:
                    name=self.model.geom(foot).name;m['foot_liftoffs'][name]=m['foot_liftoffs'].get(name,0)+1
            self.last_foot_contacts=foot_contacts
        for o in self.objs:
            delta=float(np.linalg.norm(self.object_position(o)-self.last_positions[o]))
            self.last_positions[o]=self.object_position(o)
            m['max_cargo_step_m']=max(m['max_cargo_step_m'],delta)
            if self.supported(o,self.tray_geom):m['carrier_support_samples']+=1
            speed=np.linalg.norm(self.velocity(self.objs[o])[3:]);m['max_cargo_speed']=max(m['max_cargo_speed'],float(speed))
            if speed>1.5 or self.object_position(o)[2]<-.02:self.fail('Cargo fell or moved abnormally fast')
        if self.job and self.job['status']=='running':
            j=self.job;o=j['object'];r=j['robot'];p=j['phase'];ev=j['evidence']
            if j['type'] in ('Load','Unload'):
                ev['lift']=max(ev['lift'],float(self.object_position(o)[2]-j['origin'][2]))
                dual=min(self.hand[o].get(r,[0,0]))>.05
                if dual:ev['dual_samples']+=1;m['bilateral_grasp_samples']+=1
                if p in ('lift','transfer','lower'):
                    slip=float(np.linalg.norm(self.object_position(o)-self.tcp_position(r)-j['offset']))
                    ev['max_slip']=max(ev['max_slip'],slip);m['max_grasp_slip_m']=max(m['max_grasp_slip_m'],slip)
                    # Hand friction is not an external support. Only the
                    # actual tray/table may unload the grasp at liftoff/landing.
                    permitted_supports={self.tray_geom,*self.stations.values()}
                    supported=any(g in permitted_supports and self.supported(o,g) for g in self.support[o])
                    j['gap']=j['gap']+.002 if not dual and not supported else 0
                    ev['max_force_gap']=max(ev['max_force_gap'],j['gap'])
                    if slip>.012 or j['gap']>.02001:self.fail(f'{r}/{p}: grasp lost, slip={slip:.5f}, gap={j["gap"]:.4f}')
            else:
                rel=R.T@(self.object_position(o)-self.tray_position())
                m['max_cargo_tray_offset_m']=max(m['max_cargo_tray_offset_m'],float(np.linalg.norm(rel[:2])))
                if np.max(np.abs(rel[:2]))>.065 or rel[2]<0 or rel[2]>.1:self.fail('Cargo left the physical tray')
        if any(w.number for w in self.data.warning) or not np.isfinite(self.data.qpos).all():self.fail('MuJoCo solver warning/non-finite state')

    def snapshot(self,trees=None):
        self.snapshots.append({'time':self.sim_time,'qpos':self.data.qpos.copy(),'qvel':self.data.qvel.copy(),
            'ctrl':self.data.ctrl.copy(),'action':None if not self.job else self.job['key'],
            'phase':'settle' if self.settling else ('idle' if not self.job else self.job['phase']),
            'robot':None if not self.job else self.job['robot'], 'trees':trees or {},
            'contact_evidence':{o:{'finger_normal_forces':self.hand[o],
                                   'support_forces':{self.model.geom(g).name or str(g):f for g,f in self.support[o].items()},
                                   'position':self.object_position(o).tolist()} for o in self.objs},
            'carrier_position':self.data.xpos[self.base].tolist()})

    def step(self):
        if self.failure_reason:return
        self.advance()
        if self.failure_reason:return
        for r,c in self.controllers.items():
            if self.kind[r]=='fetch':c.update(self.data,.02)
        for _ in range(10):
            for r,c in self.controllers.items():
                if self.kind[r]!='fetch':c.update(self.data,.002)
            mujoco.mj_step(self.model,self.data)
            mujoco.mj_forward(self.model,self.data)
            self.audit()
            if self.failure_reason:return
        self.tick_index+=1
        if self.sim_time>self.spec.get('max_sim_time',240):self.fail('Task simulation timeout')
