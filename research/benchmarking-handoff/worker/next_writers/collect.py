"""Transfer completed generation only after all workers have stopped. Default is read-only."""
import argparse, json, os, sqlite3
from contextlib import closing
from generate import HOME, MAIN, MODELS, b, engine
from prepare import SHARED

def validate(src,dst,model):
    check=engine.check
    for db in (src,dst):
        check(db.execute('pragma quick_check').fetchone()==('ok',),'Journal integrity')
        check(not db.execute("select 1 from requests where state not in ('done','invalid')").fetchone(),'Unfinished requests')
    rows=dict(src.execute('select id,value from stages'))
    old=dict(dst.execute('select id,value from stages'))
    check(json.loads(rows['manifest'])==json.loads(old['manifest']),'Manifest mismatch')
    check(json.loads(rows['client/'+model])==b.digest(b.clients()[model].spec),'Client mismatch')
    expected=set()
    for doc in json.loads(rows['manifest'])['plan']['documents']:
        prefix=doc['sha256'][:12]+'/'
        for v in 'AB':
            for k in old:
                tag='writer/'+prefix+'gpt-6-luna/'+v+'/'
                if k.startswith(tag):expected.add(k.replace('gpt-6-luna',model))
    check(len(expected)==234,'Wrong inventory')
    add=expected|{k.replace('writer/','local/',1) for k in expected}|{'client/'+model}
    check(add<=rows.keys() and not add.intersection(old),'Incomplete or already imported')
    for k in rows.keys()-add:
        check(k in old and json.loads(rows[k])==json.loads(old[k]),'Unexpected stage')
    requests=src.execute('select * from requests').fetchall()
    check(0<len(requests)<=b.LIMITS[model][0],'Wrong request count')
    for r in requests:
        check('writer/'+json.loads(r[1]) in expected and json.loads(r[3])==b.clients()[model].spec,'Wrong writer')
    events=src.execute('select * from events order by rowid').fetchall()
    check({e[0] for e in events}=={r[0] for r in requests},'Event mismatch')
    return [(k,rows[k]) for k in sorted(add)],requests,events

def transfer(src,dst,model):
    with dst:
        dst.execute('begin immediate')
        rows,requests,events=validate(src,dst,model)
        dst.executemany('insert into stages values(?,?)',rows)
        dst.executemany('insert into requests values(?,?,?,?,?,?,?,?,?,?,?,?)',requests)
        dst.executemany('insert into events values(?,?,?,?)',events)
        engine.check(dst.execute('pragma quick_check').fetchone()==('ok',),'Import failure')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('writer',choices=MODELS)
    parser.add_argument('--commit',action='store_true')
    a=parser.parse_args()
    os.chdir(engine.PROJECT)
    home=HOME/a.writer/'generation'
    folder=home/'controlled'
    with engine.exclusive(SHARED),engine.exclusive(b.ROOT),engine.exclusive(home),engine.exclusive(folder):
        with closing(sqlite3.connect((folder/'benchmark.sqlite').as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(MAIN.as_uri()+'?mode='+('rw' if a.commit else 'ro'),uri=True)) as dst:
            validate(src,dst,MODELS[a.writer])
            if a.commit:
                backup=home/'before-import.sqlite'
                engine.check(not backup.exists(),'Review existing backup')
                with closing(sqlite3.connect(backup)) as snapshot:
                    dst.backup(snapshot)
                    engine.check(snapshot.execute('pragma integrity_check').fetchone()==('ok',),'Backup failed')
                transfer(src,dst,MODELS[a.writer])
            print('Imported' if a.commit else 'Ready to import',a.writer)
