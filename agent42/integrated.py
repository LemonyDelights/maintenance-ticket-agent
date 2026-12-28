"""Versioned integrated runtime for the work-order and reference workflows."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import re

from agent3.semantics import physical, scope as split_scope
from agent41.answer import Evidence, TOPICS, requested, outcome as answer_outcome
from agent41.cli import ASSETS
from agent41.search import BM25, expand, infer
from agent41.workflow import Factory
from agent3.experiment import stable


OPEN_DECISION = re.compile(r"带病工作|继续开|继续运行|能坚持一个班|导致起火|怎么恢复|怎么维修|怎么修|该不该|是不是.{0,12}(?:原因|故障|联轴器|轴承|叶轮|堵塞|磨损)|(?:原因|根因).{0,8}(?:是什么|为何)|是.{0,16}(?:联轴器|轴承|叶轮|堵塞|磨损|泄漏|不对中).{0,4}吗")
ALTERNATIVE_UNITS = re.compile(r"(?i)(?:kPa|MPa|Pa|bar|m/s|cm/s|r/min|m³/h|m³/min).{0,8}(?:还是|或).{0,8}(?:kPa|MPa|Pa|bar|m/s|cm/s|r/min|m³/h|m³/min)")
UNIT_TOKEN = re.compile(r"(?i)\b(?:kPa|MPa|Pa|bar|m/s|cm/s|r/min|m³/h|m³/min)\b")
INLET = re.compile(r"进口|入口|进水")
OUTLET = re.compile(r"出口|出水")

OBSERVATION_QUERY = {
    "声音": "水泵启动异响观察记录要填什么",
    "压力": "水泵出口压力下降观察记录要填什么",
    "启动": "水泵启动失败观察记录要填什么",
    "振动": "水泵振动观察记录要填什么",
    "渗漏": "水泵渗漏观察记录要填什么",
    "温度": "水泵温度异常观察记录要填什么",
    "流量": "水泵流量下降观察记录要填什么",
}
NEGATE = re.compile(r"撤销|取消|误报|不存在|没有|未见|不再|并无|不是|写错|说错")
DEVICE_CORRECTION = re.compile(r"正确设备|设备写错|设备说错|设备更正|实际设备是")
REPLACE_OBSERVATION = re.compile(r"(?:现象|症状)(?:更正|改)(?:为|成)|更正现象(?:为|成)")


def _digest(value):
    payload = json.dumps(stable(value), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return sha256(payload).hexdigest()


class IntegratedSession:
    """One per-session owner for work-order state, observation evidence and references."""

    def __init__(self):
        self.flow = Factory()
        self.index = BM25()
        self.checker = Evidence()
        self.observations: dict[str, dict] = {}
        self.observation_ledger: list[dict] = []
        self.references: list[dict] = []
        self.reference_ledger: list[dict] = []

    @property
    def state(self):
        return self.flow.state

    def _apply_observations(self, text, old_asset):
        state = self.state
        changes = []
        if old_asset and state.asset_id != old_asset:
            if DEVICE_CORRECTION.search(text):
                for field, evidence in self.observations.items():
                    prior_asset = evidence.get("asset")
                    evidence["asset"] = state.asset_id
                    entry = dict(field=field, op="rebind_after_device_correction",
                                 prior_asset=prior_asset, evidence=evidence,
                                 turn=state.turn_index, asset=state.asset_id)
                    self.observation_ledger.append(entry)
                    changes.append(entry)
            else:
                for field, evidence in list(self.observations.items()):
                    entry = dict(field=field, op="invalidate_device_change", prior=evidence,
                                 turn=state.turn_index, asset=old_asset)
                    self.observation_ledger.append(entry)
                    changes.append(entry)
                self.observations.clear()

        if state.asset_id:
            for evidence in self.observations.values():
                if evidence.get("asset") is None:
                    evidence["asset"] = state.asset_id
                    entry = dict(field=evidence["field"], op="bind", evidence=evidence,
                                 turn=state.turn_index, asset=state.asset_id)
                    self.observation_ledger.append(entry)
                    changes.append(entry)

        clauses = split_scope(text)
        if any(REPLACE_OBSERVATION.search(p["text"]) and not p["history"] and not p["other"] for p in clauses):
            for field, evidence in list(self.observations.items()):
                entry = dict(field=field, op="replace", prior=evidence,
                             turn=state.turn_index, asset=state.asset_id)
                self.observation_ledger.append(entry)
                changes.append(entry)
            self.observations.clear()

        for clause in clauses:
            if clause["history"] or clause["other"]:
                continue
            normalized = expand(clause["text"])
            matched = [field for field, pattern in TOPICS.items() if re.search(pattern, normalized)]
            if not matched:
                continue
            if NEGATE.search(clause["text"]):
                for field in matched:
                    prior = self.observations.pop(field, None)
                    entry = dict(field=field, op="revoke", prior=prior,
                                 turn=state.turn_index, asset=state.asset_id,
                                 span=clause)
                    self.observation_ledger.append(entry)
                    changes.append(entry)
                continue
            observation = physical([clause])
            if not observation:
                continue
            for field in matched:
                evidence = dict(field=field, turn=state.turn_index, asset=state.asset_id,
                                span=clause, text=observation)
                prior = self.observations.get(field)
                self.observations[field] = evidence
                entry = dict(field=field, op="add" if prior is None else "replace",
                             evidence=evidence, prior=prior)
                self.observation_ledger.append(entry)
                changes.append(entry)

        active_text = "；".join(item["text"] for item in self.observations.values()) or None
        state.symptom = active_text
        state.resolve()
        return changes

    def _retire_references(self, reason):
        retired = []
        for ref in self.references:
            item = dict(ref, active=False, invalidated_reason=reason)
            self.reference_ledger.append(item)
            retired.append(item)
        self.references = []
        return retired

    def _refresh_knowledge(self):
        self.index = BM25()
        self.checker = Evidence()

    def _lookup_observations(self):
        self._refresh_knowledge()
        state = self.state
        device = ASSETS.get(state.asset_id)
        if not device or not self.observations:
            return dict(status="CLARIFY" if not device else "INSUFFICIENT",
                        reason="设备尚未确认" if not device else "没有活动现象证据",
                        items=[], passages=[], manual_review=True)

        before = state.model_dump_json()
        rows = []
        passages = {}
        for field in self.observations:
            query = OBSERVATION_QUERY.get(field)
            if not query:
                rows.append(dict(question=field, status="INSUFFICIENT",
                                 reason="该现象没有配置教学检索问法", citations=[]))
                continue
            hits = self.index.search(device, query)
            outcome = self.checker.answer(device, query, hits)
            citations = [item["id"] for item in outcome["claims"]]
            rows.append(dict(question=query, field=field, status=outcome["status"],
                             reason=outcome["reason"], citations=citations))
            passages.update((item["id"], item) for item in outcome["claims"])
        if before != state.model_dump_json():
            raise RuntimeError("retrieval mutated work-order state")
        answered = sum(row["status"] == "ANSWERED" for row in rows)
        status = ("ANSWERED" if rows and answered == len(rows) else
                  "RELATED_ONLY" if answered or any(row["status"] == "RELATED_ONLY" for row in rows) else
                  "CLARIFY" if any(row["status"] == "CLARIFY" for row in rows) else "INSUFFICIENT")
        return dict(status=status, items=rows, passages=list(passages.values()), manual_review=True)

    def turn(self, text):
        if not text or not text.strip():
            raise ValueError("工单文本不能为空")
        old_asset = self.state.asset_id
        result = self.flow.turn(text)
        retired = self._retire_references("new_turn_requires_revalidation")
        changes = self._apply_observations(text, old_asset)
        result["draft"] = self._sync_draft(result.get("draft"))
        references = self._lookup_observations()
        new_refs = []
        for passage in references["passages"]:
            ref = dict(asset=self.state.asset_id, turn=self.state.turn_index,
                        observation_digest=_digest(self.observations), id=passage["id"],
                        quote_hash=passage["hash"], active=True)
            new_refs.append(ref)
        self.references = new_refs
        return dict(workflow=result, observations=deepcopy(self.observations),
                    observation_changes=changes, observation_ledger=deepcopy(self.observation_ledger),
                    reference=references, refs=deepcopy(self.references),
                    invalidated_refs=retired, reference_ledger=deepcopy(self.reference_ledger),
                    draft=result.get("draft"), state_hash=_digest(self.state.model_dump()),
                    manual_review=True)

    def _sync_draft(self, draft):
        if not draft:
            return None
        output = dict(draft)
        output["现象"] = self.state.symptom
        if self.state.diagnosis and self.state.diagnosis.status == "已确认":
            output["故障类别"] = self.state.diagnosis.category
            output["诊断状态"] = "已确认"
            output["证据"] = self.state.diagnosis.evidence.text if self.state.diagnosis.evidence else None
            output["evidence_turn"] = self.state.evidence_turn
        elif self.state.diagnosis:
            output["故障类别"] = None
            output["诊断状态"] = self.state.diagnosis.status
            output["证据"] = self.state.diagnosis.evidence.text if self.state.diagnosis.evidence else None
            output["evidence_turn"] = self.state.evidence_turn
        return output

    def ask(self, question, scope=None):
        if not question or not question.strip():
            raise ValueError("问题不能为空")
        self._refresh_knowledge()
        before = self.state.model_dump_json()
        rows = []
        passages = {}
        related_passages = {}
        last_model = None
        pieces = re.split(r"[？?；;\n]+|[，,](?=另问|还有|另外|以及|电机额定)", question)
        for piece in pieces:
            part = piece.strip()
            if not part:
                continue
            ids = re.findall(r"(?:CW|EF)-\d+", part.upper())
            if len(ids) == 1:
                last_model = ids[0]
            elif not ids and last_model and infer(part) == "unknown":
                part = last_model + " " + part
            elif not ids:
                last_model = None
            device = scope or infer(part)
            if device == "unknown" and not scope:
                device = infer(question)
            hits = self.index.search(device, part)
            support_part = UNIT_TOKEN.sub("", part) if ALTERNATIVE_UNITS.search(part) else part
            if re.search(r"测点|标识|代号|编号|标签", support_part) and re.search(r"单位|制式", support_part):
                support_part += " 分别核对测点与单位"
            answer_result = self.checker.answer(device, support_part, hits)
            position_missing = False
            point_claims = [item for item in answer_result["claims"]
                            if item["field"].endswith("点")]
            if answer_result["status"] == "ANSWERED" and point_claims:
                requested_positions = []
                if INLET.search(part):
                    requested_positions.append("入口")
                if OUTLET.search(part):
                    requested_positions.append("出口")
                position_missing = any(
                    not any(position in item["quote"] for item in point_claims)
                    for position in requested_positions)
            if position_missing:
                answer_result = answer_outcome(
                    "RELATED_ONLY", "资料提到了相同测量属性，但没有支持所问的入口/出口位置",
                    related=hits)
            elif OPEN_DECISION.search(part) and answer_result["status"] == "ANSWERED":
                related = hits or answer_result["claims"]
                answer_result = answer_outcome(
                    "RELATED_ONLY", "资料涉及该现象，但未提供运行许可、原因或维修方案",
                    related=related)
            claims = answer_result["claims"]
            related_ids = list(answer_result["related"])
            related_passages.update((item["id"], item) for item in hits if item["id"] in related_ids)
            rows.append(dict(question=part, scope=device, fields=requested(part),
                             status=answer_result["status"], reason=answer_result["reason"],
                             citations=[item["id"] for item in claims],
                             related=related_ids,
                             related_passages=[item for item in hits if item["id"] in related_ids]))
            passages.update((item["id"], item) for item in claims)
        if before != self.state.model_dump_json():
            raise RuntimeError("knowledge lookup mutated work-order state")
        count = sum(row["status"] == "ANSWERED" for row in rows)
        status = ("ANSWERED" if rows and count == len(rows) else
                  "RELATED_ONLY" if count or any(row["status"] == "RELATED_ONLY" for row in rows) else
                  "CLARIFY" if not rows or any(row["status"] == "CLARIFY" for row in rows) else
                  "INSUFFICIENT")
        return dict(status=status, items=rows, passages=list(passages.values()),
                    related_passages=list(related_passages.values()), manual_review=True)

    def snapshot(self):
        return dict(session_id=self.state.session_id, state=self.state.model_dump(),
                    observations=deepcopy(self.observations), references=deepcopy(self.references),
                    observation_ledger=deepcopy(self.observation_ledger),
                    reference_ledger=deepcopy(self.reference_ledger))
