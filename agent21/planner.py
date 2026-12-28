import json
from ticket_schema import parse_json
from agent.planning_v2 import PROTOCOL, QUESTIONS, inspect_action, options, model_input, rule_plan

PROMPTS = {
    'A': PROTOCOL,
    'B': PROTOCOL.splitlines()[0].split('顶层为')[0] + '顶层为 {"action":"动作名","arguments":{}}。只使用状态中已有的值。\n' + '\n'.join(PROTOCOL.splitlines()[1:]),
    'C': '''你为设备维修系统选择一次动作。从本步允许的动作中选择一个，严格只输出一行 JSON {"action":"动作名"}，只写 action 一个键。参数由系统填写。
search_assets 定位设备。ask_clarification 补充缺项。
get_history 仅用于已定位且历史未查询。
generate_draft 已定位且历史已查且有现象时生成。空记录也算已查。
escalate 仅限工具重试耗尽。不得自行填写诊断。'''
}


def bind(name,state):
    if name=='get_history' and state.asset_id:
        return dict(asset_id=state.asset_id,limit=5)
    if name=='search_assets' and state.query:
        return dict(query=state.query,line=state.line)
    if name=='ask_clarification':
        field = state.missing
        if not field and state.query and not state.line and not state.asset_id:
            field = 'line'
        if field in QUESTIONS:
            return dict(field=field,question=QUESTIONS[field])
    if name=='generate_draft':
        return {}
    raise ValueError('no_unique_parameters')


def validate(raw,protocol,state,allowed):
    info = dict(json_ok=False,schema_ok=False,accepted=False,name=None,legal=False,
                bound=None,model_args=None,arg_ok=None,schema_errors=[],state_errors=[])
    try:
        proposal = parse_json(raw)
        info['json_ok'] = True
        if not isinstance(proposal,dict) or not isinstance(proposal.get('action'),str):
            raise ValueError('expected_object_with_action')
        name = proposal['action']
        info.update(name=name,legal=name in allowed,model_args=proposal.get('arguments'))
        keys = {'A':{'action','arguments','rationale'},'B':{'action','arguments'},'C':{'action'}}[protocol]
        shape = set(proposal)==keys
        if protocol=='C':
            if not shape:
                raise ValueError('unexpected_fields')
            if name not in allowed:
                info['state_errors'] = ['not_allowed:'+name]
                return None,info
            args = info['bound'] = bind(name,state)
        else:
            args = proposal.get('arguments')
        payload = dict(action=name,arguments=args,rationale='')
        action,checks = inspect_action(json.dumps(payload),state,allowed)
        if protocol!='C' and name in allowed:
            info['arg_ok'] = bool(action) and (name!='get_history' or args.get('limit',5)==5)
        if protocol=='A':
            action,checks = inspect_action(raw,state,allowed)
        info.update(checks)
        if not shape:
            info.update(accepted=False,schema_ok=False,schema_errors=['missing_or_extra_keys'])
        if action and name=='get_history' and args.get('limit',5)!=5:
            info.update(accepted=False,state_errors=['history_limit'])
        return (action if info['accepted'] else None),info
    except (ValueError,RecursionError) as err:
        info['schema_errors'] = [str(err)]
        return None,info


def decide(state,protocol,engine,reverse=False):
    allowed = options(state)
    if reverse:
        allowed = allowed[::-1]
    _,ticket = model_input('P3',state,allowed)
    event = dict(allowed=allowed,choices=len(allowed),input=ticket,protocol=protocol,executed=None)
    if protocol in PROMPTS:
        response = engine(protocol,ticket)
        action,checks = validate(response['raw'],protocol,state,allowed)
        event.update(response,**checks,source='model' if action else 'rejected')
    else:
        name = {'majority':'search_assets','first':allowed[0]}.get(protocol)
        if name is None:
            name = rule_plan(state).action
        action,checks = validate(json.dumps(dict(action=name)),'C',state,allowed)
        event.update(checks,source=protocol)
    if action:
        event['executed'] = action.model_dump()
    return action,event
