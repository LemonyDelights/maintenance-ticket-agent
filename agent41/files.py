from pathlib import Path
from contextlib import closing
import json
import re
import sqlite3

from agent4.files import digest, text, hash_text

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / 'knowledge_v41'
DB = ROOT / 'runtime' / 'reference.sqlite'


def documents():
    for path in sorted(KB.glob('*.md')):
        content = text(path)
        title,kind,device,name = content.splitlines()[:4]
        assert kind=='来源类型：教学合成' and name=='文档编号：'+path.stem
        sections = list(re.finditer(r'^## (现行|失效) (\w+) (\S+) (.+)$',content,re.M))
        for i,m in enumerate(sections):
            start = m.end()+1
            stop = sections[i+1].start() if i+1<len(sections) else len(content)
            quote = content[start:stop].rstrip()
            assert quote and len(quote)<=160
            models = set(re.findall(r'(?:CW|EF)-\d+',quote))
            assert len(models)<=1
            yield dict(id=path.stem+'/'+m[2],doc=path.stem,title=title[2:],source=kind.split('：')[1],
                       scope=device.split('：')[1],model=next(iter(models),None),active=m[1]=='现行',
                       field=m[3],chapter=m[4],start=start,end=start+len(quote),quote=quote,
                       hash=hash_text(quote),doc_hash=digest(path))


def build(path=DB):
    rows = list(documents())
    if not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(path)) as db,db:
            db.execute('CREATE TABLE sections (id TEXT PRIMARY KEY, body TEXT)')
            db.executemany('INSERT INTO sections VALUES (?,?)',[(r['id'],json.dumps(r,ensure_ascii=False)) for r in rows])
    return load(path)


def load(path=DB):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows = [json.loads(v) for v, in db.execute('SELECT body FROM sections ORDER BY id')]
    if sorted(documents(),key=lambda d:d['id'])!=rows:
        raise ValueError('metadata/source mismatch')
    return rows



if __name__ == '__main__':
    print('Verified sections:', len(build()))
