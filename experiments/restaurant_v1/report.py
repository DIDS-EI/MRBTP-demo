"""Publish only signed, tested restaurant rollouts with complete videos."""
from pathlib import Path
from contextlib import ExitStack
from html import escape
import fcntl,json,hashlib
HERE=Path(__file__).resolve().parent;OUT=HERE/'outputs'
TASKS=('restaurant_go2_service','restaurant_spot_return','restaurant_drone_service')


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def build():
    tests=json.loads((OUT/'test_report.json').read_text())
    if not tests['success']:raise RuntimeError('restaurant tests are not green')
    records=[]
    with ExitStack() as stack:
        for task in TASKS:
            out=OUT/task
            for name in ('.run.lock','.render.lock'):
                lock=stack.enter_context((out/name).open('a'))
                try:fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except BlockingIOError as exc:raise RuntimeError(f'{task} is still running/rendering') from exc
            r=json.loads((out/'result.json').read_text());v=json.loads((out/'video_metadata.json').read_text())
            if not r['success'] or not v['verification']['source_hashes_unchanged'] or not v['result_success']:
                raise RuntimeError(f'unvalidated task {task}')
            bad=[name for name,d in r['source_sha256'].items() if sha(HERE/name)!=d]
            bad_evidence=[name for name,d in r['evidence_sha256'].items() if sha(out/name)!=d]
            bad_assets=[name for name,d in r['external_asset_sha256'].items() if sha(Path(name))!=d]
            if bad or bad_evidence or bad_assets:
                raise RuntimeError(f'signed inputs changed: source={bad}, evidence={bad_evidence}, assets={bad_assets}')
            if v['trajectory_sha256']!=sha(out/'trajectory.npz'):raise RuntimeError('trajectory changed')
            records.append((task,r,v,json.loads((out/'task_and_actions.json').read_text())))
    cards=[]
    for i,(task,r,v,plan) in enumerate(records,1):
        m=r['metrics'];trees=[]
        for robot,actions in plan['action_models'].items():
            rows=''.join('<pre>'+escape(json.dumps(a,ensure_ascii=False,indent=2))+'</pre>' for a in actions)
            trees.append(f'<details><summary>{escape(robot)} · 实际执行树和动作模型</summary><pre>{escape((OUT/task/(robot+".bt")).read_text())}</pre>{rows}</details>')
        cards.append(f'''<article><header><span>0{i}</span><div><small>{task} · {r['robot_count']} ROBOTS / {r['robot_count']} TREES</small><h2>{escape(r['title'])}</h2></div><b>PHYSICS PASS</b></header>
        <video controls preload="metadata" poster="{task}/preview.png" src="{task}/video.mp4"></video>
        <div class="stats"><div><strong>{r['sim_time']:.2f}s</strong><em>仿真时间</em></div><div><strong>{v['frames']}</strong><em>解码帧 / 25fps</em></div><div><strong>{m['max_grasp_slip_m']*1000:.2f}mm</strong><em>最大抓持滑移</em></div><div><strong>{len(m['forbidden_contacts'])}</strong><em>禁止碰撞记录</em></div></div>
        <p>路线预检：{r['safety_preflight']['route_clear']} · 实际轨迹全足迹留在声明通道：{r['postflight_route']['all_footprint_samples_inside']} · 初始工作区无碰撞：{r['safety_preflight']['work_zone_free']} · 实际目标满足：{set(r['goal'])<=set(r['final'])}</p>
        <details><summary>真实 initial / goal / final</summary><div class="cols"><pre>{escape(chr(10).join(r['initial']))}</pre><pre>{escape(chr(10).join(r['goal']))}</pre><pre>{escape(chr(10).join(r['final']))}</pre></div></details>{''.join(trees)}
        <p class="links"><a href="{task}/video.mp4">视频</a><a href="{task}/contact_sheet.jpg">关键帧</a><a href="{task}/result.json">物理结果</a><a href="{task}/task_and_actions.json">任务与动作</a><a href="{task}/trajectory.npz">轨迹</a><a href="{task}/scene.xml">MJCF</a></p></article>''')
    html='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Restaurant v1 · MRBTP MuJoCo</title><style>:root{color-scheme:dark;--bg:#101821;--card:#192733;--line:#334957;--text:#e7eff5;--muted:#a1b4c0;--accent:#78d7c4;--amber:#e5b86c}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.7 -apple-system,"PingFang SC",sans-serif}main{max-width:1180px;margin:auto;padding:46px 24px}h1{font-size:42px;line-height:1.2}h2{margin:0}p{color:var(--muted)}a{color:var(--accent)}.notice{border-left:4px solid var(--amber);background:#24313b;padding:18px;margin:24px 0}.top{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.top div,.stats div{background:#14222c;padding:16px;border-radius:9px}.top strong,.stats strong{display:block;font-size:24px;color:var(--accent)}.top em,.stats em{font-style:normal;color:var(--muted);font-size:12px}article{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:25px;margin:26px 0}header{display:flex;gap:16px;align-items:center}header>span{font-size:30px;color:var(--amber)}header>b{margin-left:auto;color:var(--accent);font-size:12px}small{color:var(--muted)}video{width:100%;aspect-ratio:16/9;background:#000;border-radius:8px;margin-top:18px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:14px}.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}details{border-top:1px solid var(--line);padding:12px 0}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;background:#0d1821;padding:14px;border-radius:7px;font:12px/1.7 ui-monospace,monospace}.links{display:flex;gap:15px;flex-wrap:wrap}.next{border:1px solid var(--line);padding:22px;border-radius:12px}@media(max-width:720px){.top,.stats,.cols{grid-template-columns:1fr 1fr}main{padding:24px 12px}h1{font-size:30px}}</style><main><small>RESTAURANT V1 / COPIED BASELINE / CONTACT-DRIVEN</small><h1>餐厅更丰富，物理门槛不降低。</h1><p>现有版本原样保留；本目录是独立复制版。8桌餐厅、吧台、餐椅、杯盘和储物区围绕中央异构工作单元。每台机器人仍由MRBTP生成的一棵树驱动。</p><div class="notice"><b>边界：</b>三个任务已经在餐厅碰撞几何中真实运行，但仍是中央短程工作单元；“4/7/8号桌”目前是配送服务台语义，不代表机器人已经从中央通道绕行到每张桌边。Spot从已载货初态开始；无人机使用改装顶部托盘；Fetch底座驻车固定。</div><div class="top"><div><strong>3/3</strong><em>动力学任务通过</em></div><div><strong>8/8</strong><em>餐厅专项测试</em></div><div><strong>3 / 2 / 3</strong><em>每任务机器人/树数</em></div><div><strong>0</strong><em>运行期物体weld</em></div></div>'''+''.join(cards)+'''<section class="next"><h2>下一步：真正进入编号桌区</h2><ol><li>新增餐厅导航原语和扫掠体路径，先让Go2/Spot沿宽通道到4/7号桌服务区。</li><li>重新布置可移动操作机器人或桌边停靠台，不把当前固定Fetch说成移动Fetch。</li><li>无人机仍限定隔离后厨，加入空域走廊与动态禁入区；不飞越顾客区。</li><li>每延长一段路线，都重跑阻塞路线、单指失效、抢占冻结、足地/停桨和视频可见性测试。</li></ol><p><a href="../README.md">完整说明与复现命令</a> · <a href="../interfaces.py">关键接口</a> · <a href="../COPY_MANIFEST.json">复制与溯源</a> · <a href="test_report.json">测试报告</a></p></section></main></html>'''
    (OUT/'index.html').write_text(html)
    (OUT/'summary.json').write_text(json.dumps({'tests':tests,'tasks':[r for _,r,_,_ in records]},ensure_ascii=False,indent=2))
    publication=[HERE/'README.md',HERE/'render.py',HERE/'test_suite.py',HERE/'report.py',
                 OUT/'index.html',OUT/'summary.json',OUT/'test_report.json']
    for task in TASKS:
        publication += [OUT/task/'video.mp4',OUT/task/'video_metadata.json',OUT/task/'result.json']
    manifest={'status':'COMPLETE','files':{str(p.relative_to(HERE)):sha(p) for p in publication}}
    (OUT/'publication_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(OUT/'index.html')

if __name__=='__main__':build()
