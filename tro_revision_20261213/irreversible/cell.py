"""Three mobile bowls and three metered, overhead single-portion feeders.

The only controls after initialization are velocity/position actuator commands.
In particular the food is always a free body, including before and after dosing.
"""
import copy
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "real_robots/limo_mujoco/limo_pro.xml"
SLOTS = ("slot0", "slot1", "slot2")
COLOURS = dict(apple=".85 .06 .04 1", banana=".98 .85 .12 1", orange="1 .39 .02 1",
               lemon=".88 .95 .11 1", pear=".51 .78 .12 1")
LANES = (-.43, 0., .43)
FEED = (-.44, 0., .44)
PASS = 1.05
DT = .02


def xyz(a):
    return " ".join(map(str, a))


def box(node, pos, size, colour, **kw):
    return ET.SubElement(node, "geom", type="box", pos=xyz(pos), size=xyz(size),
                         rgba=colour, **kw)


def walls(node, radius, z, h, colour, **kw):
    for side in (-1, 1):
        box(node, (side*radius, 0, z), (.005, radius+.005, h), colour, **kw)
        box(node, (0, side*radius, z), (radius-.005, .005, h), colour, **kw)


def model():
    xml = ET.parse(MODEL).getroot()
    xml.find("compiler").set("meshdir", str(MODEL.parent / "meshes/colored"))
    xml.remove(xml.find("sensor"))
    world, ctrl = xml.find("worldbody"), xml.find("actuator")
    body, motors = world.find("body"), list(ctrl)
    world.remove(body)
    ctrl.clear()
    steel = ".24 .32 .39 1"
    transparent = ".44 .75 .86 .35"
    for r, y in enumerate(LANES):
        robot = copy.deepcopy(body)
        robot.set("pos", xyz((-.99, y, .15)))
        drives = copy.deepcopy(motors)
        for e in [*robot.iter(), *drives]:
            for attr in ("name", "joint"):
                if attr in e.attrib:
                    e.set(attr, f"r{r}_" + e.get(attr))
        # Fixed rigid tray with its own mass (base_link has explicit inertia).
        tray = ET.SubElement(robot, "body", name=f"bowl{r}", pos="0 0 .118")
        box(tray, (0, 0, -.02), (.085, .069, .014), steel, mass=".075")
        box(tray, (0, 0, 0), (.121, .111, .006), ".88 .93 .96 1", mass=".10")
        walls(tray, .106, .058, .052, ".15 .57 .65 .57", mass=".025")
        world.append(robot)
        ctrl.extend(drives)
        box(world, (PASS, y, .0001), (.17, .16, .0001), ".1 .55 .46 1",
            contype="0", conaffinity="0")
    for x, fruit in zip(FEED, SLOTS):
        for side in (-1, 1):
            box(world, (x, side*.73, .36), (.015, .015, .36), steel)
        box(world, (x, 0, .715), (.018, .745, .012), steel)
        hopper = ET.SubElement(world, "body", name=fruit+"_hopper", pos=xyz((x, 0, .57)))
        ET.SubElement(hopper, "joint", name=fruit+"_rail", type="slide", axis="0 1 0",
                      range="-.60 .60")
        box(hopper, (0, 0, .123), (.045, .042, .009), steel, mass=".36")
        walls(hopper, .047, .063, .052, transparent, mass=".035")
        gate = ET.SubElement(hopper, "body", name=fruit+"_gate")
        ET.SubElement(gate, "joint", name=fruit+"_slide", type="slide", axis="1 0 0",
                      range="0 .118")
        box(gate, (0, 0, 0), (.054, .05, .005), steel, mass=".07",
            friction=".12 .001 .0001")
        for suffix, kp, kv in (("rail", "300", "28"), ("slide", "500", "11")):
            joint = fruit+"_"+suffix
            ET.SubElement(ctrl, "position", name=joint, joint=joint, kp=kp, kv=kv)
        food = ET.SubElement(world, "body", name=fruit, pos=xyz((x, 0, .604)))
        ET.SubElement(food, "freejoint", name=fruit+"_free")
        ET.SubElement(food, "geom", name=fruit+"_geom", type="sphere", size=".027",
                      mass=".075", condim="6", priority="1",
                      friction=".28 .002 .002", solref=".009 1")
    result = mj.MjModel.from_xml_string(ET.tostring(xml, encoding="unicode"))
    assert result.opt.timestep == .002
    return result


