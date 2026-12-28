from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .schemas import AssetCandidate, MaintenanceRecord, ToolResult


ASSETS = [
    AssetCandidate(
        asset_id="A-LINE-PUMP-02",
        line="A线",
        name="A线2号循环水泵",
        aliases=["2号泵", "2号循环水泵", "循环水泵"],
        location="A线泵房",
    ),
    AssetCandidate(
        asset_id="B-LINE-PUMP-02",
        line="B线",
        name="B线2号循环水泵",
        aliases=["2号泵", "2号循环水泵", "循环水泵"],
        location="B线泵房",
    ),
    AssetCandidate(
        asset_id="A-LINE-FAN-03",
        line="A线",
        name="A线3号排风机",
        aliases=["3号风机", "3号排风机", "排风机"],
        location="A线风机房",
    ),
]

HISTORY = [
    MaintenanceRecord(
        record_id="H-A-PUMP-0021",
        asset_id="A-LINE-PUMP-02",
        date="2026-08-12",
        diagnosis="轴承磨损",
        action="更换轴承",
        source="模拟维修记录",
    ),
    MaintenanceRecord(
        record_id="H-B-PUMP-0014",
        asset_id="B-LINE-PUMP-02",
        date="2026-07-04",
        diagnosis="密封泄漏",
        action="更换机械密封",
        source="模拟维修记录",
    ),
    MaintenanceRecord(
        record_id="H-A-FAN-0007",
        asset_id="A-LINE-FAN-03",
        date="2026-09-01",
        diagnosis="供电故障",
        action="修复供电线缆",
        source="模拟维修记录",
    ),
]


@dataclass(frozen=True)
class Fixture:
    assets_mode: str = "normal"
    history_mode: str = "normal"


FIXTURES = {
    "NORMAL": Fixture(),
    "ASSET_EMPTY": Fixture(assets_mode="empty"),
    "HISTORY_TIMEOUT_ALWAYS": Fixture(history_mode="timeout_always"),
    "HISTORY_TIMEOUT_THEN_OK": Fixture(history_mode="timeout_then_ok"),
}


class ToolRegistry:
    """只读模拟工具。fixture_id 决定可重复的故障行为。"""

    def __init__(self, fixture_id: str = "NORMAL"):
        if fixture_id not in FIXTURES:
            raise ValueError(f"unknown fixture_id: {fixture_id}")
        self.fixture_id = fixture_id
        self.fixture = FIXTURES[fixture_id]
        self._history_attempts: dict[str, int] = {}

    def search_assets(self, query: str, line: str | None = None) -> ToolResult:
        if not isinstance(query, str) or not query.strip():
            return ToolResult(
                tool="search_assets", status="invalid_params", error_code="EMPTY_QUERY",
                summary="设备查询词为空",
            )
        if self.fixture.assets_mode == "empty":
            return ToolResult(tool="search_assets", status="empty", data=[], summary="台账无匹配")
        query = query.strip()
        matches = [
            item for item in ASSETS
            if query in item.name or any(query in alias for alias in item.aliases)
        ]
        if line:
            matches = [item for item in matches if item.line == line]
        return ToolResult(
            tool="search_assets",
            status="success" if matches else "empty",
            data=[item.model_dump() for item in matches],
            summary=f"台账返回 {len(matches)} 个候选",
        )

    def get_history(self, asset_id: str, limit: int = 5) -> ToolResult:
        if asset_id not in {item.asset_id for item in ASSETS}:
            return ToolResult(
                tool="get_history", status="invalid_params", error_code="UNKNOWN_ASSET",
                summary="设备不在台账中",
            )
        if limit < 1 or limit > 20:
            return ToolResult(
                tool="get_history", status="invalid_params", error_code="INVALID_LIMIT",
                summary="limit 必须在 1 到 20 之间",
            )
        attempts = self._history_attempts.get(asset_id, 0) + 1
        self._history_attempts[asset_id] = attempts
        if self.fixture.history_mode == "timeout_always":
            return ToolResult(
                tool="get_history", status="timeout", error_code="HISTORY_TIMEOUT",
                attempt=attempts, summary="模拟维修记录查询超时",
            )
        if self.fixture.history_mode == "timeout_then_ok" and attempts == 1:
            return ToolResult(
                tool="get_history", status="timeout", error_code="HISTORY_TIMEOUT",
                attempt=attempts, summary="模拟首次查询超时",
            )
        records = [item.model_dump() for item in HISTORY if item.asset_id == asset_id][:limit]
        return ToolResult(
            tool="get_history",
            status="success" if records else "empty",
            data=records,
            attempt=attempts,
            summary=f"返回 {len(records)} 条历史记录",
        )
