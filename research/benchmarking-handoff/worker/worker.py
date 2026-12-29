"""Local-only scheduler for one assigned writer or its judge. Offline by default."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2] / 'benchmark'
sys.path.insert(0, str(PROJECT))
from smartcampus.evaluation import benchmark as bench
from smartcampus.evaluation.queue_v2 import drain, exclusive
from smartcampus.llm import QuotaExceeded, daily_window

WRITERS = {'Gemini': bench.G, 'OpenAI': 'gpt-6-luna'}
EXPECTED = '9f2337ec2706a5872300102ec619b18e928cb95d564a9c7599d5f6b65d0d5a72'


def retry_time(provider, error, now, failures):
    due = error.retry_at
    if provider == bench.G and str(error).startswith('Provider daily quota reached'):
        # Gemini sometimes gives a short retry delay even for requests-per-day.
        due = max(due or 0, daily_window('pacific', now)[1])
    if not due:
        due = now + 3600
    if str(error) == 'Rate limited' and failures > 1:
        due = max(due, now + min(900, 60 * 2 ** min(4, failures-1)))
    return max(due, now+1) + 2


def schedule(folder, tasks, report, now=time.time, wait=time.sleep):
    tasks = list(tasks)
    providers = {p for p, _ in tasks}
    if len(providers) != 1:
        raise ValueError('One provider per stage required')
    provider = providers.pop()
    def wrap(task, index):
        failures = 0
        def execute():
            nonlocal failures
            report('running', item=index, total=len(tasks))
            try:
                task()
            except QuotaExceeded as error:
                failures += 1
                due = retry_time(provider, error, now(), failures)
                report('waiting for quota', item=index, total=len(tasks),
                       retry_utc=datetime.fromtimestamp(due, timezone.utc).isoformat())
                raise QuotaExceeded('Scheduled retry', due) from None
        return execute
    jobs = [(p, wrap(task,i)) for i,(p,task) in enumerate(tasks,1)]
    # Preserve the standard SQLite cooldowns, process lock and all billing/request caps.
    drain(folder, jobs, now=now, wait=wait, max_deferrals=bench.LIMITS[provider][0]+1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--writer', choices=WRITERS, required=True)
    p.add_argument('--stage', choices=['write','judge'], default='write')
    p.add_argument('--live', action='store_true')
    args = p.parse_args()
    os.chdir(PROJECT)
    writer = WRITERS[args.writer]
    def report(state, **extra):
        if not args.live:
            print(state)
            return
        data = dict(state=state, pid=os.getpid(), writer=writer, stage=args.stage,
                    updated_utc=datetime.now(timezone.utc).isoformat(), **extra)
        temp = HERE / 'status.tmp'
        temp.write_text(json.dumps(data,indent=2), encoding='utf8')
        temp.replace(HERE/'status.json')
    def run():
        if bench.digest(bench.read_lock(bench.inventory())) != EXPECTED:
            raise RuntimeError('Release mismatch')
        if args.live and args.stage=='judge' and not (bench.ROOT/'benchmark.sqlite').is_file():
            raise RuntimeError('No writer journal')
        # Patch scheduling only in this process. Requests go through the stock journal.
        with patch.object(bench,'drain',lambda folder,tasks:schedule(folder,tasks,report)):
            bench.run(argparse.Namespace(stage=args.stage, writer=writer, lecture='all',live=args.live))
    if not args.live:
        run()
        return
    with exclusive(HERE):
        report('checking inputs')
        try:
            run()
        except BaseException as exc:
            report('stopped for review', category=type(exc).__name__)
            raise SystemExit(1) from None
        report('stage finished - check results')


if __name__ == '__main__':
    main()
