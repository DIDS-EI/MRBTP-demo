"""Add validated original-gripper controller demos and the new final relay card."""
from pathlib import Path
import hashlib
import json
import re
from html import escape
import numpy as np

ROOT=Path(__file__).resolve().parent
HOME=ROOT/'home_r1_spot'
LABELS={
 'spot_grasp_handle':'原夹爪抓杆并提起快递','spot_carry_to_door':'先转向、沿朝向持物走到屋门',
 'spot_release_on_door':'放到固定门口桌、松爪并退手','spot_clear_handoff':'折臂退让，交出门口空间',
 'r1_wait_for_delivery':'等待落桌稳定且 Spot 已让开','r1_face_and_navigate_to_door':'抬手避桌、转向并前行到取货位',
 'r1_grasp_handle':'双指夹杆、抬起同一件快递','r1_carry_to_living':'转向沿门洞路线进入客厅','r1_release_on_living':'客厅桌放下、张爪退手并验收',
 'stand':'站稳','settle':'稳定','unfold':'展开机械臂','pregrasp_high':'抬臂接近','pregrasp_low':'降低预抓取位',
 'insert':'伸爪对准提杆','close':'闭爪接触','lift':'抬起','hold':'离台保持','forward_loaded':'持物前进',
 'turn_loaded':'持物转向','forward_turned_loaded':'沿新朝向前进','hold_mobile':'移动后保持','transfer':'移动到放置位',
 'place_lower':'下降放置','release':'张爪释放','jaw_clear_down':'下移松脱提杆','retreat':'退手',
 'final_support':'桌面独立支撑','approach':'接近提杆','descend':'下降对准','align':'精对齐',
 'turn':'持物转向','forward':'朝向前进','transport_hold':'运输后保持','place_align':'对齐桌面',
 'place_settle':'落桌稳定','released_support':'释放后支撑验收',
}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def verified(folder,gate):
    d=HOME/folder;r=json.loads((d/'result.json').read_text());v=json.loads((d/'video_metadata.json').read_text())
    if not r.get(gate):raise ValueError(folder+' is not successful')
    for key in ('scene','result','trajectory','video'):
        name={'scene':'scene.xml','result':'result.json','trajectory':'trajectory.npz','video':'video.mp4'}[key]
        expected=v.get(key+'_sha256') or v.get('source_sha256',{}).get(key)
        if expected and digest(d/name)!=expected:raise ValueError('Stale '+folder+'/'+name)
    return r,v

def block(key,labels,trees,trace,speed):
    data=dict(labels=labels,trees=trees,trace=trace,speed=speed)
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    buttons=''.join(f'<button type="button" data-armed-robot="{escape(k)}" aria-pressed="{str(i==0).lower()}">查看 {escape(v)} 行为树</button>' for i,(k,v) in enumerate(labels.items()))
    return f'<div class="tree-controls">{buttons}</div><div class="tree-graph" data-armed-graph></div><p class="tree-hint">按钮与各自视频独立联动。仅回放真实记录，不重新启动机器人。</p><script class="armed-data" type="application/json">{payload}</script>'

