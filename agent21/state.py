"""Evidence stays in the original utterance. Only identity management is inherited."""
import re
from pydantic import Field
from agent.schemas import Diagnosis, EvidenceRef
from agent.diagnosis import CATEGORY_MARKERS
from agent.state_v2 import WorkState, DEVICE, PAST, CURRENT, compact

OTHER = re.compile('旁边|旁侧|邻机|相邻|另一台|隔壁')
SCOPE = re.compile(f'{PAST.pattern}|{CURRENT.pattern}|本轮|眼下|这回')
UNCERTAIN = re.compile(r'(未|不|无|没|缺|待|难|尚欠|不足).{0,10}(确认|确诊|判定|认定|排除|证实|表明|证明)|'
                       r'未查明|未拆检|待检|待查|待定|疑似|可能|怀疑|猜测|是否|[?？吗]|推测|存疑|或许|如果|假如|尚需')
NEGATIVE = re.compile(r'排除(?!其他原因)|未发现|没有发现|不支持|并非|不是|否认|无此故障|未见|未(?:堵塞|磨损|损坏|泄漏|断路)')
POSITIVE = re.compile('确认|确诊|查明|判定为|认定为|(?:检|查|测)发现|证实')
FAULT = re.compile('磨损|损坏|故障|断路|破损|堵塞|泄漏|开裂|断裂|失效|烧毁')
REVISE = re.compile('更正|纠正|改判|复检|复查|改为|修正|最终|拆检后|重新检查')
ADMIN = re.compile('漏填|漏签|漏录|遗漏|漏盖|登记|计划|回放|回看|报警记录|记录报警|维修记录|联系电话')
SIGNAL = re.compile('轰鸣|异响|抖动|振动|震动|啸叫|滴液|渗[水漏油液]|漏[水油液气]|泄漏|卡死|跳闸|'
                    '电流|温升|温度|[水油气]压|压力|流量|转速|负荷|功率|扬程|风量|过载|焦味|气泡|噪声|噪音|'
                    '过热|发烫|发热|水锤|[叫啸擦属尖嗡]声|摩擦音|嗡嗡|窜动|停转|不转|停机|未启动|'
                    '启动失败|无法启动|重启失败|不启动|没水|没有气流|报警|灯灭|冒烟|断电|掉电|无响应')
DENIED = re.compile('(?:无|没有|未见|未出现|未发现|没有出现)(?:异常|明显|明显的)?(?:异响|振动|震动|渗漏|漏水|报警|抖动|噪声|发热|滴液)')


def segments(text):
    """Retain question marks; reset time scope at sentence boundaries."""
    past = other = False
    for match in re.finditer(r'[^，,。！；;\n、]+[。；;！]?',text):
        raw = match.group()
        parts = re.split(r'(?=但|不过|然而|而本次|本次|今天|当前|此次|现在|今日|这次|本轮|旁边|旁侧|隔壁)',raw.rstrip('。；;！'))
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if OTHER.search(part):
                other = True
            marker = next(reversed(list(SCOPE.finditer(part))),None)
            if marker:
                past = bool(PAST.fullmatch(marker.group()))
            yield part, 'OTHER_DEVICE' if other else 'HISTORY' if past else 'CURRENT_TICKET'
        if raw[-1] in '。；;！':
            past = other = False


def signal(part):
    device = re.search(r'(?:[AB]\s*线\s*)?\d+\s*号\s*(?:循环水泵|泵|排?风机)|循环水泵|排风机',part)
    fragment = part[device.end():] if device and SIGNAL.search(part[device.end():]) else part
    if device and fragment==part and SIGNAL.search(part[:device.start()]):
        fragment = part[:device.start()].removesuffix('的是')
    fragment = re.sub('^.*?(?:现象改为|现象更正为|异常改为)|^(?:这次|今天|本次|当前|此次|现在|先是|随后|今日|本轮|的|只看到|现象为)+','',fragment).strip()
    if ADMIN.search(fragment) or DENIED.search(fragment) or not SIGNAL.search(fragment):
        return None
    return fragment


def classify(part, categories):
    if len(categories)>1:
        return 'conflict'
    if UNCERTAIN.search(part):
        if re.search('(不能|不|未|无法).{0,4}排除|疑似|怀疑|可能|猜测',part):
            return 'possible'
        return 'unverified'
    if NEGATIVE.search(part):
        return 'excluded'
    if POSITIVE.search(part) and FAULT.search(part):
        return 'confirmed'
    return 'unverified'


