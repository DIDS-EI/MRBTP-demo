"""CrossTree journal experiments. Default is offline verification. No hardware access."""
from pathlib import Path
import argparse
import os
import subprocess
import sys

DEMO = Path(__file__).resolve().parents[2]
choices = [DEMO.parent / 'CrossTree/neurosymbolic_plan_20261214',
           DEMO.parent / 'IEEE-TRO-MRBTP/IEEE-TRO-MRBTP_修改版/neurosymbolic_plan_20261214']
PROJECT = Path(os.getenv('CROSSTREE_TRO', next((p for p in choices if p.is_dir()), choices[0])))
NS = PROJECT / 'ns_eval'
M = PROJECT / 'manuscript'
JOBS = {
    'verify': [(M, 'check_joint.py')],
    'joint': [(NS, '-m', 'joint.cell')],
    'replay': [(NS, '-m', 'joint.replay')],
    'joint-score': [(NS, '-m', 'joint.audit')],
    'native-score': [(NS, '-m', 'Native_baselines.score')],
    'upstream-check': [(NS, '-m', 'Native_baselines.checkout')],
    'joint-more-language': [(NS, '-m', 'joint_more.design'), (NS, '-m', 'joint_more.fields')],
    'joint-more': [(NS, '-m', 'joint_more.paired'), (NS, '-m', 'joint_more.paired', '--fields'),
                   (NS, '-m', 'joint_more.holdout', 'simulate')],
    'joint-more-score': [(NS, '-m', 'joint_more.audit'), (NS, '-m', 'joint_more.holdout', 'audit')],
    'native-inventory': [(NS, '-m', 'Native_baselines.inventory'), (NS, '-m', 'Native_baselines.suite')],
    'native-generate': [(NS, '-m', 'Native_baselines.suite'), (NS, '-m', 'Native_baselines.batch')],
    'native-format': [(NS, '-m', 'Native_baselines.batch')],
    'native-receipts': [(NS, '-m', 'Native_baselines.receipts','--expanded')],
    'native-literals': [(NS, '-m', 'Native_baselines.literals','--run')],
    'native-execute': [(NS, '-m', 'Native_baselines.expanded_exec')],
    'native-more-score': [(NS, '-m', 'Native_baselines.expanded_score'), (NS, '-m', 'Native_baselines.literals')],
    'compare': [(NS, '-m', 'joint_more.compare')],
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task', choices=JOBS, default='verify', nargs='?')
    task = parser.parse_args().task
    env = dict(os.environ, MRBTP_DEMO=str(DEMO), PYTHONHASHSEED='0', TOKENIZERS_PARALLELISM='false')
    for key in ('SMART_FORMAT', 'PDDL_FORMAT', 'CT_SUITE'):
        env.pop(key, None)
    if task in ('native-generate','native-format'):
        env['CT_SUITE']='expanded'
    if task=='native-format':
        env['SMART_FORMAT']='1'
    for folder,*args in JOBS[task]:
        if not folder.is_dir():
            parser.error('Set CROSSTREE_TRO to the project directory containing ns_eval and manuscript.')
        subprocess.run([sys.executable,'-Bu',*args], cwd=folder, check=True, env=env)

if __name__=='__main__':
    main()
