"""Build a local, ignored working directory from the pinned Maya tree and our reviewed changes."""
from pathlib import Path
import sys, shutil, subprocess, os

here = Path(__file__).resolve().parent
out = here / 'workspace'
base = Path(sys.argv[1]).resolve()
revision = '1ebb9979f04d465a9e30bec06dc03d2c551e5114'
if subprocess.check_output(['git','-C',str(base),'rev-parse','HEAD'],text=True).strip()!=revision:
    raise SystemExit('Use the pinned Maya checkout in README.md')
if subprocess.check_output(['git','-C',str(base),'status','--porcelain','--untracked-files=no']):
    raise SystemExit('Use a clean Maya checkout')
out.mkdir(exist_ok=True)
for name in ['smartcampus','prompts','app','tests','config','data/testsets','tools']:
    shutil.copytree(base/name,out/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','.env'))
shutil.copytree(here/'changes',out,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','.env'))
shutil.copytree(here.parent/'lectures for testing',out/'data/lectures',dirs_exist_ok=True)
if not (out/'.env').exists():
    shutil.copy2(out/'.env.benchmark.example',out/'.env')
if os.environ.get('SMARTCAMPUS_RUNS'):
    raise SystemExit('Unset SMARTCAMPUS_RUNS first to isolate outputs')
for module,args in [('assets',[str(base/'runs/lectures')]),('benchmark',['--lecture','all'])]:
    subprocess.run([sys.executable,'-B','-m','smartcampus.evaluation.'+module,*args],cwd=out,check=True)
