"""Shared, deterministic observation and evidence reduction. No action selection here."""
import re
from typing import Literal
from .schemas import SessionState, Turn, Diagnosis, EvidenceRef
from .diagnosis import CATEGORY_MARKERS

Mode = Literal['rules-only', 'model-only', 'model-with-fallback']
Version = Literal['P1', 'P2', 'P3']
DEVICE = re.compile(r'\d+号(?:(?:循环水)?泵|排?风机)|循环水泵|排风机')
PAST = re.compile('上次|历史|曾经?|去年|上月|过去|此前|旧记录|旧单|昨日|昨天')
CURRENT = re.compile('本次|这次|今天|当前|现在|此次|今日')
NEG = re.compile('已?排除|未发现|不支持|并非|不是|没有发现|无此故障')
DOUBT = re.compile('不排除|不能排除|无法排除|可能|疑似|怀疑|待查|尚?未确认|未确诊|尚未|无法确认|不能确认|猜测|是否|[?？]')
POS = re.compile('确认|确诊|判定为|检查发现|拆检发现|检测发现')
FAULT = re.compile('磨损|损坏|故障|断路|破损|堵塞|泄漏|开裂|断裂|失效')
OBSERVATION = re.compile('声音|响|振|抖|震|热|停|流|压|过载|漏|渗|水|发烫|温|断电|掉电|电流|报警|启动|冒烟|风量|卡|声|转速|不转|空转|停转|转动|噪|滴|窜|音|复位|负荷|焦味|气泡|摩擦|跳闸|变尖|过高|不足|过低|异常|灭|扬程|过大|过小')


def compact(text):
    return re.sub(r'\s+', '', text)


def current_parts(text):
    historical = False
    for clause in re.split(r'([。；！!?？])', text):
        if not clause or clause in '。；！!?？':
            continue
        for part in re.split('[，,]', clause):
            changes = list(re.finditer(f'{PAST.pattern}|{CURRENT.pattern}', part))
            if changes:
                marker = changes[-1]
                historical = bool(PAST.fullmatch(marker.group()))
                if not historical and PAST.search(part):
                    part = part[marker.start():]
            if not historical and part.strip():
                yield part.strip()
        historical = False


def diagnosis_of(part):
    categories = {value for word, value in CATEGORY_MARKERS if word in part}
    if not categories:
        return None
    category = None
    if DOUBT.search(part) or len(categories)>1:
        status = '仅怀疑'
    elif NEG.search(part):
        status = '明确排除'
    elif POS.search(part) and FAULT.search(part):
        status = '已确认'
        category = next(iter(categories))
    else:
        return None
    return Diagnosis(category=category, status=status, evidence=EvidenceRef(
        text=part, source='CURRENT_TICKET', supports_current_diagnosis=bool(category)))


class WorkState(SessionState):
    query: str | None = None
    line: str | None = None
    symptom: str | None = None
    evidence_turn: int | None = None
    searched: bool = False
    latest_tool: str | None = None
    model_calls: int = 0
    failed: str | None = None

    @property
    def asset_id(self):
        return self.confirmed_asset.asset_id if self.confirmed_asset else None

    @property
    def loaded(self):
        return self.asset_id is not None and self.history_loaded_for_asset == self.asset_id

    @property
    def missing(self):
        if self.asset_id:
            return None if self.symptom else 'symptom'
        if not self.query or (self.searched and not self.candidate_assets):
            return 'device'
        if self.searched and len(self.candidate_assets)>1:
            return 'line'
        return None

    def observe(self, text):
        self.turn_index += 1
        self.turn_tool_calls = 0
        self.transcript.append(Turn(turn_index=self.turn_index,user_text=text))
        self.ticket_text = (self.ticket_text+' '+text).strip()
        clean = compact(text)
        names = set(DEVICE.findall(clean))
        lines = set(re.findall('[AB]线',clean))
        query = next(iter(names)) if len(names)==1 else None
        line = next(iter(lines)) if len(lines)==1 else None
        new_device = bool(names and self.query and query!=self.query)
        previous_line = self.confirmed_asset.line if self.confirmed_asset else self.line
        changed = new_device or bool(lines and previous_line and line!=previous_line)
        old = self.asset_id
        if changed:
            self.confirmed_asset = self.history_loaded_for_asset = None
            self.candidate_assets.clear()
            self.history_records.clear()
            self.current_observations.clear()
            self.diagnosis = self.evidence_turn = self.latest_tool = None
            self.pending_field = None
            self.status = 'NEED_CLARIFICATION'
            self.searched = False
            if not new_device and self.symptom and previous_line and previous_line in compact(self.symptom):
                self.symptom = None
            if new_device:
                self.symptom = self.line = None
        if names:
            if query != self.query:
                self.searched = False
            self.query = query
        if lines:
            if line != self.line:
                self.searched = False
            self.line = line
        for part in current_parts(text):
            dx = diagnosis_of(part)
            if dx and len(names)<=1 and len(lines)<=1:
                if re.search('[?？]',text) and dx.category:
                    dx = Diagnosis(status='仅怀疑',evidence=EvidenceRef(text=part,source='CURRENT_TICKET'))
                self.diagnosis = dx
                self.evidence_turn = self.turn_index
            elif '撤回' in part and '结论' in part:
                self.diagnosis = self.evidence_turn = None
            elif not self.symptom and OBSERVATION.search(DEVICE.sub('',compact(part))) and len(names)<=1:
                fragment = re.sub(r'^.*?(?:[AB]\s*线\s*)?(?:\d+\s*号\s*(?:(?:循环水)?泵|排?风机))', '', part).strip()
                self.symptom = fragment if OBSERVATION.search(fragment) else part
        if self.diagnosis and self.diagnosis.evidence and self.evidence_turn!=self.turn_index and '撤回诊断' in text:
            self.diagnosis = self.evidence_turn = None
        if not self.diagnosis:
            self.diagnosis = Diagnosis(status='未提及')
        if self.pending_field and not self.missing and (self.asset_id or self.line or self.query):
            self.pending_field = None
        return old if changed else None

    def summary(self):
        stage = '待定位'
        if self.missing:
            stage = '待补充'
        elif self.asset_id:
            stage = '已定位' if not self.loaded else '材料就绪'
        history = '未查询'
        if self.loaded:
            history = '已查有记录' if self.history_records else '已查为空'
        return dict(stage=stage, query=self.query, line=self.line, confirmed=bool(self.asset_id),
                    asset_id=self.asset_id, pending=self.missing, need_line=self.missing=='line',
                    history=history, latest_tool=self.latest_tool, candidates=len(self.candidate_assets),
                    symptom=self.symptom)
