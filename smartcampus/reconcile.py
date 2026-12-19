"""Offline local operator tool. Stop the backend and check provider records first."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def reconcile(path, *, release=None, billing=None, confirmed=False):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if release or billing:
            if not confirmed or (release and billing):
                raise ValueError("Stop workers, check provider receipts and confirm the action")
            if release:
                changed = db.execute("""UPDATE requests SET state='released',response=NULL
                    WHERE id=? AND state IN ('unknown','dispatch','private','invalid')""", (release,))
            else:
                changed = db.execute("DELETE FROM cooldowns WHERE bucket=? AND reason='billing'", (billing,))
            if changed.rowcount != 1:
                raise ValueError("No matching hold")
            db.execute("""CREATE TABLE IF NOT EXISTS resolutions
                          (stamp TEXT, action TEXT, target TEXT)""")
            db.execute("INSERT INTO resolutions VALUES(current_timestamp,?,?)",
                       ("release" if release else "billing", release or billing))
        return db.execute("""SELECT r.id,r.state,e.model,e.task,e.stamp,e.receipt
            FROM requests r JOIN events e ON e.rowid=(SELECT max(rowid) FROM events WHERE id=r.id)
            WHERE r.state IN ('unknown','dispatch','private','invalid')""").fetchall() + db.execute(
                "SELECT bucket,reason,until FROM cooldowns WHERE until>strftime('%s','now')+0").fetchall()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--release", help="One full HMAC after authorizing a potentially billed repeat")
    parser.add_argument("--billing", help="One provider after resolving its billing hold")
    parser.add_argument("--confirmed", action="store_true")
    for row in reconcile(**vars(parser.parse_args())):
        print(*row)
