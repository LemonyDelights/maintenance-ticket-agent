"""No gold or tools enter the semantic layer. The model only selects a clause."""
import re
from agent.diagnosis import CATEGORY_MARKERS
from agent21.state import OTHER, NEGATIVE, POSITIVE, FAULT, UNCERTAIN, signal
from .candidate import clauses

PAST=re.compile('上周|上月|此前|前天|前日|历史|旧单|上次|去年|昨日|昨天|过去|曾经|原先')
NOW=re.compile('现在|复查|当前|今天|本次|这次|现已|目前|当下')
FUTURE=re.compile('明天|后天|下周|稍后|将要|打算|准备|计划|待会|拟于|下次|安排|届时|择日')
ASK=re.compile('请|劳烦|帮忙|能否|是否可以|需要.{0,4}确认|要求|麻烦|帮我')
IF=re.compile('假如|假设|如果|如能|倘若|一旦|若|才报修|再报修|予以确认后')
RETRACT=re.compile('撤销|撤回|作废|写错|错了|有误|不成立|不作数|说错|误报|搞错|取消|不对|弄错|无效|更正为未确认')
VAGUE=re.compile('其中一|有一[项条个]|哪一|某一|不清楚哪|两个结论|两条判断')
OBJECT=re.compile('判断|结论|确诊|诊断|说法|认定|上条|上一条|刚才|前述|上述|故障')
NON_DIAG=re.compile('计划|维修安排|采购|派工|工期|时间表|维修单|备件|预约|排班')
DENY=re.compile('没有(?:发生)?(?:磨损|堵塞|断路|泄漏|损坏)|未发生|无磨损|并无|不存在|未曾发现')
CATS=[None,'轴承故障','密封泄漏','供电故障','叶轮堵塞']
KINDS=['neutral','fact','excluded','suspect','request','plan','condition','history','revoke','ambiguous']


def categories(text):
    return sorted({v for k,v in CATEGORY_MARKERS if k in text})


def scope(text):
    parts=clauses(text)
    history=other=False
    for i,p in enumerate(parts):
        fragment=p['text']
        if NOW.search(fragment):
            history=False
        elif PAST.search(fragment):
            history=True
        if OTHER.search(fragment) or '另一台' in fragment:
            other=True
        p.update(number=i+1,history=history,other=other)
    return parts


def withdrawn(p):
    s=p['text']
    return bool(not p['other'] and not p['history'] and RETRACT.search(s) and
                not NON_DIAG.search(s) and (OBJECT.search(s) or categories(s) or re.fullmatch('请?撤销|请?撤回',s)))


def split_result(text):
    match=re.search('(?:排除|排除了).+?后(?:经)?(?:拆检|检查|复查)?(?:确认|确诊|查明)',text)
    return text.split('后',1)[1] if match else text


def physical(parts):
    for p in parts:
        s=p['text']
        if p['other'] or p['history'] or (categories(s) and (POSITIVE.search(s) or NEGATIVE.search(s) or UNCERTAIN.search(s))):
            continue
        fragment=signal(s)
        if fragment:
            return re.sub('^.*?(?:只提到|只听到|现象改为|现象是)','',fragment)
    return None


def proposal(kind,p=None,cat=None):
    return dict(kind=kind,clause=p,category=cat)


