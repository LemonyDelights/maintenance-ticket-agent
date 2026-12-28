# 一轮请求的边界

1. [API 会话](../api_v42.py) 用 ID 和进程内 RLock 隔离请求。[事件状态](../agent41/workflow.py) 按分句区分历史、别的设备、本次确认与撤销，保留轮次和原文位置。
2. [动作限制](../agent/planning_v2.py) 先列出允许动作，再验证参数。[工作流](../agent/runtime_v2.py) 把历史查询绑定到已确认的 asset_id，历史最多尝试两次。每轮最多五个决策步、三次工具调用，会话工具上限十二次。超时可用模拟 fixture 测试。
3. [集成层](../agent42/integrated.py) 先运行工作流，再更新观察账本和草稿。每轮先退役所有旧引用，明确更正设备时可重新绑定原现象，旧确诊随设备切换失效。仅改现象时独立诊断保留。检查最终 draft、observations、refs，workflow.after 是同步前快照。
4. [索引](../agent41/files.py) 从 Markdown 还原片段，按文档和片段哈希、位置与 SQLite 比对。[检索](../agent41/search.py) 过滤时效、设备范围与型号，按中文双字、数字、型号和同义归一打分。[证据校验](../agent41/answer.py) 从前五挑出属性依据，集成层再查测点方向、运行与维修意图。规则只覆盖有限表达，不能验证任意语义蕴含。
5. ANSWERED 表示字段有直接支持，RELATED_ONLY 表示相关或部分可答，INSUFFICIENT 表示缺资料或冲突，CLARIFY 表示需具体设备或属性。复合问题看 items，related 不计答案。ask 前后检查工单状态，API 仍保存一次修订。
6. [SQLite](../agent42/persistence.py) 保存 session、turn、evidence_ledger、reference。重启按用户轮次回放，依赖相同代码和资料。写盘失败后内存可能已推进，重试缺少幂等键。演示只用单进程和合成输入。
