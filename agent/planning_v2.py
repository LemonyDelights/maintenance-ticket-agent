import json
from typing import Literal
from pydantic import Field, BaseModel, ConfigDict, ValidationError
from ticket_schema import parse_json
from .schemas import ActionProposal
from .planner_model import build_action_ticket
from .state_v2 import WorkState, compact

SETTINGS = {'max_new_tokens':96, 'do_sample':False}
PROTOCOL = '''你为设备维修系统选择一次动作。仅输出一行 JSON，顶层为 {"action":"动作名","arguments":{},"rationale":"简短原因"}。rationale 只能位于顶层。只使用状态中已有的值。
search_assets 定位设备，参数 query 复制设备词，line 复制产线，没有产线用 null。
ask_clarification 补充缺项，参数 field 取 line、device 或 symptom，question 只询问该项。
get_history 仅用于已定位且历史未查询，参数 asset_id 原样复制，limit 为 5。
generate_draft 已定位且历史已查且有现象时生成，参数 {}。空记录也算已查。
escalate 仅限工具重试耗尽，参数 {}。不得自行填写诊断。'''


class Args(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Search(Args):
    query: str = Field(min_length=1)
    line: Literal['A线','B线'] | None = None


class History(Args):
    asset_id: str = Field(min_length=1)
    limit: int = Field(default=5,ge=1,le=20)


class Question(Args):
    field: Literal['line','device','symptom']
    question: str = Field(min_length=1)


SCHEMAS = dict(search_assets=Search,get_history=History,ask_clarification=Question,
               generate_draft=Args,escalate=Args)
QUESTIONS = {'line':'请提供产线，A线还是B线？','device':'请提供一台设备的名称或编号。','symptom':'请说明当前异常现象。'}


def options(state):
    if state.asset_id:
        names = []
        if not state.loaded:
            names.append('get_history')
        if not state.symptom:
            names.append('ask_clarification')
        elif state.loaded:
            names.append('generate_draft')
        return names
    if state.missing:
        return ['ask_clarification']
    names = ['search_assets']
    if not state.line:
        names.append('ask_clarification')
    return names


def violations(action, state, allowed):
    args = action.arguments
    errors = []
    if action.action not in allowed:
        errors.append('not_allowed:'+action.action)
    if action.action=='get_history':
        if state.loaded:
            errors.append('duplicate_history')
        if not state.asset_id or args.get('asset_id')!=state.asset_id:
            errors.append('unconfirmed_asset')
    if action.action=='search_assets':
        if compact(str(args.get('query'))) != state.query or args.get('line')!=state.line:
            errors.append('ungrounded_lookup')
    if action.action=='ask_clarification':
        field = state.missing or 'line'
        question = str(args.get('question',''))
        terms = dict(line=('线','产线'),device=('设备','编号','机号'),symptom=('现象','异常','症状'))
        if args.get('field')!=field or not any(w in question for w in terms[field]):
            errors.append('wrong_question')
        if any(w in question for w in ('确诊','已确认','故障类别','轴承','堵塞','泄漏','已生成')):
            errors.append('unsupported_claim')
    return errors


def inspect_action(raw,state,allowed):
    checks = dict(json_ok=False,schema_ok=False,state_errors=[],schema_errors=[])
    try:
        obj = parse_json(raw)
        checks['json_ok'] = True
        proposal = ActionProposal.model_validate(obj,strict=True)
        checks['state_errors'] = violations(proposal,state,allowed)
        SCHEMAS[proposal.action].model_validate(proposal.arguments)
        if 'arguments' not in obj or 'rationale' not in obj:
            raise ValueError('missing_top_level_keys')
        checks['schema_ok'] = True
    except ValidationError as exc:
        checks['schema_errors'] = [str(x['loc'])+':'+x['type'] for x in exc.errors()]
    except (ValueError,RecursionError) as exc:
        checks['schema_errors'] = [str(exc)]
    checks['accepted'] = checks['schema_ok'] and not checks['state_errors']
    return (proposal if checks['accepted'] else None), checks


def rule_plan(state: WorkState):
    if state.missing:
        return ActionProposal(action='ask_clarification',arguments={'field':state.missing,'question':QUESTIONS[state.missing]})
    if not state.asset_id:
        return ActionProposal(action='search_assets',arguments={'query':state.query,'line':state.line})
    if not state.loaded:
        return ActionProposal(action='get_history',arguments={'asset_id':state.asset_id,'limit':5})
    return ActionProposal(action='generate_draft')


def model_input(version,state,allowed):
    text = state.transcript[-1].user_text
    if version=='P1':
        return 'agent_action',build_action_ticket(state,text)
    content = dict(state.summary(), user_text=text)
    if version=='P3':
        content['本步允许的动作'] = allowed
    return 'agent_compact_v2',json.dumps(content,ensure_ascii=False,separators=(',',':'))
