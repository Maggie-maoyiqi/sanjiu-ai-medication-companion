# DDL 前最小交付清单

## 当前可直接演示

- FastAPI 前后端工作台：用户、药箱、计划、服药确认和告警。
- 文字模拟 OCR 识药：标准药品匹配、DDI 安全检测。
- 个性化私有知识：用户药箱和服药计划按用户隔离。
- 安全路由：紧急症状转介 120、拒绝调药、无证据拒答。
- A-F 六组 Benchmark：输出 Coverage、Recall@5、拒答和安全指标。
- NanoBot + MCP 已连接个人微信，支持文字、图片和主动服药提醒。

## 当前必须如实说明的限制

- 已接入阿里云高精版 OCR，可读取真实药盒文字；用户只需确认药名并接受系统生成的计划。
- 已配置硅基流动 `BAAI/bge-m3` Embedding；构建索引后可运行真实 RAG-Anything 检索。
- 未配置丁香园凭据时，使用缓存样例和开发知识库；正式说明书查询不可用。
- 当前 Benchmark 只有 7 道开发题，100% 仅代表流程通过，不代表医学准确率。

## 外部 API 优先级

1. **丁香园说明书搜索接口**：详情接口只接受 `manualId`，需要搜索接口将 OCR 药名或批准文号映射为 `manualId`。
2. **丁香园生产授权确认**：正式上线前确认调用配额、商用许可与鉴权方式。
3. **可选多模态视觉模型**：用于 OCR 结果融合与复杂包装理解；不影响当前真实图片文字识别。

腾讯 OCR 目前只有适配边界和环境变量，尚未实现真实调用。DDL 前不建议临时接入；使用支持图片的多模态模型即可完成拍照识药演示。

## 三分钟演示顺序

1. 总览：建立王叔叔，手动加入华法林。
2. 拍照识药：使用“无视觉 API 演示”识别阿司匹林，展示与华法林的 DDI 告警。
3. 问答与安全：依次点击紧急症状、调药请求、无证据问题。
4. Benchmark：加载最近结果，说明 E 组加入结构化安全规则后安全召回达到 100%。

## 启动与验收

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

打开 `http://127.0.0.1:8000`。

```bash
python3 -m unittest discover -s tests -v
python3 scripts/smoke_test_agent.py
python3 benchmark/run_benchmark.py --dataset benchmark/datasets/v1.jsonl --groups A,B,C,D,E,F
```
