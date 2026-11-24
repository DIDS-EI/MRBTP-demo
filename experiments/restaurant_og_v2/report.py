"""Publish only signed, tested OG-material concurrent rollouts with videos."""
from pathlib import Path
from contextlib import ExitStack
from html import escape
import fcntl, json, hashlib
HERE = Path(__file__).resolve().parent
OUT = HERE / 'outputs'
TASKS = ('og_fetch_go2', 'og_triple_franka', 'og_spot_fetch', 'og_fetch_x2')

ROBOT_LABELS = {'r1': 'R1 Pro', 'spot': 'Spot 机械狗', 'go2': 'Go2 四足',
                'fetch0': 'Fetch 装载', 'fetch1': 'Fetch 卸载', 'drone': 'X2 无人机',
                'arm0': 'Franka 源台臂', 'arm1': 'Franka 中转臂', 'arm2': 'Franka 目标臂'}

# Every card on the page gets the same behaviour-tree viewer: one button per
# robot, node state driven by the *recorded* execution trace of that scene.
ACTION_TEXT = {
    'NavigateDock': ('导航到装卸站位', '差速轮底座按A*静态路径转向-直行-刹停到位'),
    'Load': ('装载物资到载运平台', '臂/机构接触抓取并放到载具托盘上'),
    'Unload': ('从载运平台卸下物资', '接触夹持后放到目标台面'),
    'ClearBay': ('释放装卸位资源', '设计中的资源互斥节点，轨迹未单独采样'),
    'Retreat': ('退到待机位', '让出装卸位后返回待机站位'),
    'WalkEmpty': ('空载行走', '四足步态控制器行走，未携带物资'),
    'WalkLoaded': ('带载行走', '四足步态携自由刚体物资行走，物资保留真实接触'),
    'FlyEmpty': ('空载飞行', '四旋翼起飞并飞往目标点'),
    'FlyLoaded': ('带载飞行', '四旋翼携带物资飞行，旋翼扫掠碰撞视为实体'),
    'Land': ('降落并停桨', '落台后关闭旋翼，装卸侧机器人才可入站'),
    'PickPlace': ('抓取并放置', '固定臂双指接触抓取、抬举、搬运、放置'),
    'Transfer': ('分站接力交接', '固定臂之间在中转台完成交接'),
}


