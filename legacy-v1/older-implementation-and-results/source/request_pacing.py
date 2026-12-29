"""Share request spacing across lecture jobs and chat/processing ledgers.

Only scheduling metadata is stored. Keys and account identifiers are never used
as a way to reset this pacing state or the provider's quota cooldown.
"""
import contextlib
import hashlib
import json
import os
import re
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
GROQ_WINDOWS = APP / 'run/provider_pacing/groq_token_windows'


def groq_transport_lock(model):
    return locked(GROQ_WINDOWS / (hashlib.sha256(model.encode()).hexdigest()[:20] + '.transport.lock'))


def groq_token_estimate(prompt, system, image_count, output_limit):
    # Scheduling estimate calibrated against the observed multimodal requests.
    # The provider's header and 429 boundaries remain authoritative.
    return (len((prompt + system).encode('utf-8')) + 2) // 3 + 1700 * image_count + output_limit


def wait_for_groq_output(model, allowance, ceiling=1000):
    """Reserve the maximum possible output in a shared rolling minute."""
    if not 0 < allowance <= ceiling:
        raise ValueError('Groq response allowance exceeds the measured output ceiling.')
    path = GROQ_WINDOWS / (hashlib.sha256(model.encode()).hexdigest()[:20] + '.output.json')
    started = time.monotonic()
    while True:
        now = time.time()
        with locked(path.with_suffix('.lock')):
            entries = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []
            entries = [row for row in entries if row[0] + 60.2 > now]
            if sum(row[1] for row in entries) + allowance <= ceiling:
                temp = path.with_suffix('.tmp')
                temp.write_text(json.dumps([*entries, [now, allowance]]), encoding='utf-8')
                temp.replace(path)
                return now, time.monotonic() - started
            delay = max(.1, entries[0][0] + 60.2 - now)
        time.sleep(min(30, delay))


def reconcile_groq_output(model, reservation, observed):
    if not isinstance(observed, int) or observed < 0:
        return
    path = GROQ_WINDOWS / (hashlib.sha256(model.encode()).hexdigest()[:20] + '.output.json')
    with locked(path.with_suffix('.lock')):
        entries = json.loads(path.read_text(encoding='utf-8'))
        for item in entries:
            if item[0] == reservation:
                item[1] = observed
                break
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(entries), encoding='utf-8')
        temp.replace(path)


def remaining_window(reset):
    match = re.fullmatch(r'(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?', reset)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds, millis = (float(value or 0) for value in match.groups())
    return 3600 * hours + 60 * minutes + seconds + millis / 1000


def observe_groq_window(model, headers):
    observation = {}
    for unit in ('tokens', 'requests'):
        try:
            duration = remaining_window(headers[f'x-ratelimit-reset-{unit}'])
            if duration is not None:
                observation[unit] = {
                    'limit': int(headers[f'x-ratelimit-limit-{unit}']),
                    'remaining': int(headers[f'x-ratelimit-remaining-{unit}']),
                    'reset_at': time.time() + duration,
                }
        except (KeyError, ValueError, TypeError):
            continue
    if observation:
        path = GROQ_WINDOWS / (hashlib.sha256(model.encode()).hexdigest()[:20] + '.json')
        with locked(path.with_suffix('.lock')):
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(observation), encoding='utf-8')
            temp.replace(path)


def wait_for_groq_window(model, upper_token_estimate):
    path = GROQ_WINDOWS / (hashlib.sha256(model.encode()).hexdigest()[:20] + '.json')
    with locked(path.with_suffix('.lock')):
        observation = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    now = time.time()
    daily = observation.get('requests', {})
    if daily and daily['remaining'] <= 0 and daily['reset_at'] > now:
        raise RuntimeError('provider_window: Groq reports no daily requests remaining. Checkpoints retained.')
    tokens = observation.get('tokens', {})
    if not tokens or tokens['remaining'] >= min(tokens['limit'], upper_token_estimate):
        return 0.0
    delay = max(0.0, tokens['reset_at'] - now)
    if delay:
        if delay > 61:
            raise RuntimeError('provider_window: Groq token window has not reset. Checkpoints retained.')
        time.sleep(delay + 0.2)
    return time.time() - now


@contextlib.contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        if os.name == 'nt':
            import msvcrt
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in {13, 36}:
                        raise
                    time.sleep(0.1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def prior_dispatch(provider, model):
    """Seed the first shared clock from existing, unchanged request ledgers."""
    latest = 0.0
    for path in (APP / 'run/full_lectures').glob('*/progress.json'):
        state = json.loads(path.read_text(encoding='utf-8'))
        config = state.get('configuration', {})
        if config.get('provider', 'gemini') != provider or config.get('model', 'gemini-3.5-flash-lite') != model:
            continue
        for name in ['request_ledger.json', 'chat_request_ledger.json']:
            ledger = path.parent / name
            if ledger.exists():
                timestamps = json.loads(ledger.read_text(encoding='utf-8')).get('timestamps', [])
                latest = max(latest, max(timestamps, default=0.0))
    return latest


def wait_for_provider_slot(provider, model, requests_per_minute):
    if requests_per_minute <= 0:
        raise ValueError('Requests per minute must be positive')
    interval = 60.0 / requests_per_minute + 0.2
    identity = hashlib.sha256((provider + ':' + model).encode()).hexdigest()[:20]
    root = APP / 'run/provider_pacing'
    state_path = root / (identity + '.json')
    started = time.time()
    with locked(root / (identity + '.lock')):
        state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
        previous = state.get('next_request_at')
        if previous is None:
            previous = prior_dispatch(provider, model) + interval
        slot = max(time.time(), previous)
        state = {'provider': provider, 'model': model, 'last_reserved_at': time.time(),
                 'next_request_at': slot + interval, 'interval_seconds': interval,
                 'policy': 'shared_provider_spacing_v1'}
        temporary = state_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, indent=2), encoding='utf-8')
        temporary.replace(state_path)
    if slot > time.time():
        print(f'Shared {provider} pacing: waiting {slot-time.time():.1f}s', flush=True)
    while time.time() < slot:
        time.sleep(min(30.0, slot - time.time()))
    return time.time() - started
