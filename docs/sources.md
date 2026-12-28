# 来源、依赖与使用范围

本仓库采用 [MIT 许可证](../LICENSE)。台账和维修知识文档均为教学合成资料，型号、位号与参数仅用于演示。第三方依赖沿用各自许可证。

依赖由使用者自行安装，仓库不捆绑第三方包。按验证环境的包元数据记录直接依赖和关键测试依赖

|发行包|上游|许可标识|
|---|---|---|
|FastAPI|fastapi/fastapi|MIT|
|Pydantic|pydantic/pydantic|MIT|
|Uvicorn|Kludex/uvicorn|BSD-3-Clause|
|Starlette|Kludex/starlette|BSD-3-Clause|
|HTTPX2|pydantic/httpx2|BSD-3-Clause|
|NumPy|numpy.org|BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0|

历史研究参考 shuxiachai/qwen3-lora-extraction、codebyj857/SchemaExtract 和 LoRA 论文。历史实验使用 Qwen/Qwen3-0.6B 与 BAAI/bge-small-zh-v1.5，依赖 PyTorch CPU、Transformers 和 NumPy。此处仅报告实验和脱敏指标，不随包提供参考仓库文件、外部数据集、模型、适配器、模型缓存或训练入口。安装这些可选工具也无法单独复建全部历史实验。
