from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AgentStatus = Literal["NEED_CLARIFICATION", "DRAFT_READY", "HUMAN_REVIEW"]
SourceKind = Literal["CURRENT_TICKET", "USER_CORRECTION", "HISTORY"]
ActionName = Literal[
    "search_assets",
    "get_history",
    "ask_clarification",
    "generate_draft",
    "escalate",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Turn(StrictModel):
    turn_index: int
    user_text: str = Field(min_length=1)


class AssetCandidate(StrictModel):
    asset_id: str
    line: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    location: str


class MaintenanceRecord(StrictModel):
    record_id: str
    asset_id: str
    date: str
    diagnosis: str
    action: str
    source: str


class EvidenceRef(StrictModel):
    text: str
    source: SourceKind
    asset_id: str | None = None
    supports_current_diagnosis: bool = False


class Diagnosis(StrictModel):
    category: str | None = None
    status: Literal["已确认", "仅怀疑", "明确排除", "未提及"]
    evidence: EvidenceRef | None = None


class ActionProposal(StrictModel):
    action: ActionName
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class ToolResult(StrictModel):
    tool: Literal["search_assets", "get_history"]
    status: Literal["success", "empty", "timeout", "invalid_params", "error"]
    data: list[AssetCandidate] | list[MaintenanceRecord] | None = None
    error_code: str | None = None
    attempt: int = 1
    max_attempts: int = 2
    latency_ms: int = 0
    summary: str = ""


class TraceEvent(StrictModel):
    trace_id: str
    session_id: str
    turn_index: int
    event_index: int
    event_type: str
    state_revision_before: int
    state_revision_after: int
    payload: dict[str, Any] = Field(default_factory=dict)


class SessionState(StrictModel):
    session_id: str
    fixture_id: str = "NORMAL"
    turn_index: int = 0
    state_revision: int = 0
    transcript: list[Turn] = Field(default_factory=list)
    ticket_text: str = ""
    candidate_assets: list[AssetCandidate] = Field(default_factory=list)
    confirmed_asset: AssetCandidate | None = None
    current_observations: list[EvidenceRef] = Field(default_factory=list)
    history_records: list[MaintenanceRecord] = Field(default_factory=list)
    history_loaded_for_asset: str | None = None
    diagnosis: Diagnosis | None = None
    pending_field: str | None = None
    status: AgentStatus = "NEED_CLARIFICATION"
    last_message: str = ""
    invalidated_fields: list[str] = Field(default_factory=list)
    tool_calls: int = 0
    turn_tool_calls: int = 0
    retries: int = 0
    trace: list[TraceEvent] = Field(default_factory=list)


class AgentDraft(StrictModel):
    设备: str | None
    现象: str | None
    故障类别: str | None
    诊断状态: Literal["已确认", "仅怀疑", "明确排除", "未提及"]
    当前证据: str | None = None
    历史摘要: list[str] = Field(default_factory=list)


class AgentResponse(StrictModel):
    session_id: str
    turn_index: int
    status: AgentStatus
    status_label: str
    message: str
    draft: AgentDraft | None = None
    candidates: list[AssetCandidate] = Field(default_factory=list)
    confirmed_asset: AssetCandidate | None = None
    history: list[MaintenanceRecord] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    fallback_used: bool = False


STATUS_LABELS = {
    "NEED_CLARIFICATION": "需澄清",
    "DRAFT_READY": "已生成草稿",
    "HUMAN_REVIEW": "因工具失败待人工处理",
}
