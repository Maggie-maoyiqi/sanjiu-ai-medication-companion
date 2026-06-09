# 项目提交信息

## 项目名称

小九 AI 用药伴侣：基于 NanoBot 与 RAG-Anything 的微信用药管理 Agent

## 一句话介绍

面向中老年慢病患者的微信用药 Agent，支持拍照识药、药品说明书检索、个性化用药计划、主动提醒、安全检测和服药确认。

## 项目简介

项目基于 HKUDS/NanoBot 构建微信对话 Agent，通过 MCP 调用 FastAPI 业务工具；使用阿里云 OCR 读取药盒文字，结合丁香园说明书 API 补充药品资料并自动生成服药计划；使用 HKUDS/RAG-Anything 构建公共药品知识与用户私有用药知识索引。高风险场景采用结构化规则处理，支持 DDI 检测、紧急症状转介、拒绝自行调药和无证据拒答。

## 核心功能

- 微信文字与图片对话，支持按药名或药盒照片添加药品。
- 自动查询规格、批准文号、厂家和说明书用法用量。
- 用户接受计划后生成每日服药任务，并主动发送微信提醒。
- RAG-Anything 公共知识检索与用户级私有知识隔离。
- 药物相互作用、疾病禁忌、过敏与食物风险检测。
- 前后端测试工作台与 A-F 六组 RAG Benchmark。

## 技术栈

Python、FastAPI、NanoBot、MCP、RAG-Anything、LightRAG、DeepSeek、硅基流动 BGE-M3、阿里云 OCR、丁香园药品说明书 API、SQLite、Docker。

## 量化结果

当前 7 题开发集上，`RAG-Anything + 私有知识 + 结构化安全规则` 实验组取得：

- Coverage：100%
- Recall@5：100%
- DDI 安全召回：100%
- 紧急症状转介：100%
- 调药请求拒绝：100%
- 无证据拒答：100%
- 危险建议率：0%

以上结果用于验证工程流程，不代表正式临床准确率；正式上线需要扩展测试集并由药师审核。

## 创新点

1. NanoBot 负责微信消息接入，业务能力通过 MCP 解耦为可测试工具。
2. RAG-Anything 同时处理公共药品资料与按用户隔离的私有药箱、计划信息。
3. 将生成式问答与确定性安全规则分离，降低高风险回答依赖模型猜测的问题。
4. 建立检索、回答和安全三层 Benchmark，能够区分知识缺失、检索失败和生成错误。

## GitHub 简介

```text
WeChat medication companion agent built with NanoBot, MCP and RAG-Anything. Supports medicine OCR, personalized schedules, proactive reminders and safety checks.
```

## 推荐标签

`nanobot` `rag-anything` `mcp` `fastapi` `wechat-bot` `healthcare-ai` `rag` `ocr`
