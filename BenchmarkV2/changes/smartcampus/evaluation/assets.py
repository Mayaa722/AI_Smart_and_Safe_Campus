"""Import a frozen set of Maya's seven processed documents without running vision."""
import hashlib
import json
import shutil
from pathlib import Path
from ..lecture import Lecture
from ..config import ROOT, RUNS_DIR
from ..describe import needs_description
from ..checks import description_findings
from ..index import index_key, build_chunks
from .plan import inventory, digest

PIN = ROOT / 'config' / 'evidence_v2.json'

def inspect_document(doc):
    issues = {}
    for page in doc['pages']:
        if needs_description(page):
            sid = page['source_id']
            desc = page.get('description') or {}
            if desc.get('slide_id') != sid or not desc.get('description'):
                raise ValueError('Missing or mismatched description: ' + sid)
            found = description_findings(desc, sid)
            if found:
                issues[sid] = [f['issue'] for f in found]
    return issues

def fingerprint(doc):
    return digest([{**p,'image':hashlib.sha256(Path(p['image']).read_bytes()).hexdigest()}
                   for p in doc['pages']])

def prepare(source):
    pins = json.loads(PIN.read_text()) if PIN.exists() else {}
    for row in inventory()['documents']:
        key = row['sha256'][:12]
        src = source / key
        dst = RUNS_DIR / 'lectures' / key
        if dst.resolve() == src.resolve():
            raise ValueError('Use a separate runs folder')
        doc = json.loads((src/'document.json').read_bytes())
        if doc['sha256'] != row['sha256'] or doc['doc_id'] != key or len(doc['pages']) != row['pages']:
            raise ValueError('Wrong document: ' + key)
        for i,page in enumerate(doc['pages'],1):
            if page['source_id'] != f'{key}:p{i}':
                raise ValueError('Unexpected page identifier')
            page['image'] = str(src/'pages'/f'p{i:04}.png')
        lecture = Lecture(doc)
        issues = inspect_document(doc)
        chunks = build_chunks(doc,lecture.settings)
        matches = sorted(p.parent for p in (src/'index').glob('*/chunks.json')
                         if json.loads(p.read_bytes()) == chunks and (p.parent/'chroma/chroma.sqlite3').exists())
        if not matches:
            raise ValueError('No matching saved index: '+key)
        pin = dict(evidence=fingerprint(doc), chunks=digest(chunks), index=matches[0].name, warnings=issues)
        if pins.get(key) != pin:
            raise ValueError('Unexpected snapshot: '+key)
        dst.mkdir(parents=True,exist_ok=True)
        if (dst/'document.json').exists():
            if fingerprint(Lecture.load(key).document) != pin['evidence']:
                raise ValueError('Use a new workspace for changed data')
        shutil.copytree(src/'pages',dst/'pages',dirs_exist_ok=True)
        for page in doc['pages']:
            page['image'] = str(dst/'pages'/Path(page['image']).name)
        target = dst/'index'/index_key(doc,lecture.settings)
        if not target.exists():
            shutil.copytree(matches[0],target)
        shutil.copy2(src/'descriptions.json',dst/'descriptions.json')
        (dst/'document.json').write_text(json.dumps(doc), encoding='utf8')
        print(row['lecture'],len(chunks),'chunks',len(issues),'flagged pages')

if __name__ == '__main__':
    import sys
    prepare(Path(sys.argv[1]).resolve())
