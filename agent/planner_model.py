import json
from .schemas import SessionState


def build_action_ticket(state: SessionState, user_text: str) -> str:
    summary = {
        "confirmed_asset": state.confirmed_asset.model_dump() if state.confirmed_asset else None,
        "candidate_count": len(state.candidate_assets),
        "pending_field": state.pending_field,
        "history_loaded_for_asset": state.history_loaded_for_asset,
        "status": state.status,
        "ticket_text": state.ticket_text,
        "user_text": user_text,
    }
    return "会话摘要：\n" + json.dumps(summary, ensure_ascii=False)
