"""One process per writer. Default command only reads a checkpoint."""
import argparse
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from contextlib import closing

HOME = Path(__file__).resolve().parent
SHARED = HOME.parent
sys.path.insert(0, str(SHARED))
import judge_three as engine
write_status = engine.report

MODELS = {'Claude': 'claude-haiku-5-5', 'Gemini': 'gemini-3.5-flash-lite'}

def select(writer):
    model = MODELS[writer]
    engine.check(model in engine.b.WRITERS and model != engine.b.J, 'Writer mismatch')
    # Python module state is private to this process. Keep Luna's global locks,
    # pause switch, database, judge settings and combined spending limits.
    engine.W = model
    engine.HERE = HOME / writer
    return model

def readiness(db, model):
    rows = dict(db.execute("SELECT id,value FROM stages WHERE id IN ('manifest','evaluators',?)",
                           ('client/'+model,)))
    models = engine.b.clients()
    engine.check('manifest' in rows, 'Missing benchmark manifest')
    plan = engine.b.inventory()
    lock = engine.b.read_lock(plan)
    engine.check(engine.b.digest(lock)==engine.EXPECTED and not engine.b.SECOND,'Frozen profile changed')
    manifest = dict(plan=plan,models={k:c.spec for k,c in models.items()},
                    rates=engine.b.RATES,frozen_inputs=engine.b.digest(lock))
    engine.check(engine.b.digest(json.loads(rows['manifest']))==engine.b.digest(manifest),'Manifest mismatch')
    client = rows.get('client/'+model)
    if client is not None:
        engine.check(json.loads(client)==engine.b.digest(models[model].spec),'Wrong writer profile')
    count = db.execute("SELECT count(*) FROM stages WHERE id LIKE ?",('writer/%/'+model+'/%',)).fetchone()[0]
    unresolved = db.execute("SELECT count(*) FROM requests WHERE state in ('dispatch','blocked','unknown')").fetchone()[0]
    return count, bool(client), unresolved

def publish(state, **details):
    write_status(state, **details)
    tmp = SHARED/'next-status.tmp'
    tmp.write_bytes((engine.HERE/'status.json').read_bytes())
    tmp.replace(SHARED/'status.json')

def apply_cumulative_cap(cap):
    """Apply an explicitly chosen launcher ceiling in this judge process only."""
    engine.check(math.isfinite(cap) and cap > 0, 'Invalid cumulative spending cap')
    calls, _ = engine.b.LIMITS[engine.b.J]
    engine.b.LIMITS[engine.b.J] = (calls, cap)
    engine.b.CFG['openrouter_shared_usd'] = cap
    engine.CAP = cap

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('writer', choices=MODELS)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--cumulative-usd', type=float,
                        help='Preview a cumulative judge cap offline or apply it for an authorized live run')
    parser.add_argument('--cumulative-requests', type=int,
                        help='Resume Gemini on unscored records with a higher cumulative request limit')
    parser.add_argument('--concurrency', type=int, choices=range(1, engine.WIDTH+1), default=engine.WIDTH,
                        help='Maximum judge requests in flight for this launch')
    args = parser.parse_args()
    os.chdir(engine.PROJECT)
    model = select(args.writer)
    with closing(sqlite3.connect(engine.DB.as_uri()+'?mode=ro',uri=True)) as db:
        count,registered,unresolved = readiness(db,model)
        estimated, requests = db.execute(
            """SELECT coalesce(sum(cost),0), count(*) FROM requests
               WHERE json_extract(spec,'$.model') IN (?,?) AND state!='quota'""",
            (engine.b.J, engine.b.S),
        ).fetchone()
        if args.cumulative_requests is not None:
            dispatches = db.execute(
                """SELECT count(*) FROM events JOIN requests USING (id)
                   WHERE event='dispatch' AND json_extract(spec,'$.model')=?""",
                (engine.b.J,),
            ).fetchone()[0]
            engine.check(args.writer == 'Gemini' and
                         args.cumulative_requests > max(dispatches, engine.b.LIMITS[engine.b.J][0]),
                         'Gemini resumption requires a higher cumulative request limit')
            print(f'Gemini unscored-only resume: {dispatches}/{args.cumulative_requests} cumulative judge requests.')
    print(f'{model}: {count}/234 saved writer outputs, {unresolved} outstanding or unresolved requests across the journal.')
    cap = engine.CAP if args.cumulative_usd is None else args.cumulative_usd
    engine.check(math.isfinite(cap) and cap > 0, 'Invalid cumulative spending cap')
    print(f'Judge cap preview: USD {cap:.2f} cumulative; USD {estimated:.4f} recorded in the worker meter so far '
          f'across {requests} judge and solver request records. Extra reservation checks apply during judging.')
    print(f'Maximum concurrent judge requests: {args.concurrency}.')
    if not args.live:
        print('Offline only. No job queued. Final input and budget checks run again before judging.')
        return
    engine.check(count==234 and registered and not unresolved and not engine.PAUSE.exists(),
                 'Finish generation and resolve any interrupted work before judging')
    with engine.exclusive(SHARED):
        engine.WIDTH = args.concurrency
        # The inherited export backup location is relative to HERE, private per writer.
        (engine.HERE/'restart-20261225-1148').mkdir(parents=True,exist_ok=True)
        if args.cumulative_usd is not None:
            apply_cumulative_cap(cap)
        unscored_only = args.cumulative_requests is not None
        if unscored_only:
            _, dollars = engine.b.LIMITS[engine.b.J]
            engine.b.LIMITS[engine.b.J] = (args.cumulative_requests, dollars)
        publish('checking inputs')
        engine.report=publish
        try:
            engine.run(unscored_only=unscored_only)
        except BaseException as exc:
            publish('stopped for review',category=type(exc).__name__)
            raise SystemExit(1) from None
        publish('stage finished - check results')

if __name__ == '__main__':
    main()
