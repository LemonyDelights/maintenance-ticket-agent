import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExtractResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    设备: str | None = Field(min_length=1)
    现象: str | None = Field(min_length=1)
    故障类别: Literal[
        "轴承故障", "叶轮堵塞", "供电故障", "密封泄漏", "其他已确认故障"
    ] | None


FIELDS = tuple(ExtractResult.model_fields)


class EvidenceCandidate(ExtractResult):
    诊断状态: Literal["已确认", "仅怀疑", "明确排除", "未提及"]
    证据: str | None = Field(min_length=1)


def reject_constant(value):
    raise ValueError(f"非 JSON 数值 {value}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复 JSON 键 {key!r}")
        result[key] = value
    return result


def parse_json(text):
    return json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_object)
