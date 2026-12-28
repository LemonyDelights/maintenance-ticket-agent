from .tools import FIXTURES, ToolRegistry
from .schemas import ToolResult

FIXTURE_NAMES = (*FIXTURES, 'HISTORY_EMPTY')


class EvaluationTools(ToolRegistry):
    def __init__(self, fixture='NORMAL'):
        self.empty = fixture == 'HISTORY_EMPTY'
        super().__init__('NORMAL' if self.empty else fixture)

    def get_history(self, asset_id, limit=5):
        result = super().get_history(asset_id, limit)
        if self.empty and result.status == 'success':
            return ToolResult(tool='get_history', status='empty', data=[], summary='历史库无记录')
        return result
