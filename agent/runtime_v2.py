from time import perf_counter
from uuid import uuid4
from .fixtures_v2 import EvaluationTools
from .planning_v2 import options, model_input, inspect_action, rule_plan, QUESTIONS
from .state_v2 import WorkState

LIMITS = dict(turns=5, steps=5, models=15, tools=12, turn_tools=3, history_attempts=2)


class Workflow:
    def __init__(self, mode='rules-only', version='P3', generate=None, fixture='NORMAL'):
        if mode not in ('rules-only','model-only','model-with-fallback') or version not in ('P1','P2','P3'):
            raise ValueError('unknown planner')
        if mode!='rules-only' and generate is None:
            raise ValueError('model required')
        self.state = WorkState(session_id=uuid4().hex)
        self.mode, self.version, self.generate = mode, version, generate
        self.tools = EvaluationTools(fixture)

    def choose(self, event):
        state = self.state
        allowed = options(state)
        event.update(allowed=allowed, choices=len(allowed), source='rules', executed=None)
        if self.mode != 'rules-only':
            event['source']='rejected'
            if state.model_calls>=LIMITS['models']:
                state.failed='model_budget'
                return None
            prompt, ticket = model_input(self.version,state,allowed)
            state.model_calls += 1
            start = perf_counter()
            raw = self.generate(prompt,ticket)
            event.update(inference_ms=(perf_counter()-start)*1000, prompt=prompt, input=ticket, raw=raw)
            proposal, checks = inspect_action(raw,state,allowed)
            event.update(checks)
            if proposal is not None:
                event['source']='model'
                return proposal
            if self.mode=='model-only':
                state.failed='invalid_action'
                return None
            event['source']='fallback'
        action = rule_plan(state)
        validated, checks = inspect_action(action.model_dump_json(),state,allowed)
        if not validated:
            event['rule_error']=checks
            state.failed='invalid_rule'
        return validated

    def tool(self, proposal, event):
        s = self.state
        name = proposal.action
        attempts = LIMITS['history_attempts'] if name=='get_history' else 1
        for index in range(attempts):
            if s.tool_calls>=LIMITS['tools'] or s.turn_tool_calls>=LIMITS['turn_tools']:
                s.failed='tool_budget'
                return
            s.tool_calls += 1
            s.turn_tool_calls += 1
            s.retries += int(index>0)
            start = perf_counter()
            result = getattr(self.tools,name)(**proposal.arguments)
            elapsed = (perf_counter()-start)*1000
            event.setdefault('tools',[]).append(dict(source='program_retry' if index else event['source'],
                result=result.model_dump(), ms=elapsed))
            s.latest_tool = name+'/'+result.status
            if result.status!='timeout':
                break
        if result.status not in ('success','empty'):
            s.status='HUMAN_REVIEW'
            event.update(forced='escalate',reason=result.error_code)
        elif name=='search_assets':
            s.searched = True
            s.candidate_assets = result.data or []
            if len(s.candidate_assets)==1:
                s.confirmed_asset=s.candidate_assets[0]
                s.pending_field=None
            else:
                s.pending_field=s.missing
        else:
            s.history_records=result.data or []
            s.history_loaded_for_asset=s.asset_id

    def turn(self,text):
        s=self.state
        if not text.strip():
            raise ValueError('empty input')
        if s.failed or s.status=='HUMAN_REVIEW' or s.turn_index>=LIMITS['turns']:
            raise ValueError('session terminated or user turn budget reached')
        previous=s.summary()
        removed=s.observe(text)
        events=[]
        draft=None
        message=''
        for _ in range(LIMITS['steps']):
            event={'before':s.summary()}
            events.append(event)
            proposal=self.choose(event)
            if proposal is None:
                break
            event['executed']=proposal.model_dump()
            action=proposal.action
            if action=='ask_clarification':
                s.pending_field=proposal.arguments['field']
                s.status='NEED_CLARIFICATION'
                message=QUESTIONS[s.pending_field]
                event['rendered_question']=message
                break
            if action=='generate_draft':
                s.status='DRAFT_READY'
                dx=s.diagnosis
                draft=dict(设备=s.confirmed_asset.name,现象=s.symptom,故障类别=dx.category,
                           诊断状态=dx.status,证据=dx.evidence.text if dx.evidence else None,
                           source=dx.evidence.source if dx.evidence else None,evidence_turn=s.evidence_turn)
                message='草稿已生成，请人工复核。'
                break
            self.tool(proposal,event)
            event['after']=s.summary()
            if s.failed or s.status=='HUMAN_REVIEW':
                message='工具查询失败，转人工处理。'
                break
        else:
            s.failed='decision_budget'
        if s.failed:
            message='规划失败，已停止执行。'
        return dict(session_id=s.session_id, turn=s.turn_index,user=text,previous=previous,
                    invalidated=removed,events=events,status='FAILED' if s.failed else s.status,
                    error=s.failed, message=message,asset_id=s.asset_id,pending=s.pending_field,
                    draft=draft,history=[r.model_dump() for r in s.history_records],after=s.summary())