class Cell:
    def __init__(self, m, seed, stock):
        self.labels = stock
        self.m, self.d = m, mj.MjData(m)
        d = self.d
        rand = np.random.default_rng(seed).uniform
        self.params = dict(x=rand(-1.08, -.90, 3).tolist(), y=rand(-.016, .016, 3).tolist(),
                           drive=rand(.32, .51, 3).tolist(), rail=rand(.25, .43, 3).tolist(),
                           feeder=rand(-.20, .20, 3).tolist(), dx=rand(-.009, .009, 3).tolist(),
                           dy=rand(-.009, .009, 3).tolist(), friction=rand(.22, .34, 3).tolist())
        self.base, self.bowl, self.feeder, self.food = [], [], [], []
        self.active, self.drops = {}, []
        for r, f in enumerate(SLOTS):
            p = self.params
            d.joint(f"r{r}_base_free").qpos[:2] = p["x"][r], LANES[r]+p["y"][r]
            d.joint(f+"_rail").qpos[0] = d.ctrl[12+2*r] = p["feeder"][r]
            d.joint(f+"_free").qpos[:2] = FEED[r]+p["dx"][r], p["feeder"][r]+p["dy"][r]
            m.geom(f+"_geom").friction[0] = p["friction"][r]
            m.geom(f+"_geom").rgba[:] = np.fromstring(COLOURS[stock[r]], sep=" ")
            self.base.append(d.body(f"r{r}_base_link"))
            self.bowl.append(d.body(f"bowl{r}"))
            self.feeder.append(d.body(f+"_hopper"))
            self.food.append(d.body(f))
        mj.mj_step(m, d, nstep=150)

    def in_bowl(self, r, i):
        delta = self.food[i].xpos - self.bowl[r].xpos
        return abs(delta[0]) < .084 and abs(delta[1]) < .084 and .022 < delta[2] < .05

    def stock(self, i):
        delta = self.food[i].xpos - self.feeder[i].xpos
        return abs(delta[0]) < .032 and abs(delta[1]) < .032 and .02 < delta[2] < .05

    def snapshot(self):
        return dict(portions=[b.xpos.tolist() for b in self.food],
                    trays=[b.xpos.tolist() for b in self.bowl],
                    gates=self.d.qpos[[self.m.joint(f+"_slide").qposadr[0] for f in SLOTS]].tolist())

    def start(self, r, i):
        assert r not in self.active
        self.active[r] = dict(food=i, released=False, stable=0, age=0)

    def tick(self):
        """One 50-Hz control update. None denotes delivery, not a dispensing job."""
        done = []
        for r, job in self.active.items():
            i = job["food"]
            job["age"] += 1
            target = PASS if i is None else FEED[i]
            x, y, _ = self.bowl[r].xpos
            error = target - x
            speed = self.params["drive"][r]
            v = max(-speed, min(speed, 4*error))
            if abs(error) < .004:
                v = 0.
            self.d.ctrl[4*r:4*r+4] = v/.0481
            arrived = not v and abs(self.base[r].cvel[3]) < .025
            if i is not None:
                j = 12+2*i
                if not job["released"]:
                    step = DT*self.params["rail"][i]
                    self.d.ctrl[j] += max(-step, min(step, y-self.d.ctrl[j]))
                    if arrived and abs(y-self.feeder[i].xpos[1]) < .005:
                        job["released"] = True
                        self.d.ctrl[j+1] = .113
                        self.drops.append(dict(robot=r, fruit=self.labels[i], t=round(self.d.time-.3, 4),
                                               release=self.food[i].xpos.tolist()))
                settled = job["released"] and self.in_bowl(r, i) and abs(self.food[i].cvel[5]) < .03
            else:
                settled = any(self.in_bowl(r, k) for k in range(3))
            job["stable"] = job["stable"]+1 if arrived and settled else 0
            if job["stable"] >= 8:
                done.append(r)
        mj.mj_step(self.m, self.d, nstep=10)
        for r in done:
            del self.active[r]
        return done

    def render(self, path):
        from PIL import Image
        cam = mj.MjvCamera()
        cam.lookat[:] = [0, 0, .32]
        cam.distance, cam.elevation, cam.azimuth = 2.52, -29, 65
        with mj.Renderer(self.m, height=900, width=1500) as renderer:
            renderer.update_scene(self.d, camera=cam)
            Image.fromarray(renderer.render()).save(path)