class EvidenceState(WorkState):
    ledger: list[dict] = Field(default_factory=list)
    active: dict[str,dict] = Field(default_factory=dict)
    observations: list[dict] = Field(default_factory=list)
    reason: str = 'absent'

    def observe(self,text):
        parts = list(segments(text))
        target = [p for p,source in parts if source=='CURRENT_TICKET']
        mentions = ' '.join(target)
        if not DEVICE.search(compact(mentions)) and not self.query:
            mentions = ' '.join(p for p,s in parts if s!='OTHER_DEVICE')
        names = set(DEVICE.findall(compact(mentions)))
        lines = set(re.findall('[AB]线',compact(mentions)))
        ambiguous = len(names)>1 or (len(lines)>1 and '都' not in mentions and '各一台' not in mentions)
        # Pass only identity tokens to the V2 invalidation path. Restore raw user text.
        previous = self.query, self.line, self.asset_id
        ticket, symptom = self.ticket_text, self.symptom
        identity = ' '.join(sorted(lines)+sorted(names))
        removed = super().observe(identity or ' ')
        self.transcript[-1].user_text = text
        self.ticket_text = (ticket+' '+text).strip()
        if ambiguous:
            self.query = self.line = self.confirmed_asset = self.history_loaded_for_asset = None
            self.candidate_assets.clear()
            self.history_records.clear()
            self.latest_tool = None
            self.searched = False
        changed = removed or (previous[0] and self.query!=previous[0]) or (previous[1] and self.line!=previous[1])
        if changed or ambiguous:
            self.active.clear()
            self.ledger.append(dict(turn=self.turn_index,reason='reset_target',old=previous))
            if previous[0]!=self.query or ambiguous:
                symptom = None
        self.symptom = symptom
        found = []
        revision = False
        for part,source in parts:
            if ambiguous:
                source = 'AMBIGUOUS_DEVICE'
            categories = sorted({cat for word,cat in CATEGORY_MARKERS if word in part})
            event = dict(text=part,turn=self.turn_index,source=source,query=self.query,line=self.line,
                         asset_id=self.asset_id if source=='CURRENT_TICKET' else None)
            if source!='CURRENT_TICKET':
                self.ledger.append(dict(event,reason='out_of_scope'))
                continue
            if '撤回' in part:
                self.active.clear()
                self.ledger.append(dict(event,reason='withdrawn'))
                continue
            revision = revision or bool(REVISE.search(part))
            continuation = (not categories and len(self.active)==1 and REVISE.search(part)
                            and re.search('排除|确认|确诊',part))
            if continuation:
                categories = list(self.active)
            if categories and (POSITIVE.search(part) or NEGATIVE.search(part) or UNCERTAIN.search(part)
                               or '否认' in part or FAULT.search(part) and not SIGNAL.search(part)):
                reason = classify(part,categories)
                if continuation and reason=='unverified' and not UNCERTAIN.search(part) and POSITIVE.search(part):
                    reason = 'confirmed'
                    event['antecedent'] = self.active[categories[0]]['text']
                key = categories[0]
                old = self.active.get(key)
                if re.search('改判|更正|纠正|改为|修正',part) or (reason=='confirmed' and revision):
                    self.active.clear()
                elif old and not REVISE.search(part) and old['reason']!=reason:
                    if 'confirmed' in (old['reason'],reason) and ('excluded' in (old['reason'],reason) or old['reason']=='confirmed'):
                        reason='conflict'
                revision = False
                event.update(reason=reason,categories=categories)
                self.ledger.append(event)
                self.active.pop(key,None)
                self.active[key] = event
                continue
            fragment = signal(part)
            if fragment:
                rank = 1 if re.search('报警|灯灭',fragment) else 2
                found.append((rank,fragment))
                self.observations.append(dict(event,fragment=fragment,rank=rank))
            elif ADMIN.search(part) or DENIED.search(part):
                self.observations.append(dict(event,reason='administrative_or_negated'))
        if found and (not self.symptom or REVISE.search(text) or '现象改' in text):
            top = max(rank for rank,_ in found)
            best = {s for rank,s in found if rank==top}
            self.symptom = next(iter(best)) if len(best)==1 else None
        self.resolve()
        return removed

    def resolve(self):
        self.diagnosis = Diagnosis(status='未提及')
        self.evidence_turn = None
        self.reason = 'absent'
        if not self.active:
            return
        positives = [v for v in self.active.values() if v['reason']=='confirmed']
        conflict = len(positives)>1 or any(v['reason']=='conflict' for v in self.active.values())
        best = positives[0] if positives and not conflict else list(self.active.values())[-1]
        self.reason = 'conflict' if conflict else best['reason']
        status = {'confirmed':'已确认','excluded':'明确排除'}.get(self.reason,'仅怀疑')
        category = best['categories'][0] if status=='已确认' else None
        self.evidence_turn = best['turn']
        self.diagnosis = Diagnosis(status=status,category=category,evidence=EvidenceRef(
            text=best['text'],source='CURRENT_TICKET',asset_id=self.asset_id,
            supports_current_diagnosis=bool(category)))
