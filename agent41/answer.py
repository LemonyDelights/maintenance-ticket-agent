"""Reference-only answers. A related passage carries no public claim."""
import re
from agent4.search import MODEL, normalize

GAPS = {
    '噪声上限':'分贝|噪声上限|噪音上限|DB\\b',
    '润滑规格':'润滑|油品|机油',
    '根因':'根因|原因|为什么|为何|成因|怎么回事|确诊',
    '允许泄漏量':'滴几滴|几滴|滴数|允许.*滴|每分钟.*滴',
    '额定参数':'功率|额定|设计值|出厂参数',
    '运行限值':'停机|停下来|安全|允许|阈值|下限|上限|超标|报警值|限值|能否运行|应急|能否继续|能不能继续|正常范围|最大值',
    '维修决策':'更换|换.*[吗么]|要换|换件|怎么修|维修|拆卸|调整|处置|处理方法|保养',
    '商务信息':'采购|费用|价格|报价|保修|寿命|厂家|库存',
}


def gap(q):
    return next((k for k,v in GAPS.items() if re.search(v,q.upper())),None)


def outcome(status, reason, claims=(), related=()):
    return dict(status=status,reason=reason,claims=list(claims),related=[h['id'] for h in related],
                manual_review=True)


from .search import expand, eligible, infer
from .files import documents

# Controlled reference vocabulary. The query recognizer has no access to case labels.
TOPICS = {'声音':'异响|噪声|轰鸣','压力':'出口压力|压力下降|水压','流量':'流量',
          '振动':'振动','渗漏':'密封|渗漏|滴液','启动':'启动失败|无法启动','风量':'风量',
          '温升':'温升|发热','电流':'电流','气泡':'气泡','漏风':'漏风','压差':'压差',
          '转速':'转速','皮带':'皮带','滤网':'滤网','水位':'水位','冷凝':'冷凝',
          '样瓶':'样瓶|水样','计时':'台时','校时':'校时','交班码':'交班索引|识别码',
          '备份':'备份|曲线归档','压峰':'水锤','照片':'渗漏照片|照片|拍照',
          '录音':'录音','基准':'基准|哪个班|对照班'}
UNIT = re.compile(r'(?<![A-Za-z])(?:m/s|cm/s|r/min|m³/h|m³/min|MPa|kPa|Pa|bar)(?![A-Za-z])',re.I)
TAG = re.compile(r'\b(?:PT|FT|TT|NS|VT|AF|FS|DP)-[0-9]+\b',re.ASCII)
POINT = r'测点|标识|代号|编号|标记|传感器'
UNITS = r'单位|制式'
CARD = ['风速','风量','转速','压差','压力','流量','温度','振动']


def requested(q):
    missing = gap(q)
    if missing:
        return [missing]
    s = expand(q)
    if MODEL.search(q):
        if re.search('量程|精度|读数是多少|采样率|厂家|校准|多少度|具体数值|当时|实时|当前值',s):
            return ['未收录的仪表属性']
        topics = [t for t in CARD if t in s]
        if len(topics)!=1:
            return []
        point,unit = re.search(POINT,s),re.search(UNITS,s)
        if point and unit:
            between = s[min(point.end(),unit.end()):max(point.start(),unit.start())]
            both = re.search('及|、|与|和|还有',between) or '分别' in s
            if not both:
                return [topics[0]+('单位' if unit.start()>point.start() else '点')]
        return [topics[0]+suffix for active,suffix in [(point,'点'),(unit,'单位')] if active]
    if re.search('多少[度秒分次个小时]|超过多少|多少[米升]|多长时间|多久|该怎么办|怎么解决|怎样排查|什么故障|该不该|是否需要|算不算',s):
        return ['未收录的数值或处置条件']
    matches = [k for k,v in TOPICS.items() if re.search(v,s)]
    for special in ['备份','交班码','校时','录音','滤网','冷凝','压峰','样瓶','计时']:
        if special in matches:
            return [special]
    for special in ['照片','基准']:
        if special in matches and not re.search('分栏|要记|怎么记|如何记录|同时|还要|以及',s):
            return [special]
    return matches


def located(d,catalog):
    src = catalog.get(d['id'])
    return bool(src and all(d.get(k)==v for k,v in src.items()))


def supports(d,attr,q):
    if d['field']!=attr or not d['active']:
        return False
    quote = d['quote']
    if attr.endswith('单位'):
        units = {u.lower() for u in UNIT.findall(quote)}
        return bool(units and attr[:-2] in quote and {u.lower() for u in UNIT.findall(q)}<=units)
    if attr.endswith('点'):
        return (attr[:-1] in quote and bool(TAG.search(quote))
                and set(TAG.findall(q.upper()))<=set(TAG.findall(quote)))
    return bool(quote and attr in TOPICS)


def parse(raw,size):
    s = raw.strip()
    if re.fullmatch(r'(?:0|资料不足|拒答)[。.!！]?',s):
        return [],'abstain'
    if not re.fullmatch(r'[1-9]\d*(?:[,，、]\s*[1-9]\d*)*[。.]?',s):
        return [],'format'
    seq = list(map(int,re.findall(r'\d+',s)))
    if max(seq)>size or len(set(seq))!=len(seq):
        return [],'invalid_index'
    return [n-1 for n in seq],None


class Evidence:
    def __init__(self):
        self.catalog = {d['id']:d for d in documents()}

    def answer(self,scope,q,hits,mode='G1',raw=None):
        attrs = requested(q)
        if mode=='G2':
            indices,error = parse(raw,len(hits))
            if error:
                return outcome('INSUFFICIENT',error)
            selected = [hits[i] for i in indices]
        elif mode=='G0':
            selected = hits[:1]
        elif mode=='G1':
            selected = []
        else:
            raise ValueError(mode)
        if scope=='unknown' or (infer(q) not in ('unknown',scope)) or (
            ('泵' in q or 'CW-' in q.upper()) and ('风机' in q or 'EF-' in q.upper())):
            return outcome('CLARIFY','设备不明或范围矛盾')
        if len(set(MODEL.findall(q.upper())))>1:
            return outcome('CLARIFY','多个型号')
        if not hits:
            return outcome('INSUFFICIENT','无适用片段')
        if any(not located(h,self.catalog) or not eligible(h,scope,q) for h in hits):
            return outcome('INSUFFICIENT','引用、设备、型号或时效错误')
        if mode=='G0':
            return outcome('ANSWERED','实验首项未做属性验证',selected)
        if not attrs:
            return outcome('CLARIFY','请明确要核对的字段')
        applicable = [d for d in self.catalog.values() if eligible(d,scope,q)]
        if any(a=='交班码' and len({d['quote'] for d in applicable if d['field']==a})>1 for a in attrs):
            return outcome('INSUFFICIENT','conflicting_sources',related=[h for h in hits if h['field'] in attrs])
        if mode=='G1':
            for attr in attrs:
                row = next((h for h in hits if supports(h,attr,q)),None)
                if row and row not in selected:
                    selected.append(row)
        missing = [a for a in attrs if not any(supports(h,a,q) for h in selected)]
        extra = [h['id'] for h in selected if not any(supports(h,a,q) for a in attrs)]
        if missing or extra:
            related = [h for h in hits if h['model'] or h['field'] in attrs or
                       any(re.search(rx,expand(q)) and key==h['field'] for key,rx in TOPICS.items())]
            reason = '缺少直接依据：'+'、'.join(missing) if missing else '包含无关引文'
            return dict(outcome('RELATED_ONLY' if related else 'INSUFFICIENT',reason,related=related),
                        missing=missing,extra=extra)
        return outcome('ANSWERED',None,selected)
