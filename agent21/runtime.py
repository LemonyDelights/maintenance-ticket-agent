from agent.runtime_v2 import Workflow, LIMITS
from agent.planning_v2 import rule_plan, inspect_action
from .planner import decide
from .state import EvidenceState


class ReliableWorkflow(Workflow):
    def __init__(self,mode='rules-only',protocol='A',generate=None,fixture='NORMAL'):
        super().__init__(mode,'P3',generate,fixture)
        self.protocol = protocol
        self.state = EvidenceState(session_id=self.state.session_id)

    def choose(self,event):
        if self.mode=='rules-only':
            return super().choose(event)
        if self.state.model_calls>=LIMITS['models']:
            self.state.failed='model_budget'
            return None
        self.state.model_calls += 1
        action,detail = decide(self.state,self.protocol,self.generate)
        event.update(detail)
        if action:
            return action
        if self.mode=='model-only':
            self.state.failed='invalid_action'
            return None
        event['source']='fallback'
        action,checks = inspect_action(rule_plan(self.state).model_dump_json(),self.state,event['allowed'])
        if not action:
            event['rule_error']=checks
            self.state.failed='invalid_rule'
        return action

    def turn(self,text):
        result = super().turn(text)
        state = self.state
        state.resolve()
        result['evidence_trace'] = dict(reason=state.reason,active=state.active.copy(),
            diagnosis=state.diagnosis.model_dump(),ledger=list(state.ledger),signals=list(state.observations))
        return result
