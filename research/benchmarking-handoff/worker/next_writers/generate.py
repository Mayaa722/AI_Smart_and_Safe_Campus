"""Dedicated generation journal. Never invoke scoring or modify the main journal."""
import argparse, os, sqlite3, sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from prepare import MODELS, HOME, engine
import worker

b=engine.b
MAIN=b.ROOT/'benchmark.sqlite'

def check_main(model):
    with closing(sqlite3.connect(MAIN.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
        plan=b.inventory()
        lock=b.read_lock(plan)
        manifest=dict(plan=plan,models={k:c.spec for k,c in b.clients().items()},
                      rates=b.RATES,frozen_inputs=b.digest(lock))
        engine.check(b.digest(lock)==engine.EXPECTED and b.digest(engine.journal(db).read('manifest'))==b.digest(manifest),'Frozen input mismatch')
        engine.check(not db.execute("select 1 from stages where id like ? or id=?",('writer/%/'+model+'/%','client/'+model)).fetchone(),'Writer already present in main journal')
        engine.check(not db.execute("select 1 from requests where json_extract(spec,'$.model')=?",(model,)).fetchone(),'Existing writer requests')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('writer',choices=MODELS)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--review-first',action='store_true')
    args=parser.parse_args()
    os.chdir(engine.PROJECT)
    model=MODELS[args.writer]
    check_main(model)
    home=HOME/args.writer/'generation'
    root=home/'controlled'
    engine.check(root.resolve().is_relative_to(HOME.resolve()) and root.resolve()!=b.ROOT.resolve(),'Unsafe destination')
    original=b.guard
    expected=b.clients()[model].spec
    def only_writer(db,spec,output,rates):
        engine.check(spec==expected,'Unexpected provider')
        engine.check(not (home/'pause.flag').exists(),'Paused')
        original(db,spec,output,rates)
    if args.live:
        home.mkdir(parents=True,exist_ok=True)
        engine.check(not (home/'pause.flag').exists(),'Paused')
        if (root/'benchmark.sqlite').exists():
            with closing(sqlite3.connect((root/'benchmark.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
                engine.check(not db.execute("select 1 from requests where state in ('unknown','dispatch','blocked')").fetchone(),'Review unresolved request')
    # Only the output directory moves. Model-specific quota ledgers and inputs stay fixed.
    argv=['worker.py','--writer',args.writer,'--stage','write']+(['--live'] if args.live else [])
    with patch.object(worker,'HERE',home),patch.object(b,'ROOT',root),patch.object(b,'guard',only_writer),patch.dict(worker.WRITERS,{args.writer:model}),patch.object(sys,'argv',argv):
        if args.writer=='Gemini':
            from gemini_recovery import Recorded,resilient
            with patch.object(Recorded,'generate',resilient):
                worker.main()
        elif args.writer=='Claude':
            from claude_route import route
            with route(args.live):
                if not args.review_first:
                    worker.main()
                    return
                once=b.Journal.once
                def checkpoint(j,key,compute):
                    result=once(j,key,compute)
                    if key.startswith('local/') and '/'+model+'/' in key:
                        import time
                        gate=home/'first-response.ready'
                        gate.touch()
                        while gate.exists():
                            engine.check(not (home/'pause.flag').exists(),'Paused')
                            time.sleep(1)
                    return result
                def first_only(j,key,compute):
                    if getattr(j,'reviewed',False):return once(j,key,compute)
                    result=checkpoint(j,key,compute)
                    if key.startswith('local/') and '/'+model+'/' in key:j.reviewed=True
                    return result
                with patch.object(b.Journal,'once',first_only):
                    worker.main()

if __name__=='__main__':main()