def standalone(folder,robot,title,speed,gate):
    r,v=verified(folder,gate)
    with np.load(HOME/folder/'trajectory.npz') as z:
        phases=z['phase'];times=z['time']
        starts=np.r_[0,np.flatnonzero(phases[1:]!=phases[:-1])+1]
        steps=[str(phases[i]) for i in starts]
        trace=[dict(t=float(times[i]),index={robot:j},status={robot:'RUNNING'}) for j,i in enumerate(starts)]
        trace.append(dict(t=float(times[-1]),index={robot:len(steps)},status={robot:'SUCCESS'}))
    labels={robot:'Spot 原夹爪' if robot=='spot' else 'R1 Pro'}
    body=block(folder,labels,{robot:[LABELS.get(p,p) for p in steps]},trace,speed)
    caption=('原六自由度机械臂与单旋转夹爪未替换；200g包裹、24mm提杆。先夹杆、提起，再带载前进与转向，最后放桌松爪。' if robot=='spot' else
             '向机身朝向前进，独立转向，再进行笛卡尔IK抓放。修正原派生模型夹爪开口方向，避免两指垫交叉；本演示不使用吸附辅助。')
    control='spot_mobile_controller.py' if robot=='spot' else 'r1_mobile_controller.py'
    return f'''<article data-armed="{folder}" id="controller-{robot}"><header><span>{robot.upper()}</span><div><small>独立运动导航操作控制器 / CTRL-ONLY</small><h2>{title}</h2></div><b>接触验证通过</b></header>
    <video controls playsinline preload="metadata" poster="../home_r1_spot/{folder}/preview.png" src="../home_r1_spot/{folder}/video.mp4"></video>
    <p>{caption} 回放 {speed}×，无运行期物体位姿改写、无焊接、无吸附。</p>{body}
    <p class="links"><a href="../home_r1_spot/{control}">控制器源码</a><a href="../home_r1_spot/{folder}/result.json">验收数据</a><a href="../home_r1_spot/{folder}/video.mp4">下载视频</a></p></article>'''

SCRIPT='''<script>(function(){
const text=(el,s)=>{el.textContent=s;return el;};
document.querySelectorAll('[data-armed]').forEach(card=>{
 const p=JSON.parse(card.querySelector('.armed-data').textContent),v=card.querySelector('video'),g=card.querySelector('[data-armed-graph]'),buttons=[...card.querySelectorAll('[data-armed-robot]')];let who=Object.keys(p.labels)[0];
 function update(){let t=Math.min((v.currentTime||0)*p.speed,p.trace.at(-1).t);
 // The last encoded frame can sit slightly before the physical end; treat the
 // end of the replay as the signed terminal sample of that run.
 let s=null;
 if(v.ended||(v.duration&&v.currentTime>=v.duration-.35)){s={t:p.trace.at(-1).t,index:{},status:{}};t=p.trace.at(-1).t;
  for(const k of Object.keys(p.labels)){s.index[k]=p.trees[k].length;s.status[k]='SUCCESS';}}
 if(!s){let lo=0,hi=p.trace.length-1;while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(p.trace[mid].t<=t)lo=mid;else hi=mid-1;}s=p.trace[lo];}
 const idx=s.index[who],done=s.status[who]==='SUCCESS';
 g.replaceChildren();const r=text(document.createElement('div'),p.labels[who]+' / '+s.status[who]+' / 物理时间 '+t.toFixed(2)+'s');r.className='tree-root';g.append(r);
 const ol=document.createElement('ol');ol.className='tree-list';p.trees[who].forEach((name,i)=>{const state=done||i<idx?'done':i===idx?'active':'todo',li=text(document.createElement('li'),(i+1)+'. '+name+' · '+({done:'已完成',active:'执行中',todo:'待执行'}[state]));li.className=state;ol.append(li)});g.append(ol);}
 buttons.forEach(b=>b.addEventListener('click',()=>{who=b.dataset.armedRobot;buttons.forEach(x=>x.setAttribute('aria-pressed',String(x===b)));update()}));['timeupdate','seeked','loadedmetadata','ended'].forEach(e=>v.addEventListener(e,update));update();
});})();</script>'''

