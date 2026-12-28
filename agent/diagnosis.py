from __future__ import annotations

import re

from .schemas import Diagnosis, EvidenceRef

SUSPICION = ("可能", "怀疑", "疑似", "待查", "尚未拆检", "尚未检查", "未检查", "原因待查")
NEGATION = ("排除", "未发现", "不支持", "并非")
CONFIRM = ("确认", "确诊", "判定为", "检查发现", "拆检发现", "测得", "检测发现")
CATEGORY_MARKERS = (
    ("轴承", "轴承故障"),
    ("叶轮", "叶轮堵塞"),
    ("供电", "供电故障"),
    ("电源线", "供电故障"),
    ("密封", "密封泄漏"),
    ("油封", "密封泄漏"),
)


def current_diagnosis(text: str) -> Diagnosis:
    sentences = [part.strip() for part in re.split(r"(?<=[。！？])", text) if part.strip()]
    confirmed = []
    suspected = []
    excluded = []
    for sentence in sentences:
        category = next((value for marker, value in CATEGORY_MARKERS if marker in sentence), None)
        if category is None:
            continue
        if any(word in sentence for word in NEGATION):
            excluded.append(sentence)
        elif any(word in sentence for word in SUSPICION):
            suspected.append((category, sentence))
        elif any(word in sentence for word in CONFIRM):
            confirmed.append((category, sentence))

    if confirmed:
        category, evidence_text = confirmed[-1]
        status = "已确认"
    elif suspected:
        category, evidence_text = suspected[-1]
        category = None
        status = "仅怀疑"
    elif excluded:
        evidence_text = excluded[-1]
        category = None
        status = "明确排除"
    else:
        evidence_text = next((sentence for sentence in sentences if any(
            word in sentence for word in SUSPICION + NEGATION + CONFIRM
        )), None)
        category = None
        status = "未提及"
    return Diagnosis(
        category=category,
        status=status,
        evidence=EvidenceRef(
            text=evidence_text,
            source="CURRENT_TICKET",
            supports_current_diagnosis=(status == "已确认" and category is not None),
        ) if evidence_text else None,
    )
