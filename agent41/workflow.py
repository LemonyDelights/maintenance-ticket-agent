"""One identity observation per turn, ordered evidence mutations per clause."""
import re
from agent.state_v2 import WorkState, compact, DEVICE
from agent3.workflow import State, V3
from agent3.semantics import (scope, rules, physical, categories, OTHER, VAGUE,
                              RETRACT, NON_DIAG, NOW, PAST, NEGATIVE, DENY)
from agent31.workflow import (HISTORY, WRONG, REPORT, KEEP, SUBJECT, contextual,
                              validate as old_validate)

PAST_MORE = re.compile(r'前[几两一二三四五六七八九十\d]+天|上个(?:月|季度|星期)|上上周')
ADMIN = re.compile('日期|单号|时间戳|报修时间|联系方式|编号|排期')
SWITCH = re.compile('正确设备|设备[应改是]|应该是|实际是|改[成到为]|更正[到为成]?|换成|应为')
NO_CHANGE = re.compile('不变|保持|仍然有效|无需修改')
DIAG = re.compile('诊断|确诊|结论|判断|说法|认定|故障')
LINE = re.compile('[AB]线')


def past(s):
    times = [(m.start(),flag) for rx,flag in [(PAST,True),(HISTORY,True),(PAST_MORE,True),(NOW,False)]
             for m in rx.finditer(s)]
    return max(times)[1] if times else None


def validate(text, raw):
    result = old_validate(text,raw)
    if result in ('format','reference'):
        return result
    i,k,who,when,cat = map(int,raw.split())
    parts = scope(text)
    p = parts[i-1]
    if PAST_MORE.search(p['text']) and past(p['text']):
        return 'ok' if (k,who,when)==(7,1,2) and not p['other'] and (
            not cat or ['','轴承','密封','供电','叶轮'][cat] in p['text']) else 'support'
    if k==8 and ADMIN.search(p['text']):
        return 'support'
    return result


def identity(s):
    name, line = DEVICE.search(s), LINE.search(s)
    return name and name[0], line and line[0]


def classify(text,p,previous):
    s = p['text']
    if p['other']:
        return 'other',None
    if p['history']:
        return 'history',None
    if KEEP.search(s) or NO_CHANGE.search(s) or ADMIN.search(s) or NON_DIAG.search(s):
        return 'keep',None
    if VAGUE.search(s) and RETRACT.search(s):
        return 'ambiguous',None
    if WRONG.search(s) and categories(previous) and SUBJECT.search(previous):
        return 'revoke',None
    intent = contextual(s)
    if intent:
        return intent,None
    cleaned = dict(p,text=REPORT.sub('',s))
    candidate = rules(text,[cleaned])
    return candidate['kind'],candidate['category']


def clauses_with_events(text):
    for p in scope(text):
        fragment = p['text']
        cut = re.search(r'(?:写错了?|说错了?|撤销|有误|不成立)(?:但|且|并)?(?=本次|这次|现在|实际|正确设备|应该是)',fragment)
        if cut:
            middle = p['start']+cut.end()
            yield dict(p,end=middle,text=text[p['start']:middle])
            yield dict(p,start=middle,text=text[middle:p['end']])
        else:
            yield p


def plan(text,state):
    """Separate mention of an asset from an instruction to change the ticket."""
    name = state.query
    line = state.confirmed_asset.line if state.confirmed_asset else state.line
    other = history = False
    events = []
    previous = ''
    for p in clauses_with_events(text):
        s = p['text']
        clean = compact(s)
        device,area = identity(clean)
        time = past(s)
        if time is not None:
            history = time
        local = (device or area) and not OTHER.search(s)
        changed = bool((device and name and device!=name) or (area and line and area!=line))
        cancel = bool((WRONG.search(s) or RETRACT.search(s)) and (DIAG.search(s) or categories(s)))
        switch = bool(SWITCH.search(s) or SWITCH.fullmatch(previous))
        if OTHER.search(s):
            other = True
        elif local:
            other = changed and (cancel or bool(NO_CHANGE.search(s)) or
                                  (not switch and bool(categories(s) or DIAG.search(s))))
        p.update(history=history,other=other)
        if local and not history and not other:
            if len(set(LINE.findall(clean)))>1 or len(set(DEVICE.findall(clean)))>1:
                events.append(('ambiguous',None,p,name,line))
                other = True
                continue
            if changed and not switch and state.asset_id and not re.fullmatch(r'[AB]线',clean):
                events.append(('ambiguous',None,p,name,line))
                other = True
                continue
            if device and device!=name:
                line = area or (line if not name else None)
            name,line = device or name, area or line
            if changed:
                events.append(('switch',None,p,name,line))
        kind,cat = classify(text,p,previous)
        events.append((kind,cat,p,device if other else name,area if other else line))
        previous = s
    return events,name,line


class EventState(State):
    def observe(self,text):
        events,name,line = plan(text,self)
        before,old = self.ticket_text,self.asset_id
        old_query = self.query
        removed = WorkState.observe(self,(line or '')+(name or '') or ' ')
        self.transcript[-1].user_text = text
        self.ticket_text = (before+' '+text).strip()
        asset = old
        last = 'neutral'
        start = len(self.ledger)
        for kind,cat,p,target,area in events:
            item = dict(turn=self.turn_index,asset=asset,query=target,line=area,origin='clause_rule',
                        kind=kind,category=cat,span=p,negative=bool(NEGATIVE.search(p['text']) or DENY.search(p['text'])))
            op = 'ignore'
            if kind=='switch':
                op = 'invalidate'
                asset = None
                self.clarification = False
                if old_query and old_query!=target:
                    self.symptom = None
            elif kind in ('ambiguous','conflict','revoke'):
                op = 'revoke' if kind=='revoke' else 'suspend'
                self.clarification = kind!='revoke'
            elif kind in ('fact','excluded','suspect'):
                prior = self.live and self.live['category']
                if prior and kind!='fact' and prior not in categories(p['text']):
                    op = 'ignore'
                elif prior and kind=='fact' and prior!=cat and not re.search('更正|改判|复查|重新|复检',p['text']):
                    op = 'conflict'
                    self.clarification = True
                    kind = 'conflict'
                else:
                    op = 'replace' if self.live else 'add'
                    self.clarification = False
            if op=='ignore':
                self.ledger.append(dict(item,op=op))
            else:
                self.ledger.append(dict(item,op=op,prior=self.live))
                self.live = item if op in ('add','replace') else None
            if kind not in ('neutral','keep','other'):
                last = kind
            obs = physical([p]) if kind not in ('switch','revoke','keep','ambiguous') else None
            if obs and (not self.symptom or '现象改' in p['text']):
                self.symptom = obs
        self.detail = dict(kind=last,source='clause_rule',changes=self.ledger[start:])
        self.resolve()
        return removed


class Factory(V3):
    def __init__(self,fixture='NORMAL'):
        super().__init__('S1',None,fixture)
        self.state = EventState(session_id=self.state.session_id,arm='S1')
