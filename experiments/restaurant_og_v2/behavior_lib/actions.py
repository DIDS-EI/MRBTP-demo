"""Concrete per-robot action models and local reactive-tree blueprints.
Expanded route/global-state planning is deferred; these are hand-designed
coordination contracts, NOT MRBTP-generated or physically executed policies.
"""

def design(task):
    groups={r['id']:[] for r in task['robots']}
    def add(robot,kind,args,pre,gain,delete=(),resources=()):
        name=f'{kind}({",".join((robot,*args))})'
        model={'name':name,'robot':robot,'pre':sorted(pre),'add':sorted(gain),'del':sorted(delete),
               'cost':1,'resources':list(resources),'implementation':'UNBOUND_NOT_EXECUTED'}
        assert not(set(model['add'])&set(model['del']))
        groups[robot].append(model)
    if task['kind']=='panda':
        add('arm0','PickPlace',('parcel','source','handoff'),['At(parcel,source)','Clear(handoff)','HandEmpty(arm0)'],['At(parcel,handoff)','Clear(source)'],['At(parcel,source)','Clear(handoff)','Home(arm0)'],['handoff'])
        add('arm0','ClearHandoff',(),['At(parcel,handoff)'],['ArmClear(arm0,handoff)'],resources=['arm0_local'])
        add('arm0','ReturnHome',(),['ArmClear(arm0,handoff)'],['Home(arm0)'],resources=['arm0_local'])
        add('arm1','PrepareReceive',(),['HandEmpty(arm1)'],['Prepared(arm1)'],['Home(arm1)'],['arm1_local'])
        add('arm1','PickPlace',('parcel','handoff','goal'),['At(parcel,handoff)','ArmClear(arm0,handoff)','Prepared(arm1)','Clear(goal)'],['At(parcel,goal)','Clear(handoff)'],['At(parcel,handoff)','Clear(goal)'],['handoff'])
        add('arm1','ReturnHome',(),['At(parcel,goal)'],['Home(arm1)'],resources=['arm1_local'])
    else:
        c=task['carrier'];flight=task['kind']=='drone';prefix='Fly' if flight else 'Walk'
        if 'fetch0' in groups:
            add('fetch0','NavigateDock',('load_bay',),['AtBase(fetch0,start)']+([f'Landed({c},pickup)',f'RotorsStopped({c})'] if flight else []),['Docked(fetch0,load_bay)'],['AtBase(fetch0,start)'],['load_bay'])
            add('fetch0','Load',('parcel',c),['At(parcel,source)','Docked(fetch0,load_bay)',f'Docked({c},pickup)',f'TrayEmpty({c})']+([f'RotorsStopped({c})'] if flight else []),[f'On(parcel,{c})','Clear(source)'],['At(parcel,source)',f'TrayEmpty({c})'],['load_bay'])
            add('fetch0','ClearBay',(),[f'On(parcel,{c})'],['BayClear(fetch0,load_bay)'],resources=['load_bay'])
            add('fetch0','Retreat',(),['BayClear(fetch0,load_bay)'],['AtBase(fetch0,retreat)'],['Docked(fetch0,load_bay)'],['fetch0_retreat'])
        add('fetch1','NavigateDock',('unload_bay',),['AtBase(fetch1,start)'],['Docked(fetch1,unload_bay)'],['AtBase(fetch1,start)'],['fetch1_staging'])
        if task['kind']!='spot':
            add(c,prefix+'Empty',('pickup',),[f'Landed({c},start)' if flight else f'AtBase({c},start)',f'TrayEmpty({c})'],[f'Docked({c},pickup)']+([f'Landed({c},pickup)',f'RotorsStopped({c})'] if flight else []),[f'Landed({c},start)' if flight else f'AtBase({c},start)'],['air_lane' if flight else 'ground_pickup'])
        pre=[f'On(parcel,{c})']+([f'Docked({c},pickup)','BayClear(fetch0,load_bay)'] if 'fetch0' in groups else [f'AtBase({c},start)'])
        add(c,prefix+'Loaded',('parcel','delivery'),pre,[f'Docked({c},delivery)']+([f'Landed({c},delivery)',f'RotorsStopped({c})'] if flight else []),[f'Docked({c},pickup)' if task['kind']!='spot' else f'AtBase({c},start)']+([f'Landed({c},pickup)'] if flight else []),['air_lane' if flight else 'ground_lane'])
        add('fetch1','Unload',('parcel',c,'goal'),[f'On(parcel,{c})',f'Docked({c},delivery)','Docked(fetch1,unload_bay)']+([f'RotorsStopped({c})',f'Landed({c},delivery)'] if flight else []),['At(parcel,goal)',f'TrayEmpty({c})'],[f'On(parcel,{c})'],['unload_bay'])
        add('fetch1','ClearBay',(),['At(parcel,goal)'],['BayClear(fetch1,unload_bay)'],resources=['unload_bay'])
        add('fetch1','Retreat',(),['BayClear(fetch1,unload_bay)'],['AtBase(fetch1,retreat)'],['Docked(fetch1,unload_bay)'],['fetch1_retreat'])
        add(c,prefix+'Empty',('retreat',),[f'TrayEmpty({c})','BayClear(fetch1,unload_bay)'],[f'Landed({c},retreat)',f'RotorsStopped({c})'] if flight else [f'AtBase({c},retreat)'],[f'Docked({c},delivery)']+([f'Landed({c},delivery)'] if flight else []),['air_lane' if flight else 'ground_retreat'])
    trees={}
    for robot,actions in groups.items():
        trees[robot]={'robot':robot,'type':'ReactiveFallback','status':'DESIGN_NOT_RUNNING',
            'children':[{'type':'GoalCondition','conditions':task['goal']},
                {'type':'LocalSequence','children':[
                    {'type':'GuardedPrimitive','action':a['name'],'wait_for':a['pre'],
                     'acquire':a['resources'],'cancel_on':['safety_fault','lease_lost','wrong_identity'],
                     'verify':'physical preserved-pre + add; del absent; then release resources'} for a in actions]}]}
    return groups,trees
