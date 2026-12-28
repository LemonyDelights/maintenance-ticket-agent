# 本地复现

先按 [首页](../README.md) 建库和启动单进程服务。第二个 PowerShell 窗口执行

```powershell
$url = 'http://127.0.0.1:8000/v42/sessions'
$id = (Invoke-RestMethod -Method Post -Uri $url).session_id
function Send-Demo($route, $payload) {
  $body = [Text.Encoding]::UTF8.GetBytes(($payload | ConvertTo-Json -Compress))
  Invoke-RestMethod -Method Post -Uri "$url/$id/$route" -ContentType 'application/json' -Body $body
}
$a = Send-Demo turn @{text='2号泵启动后异响，出口压力下降，怀疑叶轮堵塞，尚未拆检。'}
$a.workflow.message
$b = Send-Demo turn @{text='A线'}
$b.draft
$c = Send-Demo turn @{text='刚才说错了，正确设备是B线2号泵。'}
$c.invalidated_refs
$c.refs
(Send-Demo ask @{question='水泵异响能带病工作吗？'}).items
Invoke-RestMethod "$url/$id"
```

POST 创建会话，turn 写入工单轮次，ask 独立查询资料，GET 返回快照。在首个窗口按 Ctrl+C 后用相同命令重启，保留第二个窗口的 id，再执行末行，检查 B 线与活动引用。页面新建会话会分配新 ID。

- 连接失败先看 Uvicorn 是否就绪、地址和端口是否一致。404 检查会话 ID，422 检查字段名、空文本与多余字段。
- CLI 的 demo 输出连续 JSON，chat 支持 /new 和 /quit。第一轮 draft 为空时可从页面看状态、从 API 的 workflow.message 看完整追问。单会话最多五轮。
- 启动前执行 `python -m agent41.files`。如果 SQLite 报索引不匹配，停服、核对教学文档来源，备份并移走 runtime/reference.sqlite 后重建。会话库 runtime/sessions.sqlite 单独保存。
- 运行环境用 [直接依赖](../requirements.txt)，测试额外用 [测试客户端](../requirements-test.txt)。版本来自本机，不含完整传递依赖锁。无 GPU 和外部服务要求。
