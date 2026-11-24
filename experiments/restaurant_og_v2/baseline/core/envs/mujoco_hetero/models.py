"""Ground heterogeneous STRIPS models, with explicit per-robot capabilities."""
from core.envs.mujoco.planning_action import PlanningAction


def models(spec):
    actions=[]
    for source in spec['actions']:
        a=source.copy();r,o,t=a['robot'],a['object'],a['type']
        if t=='Load':
            s,c,d=a['source'],a['carrier'],a['dock']
            args=(r,o,s,c,d)
            pre={f'At({o},{s})',f'Docked({c},{d})',f'TrayEmpty({c})',f'Ready({r})',f'Ready({c})'}
            add={f'On({o},{c})',f'Clear({s})'};delete={f'At({o},{s})',f'TrayEmpty({c})'}
        elif t=='Unload':
            c,d,s=a['carrier'],a['dock'],a['target']
            args=(r,o,c,d,s)
            pre={f'On({o},{c})',f'Docked({c},{d})',f'Clear({s})',f'Ready({r})',f'Ready({c})'}
            add={f'At({o},{s})',f'TrayEmpty({c})'};delete={f'On({o},{c})',f'Clear({s})'}
        elif t in ('WalkLoaded','FlyLoaded'):
            s,d=a['source'],a['target'];args=(r,o,s,d)
            pre={f'On({o},{r})',f'Docked({r},{s})',f'Ready({r})'}
            # Do not depart until all loading arms are physically home/open.
            pre|={f'Ready({bot["id"]})' for bot in spec['robots'] if bot['kind']=='fetch'}
            add={f'Docked({r},{d})'};delete={f'Docked({r},{s})'}
        else:raise ValueError(t)
        a['name']=f'{t}({",".join(args)})'
        model=PlanningAction(a['name'],pre,add,delete,cost=1.)
        actions.append((a,model))
    return actions
