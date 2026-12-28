# 设备故障维修工单 Agent · V4.2

**两条产线都有 2 号泵。用户更正了产线，上一轮查到的维修历史、诊断和引用怎么办？** 这个 Windows CPU 本地项目展示从追问到草稿、再到证据失效的完整过程。

A local, rule-driven maintenance assistant for synthetic tickets. It resolves asset ambiguity, invalidates stale references and checks whether retrieved passages support a requested field. Historical LLM experiments are documented separately.

项目源码、测试、合成台账、教学文档与示例数据采用 [MIT License](LICENSE)。

## 本机演示

|用户输入|系统行为|
|---|---|
|2号泵启动后异响，出口压力下降，怀疑叶轮堵塞，尚未拆检。|查模拟台账，追问「请提供产线，A线还是B线？」|
|A线|查该设备历史。按声音和压力分别检索，引用 P-LOG/noise、P-LOG/press。|
|刚才说错了，正确设备是B线2号泵。|旧 A 线两条引用失效，重新检索并绑定 B 线。|
|现象更正为出口压力下降。|草稿只留压力下降，当前引用只剩 P-LOG/press。|

第二轮草稿节选

```json
{"设备":"A线2号循环水泵","现象":"启动后异响；出口压力下降","故障类别":null,"诊断状态":"仅怀疑","证据":"怀疑叶轮堵塞"}
```

另问「水泵异响能带病工作吗？」得到 `RELATED_ONLY` 和空答案引用。巡检记录只说明要记录什么。可核对 [HTTP 实测摘要](evidence/demo.json) 和 [教学原文](knowledge_v41/P-LOG.md)。

## Windows 快速开始

在仓库根目录打开 PowerShell。使用 CPython 3.13，首次安装依赖需要相应包源。已有匹配环境可从建索引开始。

```powershell
py -3.13 -m venv .venv
$p = '.\.venv\Scripts\python.exe'
& $p -m pip install -r requirements-test.txt
& $p -X utf8 -B -m agent41.files
& $p -X utf8 -B -m agent42.cli demo
& $p -X utf8 -B -m unittest -v agent42.tests
```

只运行服务可安装 requirements.txt。建库应显示 64 段，公开测试共 22 项。交付验证使用已有环境和空运行目录，未验证从包源全新安装。

```powershell
& $p -X utf8 -B -m agent42.cli ask 'EF-03风速单位是什么？电机额定功率是多少？'
& $p -X utf8 -B -m agent42.cli chat
# 输入 /quit 退出交互，再启动页面
& $p -X utf8 -B -m uvicorn api_v42:app --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000/v42/`，点「新建会话」，依次提交表中四轮。页面展示工单和引用，单独问答通过 CLI 或 `/docs` 中的 ask 调用。[HTTP 示例与排错](docs/run.md)

## 默认路径与实验结论

```mermaid
flowchart LR
  U[工单轮次] --> W[受限规则工作流]
  W --> T[只读台账与历史]
  T --> W
  W --> D[本轮证据与草稿]
  D --> Q[按现象查询]
  A[独立知识问题] --> R[同义 BM25]
  Q --> R
  R --> G[适用范围与属性校验]
  G --> C[出处或拒答]
  D --> S[(SQLite 会话)]
  C -->|工单关联引用| S
```

- [agent42](agent42/integrated.py) 同步现象、草稿和引用。[api_v42.py](api_v42.py) 管理会话。[agent](agent/tools.py) 提供只读模拟工具，agent21、agent3、agent31 保留工作流所需模块。
- agent4、[agent41](agent41/search.py) 提供词项、检索和证据校验。[knowledge_v41](knowledge_v41) 存放 8 份教学文档。runtime 只存本地生成的索引和会话。
- [evidence](evidence) 提供脱敏对照。历史 Qwen3-0.6B、原生 LoRA、动作规划、BGE 和 RRF 实验未证明应替代当前规则及同义 BM25。默认运行无需模型权重。

[架构与代码路径](docs/design.md) · [实验分母与复算](docs/studies.md) · [三个错例与当前限制](docs/cases.md) · [来源与依赖](docs/sources.md)

仅用内部合成工单和教学资料。系统生成待人工复核的草稿，不创建真实工单。缺少生产级认证、审计与并发保障，不能用于真实维修、停机或安全决策。
