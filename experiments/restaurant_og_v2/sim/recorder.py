"""Shared recording helpers; never modify physics state or step the model."""
from pathlib import Path
import json
import numpy as np

class Recorder:
    def __init__(self):
        self.rows=[]
        self.events=[]

    def capture(self,data,phase=''):
        self.rows.append({'time':float(data.time),'qpos':data.qpos.copy(),
                          'qvel':data.qvel.copy(),'ctrl':data.ctrl.copy(),'phase':phase})

    def event(self,data,name,**details):
        self.events.append({'time':float(data.time),'event':name,**details})

    def save(self,output):
        out=Path(output)
        out.mkdir(parents=True,exist_ok=True)
        if not self.rows:raise ValueError('No recorded samples')
        for name in ('trajectory.npz','events.json'):
            if (out/name).exists():raise FileExistsError(out/name)
        np.savez_compressed(out/'trajectory.npz',**{k:np.asarray([r[k] for r in self.rows]) for k in self.rows[0]})
        (out/'events.json').write_text(json.dumps(self.events,ensure_ascii=False,indent=2))
