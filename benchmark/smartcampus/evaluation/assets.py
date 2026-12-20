"""Import a frozen set of Maya's seven processed documents without running vision."""
import hashlib
import json
import io
import tempfile
import zipfile
import numpy as np
from pathlib import Path
from ..lecture import Lecture
from ..config import ROOT, RUNS_DIR, benchmark_settings
from ..describe import needs_description
from ..checks import description_findings
from ..index import build_chunks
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

def restore(row, pin):
    key = row['sha256'][:12]
    dst = RUNS_DIR / 'lectures' / key
    dst.parent.mkdir(parents=True, exist_ok=True)
    settings = benchmark_settings()
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        work = Path(tmp)
        (work / 'pages').mkdir()
        with zipfile.ZipFile(ROOT / 'data' / 'evidence' / (key + '.zip')) as z:
            doc = json.loads(z.read('document.json'))
            if doc['sha256'] != row['sha256'] or doc['doc_id'] != key or len(doc['pages']) != row['pages']:
                raise ValueError('Wrong document: ' + key)
            for i, page in enumerate(doc['pages'], 1):
                if page['source_id'] != f'{key}:p{i}':
                    raise ValueError('Unexpected page identifier')
                image = work / 'pages' / f'p{i:04}.png'
                image.write_bytes(z.read(image.name))
                page['image'] = str(image)
            raw = z.read('vectors.npy')
        lecture = Lecture(doc, settings)
        chunks = build_chunks(doc, settings)
        if (fingerprint(doc) != pin['evidence'] or digest(chunks) != pin['chunks']
                or inspect_document(doc) != pin['warnings']
                or hashlib.sha256(raw).hexdigest() != pin['vectors']):
            raise ValueError('Unexpected evidence: ' + key)
        vectors = np.load(io.BytesIO(raw), allow_pickle=False)
        if vectors.shape != (len(chunks), 1024) or not np.isfinite(vectors).all():
            raise ValueError('Invalid embeddings')
        if dst.exists():
            old = Lecture.load(key, settings)
            if fingerprint(old.document) != pin['evidence']:
                raise ValueError('Existing evidence differs. Use a fresh SMARTCAMPUS_RUNS folder.')
            lecture = old
        else:
            for page in doc['pages']:
                page['image'] = str(dst / 'pages' / Path(page['image']).name)
            (work/'document.json').write_text(json.dumps(doc), encoding='utf8')
            work.rename(dst)
        idx = lecture.retriever.index
        if digest(idx.chunks) != pin['chunks']:
            raise ValueError('Existing chunks differ')
        idx.populate(vectors)
        print(row['lecture'], len(chunks), 'chunks,', len(pin['warnings']), 'flagged pages')


def prepare():
    pins = json.loads(PIN.read_text())
    for row in inventory()['documents']:
        restore(row, pins[row['sha256'][:12]])


if __name__ == '__main__':
    prepare()
