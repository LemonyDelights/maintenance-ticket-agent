"""No labels in the index. Common eligibility and deterministic tie breaking."""
from collections import Counter
from math import log1p
import re
import numpy as np
from agent4.search import normalize,terms,K1,B,MODEL
from .files import load

DEPTH, RRF_K = 20,60
ALIASES = {'采集器':'记录仪','对时':'校时','对表':'校时','水池液面':'水位','液面':'水位',
           '撞击波':'水锤','过滤网':'滤网','灰尘':'积尘','相片':'照片','音频':'录音','响声':'异响',
           '风速代号':'风速测点','仪表代号':'测点','位号':'测点','标签':'测点',
           '发颤':'振动','底脚':'泵座','对比':'基准','读表':'抄表','计量单位':'单位',
           '辨识码':'识别码','出风量':'风量','量纲':'单位'}


def expand(s):
    for src,dst in ALIASES.items():
        s = s.replace(src,dst)
    return normalize(s)


def infer(q):
    q = q.upper()
    pump = re.search('泵|CW-',q)
    fan = re.search('风机|EF-',q)
    if bool(pump)==bool(fan):
        return 'unknown'
    return 'pump' if pump else 'fan'


def eligible(d,device,q):
    ids = set(MODEL.findall(q.upper()))
    return (d['active'] and d['scope']==device and
            (ids=={d['model']} if ids else d['model'] is None))


def body(d):
    return d['chapter']+' '+d['quote']


def ordered(rows,k):
    return sorted(rows,key=lambda x:(-x['score'],x['id']))[:k]


class BM25:
    def __init__(self,expanded=True,docs=None):
        self.docs = load() if docs is None else docs
        self.tokenize = lambda x:terms(expand(x) if expanded else x)
        self.tf = {}
        df = Counter()
        for d in self.docs:
            if d['active']:
                tf = self.tf[d['id']] = Counter(self.tokenize(body(d)))
                df.update(tf.keys())
        n = len(self.tf)
        self.mean = sum(v.total() for v in self.tf.values())/n
        self.idf = {t:log1p((n-f+.5)/(f+.5)) for t,f in df.items()}

    def search(self,scope,q,k=5):
        tokens = set(self.tokenize(q))
        rows = []
        for d in self.docs:
            if not eligible(d,scope,q):
                continue
            tf = self.tf[d['id']]
            norm = K1*(1-B+B*tf.total()/self.mean)
            weights = {t:round(self.idf[t]*(K1+1)*tf[t]/(tf[t]+norm),6)
                       for t in sorted(tokens.intersection(tf))}
            if weights:
                rows.append(dict(d,score=round(sum(weights.values()),6),terms=weights))
        return ordered(rows,k)


def unit(vectors):
    x = np.asarray(vectors,dtype=np.float32)
    if x.ndim!=2 or not np.isfinite(x).all():
        raise ValueError('expected finite matrix')
    norm = np.linalg.norm(x,axis=1,keepdims=True)
    if (norm==0).any():
        raise ValueError('zero embedding')
    return x/norm


def cosine(query,vectors):
    return (unit(vectors) @ unit([query])[0]).tolist()


def rrf(left,right,k=5):
    rows = {}
    for branch,docs in [('R2',left),('R3',right)]:
        for rank,d in enumerate(docs[:DEPTH],1):
            row = rows.setdefault(d['id'],dict(d,score=0.,ranks={},contributions={}))
            if branch in row['ranks']:
                raise ValueError('duplicate within ranking')
            row['ranks'][branch] = rank
            row['contributions'][branch] = 1/(RRF_K+rank)
            row['score'] += 1/(RRF_K+rank)
    return ordered(list(rows.values()),k)