def enhance(html):
    demos=standalone('spot_controller_test','spot','原夹爪 Spot：抓杆、持物前进与转向、放桌',2,'passed')
    demos+=standalone('r1_handle_test','r1','R1 Pro：朝向导航、转弯持物与双指放置',1,'success')
    d=HOME/'armed_delivery'
    if (d/'video_metadata.json').exists() and json.loads((d/'result.json').read_text()).get('success'):
        r,v=verified('armed_delivery','success')
        raw=json.loads((d/'bt_trace.json').read_text());trace=[]
        previous=None
        for s in raw:
            signature=json.dumps([s['index'],s['status']],sort_keys=True)
            if signature!=previous:trace.append({k:s[k] for k in ('t','index','status')});previous=signature
        trace.append({k:raw[-1][k] for k in ('t','index','status')})
        trees={k:[LABELS.get(n,n) for n in nodes] for k,nodes in r['behavior_trees'].items()}
        controls=block('relay',{'spot':'Spot 原夹爪','r1':'R1 Pro'},trees,trace,int(v['physics_seconds_per_video_second']))
        card=f'''<article id="full-garden-home" data-armed="relay"><header><span>06</span><div><small>完整 rs_garden / 原 Spot 臂夹爪 / 朝向导航</small><h2>Spot 提杆送到屋门，R1 前向导航接力入客厅</h2></div><b>PHYSICS PASS</b></header>
        <video controls playsinline preload="metadata" poster="../home_r1_spot/armed_delivery/preview.png" src="../home_r1_spot/armed_delivery/video.mp4"></video>
        <div class="stats"><div><strong>{r['simulated_seconds']:.1f}s</strong><em>连续物理运行</em></div><div><strong>200g</strong><em>同一个带杆包裹</em></div><div><strong>0</strong><em>吸附／焊接／推杆卸货</em></div><div><strong>4 + 5</strong><em>Spot 与 R1 顺序任务节点</em></div></div>
        <p>Spot 在花园入口用原夹爪抓提杆，持物转向并朝前走到固定门口桌，放稳、松爪、退手并折臂撤离；R1 在远处等待该条件成立后才收臂、转向前往取货，夹住同一根提杆并携包裹穿过门洞，最后在客厅桌放下。两机都先转向再沿机身朝向前进，不做横移；Spot 慢爬存在躯干支撑摆动。三视图：左全景、右上 Spot、右下 R1，{int(v['physics_seconds_per_video_second'])}× 回放，画面标注真实物理时间。</p>{controls}
        <p><b>模型边界：</b>Spot 保留原模型臂爪。R1 夹爪行程方向已修正，底座仍是 x/y/yaw 位置伺服而非轮式动力学；布景碰撞使用测量代理。全部抓取是接触力持物，不是吸附或位姿绑定。</p>
        <p class="links"><a href="../home_r1_spot/armed_delivery/result.json">完整验收数据</a><a href="../home_r1_spot/armed_delivery.py">接力任务源码</a><a href="../home_r1_spot/armed_delivery_scene.py">新场景生成器</a><a href="../home_r1_spot/doorstep/result.json">历史推杆版记录</a></p></article>'''
        html,n=re.subn(r'<article id="full-garden-home"[\s\S]*?</article>',lambda _:card,html,count=1)
        if n!=1:raise ValueError('Missing final task card')
        # Replace outdated introductory claim, retaining all earlier task boundaries.
        html=html.replace('Spot前伸托架与电动推杆将初态自由箱真正放上屋门升降台，R1改装接触吸附指垫抓起<b>同一个箱体</b>经门洞放到客厅桌。两种改装均非原厂功能，R1底座x/y/yaw仍是位置伺服。',
                          'Spot恢复原机械臂和夹爪，以接触夹持提杆将同一包裹放到固定屋门桌；R1在它撤离后夹杆接力入客厅。无吸附/焊接/电动推杆，R1修正夹爪行程方向，底座仍为位置伺服。')
    html=html.replace('</main>', '<section id="independent-controllers"><h2>独立控制器与接触抓放验证</h2><p>两套控制器分别接受朝向导航、转向、末端 IK 和夹爪命令。以下是独立物理测试，不是合成动画。</p>'+demos+'</section></main>')
    html=html.replace('</html>',SCRIPT+'</html>')
    # Standalone access point with the same CSS and validated videos.
    styles=''.join(re.findall(r'<style>[\s\S]*?</style>',html))
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Spot 与 R1 独立控制器</title>'+styles+'<main><h1>朝向导航与机械臂操作控制器</h1><p><a href="index.html#full-garden-home">返回场景 6 协作任务</a></p>'+demos+'</main>'+SCRIPT+'</html>'
    (ROOT/'outputs/armed_controllers.html').write_text(page)
    return html
