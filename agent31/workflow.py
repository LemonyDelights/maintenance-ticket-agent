"""V3.1 contextual guards around the frozen S1 state machine."""
import re
from agent3.workflow import State,V3
from agent3.semantics import scope,model_candidate,categories,RETRACT,NON_DIAG,OTHER

HISTORY=re.compile(r'(?:半|[零一二两三四五六七八九十百\d]+)个?(?:月|周|年|天|小时)(?:以|之)?前')
PLAN=re.compile(r'(?:等到?|下个|本周|到).{0,9}再(?:来)?确认|等到|计划|安排|明天|下周')
CONDITION=re.compile(r'(?:还得等|待|等待|等).{0,16}(?:才能|方可|才可|之后再)确认')
REQUEST=re.compile('辛苦|有劳|拜托|麻烦|请(?:协助|帮忙|师傅|来|检查|确认)')
REPORT=re.compile(r'^请(?:记录|登记|录入|备注|记下)[：:，,\s]+')
KEEP=re.compile(r'(?:不要|别|勿|不用|先不|禁止|无需).{0,3}(?:撤销|撤回|取消|作废)')
WRONG=re.compile('写反|弄反|搞反|说反|说错|报错|记反|写错|不属实')
SUBJECT=re.compile('结论|诊断|判断|确诊|上[一轮条]|前面|先前|刚才|说法')


def contextual(text):
    if KEEP.search(text) or (NON_DIAG.search(text) and RETRACT.search(text) and not categories(text)):
        return 'keep'
    if WRONG.search(text) and (SUBJECT.search(text) or categories(text)):
        return 'revoke'
    if not categories(text):
        return None
    if HISTORY.search(text) and not re.search('本次|这次|今天|当前',text[HISTORY.search(text).end():]):
        return 'history'
    if CONDITION.search(text):
        return 'condition'
    if PLAN.search(text):
        return 'plan'
    if REQUEST.search(text):
        return 'request'
    return None


def diagnostic_trigger(text):
    return bool(HISTORY.search(text) or CONDITION.search(text) or PLAN.search(text) or REQUEST.search(text)
                or KEEP.search(text) or WRONG.search(text) or RETRACT.search(text) or OTHER.search(text))


def validate(text,raw):
    m=re.fullmatch(r'\s*([1-9]\d*)\s+([0-9])\s+([12])\s+([123])\s+([0-4])\s*',raw)
    if not m:
        return 'format'
    i,k,who,when,cat=map(int,m.groups())
    parts=scope(text)
    if i>len(parts):
        return 'reference'
    p=parts[i-1]
    if p['other'] or who!=1:
        return 'support'
    if k==1 and any(contextual(t['text'])=='revoke' for t in parts[i:] if not t['other']):
        return 'support'
    intent=contextual(p['text'])
    if intent:
        expected={'request':4,'plan':5,'condition':6,'history':7,'revoke':8}.get(intent)
        if k!=expected or (when==2)!=(intent=='history'):
            return 'support'
        if cat and ['','轴承','密封','供电','叶轮'][cat] not in p['text']:
            return 'support'
        return 'ok'
    p['text']=REPORT.sub('',p['text'])
    return 'ok' if model_candidate(raw,text,parts)[0] else 'support'


class ReliableState(State):
    def observe(self,text):
        parts=scope(text)
        relevant=[p for p in parts if not p['other']]
        intent=None
        filtered=list(text)
        for p in relevant:
            kind=contextual(p['text'])
            if kind:
                intent=kind
                start=p['start']
                # Preserve identity and physical observations preceding a guarded assertion.
                marker=re.search(r'(?:半|[一二两三四五六七八九十\d]+)个?(?:月|周|年|天|小时)前|辛苦|有劳|拜托|麻烦|请|等|待|安排|计划|明天|下周|别|不要|先不|撤销|取消|写反|弄反|搞反|说错',p['text'])
                if marker:
                    start+=marker.start()
                filtered[start:p['end']]=' '*(p['end']-start)
            prefix=REPORT.match(p['text'])
            if prefix:
                filtered[p['start']:p['start']+prefix.end()]=' '*prefix.end()
        combined='，'.join(p['text'] for p in relevant if not p['history'])
        if not intent and WRONG.search(combined) and SUBJECT.search(combined) and not NON_DIAG.search(combined):
            intent='revoke'
        if intent=='revoke':
            # A correction may name the old fault in a preceding clause.
            filtered=list(' '*len(text)) if self.live else filtered
        previous=self.ticket_text
        removed=super().observe(''.join(filtered))
        self.transcript[-1].user_text=text
        self.ticket_text=(previous+' '+text).strip()
        event=self.ledger[-1]
        if intent=='revoke':
            event.update(op='revoke',kind='revoke',prior=self.live,category=None)
            self.live=None
            self.clarification=False
            self.resolve()
        elif intent and event['op']=='ignore':
            event['kind']=intent
        if event.get('span'):
            span=event['span']
            span['text']=text[span['start']:span['end']]
        if intent and event['op'] in ('revoke','ignore'):
            self.detail.update(kind=intent,chosen=dict(kind=intent,category=None,clause=None),source='context_guard')
            event.update(origin='context_guard',original=text)
        self.detail['audit_trigger']=diagnostic_trigger(text)
        return removed


class Factory(V3):
    def __init__(self,fixture='NORMAL'):
        super().__init__('S1',None,fixture)
        self.state=ReliableState(session_id=self.state.session_id,arm='S1')
