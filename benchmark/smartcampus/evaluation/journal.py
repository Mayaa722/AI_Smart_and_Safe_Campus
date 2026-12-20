"""One SQLite journal per experiment. A lost receipt is never retried automatically."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from ..llm import LLMResponse, QuotaExceeded
from .plan import digest


class StopRun(RuntimeError):
    pass


class Journal:
    def __init__(self, path, manifest):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS stages(id TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS requests(
              id TEXT PRIMARY KEY, tags TEXT, task TEXT, spec TEXT, evidence TEXT,
              prompt TEXT, state TEXT, start REAL, end REAL, response TEXT, cost REAL,
              hits INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS events(id TEXT, stamp REAL, event TEXT, detail TEXT);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO stages VALUES('manifest',?)", (json.dumps(manifest),))
        if digest(self.read("manifest")) != digest(manifest):
            raise StopRun("Changed configuration or inputs. Use a new experiment.")

    def read(self, key):
        row = self.db.execute("SELECT value FROM stages WHERE id=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def once(self, key, compute):
        value = self.read(key)
        if value is None:
            value = compute()
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO stages VALUES(?,?)",
                                (key, json.dumps(value, allow_nan=False)))
            value = self.read(key)
        return value

    def client(self, client, tags, rates=None):
        return Recorded(self, client, tags, rates)


def estimate_cost(usage, rates):
    if not rates or not usage:
        return None
    inputs = usage.get("prompt_tokens", usage.get("input_tokens", usage.get("promptTokenCount")))
    outputs = usage.get("completion_tokens", usage.get("output_tokens"))
    if outputs is None and "candidatesTokenCount" in usage:
        outputs = usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
    if inputs is None or outputs is None:
        return None
    estimate = (inputs*rates[0] + outputs*rates[1])/1_000_000
    # Count the higher figure when the OpenRouter receipt includes billed USD.
    billed = usage.get("cost")
    return max(estimate, billed) if isinstance(billed, (int, float)) else estimate


class Recorded:
    strict = True
    def __init__(self, journal, client, tags, rates):
        self.guard = getattr(journal, "guard", None)
        self.db, self.client, self.tags, self.rates = journal.db, client, tags, rates
        self.vision, self.spec = client.vision, client.spec
        if any(k.lower() in ("api_key", "authorization", "password", "token") for k in self.spec):
            raise StopRun("Use environment references only")
        if hasattr(client, "max_retries"):
            client.max_retries = 0
            client.cache = False
            client.strict_dispatch = True

    def generate(self, system, user, schema=None, images=None, temperature=0.,
                 max_output_tokens=None, task=""):
        images = images or []
        hashes = [(sid, hashlib.sha256(Path(p).read_bytes()).hexdigest()) for sid, p in images]
        prompt = dict(system=system, user=user, schema=schema, images=hashes,
                      temperature=temperature, max_output_tokens=max_output_tokens)
        evidence = digest([user.split("</lecture_evidence>")[0], hashes])
        key = digest([self.tags, task, self.spec, prompt])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute("SELECT state,response FROM requests WHERE id=?", (key,)).fetchone()
            if old and old[0] in ("done", "invalid"):
                self.db.execute("UPDATE requests SET hits=hits+1 WHERE id=?", (key,))
                return LLMResponse(**{**json.loads(old[1]), "cached": True})
            if old and old[0] == "quota":
                reset = self.db.execute("SELECT detail FROM events WHERE id=? AND event='quota' ORDER BY stamp DESC LIMIT 1",
                                        (key,)).fetchone()
                if reset and reset[0] not in (None, "None") and float(reset[0]) > time.time():
                    raise QuotaExceeded("Quota cooldown", float(reset[0]))
            if old and old[0] != "quota":
                raise StopRun("Unresolved dispatch. Reconcile before retry: " + key)
            if self.guard:
                self.guard(self.db, self.spec, max_output_tokens, self.rates)
            now = time.time()
            self.db.execute("INSERT OR REPLACE INTO requests(id,tags,task,spec,evidence,prompt,state,start) "
                            "VALUES(?,?,?,?,?,?,'dispatch',?)", (key,json.dumps(self.tags),task,
                            json.dumps(self.spec),evidence,json.dumps(prompt),now))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)", (key,now,"dispatch",None))
        try:
            result = self.client.generate(system, user, schema=schema, images=images, temperature=temperature,
                                          max_output_tokens=max_output_tokens, task=task)
        except BaseException as exc:
            state = "quota" if isinstance(exc, QuotaExceeded) else "unknown"
            with self.db:
                self.db.execute("UPDATE requests SET state=?,end=? WHERE id=?", (state,time.time(),key))
                self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                                (key,time.time(),state,str(getattr(exc,"retry_at",None))))
            raise
        if result.error and not result.text and not result.finish_reason:
            result.error = "Blocked provider or input error. Check billing, limits, configuration and input length."
        state = "done" if result.ok else "invalid" if result.finish_reason or result.text else "blocked"
        with self.db:
            self.db.execute("UPDATE requests SET state=?,end=?,response=?,cost=? WHERE id=?",
                            (state,time.time(),json.dumps(result.to_dict()),estimate_cost(result.usage,self.rates),key))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)", (key,time.time(),state,None))
        if state == "blocked":
            raise StopRun("Check provider response before continuing: " + key)
        return result
