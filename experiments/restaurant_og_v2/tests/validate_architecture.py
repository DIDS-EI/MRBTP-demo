"""Read-only registry/scene/history validation and unchanged evidence checks."""
from pathlib import Path
import sys
import json
import hashlib

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True
from tasks.registry import ALL_NAMES
from tasks.entrypoints import validate_run, history_manifest
from robots.models import get_model_spec


def main():
    runs=[]
    for name in ALL_NAMES:
        entry=validate_run(name)
        history=history_manifest(name)
        row={'name':name,'run_validate':entry['passed'],'render_validate':history['passed'],
             'dimensions':entry['dimensions'],'missing_assets':entry['missing_assets'],'backend':entry['backend']}
        runs.append(row)
        print(row,flush=True)
    manifests=sorted(ROOT.parent.glob('restaurant_og_v2_evidence_before_*.json'))
    before=json.loads(manifests[-1].read_text())
    changed=[n for n,h in before.items() if not (ROOT/n).is_file() or hashlib.sha256((ROOT/n).read_bytes()).hexdigest()!=h]
    models=[get_model_spec(k).manifest() for k in ('fetch','franka','go2','spot','r1pro','x2')]
    result={'passed':all(x['run_validate'] and x['render_validate'] for x in runs) and not changed and all(m['exists'] for m in models),
            'entries':runs,'entry_checks':len(runs)*2,'physics_steps':0,'models':models,
            'frozen_evidence_checked':len(before),'changed_frozen_evidence':changed,
            'scope':'Interface/scene/assets/immutability validation; not a new end-to-end success claim.'}
    (ROOT/'outputs/architecture_entrypoint_tests.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    assert result['passed'],result
    print('PASS',len(runs),'entries,',len(before),'immutable evidence files')

if __name__=='__main__':main()