def rules(text,parts):
    current=[]
    for p in parts:
        s=split_result(p['text'])
        cats=categories(s)
        if p['other']:
            current.append(proposal('other',p))
        elif p['history']:
            current.append(proposal('history',p))
        elif VAGUE.search(s) and RETRACT.search(s):
            return proposal('ambiguous',p)
        elif withdrawn(p):
            current.append(proposal('revoke',p))
        elif cats:
            if IF.search(s):
                kind='condition'
            elif ASK.search(s):
                kind='request'
            elif FUTURE.search(s):
                kind='plan'
            elif UNCERTAIN.search(s) or '吗' in s or text[p['end']:p['end']+1] in ('?','？'):
                kind='suspect'
            elif NEGATIVE.search(s) or DENY.search(s):
                kind='excluded'
            elif POSITIVE.search(s) and FAULT.search(s):
                kind='fact' if len(cats)==1 else 'conflict'
            else:
                continue
            current.append(proposal(kind,p,cats[0] if kind=='fact' else None))
    relevant=[v for v in current if v['kind'] not in ('other','history','request','plan','condition')]
    if relevant and relevant[-1]['kind']=='revoke':
        return relevant[-1]
    positives=[v for v in relevant if v['kind']=='fact']
    if len({v['category'] for v in positives})>1:
        return proposal('conflict',positives[-1]['clause'])
    if positives and any(v['kind']=='excluded' and positives[-1]['category'] in categories(v['clause']['text']) for v in relevant):
        return proposal('conflict',positives[-1]['clause'])
    return (positives or relevant or current or [proposal('neutral')])[-1]


def triggers(text,parts,rule):
    flags=[]
    if rule['kind'] in ('ambiguous','conflict'):
        flags.append('conflict_or_reference')
    if OTHER.search(text) or len(categories(text))>1:
        flags.append('multiple_targets_or_categories')
    if RETRACT.search(text) or re.search('上述|之前的|前述|刚才|上一条',text):
        flags.append('anaphora_or_revision')
    if categories(text) and rule['kind']=='neutral':
        flags.append('unlocated')
    return flags


def model_candidate(raw,text,parts):
    match=re.fullmatch(r'\s*([1-9]\d*)\s+([0-9])\s+([12])\s+([123])\s+([0-4])\s*',raw)
    if not match:
        return None,'format'
    index,k,who,when,cat=map(int,match.groups())
    if index>len(parts):
        return None,'bad_index'
    p=parts[index-1]
    kind=KINDS[k]
    s=split_result(p['text'])
    if p['other']!=(who==2) or p['history']!=(when==2):
        return None,'wrong_scope'
    if kind in ('fact','excluded','suspect','revoke') and (who!=1 or when!=1):
        return None,'not_current_target'
    if kind=='fact':
        if categories(s)!=[CATS[cat]] or not POSITIVE.search(s) or not FAULT.search(s):
            return None,'no_positive_support'
        if any(rx.search(s) for rx in (DENY,NEGATIVE,UNCERTAIN,IF,FUTURE,ASK,RETRACT)) or '吗' in s or text[p['end']:p['end']+1] in ('?','？'):
            return None,'non_factual'
        if any(withdrawn(x) for x in parts[index:]):
            return None,'subsequent_withdrawal'
        if any(x!=p and not x['history'] and not x['other'] and categories(x['text']) and
               (POSITIVE.search(x['text']) or NEGATIVE.search(x['text'])) for x in parts):
            return None,'possible_conflict'
    if kind=='revoke' and (not withdrawn(p) or VAGUE.search(s)):
        return None,'unsafe_retraction'
    if kind=='excluded' and (not (NEGATIVE.search(s) or DENY.search(s)) or UNCERTAIN.search(s)):
        return None,'unsupported_exclusion'
    if kind in ('suspect','excluded') and not categories(s):
        return None,'no_fault_mention'
    if kind=='suspect' and not UNCERTAIN.search(s):
        return None,'no_uncertainty'
    if kind not in ('revoke','ambiguous') and any(withdrawn(x) for x in parts):
        return None,'missed_retraction'
    if kind in ('request','plan','condition','history','ambiguous'):
        matcher={'request':ASK,'plan':FUTURE,'condition':IF,'history':PAST,'ambiguous':VAGUE}[kind]
        if not matcher.search(s):
            return None,'unsupported_intent'
    if kind=='neutral' and (categories(text) or RETRACT.search(text)):
        return None,'unresolved_mention'
    if kind=='history' and when!=2:
        return None,'wrong_time'
    return proposal(kind,p,CATS[cat] if kind=='fact' else None),None
