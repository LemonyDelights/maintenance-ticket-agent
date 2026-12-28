from agent.runtime_v2 import Workflow
from .runtime import ReliableWorkflow


class Session(ReliableWorkflow):
    def choose(self,event):
        if self.state.pending_field and not self.state.missing:
            self.state.pending_field = None
        return super().choose(event)
