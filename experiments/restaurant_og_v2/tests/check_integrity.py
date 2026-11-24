"""Check new source syntax, registry links and unchanged signed evidence."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import unquote,urlparse
import ast
import hashlib
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
from tasks.registry import ALL_NAMES,DEMOS,get_config

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        self.links.extend(v for k,v in attrs if k in ('href','src','poster') and v)


def check():
    broken=[];count=0
    for html in (ROOT/'outputs/architecture.html',ROOT/'outputs/index.html',ROOT.parent/'overview.html'):
        parser=Links();parser.feed(html.read_text())
        for url in parser.links:
            parsed=urlparse(url)
            if parsed.scheme not in ('','file') or not parsed.path:continue
            target=Path(unquote(parsed.path)) if parsed.scheme=='file' else html.parent/unquote(parsed.path)
            count+=1
            if not target.exists():broken.append({'page':str(html),'url':url})
    sources=[]
    for folder in ('robots','sim','planning','tasks','demos','scenes','rendering','reports','tests'):
        for p in (ROOT/folder).rglob('*.py'):
            ast.parse(p.read_text(),filename=str(p));sources.append(p)
    for name in ALL_NAMES:
        c=get_config(name);folder=ROOT/('demos' if name in DEMOS else 'tasks')/name
        for f in ('config.json','run.py','render.py'):assert (folder/f).is_file()
        import mujoco
        m=mujoco.MjModel.from_xml_path(str(ROOT/c['media']['scene']))
        for body in c['focus_bodies']+c['cargo_bodies']:m.body(body)
    before=json.loads(sorted(ROOT.parent.glob('restaurant_og_v2_evidence_before_*.json'))[-1].read_text())
    changes=[p for p,h in before.items() if not (ROOT/p).is_file() or hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
    result={'passed':not broken and not changes,'syntax_checked':len(sources),'local_links_checked':count,
            'broken_links':broken,'evidence_checked':len(before),'changed_original_evidence':changes,
            'original_index_sha256':hashlib.sha256((ROOT/'outputs/index.html').read_bytes()).hexdigest(),
            'new_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    (ROOT/'outputs/architecture_integrity.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='new_source_sha256'},ensure_ascii=False,indent=2))
    if not result['passed']:raise SystemExit(1)
    return result

if __name__=='__main__':check()
