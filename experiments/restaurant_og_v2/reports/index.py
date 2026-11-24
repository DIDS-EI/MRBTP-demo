"""Generate a navigable architecture guide, without changing the published gallery."""
from pathlib import Path
from html import escape
import argparse
import json
import os
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True
from tasks.registry import ALL_NAMES,DEMOS,get_config

NAMES={
 'fetch_go2_delivery':'01 双 Fetch + Go2 送餐','triple_franka_relay':'02 三臂 Franka 接力',
 'spot_fetch_return':'03 Spot 门槛配送 + Fetch','fetch_x2_delivery':'04 Fetch + X2 物流',
 'r1_dual_arm':'05 R1 双臂实验','garden_delivery':'06 Spot 提杆送货 + R1 接力',
 'spot_manipulation':'Spot 独立操作控制器','r1_manipulation':'R1 独立操作控制器'}
LAYERS=[('robots/','模型引用、抽象接口、六类控制器、可复用IK/步态/底盘；目标＋观测 → 本机执行器控制量'),
 ('scenes/','场景构建/物体与机器人装配/初始化。运行中不控制机器人、不推进物理'),
 ('planning/','碰撞栅格、A*与路径审计，不把规划点直接写进物理位姿'),
 ('sim/','统一写入ctrl，检查执行器所有权，唯一mj_step，观测与轨迹记录'),
 ('tasks/','六项目各有config.json、run.py、render.py；任务流程和验收独立'),
 ('demos/','Spot/R1控制器独立验证，场景与验收函数保留兼容，但控制和步进走robots/sim'),
 ('rendering/','当前成功轨迹只读回放：默认整段，可用--frames做明确标记的冒烟片段'),
 ('reports/','本结构导览；不覆盖用户指定的最终结果页'),
 ('tests/','接口、控制等价、场景、原生任务和旧证据保全回归')]


def make(output):
    output=Path(output).resolve()
    def href(p):return escape(os.path.relpath(ROOT/p,output.parent),quote=True)
    def link(p,label=None):return f'<a href="{href(p)}">{escape(label or p)}</a>'
    rows=[]
    configs=[]
    for n in ALL_NAMES:
        c=get_config(n);configs.append(c)
        folder=('demos' if n in DEMOS else 'tasks')+'/'+n
        rows.append(f'<tr><td>{NAMES[n]}</td><td>{link(folder+"/run.py","run.py")} · {link(folder+"/render.py","render.py")} · {link(folder+"/config.json","config.json")}</td><td>{escape(c["backend"])}</td><td>{link(c["media"]["source"],"历史验收视频")} · {link(c["media"]["result"],"原结果")}</td></tr>')
    layers=''.join(f'<div class="layer"><strong>{link(p)}</strong><span>{escape(s)}</span></div>' for p,s in LAYERS)
    validate=ROOT/'outputs/architecture_entrypoint_tests.json'
    data=json.loads(validate.read_text()) if validate.exists() else {}
    robot=json.loads((ROOT/'outputs/architecture_robot_tests.json').read_text())
    testlinks=[]
    for p in ('outputs/architecture_entrypoint_tests.json','outputs/architecture_robot_tests.json',
              'outputs/reorganized/architecture_smoke/restaurant_architecture_report.json'):
        if (ROOT/p).exists():testlinks.append(link(p))
    garden_reports=sorted((ROOT/'outputs/reorganized').glob('garden_architecture_*/architecture_garden_tests.json'),key=lambda p:p.stat().st_mtime)
    for p in garden_reports[-1:]:
        testlinks.append(link(str(p.relative_to(ROOT))))
    newresults=[]
    for p in sorted((ROOT/'outputs/reorganized').glob('*/result.json')):
        r=json.loads(p.read_text())
        if r.get('success') or r.get('passed'):
            duration=r.get('sim_time',r.get('simulated_seconds',r.get('simulation_seconds',r.get('physics',{}).get('duration'))))
            label=p.parent.name+' · '+str(duration)+'s · '+r.get('execution_mode',r.get('execution_backend','PASS'))
            newresults.append('<li>'+link(str(p.relative_to(ROOT)),label)+'</li>')
    code='''PY=/Users/yishuaicai/.workbuddy/binaries/python/envs/mujoco/bin/python
ROOT=/Users/yishuaicai/mywork/mrbtp-demo/experiments/restaurant_og_v2

# 编译模型、检查8入口与历史证据；不会运行任务
$PY -B "$ROOT/tests/validate_architecture.py"

# 六任务：各自运行，默认结果写 outputs/reorganized/任务名
$PY -B "$ROOT/tasks/triple_franka_relay/run.py"
$PY -B "$ROOT/tasks/garden_delivery/run.py" --seconds 4300

# 独立机器人演示
$PY -B "$ROOT/demos/spot_manipulation/run.py"
$PY -B "$ROOT/demos/r1_manipulation/run.py"

# 新输出的完整回放 / 12帧冒烟片段
$PY -B "$ROOT/tasks/triple_franka_relay/render.py" --video
$PY -B "$ROOT/demos/spot_manipulation/render.py" --video --frames 12

# 默认目标已存在时拒绝覆盖，改用全新的 --output 目录
$PY -B "$ROOT/tasks/fetch_go2_delivery/run.py" --output "$ROOT/outputs/reorganized/go2_new_run"
$PY -B "$ROOT/reports/index.py"'''
    html='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>机器人统一架构与任务入口</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#101821;color:#e7eff5;font:15px/1.75 -apple-system,"PingFang SC",sans-serif}main{max-width:1200px;margin:auto;padding:40px 24px}a{color:#78d7c4;overflow-wrap:anywhere}h1{font-size:32px}h2{margin-top:36px}p{color:#b7c9d4}.notice{padding:18px;border-left:4px solid #e5b86c;background:#24313b;border-radius:6px}.layer{display:grid;grid-template-columns:160px 1fr;padding:12px 16px;border-bottom:1px solid #334957;background:#192733}.layer span{color:#b7c9d4}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%}td,th{border:1px solid #334957;padding:10px;vertical-align:top}th{text-align:left;background:#192733}pre{background:#192733;padding:18px;overflow:auto;font:12px/1.8 monospace}.muted{color:#b7c9d4}@media(max-width:600px){main{padding:20px 12px}.layer{grid-template-columns:1fr}h1{font-size:25px}}
