"""Regenerate Unity RGB illustrations outside the timing experiment."""
import json
from run import Controller, Kitchen, OUT, SCENES, domain, ext
from PIL import Image


def render(c, scene):
    w = Kitchen(c, scene, 0)
    rec = json.loads((OUT/"raw"/f"{scene}__disjoint__{ext.PSI}__0.json").read_text())
    by_name = {a.name: a for a in domain(scene, "disjoint").actions}
    camera = c.step(action="GetMapViewCameraProperties", agentId=0).metadata["actionReturn"]
    camera["position"]["y"] -= .05
    c.step(action="AddThirdPartyCamera", **camera, raise_for_failure=True)
    x, y, z, yaw = ((-1.7, 2.25, 2.22, 145) if scene == "chill" else (1.45, 2.2, -1.33, 345))
    c.step(action="AddThirdPartyCamera", position=dict(x=x, y=y, z=z),
           rotation=dict(x=28, y=yaw, z=0), fieldOfView=73, raise_for_failure=True)
    for t in range(rec["rounds"]):
        for a in rec["actions"]:
            if a["start"] == t:
                a["queue"] = w.commands(by_name[a["name"]])
        for a in rec["actions"]:
            if a["start"] <= t < a["end"]:
                cmd = a["queue"][t-a["start"]]
                cmd["renderImage"] = True
                assert w.execute(cmd, t+1)
        if t+1 == (15 if scene == "chill" else 10):
            frames = c.last_event.events[0].third_party_camera_frames
            assert len(frames) == 2
            for label, frame in zip(("map", "view"), frames):
                Image.fromarray(frame).save(OUT/f"{scene}_{label}.png")
            print(scene, t+1, sorted(w.observe()), flush=True)
            return


if __name__ == "__main__":
    c = Controller(scene="FloorPlan1", agentCount=2, width=1024, height=1024,
                   gridSize=.25, allowAgentsToIntersect=True, makeAgentsVisible=True)
    try:
        for scene in SCENES:
            render(c, scene)
    finally:
        c.stop()
