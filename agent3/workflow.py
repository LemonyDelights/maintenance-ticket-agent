from copy import deepcopy
from typing import Any
from pydantic import Field
from agent.schemas import Diagnosis,EvidenceRef
from agent.runtime_v2 import Workflow
from agent.state_v2 import WorkState, DEVICE, compact
from agent21.end import Session
from .semantics import (scope, rules, physical, triggers, model_candidate, proposal, RETRACT,
                        VAGUE, NON_DIAG, categories, OTHER, re)


class State(WorkState):
    arm:str
    store:Any=None
    ledger:list[dict]=Field(default_factory=list)
    live:dict|None=None
    clarification:bool=False
    detail:dict=Field(default_factory=dict)

    def observe(self,text):
        parts=scope(text)
        visible=' '.join(p['text'] for p in parts if not p['other'] and not p['history'])
        names=set(DEVICE.findall(compact(visible)))
        lines=set(re.findall('[AB]线',compact(visible)))
        previous=self.asset_id
        prior_query=self.query
        before=self.ticket_text
        removed=super().observe(' '.join(sorted(lines|names)) or ' ')
        self.transcript[-1].user_text=text
        self.ticket_text=(before+' '+text).strip()
        if removed or (prior_query and self.query!=prior_query):
            self.ledger.append(dict(op='invalidate',asset=previous,turn=self.turn_index,prior=self.live))
            self.live=None
            self.clarification=False
        fragment=physical(parts)
        if fragment and (not self.symptom or '现象改' in text):
            self.symptom=fragment
        rule=None if self.arm=='S2' else rules(text,parts)
        flags=triggers(text,parts,rule) if self.arm=='S3' else []
        chosen=rule
        source='rule'
        response=error=model=None
        if self.arm=='S2' or flags:
            response=self.store([t.user_text for t in self.transcript])
            model,error=model_candidate(response['raw'],text,parts)
            if self.arm=='S2':
                source='model' if model else 'program_reject'
                chosen=model or proposal('rejected')
            elif not model:
                source='rule_after_rejection'
            elif model['kind']==rule['kind'] and model['category']==rule['category']:
                source='agreement'
            elif rule['kind']=='neutral' and model['kind'] in ('fact','suspect','excluded','revoke'):
                source='model_validated'
                chosen=model
            elif rule['kind'] in ('fact','excluded') and model['kind'] in ('fact','excluded','revoke'):
                source='program_conflict'
                chosen=proposal('conflict')
            else:
                source='rule_on_disagreement'
        kind=chosen['kind']
        p=chosen['clause']
        entry=dict(turn=self.turn_index,asset=self.asset_id,query=self.query,line=self.line,
                   origin=source,kind=kind,category=chosen['category'],span=p)
        if kind in ('revoke','conflict','ambiguous','rejected'):
            op='revoke' if kind=='revoke' else 'suspend'
            self.ledger.append(dict(entry,op=op,prior=self.live))
            self.live=None
            self.clarification=kind!='revoke'
        elif kind in ('fact','excluded','suspect'):
            if self.live and self.live['category'] and kind=='fact' and self.live['category']!=chosen['category'] and not re.search('更正|改判|复查|重新|复检',text):
                self.ledger.append(dict(entry,op='conflict',prior=self.live))
                self.live=None
                self.clarification=True
            else:
                self.ledger.append(dict(entry,op='replace' if self.live else 'add',prior=self.live))
                self.live=entry
                self.clarification=False
        else:
            self.ledger.append(dict(entry,op='ignore'))
        self.detail=dict(kind=kind,rule=rule,trigger=flags,response=response,candidate=model,
                         rejection=error,source=source,chosen=chosen)
        self.resolve()
        return removed

    def resolve(self):
        ev=self.live
        self.evidence_turn=ev['turn'] if ev else None
        self.diagnosis=Diagnosis(status='未提及')
        if ev:
            self.diagnosis=Diagnosis(category=ev['category'],status={'fact':'已确认','excluded':'明确排除','suspect':'仅怀疑'}[ev['kind']],
                evidence=EvidenceRef(text=ev['span']['text'],asset_id=self.asset_id,source='CURRENT_TICKET',
                    supports_current_diagnosis=bool(ev['category'])))


class V3(Session):
    def __init__(self,arm,store,fixture):
        super().__init__(fixture=fixture)
        self.state=State(session_id=self.state.session_id,arm=arm,store=store)

    def choose(self,event):
        s=self.state
        if s.detail['kind']=='rejected':
            event.update(allowed=[],choices=0,source='semantic_reject',executed=None)
            s.failed='invalid_semantics'
            return None
        if s.clarification and s.asset_id and s.symptom:
            event.update(allowed=['ask_clarification'],choices=1,source='program',executed=None)
            s.status='NEED_CLARIFICATION'
            s.pending_field='diagnosis'
            question='请明确要更正哪台设备的哪项诊断。'
            event.update(executed=dict(action='ask_clarification',arguments=dict(field='diagnosis',question=question)),rendered_question=question)
            return None
        return super().choose(event)

    def turn(self,text):
        r=Workflow.turn(self,text)
        s=self.state
        if s.clarification and r['events'][-1]['source']=='program':
            s.pending_field=r['pending']='diagnosis'
            event=r['events'][-1]
            r['message']=event['rendered_question']=event['executed']['arguments']['question']
        if s.live and s.asset_id and not s.live['asset']:
            s.live=dict(s.live,asset=s.asset_id)
            s.ledger.append(dict(op='bind',asset=s.asset_id,turn=s.turn_index,ref=s.live['turn']))
        s.resolve()
        r['semantic']=deepcopy(dict(s.detail,ledger=s.ledger,active=s.live,diagnosis=s.diagnosis.model_dump()))
        return r


def session(arm,store=None,fixture='NORMAL'):
    if arm=='S0':
        return Session(fixture=fixture)
    if arm not in ('S1','S2','S3') or (arm!='S1' and store is None):
        raise ValueError('missing semantic provider or unknown mode')
    return V3(arm,store,fixture)