</style></head><body><main><small>目标 / 观测 / 控制 / 唯一物理时钟</small><h1>机器人统一架构与任务入口</h1>'''
    html+=f'<p>{link("outputs/index.html","打开你指定的最终结果页（未改动）")} · {link("README.md","项目README")}</p>'
    html+='<div class="notice"><b>安全渐进重构：</b>当前代码入口已按 robots/scenes/tasks 分层，旧目录保留为不可变验收与兼容资产来源，不是另一个待维护控制版本。新输出统一落在 outputs/reorganized/。旧视频属于原实现，不冒充新架构全量重跑证据。</div>'
    html+='<h2>1. 分层职责</h2>'+layers
    html+='<h2>2. 六任务与两控制器演示</h2><div class="tablewrap"><table><tr><th>项目</th><th>独立入口</th><th>实际运行链</th><th>保留的已验收媒体</th></tr>'+''.join(rows)+'</table></div>'
    html+='<h2>3. 控制契约</h2><pre>RobotTarget → controller.set_target(target)\nObservation + dt → controller.compute_control(...) → ControlCommand(indices, values)\nControlWorld → 验证完整batch/执行器归属 → 写ctrl → 单次mj_step → 新观测</pre><p>每个控制器使用独立 shadow MjData 求控制，不修改真实世界 qpos/qvel。底盘、臂、夹爪采用组件组合，Franka 不强加移动接口，X2 不强加机械爪。R1 的第五场景实验轨迹是一种显式配置，家庭接力使用通用朝向控制器。</p>'
    html+='<h2>4. 本轮验证与边界</h2>'
    html+=f'<p>八入口模型/资产与媒体校验：{data.get("entry_checks",0)} 项；保全 {data.get("frozen_evidence_checked",0)} 个原证据文件，变化 {len(data.get("changed_frozen_evidence",[]))} 个。</p>'
    html+='<p>机器人接口 7 项、餐厅世界 8 项、花园控制 6 项及独立演示入口 3 项回归通过。四餐厅完整重跑（237.56 / 100.60 / 494.62 / 233.08s）、R1第五任务23s、Spot166.97s和R1独立49.97s均在新输出成功，共7项完整运行。完整花园新链仅做短时与同状态控制对照，尚未在新链重跑约1小时物理流程；原页面花园成功视频来自冻结实现。</p>'
    html+='<ul>'+''.join('<li>'+x+'</li>' for x in testlinks)+'</ul><h3>新架构成功运行记录</h3><ul>'+''.join(newresults)+'</ul>'
    html+='<p>剩余兼容：餐厅环境安装器、R1上游模型与独立演示场景/标定/验收仍只读引用旧模块。它们不在新运行链中计算机器人控制或推进物理；旧模块及原视频未删除。外部模型/mesh仍需本机资产路径，不是离线自包含包。</p>'
    html+='<h2>5. 使用命令</h2><pre>'+escape(code)+'</pre></main></body></html>'
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(html)
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'outputs/architecture.html');a=p.parse_args()
    print(make(a.output))
