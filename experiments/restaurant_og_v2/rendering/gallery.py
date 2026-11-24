"""Verify and publish a local gallery of the MRBTP paper media."""
from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import sys

import imageio.v2 as imageio
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

SELECTION = {
    'triple_franka_relay': ('三臂 Franka 接力', '04_arm1_pickplace_closeup.png'),
    'fetch_go2_delivery': ('Fetch + Go2 配送', '02_fetch0_load_closeup.png'),
    'spot_fetch_return': ('Spot + Fetch 卸货', '03_fetch1_unload_closeup.png'),
    'fetch_x2_delivery': ('Fetch + X2 空运', '03_drone_transport_closeup.png'),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(directory):
    directory = Path(directory).resolve()
    for name in ('index.html', 'media_summary.json', 'paper_teaser.png'):
        if (directory/name).exists():
            raise FileExistsError('Refusing to overwrite gallery: ' + name)
    sections, scenes = [], []
    highlights, labels = [], []
    for name, (title, selected) in SELECTION.items():
        output = directory/name
        manifest = json.loads((output/'media_manifest.json').read_text())
        assert manifest['task'] == name and manifest['source_success']
        assert manifest['inputs_unchanged'] and manifest['physics_steps'] == 0
        assert manifest['physics_parameter_audit']['passed']
        source = Path(manifest['source'])
        for filename, digest in manifest['source_sha256'].items():
            assert sha(source/filename) == digest, filename
        for filename, digest in manifest['artifact_sha256'].items():
            assert sha(output/filename) == digest, filename
        for record in manifest['images']:
            with Image.open(output/record['file']) as image:
                image.verify()
            with Image.open(output/record['file']) as image:
                assert list(image.size) == manifest['png_resolution']
        video = manifest['video']
        assert video['complete_trajectory_span'] and not video['cuts'] and not video['interpolation']
        reader = imageio.get_reader(str(output/video['file']))
        try:
            assert reader.count_frames() == video['frames']
            assert reader.get_meta_data()['size'] == (1280, 720)
        finally:
            reader.close()
        with Image.open(output/selected) as image:
            highlights.append(image.copy())
        labels.append(title)
        cards = []
        records = [r for r in manifest['images'] if r.get('view') != 'raw_original']
        for record in records:
            file = record['file']
            raw = file.replace('_overview.png', '_raw.png').replace('_closeup.png', '_raw.png')
            view = '全景' if record['view'] == 'overview' else '交互近景'
            cards.append(f'<article class="frame"><a href="{name}/{escape(file)}"><img loading="lazy" src="{name}/{escape(file)}" alt="{escape(title)} {view}"></a><div class="meta"><span>{escape(record["stage"])} · {record["time"]:.2f} s · {view}</span><a href="{name}/{escape(raw)}">原场景同帧全景</a></div></article>')
        description = f'{video["duration_seconds"]:.1f} 秒视频 · {video["speed"]:g}× 回放 · 24 fps · 2560 × 1440 PNG'
        section = f'<section id="{name}"><div class="section-head"><div><p class="eyebrow">VERIFIED MRBTP ROLLOUT</p><h2>{escape(title)}</h2><p>{description}</p></div><a class="button" href="{name}/rollout.mp4" download>下载 MP4</a></div><div class="showcase"><a href="{name}/{selected}"><img src="{name}/{selected}" alt="{escape(title)}精选"></a><video controls preload="metadata" poster="{name}/{selected}"><source src="{name}/rollout.mp4" type="video/mp4"></video></div><div class="links"><a href="{name}/paper_storyboard.png">阶段拼图</a><a href="{name}/media_manifest.json">来源与哈希</a><a href="{name}/presentation_scene.xml">视觉场景 XML</a></div><details><summary>查看全部高清关键帧（含原场景对照）</summary><div class="frames">{"".join(cards)}</div></details></section>'
        sections.append(section)
        scenes.append({'name': name, 'title': title, 'mp4': str(output/'rollout.mp4'),
                       'highlight': str(output/selected), 'storyboard': str(output/'paper_storyboard.png'),
                       'png_count': len(manifest['images']), 'resolution': manifest['png_resolution'],
                       'video_seconds': video['duration_seconds'], 'replay_speed': video['speed'],
                       'mp4_frame_count_verified': True, 'source_and_artifact_hashes_verified': True})
    font_path = Path('/System/Library/Fonts/Supplemental/Arial.ttf')
    font = ImageFont.truetype(str(font_path), 32) if font_path.exists() else ImageFont.load_default()
    canvas = Image.new('RGB', (3200, 1920), 'white')
    draw = ImageDraw.Draw(canvas)
    for index, image in enumerate(highlights):
        x, y = (index%2)*1600, (index//2)*960
        canvas.paste(image.resize((1600, 900), Image.Resampling.LANCZOS), (x, y))
        draw.text((x+22, y+915), f'({chr(97+index)}) {list(SELECTION)[index].replace("_", " ")}',
                  fill=(30, 45, 43), font=font)
    canvas.save(directory/'paper_teaser.png', dpi=(300, 300))
    nav = ''.join(f'<a href="#{name}">{escape(title)}</a>' for name, (title, _) in SELECTION.items())
    html = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MRBTP · 论文媒体</title><style>
:root{color-scheme:light;--ink:#203b36;--muted:#6a7771;--line:#dce3db;--paper:#f4f4ed}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;line-height:1.65}main{max-width:1400px;margin:auto;padding:55px 30px}header{padding-bottom:35px}h1{font-size:clamp(34px,5vw,60px);line-height:1.12;letter-spacing:-2px;margin:16px 0}h2{font-size:29px;margin:0}p{color:var(--muted)}.eyebrow{font-size:12px;font-weight:700;letter-spacing:2.2px;color:#698077}.tag{display:inline-block;background:#dce9dc;border-radius:30px;padding:5px 14px;font-size:13px}nav{display:flex;flex-wrap:wrap;gap:12px;margin-top:25px}a{color:#286955;text-decoration:none}nav a,.button{border:1px solid #acb9ad;padding:9px 18px;border-radius:8px}.button{background:var(--ink);color:white}.notice{border-left:3px solid #81966c;padding:13px 19px;background:#ebeee3;color:#586755;font-size:14px;margin-top:25px}section{background:white;border:1px solid var(--line);border-radius:16px;padding:27px;margin-bottom:26px;overflow:hidden}.section-head{display:flex;align-items:center;justify-content:space-between;gap:15px;margin-bottom:20px}.section-head p{margin:5px 0}.showcase{display:grid;grid-template-columns:1fr 1fr;gap:15px}.showcase img,.showcase video{width:100%;display:block;border-radius:10px;background:#ddd;aspect-ratio:16/9;object-fit:cover}.links{display:flex;gap:23px;flex-wrap:wrap;font-size:14px;margin:18px 0}summary{cursor:pointer;font-size:14px;padding-top:15px;border-top:1px solid var(--line)}.frames{display:grid;grid-template-columns:repeat(2,1fr);gap:20px;margin-top:20px}.frame{border:1px solid var(--line);border-radius:10px;overflow:hidden}.frame img{width:100%;display:block}.meta{font-size:12px;padding:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}.teaser{width:100%;border-radius:12px;margin:15px 0 35px}footer{font-size:13px;color:var(--muted)}@media(max-width:780px){main{padding:28px 16px}section{padding:16px}.showcase,.frames{grid-template-columns:1fr}.section-head{align-items:flex-start;flex-direction:column}}
</style></head><body><main><header><span class="tag">4 个真实成功场景 · 已校验媒体</span><h1>MRBTP<br>论文图像与协同视频</h1><p>真实 MuJoCo 轨迹，高清无文字关键帧，餐厅与物流环境视觉增强。</p><nav>''' + nav + '''</nav><div class="notice">论文使用说明：机器人与货物状态来自已验证成功轨迹，无 AI 合成动作、无插值、无剪切伪成功。窗墙、灯光及外围陈设属于视觉增强，不是重新通过避障验证的障碍物环境。原场景同帧全景及完整哈希均已保留。MP4 标有实际回放倍速。</div></header><a href="paper_teaser.png"><img class="teaser" src="paper_teaser.png" alt="四场景论文候选图"></a>''' + ''.join(sections) + '''<footer>论文图可使用无文字 PNG；推荐在图注注明 “Visualization of verified MuJoCo rollouts with visual-only architectural dressing.” 媒体汇总：<a href="media_summary.json">media_summary.json</a>。</footer></main></body></html>'''
    (directory/'index.html').write_text(html, encoding='utf-8')
    report = {'passed': True, 'videos': len(scenes), 'keyframe_pngs': sum(s['png_count'] for s in scenes),
              'storyboards': len(scenes), 'teaser': str(directory/'paper_teaser.png'),
              'gallery': str(directory/'index.html'), 'scenes': scenes,
              'visual_dressing_only': True, 'new_physics_validation_claimed': False,
              'gallery_source_sha256': sha(Path(__file__))}
    (directory/'media_summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    build(args.root)
