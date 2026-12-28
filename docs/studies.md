# 什么时候值得调用模型

全部数字来自内部合成实验。各版本任务与分母不同。V4.2 做集成回归，本轮无新留出、训练或模型推理。原工程跨版本单测 201/201，公开包只带 [22 项测试](../agent42/tests.py)。这些计数衡量断言通过情况。

## 抽取阶段 · Windows CPU

Qwen3-0.6B 在最后四层 q_proj 和 v_proj 上用原生 PyTorch 加低秩更新，冻结底座，rank 8、alpha 16、可训练参数 163,840。20 条训练工单、40 步 AdamW，损失覆盖答案和结束符。留出 10 条上，原模型和适配器整单全对各 3/10，结构合格 10/10 → 8/10，字段匹配 22/30 → 21/30。H06-01 缺键，H08-01 类别越界。来源为训练清单、同提示评测 metrics 与逐条 predictions 的 [字段摘录](../evidence/adapter-study.json)。

## Agent V2.1 · 工具相同，动作提议不同

[端到端 metrics 摘录](../evidence/planner.json) 中 E1 规则和 E3 模型选动作名均完成 17/20 个会话。E3 接受 76/76 个动作，平均整案约 7361 ms，E1 约 1.22 ms。动作能执行仍可能选错业务路径。原勘误记录 e-test-18、20 持续超时却要求草稿，两组均按策略升级。剔除这两例各 17/18，作为敏感性分析，主成绩仍用冻结分母。

## V4.1 · 检索、属性校验、模型选择

从 20/12/28 道开发、验证、留出中取留出记录。给定设备范围，20 道可答，8 道缺资料、冲突或需澄清。按问法族切分，文档和题目均由项目侧构造。[逐题排名与得分摘录](../evidence/retrieval.json)

|检索 + 属性选择|任一相关段 Hit@1|Hit@3|整题成功|
|---|---:|---:|---:|
|R2 同义 BM25|15/20|20/20|28/28|
|R3 BGE-small-zh-v1.5 余弦|15/20|20/20|28/28|
|R4 RRF 融合|15/20|20/20|28/28|

RRF 对每路前 20 名按 1/(60+名次) 相加，从 1 开始。三路均受相同元数据过滤。Hit 只需一个相关段，回答须覆盖每个必要组，组内可替代。仅取 R2 首项 G0 可答正确 8/20，无答案误答 5/8。G1 检查属性后 20/20 和 0/8。无答案的 G1 成功只要求未作答。没有单独隔离排序相对全量属性筛选的增益，不能把全部收益归给 BM25。

预选 13 题含可答 10、无答案 3。固定 R2 候选，Qwen3-0.6B 正序 G2 独立成功 2/13，其中可答 0/10，明确正确拒答 2/3。逆序 3/13，其中可答 1/10。正序模型单次均值约 700 ms。G1 单独 13/13。G3 回退后 13/13，挽救 11/13，相对 G1 独有改善 0/13。程序拦截错误选择不算模型主动拒答。

用标准库在根目录复算历史计数

```python
import json
from pathlib import Path

rows = json.loads(Path("evidence/retrieval.json").read_text("utf8"))
for key in ["G0", "G1", "R3_G1", "R4_G1", "G2", "G3", "reverse"]:
    batch = [r for r in rows if key in r["ok"]]
    print(key, sum(r["ok"][key] for r in batch), len(batch))
known = [r for r in rows if r["points"]]
for route in ["R2", "R3", "R4"]:
    hits = 0
    for row in known:
        relevant = {x for group in row["points"] for x in group}
        hits += bool(relevant.intersection(row["ranking"][route][:3]))
    print(route, hits, len(known))
```

可复算已记录的命中和成功数。公开包省略完整标签审计、模型权重和历史运行器，无法从头复训或独立重判所有历史样本。
