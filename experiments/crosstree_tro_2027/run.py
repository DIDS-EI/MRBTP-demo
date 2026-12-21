"""Entry point for the journal experiments. Defaults to offline checks; never commands hardware."""
from pathlib import Path
import argparse,os,subprocess,sys
DEMO=Path(__file__).resolve().parents[2]
PROJECT=Path(os.getenv('CROSSTREE_TRO',DEMO.parent/'IEEE-TRO-MRBTP/IEEE-TRO-MRBTP_修改版/neurosymbolic_plan_20261214'))
NS=PROJECT/'ns_eval'
def main():
    jobs={'verify':(PROJECT/'manuscript','check_joint.py'),'joint':(NS,'-m','joint.cell'),
          'replay':(NS,'-m','joint.replay'),'native-score':(NS,'-m','Native_baselines.score'),
          'joint-score':(NS,'-m','joint.audit'),'upstream-check':(NS,'-m','Native_baselines.checkout')}
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task',choices=jobs,default='verify',nargs='?')
    task=parser.parse_args().task
    folder,*args=jobs[task]
    if not folder.is_dir():parser.error('Set CROSSTREE_TRO to the project directory containing ns_eval and manuscript.')
    subprocess.run([sys.executable,'-B',*args],cwd=folder,check=True,
                   env=dict(os.environ,MRBTP_DEMO=str(DEMO),PYTHONHASHSEED='0'))
if __name__=='__main__':main()