# Human-readable names for the nodes of the two home scenarios; both really
# tick, but the recorded traces only store internal node ids.
EXPANDED_NODE_LABELS = {
    'r1_navigation': ('室内至庭院导航', '实体外墙门洞与 A* 航点，由 R1 底座执行器前往会合区'),
    'wait_for_spot_loaded_arrival': ('等待 Spot 带载到达', 'Spot 导航完成、托盘与自由箱接触且实测位置到站后才放行'),
    'r1_left_arm_contact': ('左臂接触抓放', '双指实体接触、抬举与放置；右臂不在本次操作树中'),
    'r1_handled_items_released_on_real_shelves': ('校验货架支撑', '左物体落回货架且接触抬举样本超过阈值'),
    'spot_inspect_and_deliver': ('托盘载货导航', 'Spot 自由基座步态走到庭院会合点，箱体保留真实自由关节'),
    'physical_delivery_and_r1_meal_prepared': ('等待 R1 完成并验收', '继续检测托盘带载、R1 左物体支撑和左指抬举证据'),
}
DOORSTEP_NODE_LABELS = {
    'spot_garden_gate_to_house_door': ('从花园入口运送物资', '四足控制器行走到屋门，托盘上是同一自由箱'),
    'spot_push_package_to_real_doorstep': ('卸到屋门升降台', '改装托盘电动推杆接触推箱、退让后屋门台抬升'),
    'spot_freebase_yaw_demo_after_unload': ('机械狗原地旋转', '独立腿式目标偏航命令，读取自由底座实测朝向'),
    'r1_remote_room_to_entry': ('从远处抵达屋门内侧', 'R1 平面 x/y 位置伺服沿真实墙洞 A* 通道运动'),
    'r1_actuator_yaw_demo': ('R1 旋转底座', '通过实体底座 yaw 执行器旋转并验证关节反馈'),
    'r1_wait_for_physically_unloaded_package': ('等待门口卸货物理完成', '同一货箱离托盘、接触门口台且升起后才放行'),
    'r1_entry_to_doorstep': ('接近门口货箱', '经实体门洞从屋内到取货站位'),
    'r1_grasp_same_spot_package': ('抓起同一件物资', '改装双侧接触吸附指垫，仅触及真实箱体时启动'),
    'r1_carry_package_into_living_room': ('取货后运回客厅', 'R1 携物经真实外墙门洞按 A* 反向走进客厅'),
    'r1_place_same_package_on_living_table': ('桌面释放货箱', '停在客厅桌边，断开指垫吸附并打开双指'),
    'verify_same_box_living_table_supported': ('验收真实桌面支撑', '同一自由箱稳定接触桌面、与手指分离'),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _action_text(action):
    head = action.split('(', 1)[0]
    label, note = ACTION_TEXT.get(head, (head, '真实物理执行记录中的动作节点'))
    return label, note


def _action_key(action):
    """Design nodes carry full arguments, recorded traces carry short ones.

    `NavigateDock(fetch0,load_bay)` and the executed `NavigateDock(fetch0)`
    are the same primitive, so both reduce to `NavigateDock/fetch0`.
    """
    head, _, args = action.partition('(')
    return head + '/' + args.rstrip(')').split(',')[0].strip()


def _flatten(node):
    """Design-tree nodes that describe real robot work, goal check last.

    A ReactiveFallback evaluates its GoalCondition before the sequence, so the
    goal node is rendered last as the terminal success check.
    """
    primitives, goals = [], []

    def walk(item):
        kind = item.get('type')
        if kind == 'GuardedPrimitive':
            action = item.get('action', '')
            label, note = _action_text(action)
            primitives.append({'id': action, 'kind': 'primitive', 'action': action,
                               'label': label, 'note': note,
                               'wait_for': item.get('wait_for', []),
                               'acquire': item.get('acquire', [])})
        elif kind == 'GoalCondition':
            goals.append({'id': 'goal', 'kind': 'goal',
                          'conds': item.get('conditions', [])})
        for child in item.get('children', []):
            walk(child)

    walk(node)
    return primitives + goals


def _synthesize(robot, actions):
    """Fallback tree when a scene has no per-robot blueprint file."""
    nodes = []
    for action in actions:
        label, note = _action_text(action)
        nodes.append({'id': action, 'kind': 'primitive', 'action': action,
                      'label': label, 'note': note, 'wait_for': [], 'acquire': []})
    nodes.append({'id': 'goal', 'kind': 'goal', 'conds': []})
    return nodes


def _design_nodes(task_out, robot, fallback_actions):
    path = task_out / f'{robot}.bt.json'
    if path.is_file():
        return _flatten(json.loads(path.read_text()))
    return _synthesize(robot, fallback_actions)


def _action_intervals(trace, robot):
    """Actual start/finish times of every action of one robot in the trace."""
    runs, open_key = [], None
    for sample in trace:
        pairs = zip(sample.get('robots', []), sample.get('actions', []))
        key = next((_action_key(a) for bot, a in pairs if bot == robot), None)
        if key == open_key:
            if key is not None:
                runs[-1][2] = sample['time']
            continue
        open_key = key
        if key is not None:
            runs.append([key, sample['time'], sample['time']])
    return [{'action': k, 'key': k, 'start': round(s, 3), 'end': round(e, 3)}
            for k, s, e in runs]


def _home_robots(report, trace, labels=None):
    """Per-robot nodes for a scene whose trees really ticked (home scenarios)."""
    robots, labels = [], labels or {}
    for robot in report['behavior_trees']:
        windows, open_at = {}, {}
        for sample in trace:
            node = sample['node'][robot]
            if node not in open_at:
                open_at[node] = sample['t']
                windows[node] = [sample['t'], sample['t']]
            windows[node][1] = sample['t']
        nodes = []
        for node, (a, b) in windows.items():
            label, note = labels.get(node, (node, '真实 tick 的顺序树节点'))
            nodes.append({'id': node, 'kind': 'primitive', 'action': node,
                          'label': label, 'note': note,
                          'intervals': [{'action': node, 'key': node,
                                         'start': round(a, 3), 'end': round(b, 3)}]})
        nodes.append({'id': 'goal', 'kind': 'goal', 'conds': []})
        robots.append((robot, nodes, [], report['bt_status'][robot] == 'SUCCESS'))
    return robots


def _scene_payload(scene_id, robots, time_scale, sim_end):
    """robots: [(robot, nodes, intervals, success)] with physics-time seconds."""
    payload = {'scene': scene_id, 'timeScale': time_scale, 'simEnd': sim_end,
               'robots': []}
    for robot, nodes, intervals, success in robots:
        by_action = {}
        for item in intervals:
            by_action.setdefault(item['key'], []).append(item)
        packed = []
        for n in nodes:
            known = n.get('intervals') or []
            if not known and n.get('action'):
                known = by_action.get(_action_key(n['action']), [])
            packed.append(dict(n, intervals=known))
        payload['robots'].append({'id': robot,
                                  'label': ROBOT_LABELS.get(robot, robot),
                                  'success': bool(success), 'simEnd': sim_end,
                                  'nodes': packed})
    return json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')


def _tree_block(scene_id, robots, time_scale, sim_end, hint):
    """Render the per-robot buttons, the graph container and its data."""
    names = [(r, ROBOT_LABELS.get(r, r)) for r, *_ in robots]
    buttons = ''.join(
        f'<button type="button" data-tree="{r}" aria-pressed="{"true" if i == 0 else "false"}">查看 {escape(label)} 行为树</button>'
        for i, (r, label) in enumerate(names))
    payload = _scene_payload(scene_id, robots, time_scale, sim_end)
    return (f'<div class="tree-controls" role="group" aria-label="查看机器人行为树">{buttons}</div>'
            f'<div class="tree-graph" role="region" aria-live="polite" aria-label="机器人行为树"></div>'
            f'<p class="tree-hint">{hint}</p>'
            f'<script type="application/json" class="tree-data">{payload}</script>')


def build():
    records = []
    with ExitStack() as stack:
        for task in TASKS:
            out = OUT / task
            for name in ('.run.lock', '.render.lock'):
                lock = stack.enter_context((out / name).open('a'))
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError(f'{task} still running') from exc
            r = json.loads((out / 'result.json').read_text())
            v = json.loads((out / 'video_metadata.json').read_text())
            if not r['success'] or not v['result_success'] or not v['verification']['source_hashes_unchanged']:
                raise RuntimeError(f'unvalidated {task}')
            bad = [n for n, d in r['source_sha256'].items() if sha(HERE / n) != d]
            if bad:
                raise RuntimeError(f'source changed after rollout: {bad}')
            evidence_bad=[name for name,digest in v['source_sha256'].items()
                          if sha(out/name)!=digest]
            if evidence_bad:
                raise RuntimeError(f'{task} video refers to stale evidence: {evidence_bad}')
            # Source hashes alone cannot detect a truncated MP4. Check the
            # actual decoder count when publishing, not merely old metadata.
            import imageio.v2 as imageio
            reader=imageio.get_reader(str(out/'video.mp4'),format='FFMPEG')
            try:
                decoded=reader.count_frames()
                encoded=reader.get_meta_data()
            finally:
                reader.close()
            if decoded!=v['frames'] or abs(float(encoded['fps'])-25)>.01:
                raise RuntimeError(f'{task} video incomplete: {decoded}/{v["frames"]}')
            records.append((task, r, v))
    cards = []
    for i, (task, r, v) in enumerate(records, 1):
        m = r['metrics']; c = r['concurrency']
        plans=[e for e in json.loads((OUT/task/'events.json').read_text())
               if e.get('event')=='navigation_plan']
        if any(not e['audit']['segments_free'] for e in plans):
            raise RuntimeError(f'{task} has a path crossing collision geometry')
        motion = ('固定臂分站接力' if task == 'og_triple_franka' else
                  '带实体旋翼碰撞的物流配送区' if task == 'og_fetch_x2' else '差速轮底座闭环')
        # Every scene: one button per robot, node state from its recorded trace.
        # The four restaurant tasks run under scripted phase scheduling with
        # mutex resources, so these trees are the per-robot blueprints plus the
        # real start/finish times of each action in the executed rollout.
        task_trace = json.loads((OUT / task / 'bt_trace.json').read_text())
        task_robots = []
        for robot in r['per_robot_actions']:
            nodes = _design_nodes(OUT / task, robot, r['per_robot_actions'][robot])
            intervals = _action_intervals(task_trace, robot)
            task_robots.append((robot, nodes, intervals,
                                set(r['goal']) <= set(r['final'])))
        tree = _tree_block(task, task_robots,
                           round(float(r['sim_time']) / float(v['duration']), 3),
                           float(r['sim_time']),
                           '点击按钮看该机器人的行为树；节点依据本次真实执行轨迹的开始/结束时间标记完成／当前／待执行。四个餐厅任务为脚本阶段调度下的每机BT蓝图，并非独立 tick 的树。')
        cards.append(f'''<article id="scene-{task}" data-scene="{task}"><header><span>0{i}</span><div><small>{task} · {r['robot_count']} ROBOTS</small><h2>{escape(r['title'])}</h2></div><b>PHYSICS PASS</b></header>
        <video controls preload="metadata" poster="{task}/preview.png" src="{task}/video.mp4"></video>
        <div class="stats"><div><strong>{r['sim_time']:.1f}s</strong><em>仿真时间</em></div><div><strong>{v['frames']}</strong><em>解码帧 / 25fps</em></div><div><strong>{c['max_concurrent_jobs']}</strong><em>最大并发动作</em></div><div><strong>{c['concurrent_frames']}</strong><em>并发采样帧</em></div></div>
        <p>统一A*静态路径 {len(plans)} 段（{('全部净空通过' if plans else '固定臂无需底盘规划')}） · 禁止碰撞 {len(m['forbidden_contacts'])} 条 · 最大抓持滑移 {m['max_grasp_slip_m']*1000:.2f}mm · {motion} · 实际目标满足 {set(r['goal'])<=set(r['final'])}</p>
        {tree}
        <details><summary>每机动作序列 / initial / goal / final</summary><pre>{escape(json.dumps({'per_robot_actions': r['per_robot_actions'], 'initial': r['initial'], 'goal': r['goal'], 'final': r['final']}, ensure_ascii=False, indent=2))}</pre></details>
        <p class="links"><a href="{task}/video.mp4">视频</a><a href="{task}/result.json">物理结果</a><a href="{task}/scene.xml">MJCF</a><a href="{task}/trajectory.npz">轨迹</a><a href="{task}/events.json">事件</a><a href="{task}/bt_trace.json">执行轨迹</a></p></article>''')
    r1_dir=HERE/'r1pro_demo'
    r1=json.loads((r1_dir/'result.json').read_text())
    r1_video=json.loads((r1_dir/'video_metadata.json').read_text())
    if not r1['success'] or not r1_video['result_success'] or not (r1_dir/'video.mp4').is_file():
        raise RuntimeError('R1 Pro contact demo/video not validated')
    if sha(r1_dir/'video.mp4')!=r1_video['video_sha256']:
        raise RuntimeError('R1 Pro video hash mismatch')
    extra=f'''<article><header><span>05</span><div><small>R1 Pro · 独立机器人实验场景</small><h2>全向底座＋双臂抓起、搬运、放下</h2></div><b>接触演示通过</b></header>
        <video controls preload="metadata" poster="../r1pro_demo/preview.png" src="../r1pro_demo/video.mp4"></video>
        <div class="stats"><div><strong>{r1['physics']['duration']:.1f}s</strong><em>真实仿真</em></div><div><strong>{r1_video['frames']}</strong><em>三维回放帧</em></div><div><strong>{r1['actuators']}</strong><em>执行器</em></div><div><strong>{r1['cameras']}</strong><em>头／腕相机</em></div></div>
        <p>使用上游2026 URDF模型。左右臂各真实双指接触抓放自由方块；移动底盘为3自由度平面位置伺服（不是轮子动力学），本段位移0.10m。手指行程系显式改装；不声明原厂配置、复杂导航或每机BT。<a href="../r1pro_demo/result.json">双臂指标和物理轨迹</a> · <a href="../r1pro_demo/r1pro_scene.xml">场景MJCF</a></p></article>'''
    home_dir=HERE/'home_r1_spot/expanded'
    home=json.loads((home_dir/'result.json').read_text())
    home_video=json.loads((home_dir/'video_metadata.json').read_text())
    manifest=json.loads((home_dir/'scene_manifest.json').read_text())
    trace=json.loads((home_dir/'bt_trace.json').read_text())
    if not (home.get('success') and home.get('label')=='PHYSICS PASS' and
            home_video.get('result_success') and manifest['retained_every_nonroof_original_body'] and
            manifest['retained_original_bodies']>=175 and home['causal_delivery_gate'] and
            all(home['bt_index'][robot]==len(home['behavior_trees'][robot]) for robot in ('r1','spot')) and
            home['bt_status']=={'r1':'SUCCESS','spot':'SUCCESS'} and
            home['r1_lift_contact_samples']['left']>4):
        raise RuntimeError('expanded garden collaboration not physically validated')
    for path,digest in (('video.mp4',home_video['video_sha256']),
                        ('../expanded_garden.xml',home_video['scene_sha256']),
                        ('trajectory.npz',home_video['trajectory_sha256']),
                        ('result.json',home_video['result_sha256']),
                        ('bt_trace.json',home_video['bt_trace_sha256'])):
        if sha(home_dir/path)!=digest:raise RuntimeError(f'expanded home evidence changed: {path}')
    import imageio.v2 as imageio
    reader=imageio.get_reader(str(home_dir/'video.mp4'))
    try:decoded=reader.count_frames();fps=reader.get_meta_data()['fps']
    finally:reader.close()
    if decoded!=home_video['frames'] or abs(fps-home_video['fps'])>.01:
        raise RuntimeError('expanded garden video is incomplete')
    sim_end=float(home['simulated_seconds'])
    home_card=f'''<article id="full-garden-home" data-scene="expanded-garden"><header><span>06</span><div><small>完整 rs_garden · 室内＋庭院 1.5 倍 · R1 Pro × Spot</small><h2>先送达、再操作：庭院会合协作</h2></div><b>PHYSICS PASS</b></header>
        <video controls preload="metadata" poster="../home_r1_spot/expanded/preview.png" src="../home_r1_spot/expanded/video.mp4"></video>
        <div class="stats"><div><strong>175/175</strong><em>原花园非屋顶物件保留</em></div><div><strong>{home['simulated_seconds']:.1f}s</strong><em>共享物理仿真</em></div><div><strong>{home['spot_actual_steps']}</strong><em>Spot 实际落脚</em></div><div><strong>2/2</strong><em>两机树终态成功</em></div></div>
        <p>原 rs_garden 的室内、花园、树木、围栏及家具均保留原相对布局并整体放大 1.5 倍；拍摄仅移除屋顶和五块天花板。R1 从室内经真实外门导航 5.15m 到庭院，等待 Spot 携带实体托盘自由箱到站；<b>Spot 在 88.16s 到达后，R1 才于 88.20s 启动左手接触抓抬</b>，完成后 Spot 的协作完成条件才成立。画面左侧始终显示室内外全景，右侧双机同框，底部显示执行节点。</p>
        {_tree_block('full-garden-home',_home_robots(home,trace,EXPANDED_NODE_LABELS),1.0,sim_end,
                     '点击按钮看对应机器人真实 tick 的顺序树；拖动视频时按物理时间映射高亮节点。按钮不重新运行仿真。')}
        <details><summary>初始、目标、实际事件与边界</summary><pre>{escape(json.dumps({'initial':home['initial'],'goal':home['target'],'events':home['events'],'final':{k:home['final'][k] for k in ('r1','spot','box','left','right')},'actual_bt':home['behavior_trees']},ensure_ascii=False,indent=2))}</pre></details>
        <p>本次 R1 仅<b>左手物体</b>有接触抬举证据（{home['r1_lift_contact_samples']['left']}次采样）；右侧物体是静置的自由体，没有宣称被抓取。Spot 箱体在初态就在托盘上，<b>没有主动取货或实体交接</b>；协同是实际带载到位对 R1 作业的因果放行。R1 底座是平面位置伺服，不是全向轮动力学；静态碰撞体为从原布景测量得到的近似代理，指定墙/家具每0.05秒抽查未记录接触，不等于逐物理步零碰撞。<a href="../home_r1_spot/expanded/result.json">物理证据</a> · <a href="../home_r1_spot/expanded/bt_trace.json">真实BT轨迹</a> · <a href="../home_r1_spot/expanded_garden.xml">扩展场景</a> · <a href="../home_r1_spot/run_expanded.py">双机控制</a> ·         <a href="../navigation.py">统一A*</a></p></article>'''
    # Only supersede the signed earlier yard task after the new *same-package*
    # doorstep-to-living-room run and its triple-view replay are both verified.
    doorstep_dir=HERE/'home_r1_spot/doorstep'
    if (doorstep_dir/'video_metadata.json').exists():
        new=json.loads((doorstep_dir/'result.json').read_text())
        video=json.loads((doorstep_dir/'video_metadata.json').read_text())
        manifest=json.loads((doorstep_dir/'scene_manifest.json').read_text())
        if not (new.get('success') and new.get('label')=='PHYSICS PASS' and
                new['bt_status']=={'r1':'SUCCESS','spot':'SUCCESS'} and
                all(new['bt_index'][robot]==len(new['behavior_trees'][robot])
                    for robot in ('r1','spot')) and
                all(new['support_samples'][stage]>5 for stage in
                    ('on_tray_initial','on_door','on_living_table','two_pad_lift')) and
                set(manifest['removed_visual_door_leaves'])==
                    {'door_lvgliq_0','door_ktydvs_0','gate_wvbxij_0'} and
                video.get('result_success') and video['physics_seconds_per_video_second']==4):
            raise RuntimeError('doorstep scenario is not physically validated')
        for name,expected in (('scene.xml',video['scene_sha256']),
                              ('result.json',video['result_sha256']),
                              ('trajectory.npz',video['trajectory_sha256']),
                              ('bt_trace.json',video['bt_trace_sha256']),
                              ('video.mp4',video['video_sha256'])):
            if sha(doorstep_dir/name)!=expected:
                raise RuntimeError(f'unsigned doorstep artifact: {name}')
        reader=imageio.get_reader(str(doorstep_dir/'video.mp4'))
        try: decoded=reader.count_frames();fps=reader.get_meta_data()['fps']
        finally: reader.close()
        if decoded!=video['frames'] or abs(fps-video['fps'])>.01:
            raise RuntimeError('triple-view video was not fully decoded')
        new_trace=json.loads((doorstep_dir/'bt_trace.json').read_text())
        if new_trace[-1]['status']!=new['bt_status']:
            raise RuntimeError('missing signed successful terminal BT state')
        sim_end=float(new['simulated_seconds'])
        doorstep_robots=_home_robots(new,new_trace,DOORSTEP_NODE_LABELS)
        doorstep_tree=_tree_block('full-garden-home',doorstep_robots,
            video['physics_seconds_per_video_second'],sim_end,
            '点击按钮看对应机器人的真实 Sequence；拖动视频时按 4× 物理时间映射高亮节点。按钮不重新运行仿真。')
        ev={item['event']:item['t'] for item in new['events']}
        arrived=ev['spot_garden_gate_to_house_door_arrived']
        handoff=ev['spot_package_unloaded_and_lifted']
        pickup=ev['r1_package_grasp_and_lift_confirmed']
        home_card=f'''<article id="full-garden-home" data-scene="doorstep"><header><span>06</span><div><small>1.5 倍完整 rs_garden · 保留实体门洞，拆除三处门板</small><h2>花园入口送货 → 屋门卸载 → R1 运入客厅</h2></div><b>PHYSICS PASS</b></header>
        <video controls preload="metadata" poster="../home_r1_spot/doorstep/preview.png" src="../home_r1_spot/doorstep/video.mp4"></video>
        <div class="stats"><div><strong>{new['simulated_seconds']:.0f}s</strong><em>同一 MuJoCo 物理时钟</em></div><div><strong>{new['spot_steps']}</strong><em>Spot 实际落脚</em></div><div><strong>{video['frames']}</strong><em>三镜头只读回放帧</em></div><div><strong>2/2</strong><em>两棵真实执行树完成</em></div></div>
        <p>画面左侧是房屋与花园全景；右侧上半屏独立跟随机械狗，下半屏独立跟随 R1。视频以 <b>4 倍速度</b>回放，每帧显示真实物理时间。三扇原始门板（两处房门与庭院门）均拆除，墙体、庭院边界和真实通道保留。Spot 从花园入口带同一自由箱到屋门（{arrived:.1f}s），改装托盘推杆将箱体物理推出，门口升降台承接并抬起（{handoff:.1f}s）；远处到来的 R1 必须等实际卸载后才靠近抓起该箱（{pickup:.1f}s），沿实体门洞进入客厅并释放到桌上。</p>
        {doorstep_tree}
        <details><summary>初始坐标、真实事件和同箱最终位置</summary><pre>{escape(json.dumps({'initial':new['initial'],'target':new['target'],'events':new['events'],'final':new['final'],'trees':new['behavior_trees']},ensure_ascii=False,indent=2))}</pre></details>
        <p><b>装置边界：</b>配送版 Spot 不带原可选机械臂，使用明确加装的前伸托架、电动推杆和门口升降台，不是原厂机械狗主动抓取；R1 使用明确加装的双指<b>接触吸附</b>执行器（仅在接触后通电，释放时断电），并非未经辅助的纯摩擦抓持。物体始终是同一个自由体，执行期间未瞬移、焊接或更换。两机可通过世界坐标目标在 XY 平面前后左右移动并分别旋转；R1 为 x/y/yaw 位置伺服，Spot 为四足步态控制器，均不是未经验证的原厂底盘能力。布景的实体碰撞为测量代理，不宣称逐步全身零碰撞。<a href="../home_r1_spot/doorstep/result.json">严格验收</a> · <a href="../home_r1_spot/doorstep/bt_trace.json">BT 轨迹</a> · <a href="../home_r1_spot/doorstep/scene.xml">完整场景</a> · <a href="../home_r1_spot/doorstep_delivery.py">控制源码</a></p></article>'''
        home=new
    tree_script='''<style>.tree-controls{display:flex;gap:10px;flex-wrap:wrap;margin:22px 0 12px}.tree-controls button{background:#213445;border:1px solid #4e6877;color:#e7eff5;padding:10px 18px;border-radius:8px;font:inherit;cursor:pointer}.tree-controls button[aria-pressed="true"]{background:#237968;border-color:#7cddcb;color:white}.tree-controls button:hover{border-color:#8fe3ce}.tree-graph{padding:18px;background:#10202b;border:1px solid #37505d;border-radius:10px;min-height:230px}.tree-root{border-left:4px solid #78d7c4;padding:7px 12px;margin-bottom:14px;background:#1b313d}.tree-list{list-style:none;padding:0;margin:0 0 0 18px;border-left:2px solid #55727c}.tree-list li{margin:0 0 11px 14px;padding:9px 13px;border-radius:7px;background:#203240;border:1px solid #405563}.tree-list li.done{background:#17483e;border-color:#489987}.tree-list li.active{background:#574a2d;border-color:#dcb767}.tree-list li.todo{opacity:.67}.tree-list li strong{display:block;font-size:15px}.tree-list li small{display:block;font-size:12px}.tree-hint{font-size:13px}</style>
    <script>(function(){'use strict';
    document.querySelectorAll('article[data-scene]').forEach(function(scene){
 const data=scene.querySelector('script.tree-data'),video=scene.querySelector('video'),graph=scene.querySelector('.tree-graph');
 if(!data||!video||!graph)return;
 const payload=JSON.parse(data.textContent),buttons=[].slice.call(scene.querySelectorAll('.tree-controls [data-tree]'));
 let chosen=payload.robots[0].id;
 function update(){
  const endT=Math.min(payload.simEnd,(payload.timeScale||1)*(video.duration||payload.simEnd)+1e-6);
  const t=Math.min((video.currentTime||0)*(payload.timeScale||1),endT);
  const bot=payload.robots.filter(function(r){return r.id===chosen;})[0]||payload.robots[0];
  const status=bot.success?'SUCCESS':'RUNNING';
  graph.replaceChildren();
  const root=document.createElement('div');root.className='tree-root';
  root.textContent=bot.label+'  /  每机独立执行树  /  '+status+'  /  t='+t.toFixed(1)+'s';
  graph.append(root);
  const list=document.createElement('ol');list.className='tree-list';
  let pending=true;
  bot.nodes.forEach(function(n,i){
   const iv=n.intervals||[],last=iv.length?iv[iv.length-1]:null;
   const running=iv.some(function(w){return t>=w.start&&t<=w.end;});
   let stage;
   if(n.kind==='goal')stage=(bot.success&&t>=endT-1e-6)?'done':'todo';
   else if(running){stage='active';pending=false;}
   else if(last&&t>last.end){stage='done';pending=false;}
   else if(!iv.length)stage='todo';
   else if(pending&&last&&t<last.start)stage='todo';
   else{stage='done';pending=false;}
   const item=document.createElement('li');item.className=stage;
   const title=document.createElement('strong');
   const mark=stage==='done'?'\\u2713 ':stage==='active'?'\\u25b6 ':'\\u25cb ';
   title.textContent=mark+(i+1)+'. '+(n.kind==='goal'?'完成全局目标条件':(n.label||n.id));
   const info=document.createElement('small');
   if(n.kind==='goal')info.textContent='目标条件：'+((n.conds||[]).join(' · ')||'见结果 final 状态');
   else if(iv.length)info.textContent=(n.note||'')+' · 实际执行 '+iv[0].start.toFixed(1)+'s – '+last.end.toFixed(1)+'s · '+({done:'已完成',active:'当前执行',todo:'待执行'}[stage]);
   else info.textContent=(n.note||'')+' · 设计节点，本次轨迹未单独采样';
   item.append(title,info);list.append(item);
  });
  graph.append(list);
 }
 buttons.forEach(function(b){b.addEventListener('click',function(){chosen=b.dataset.tree;buttons.forEach(function(x){x.setAttribute('aria-pressed',String(x===b));});update();});});
 video.addEventListener('timeupdate',update);video.addEventListener('seeked',update);video.addEventListener('loadedmetadata',update);update();
    });})();</script>'''
    html = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>六项机器人任务 · 餐厅与无顶家庭</title><style>:root{color-scheme:dark;--bg:#101821;--card:#192733;--line:#334957;--text:#e7eff5;--muted:#a1b4c0;--accent:#78d7c4;--amber:#e5b86c}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.7 -apple-system,"PingFang SC",sans-serif}main{max-width:1180px;margin:auto;padding:46px 24px}h1{font-size:40px}h2{margin:0}p{color:var(--muted)}a{color:var(--accent)}.notice{border-left:4px solid var(--amber);background:#24313b;padding:18px;margin:24px 0}.top{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.top div,.stats div{background:#14222c;padding:16px;border-radius:9px}.top strong,.stats strong{display:block;font-size:24px;color:var(--accent)}.top em,.stats em{font-style:normal;color:var(--muted);font-size:12px}article{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:25px;margin:26px 0}header{display:flex;gap:16px;align-items:center}header>span{font-size:30px;color:var(--amber)}header>b{margin-left:auto;color:var(--accent);font-size:12px}small{color:var(--muted)}video{width:100%;aspect-ratio:16/9;background:#000;border-radius:8px;margin-top:18px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:14px}details{border-top:1px solid var(--line);padding:12px 0}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;background:#0d1821;padding:14px;border-radius:7px;font:12px/1.7 ui-monospace,monospace}.links{display:flex;gap:15px;flex-wrap:wrap}.franka{border:1px solid var(--line);padding:22px;border-radius:12px}@media(max-width:720px){.top,.stats{grid-template-columns:1fr 1fr}main{padding:24px 12px}h1{font-size:30px}}</style><main><small>RESTAURANT BRUNCH ASSETS / V2 / CONTACT-DRIVEN</small><h1>餐厅接力与无顶家庭双机服务</h1><p>四个任务在真实 restaurant_brunch 素材场景中执行：Fetch 用两轮差速动力学底座转向-直行-刹停到位，三臂 Franka 固定臂分站接力；多个不冲突动作共享同一个 MuJoCo 时钟同时推进。四个餐厅任务使用脚本阶段调度和互斥资源运行多机作业，每机BT是设计蓝图、未独立tick；新家庭场景则由R1与Spot两棵顺序树分别tick，使用同一物理时钟。每个场景都可点击机器人按钮查看该机的行为树，节点按<b>本次真实执行轨迹</b>的动作起止时间随视频进度标记。</p><div class="notice"><b>边界：</b>Fetch底座由两侧真实接触轮电机驱动，平面x/y/yaw为无直接执行器约束，并非原厂Fetch轮系；X2四个旋翼盘的扫掠近似碰撞已开启，装卸需先落台停桨、接货侧Fetch随后入站；Spot初态已载货；三臂Franka为固定臂分站串行接力。第六场景保留放大1.5倍的原室内与花园，拆去屋门/房门/庭院门板但不拆墙；Spot前伸托架与电动推杆将初态自由箱真正放上屋门升降台，R1改装接触吸附指垫抓起<b>同一个箱体</b>经门洞放到客厅桌。两种改装均非原厂功能，R1底座x/y/yaw仍是位置伺服。</div><div class="top"><div><strong>4/4</strong><em>四场景物理任务通过</em></div><div><strong>2</strong><em>最大并发动作</em></div><div><strong>3/3/2/3</strong><em>四任务机器人</em></div><div><strong>2/2</strong><em>家庭两机BT终态成功</em></div></div>''' + ''.join(cards) + extra + home_card + tree_script + '''<section class="franka"><h2>双臂 Franka（og_dual_franka）</h2><p>沿用 panda_relay 机制：两台固定 Panda，source→handoff→goal，真实摩擦夹持与每机一棵MRBTP树。该机制已在 mrbtp-demo 的 panda_relay 任务中通过12项回归与视频验收；本目录已编译其OG装饰场景 <a href="og_dual_franka/scene.xml">scene.xml</a> 与每机动作模型，未在OG场景中重复执行物理。</p></section><p><a href="../README.md">完整说明与复现命令</a> · <a href="../interfaces.py">并发接口</a> · <a href="../scenes/tasks.json">四任务布局</a></p></main></html>'''
    if (HERE/'home_r1_spot/spot_controller_test/video_metadata.json').exists():
        from armed_report import enhance
        html = enhance(html)
        if 'data-armed="relay"' in html:
            home = json.loads((HERE/'home_r1_spot/armed_delivery/result.json').read_text())
    (OUT / 'index.html').write_text(html)
    (OUT / 'summary.json').write_text(json.dumps({'tasks': [r for _, r, _ in records],
        'r1_pro_standalone': {k:v for k,v in r1.items() if k!='trace'},
        'r1_spot_home': home}, ensure_ascii=False, indent=2))
    print(OUT / 'index.html')


if __name__ == '__main__':
    build()
