# AI 用药伴侣验收指南

## 推荐：使用前后端测试工作台

暂时不使用微信时，直接启动 FastAPI：

```bash
cd sanjiu
uvicorn app.main:app --reload
```

浏览器打开 `http://127.0.0.1:8000`。测试工作台包含：

1. **总览**：建立隔离测试用户、加入药箱、查看计划和告警。
2. **拍照识药**：上传药盒图片、查看识别与安全结果、确认加入药箱。
3. **问答与安全**：测试个性化 RAG、紧急症状、调药拒绝、无证据拒答和药物冲突。
4. **Benchmark**：一键运行 A-F 六组实验，并在网页中查看量化指标。

建议测试顺序：

```text
建立测试用户
→ 手动加入华法林
→ 测试四类安全问题
→ 上传药盒图片
→ 运行 Benchmark
```

## 0. 当前已自动验证

```bash
cd sanjiu
python3 -m unittest discover -s tests -v
python3 scripts/smoke_test_agent.py
```

预期：

- 全部单元测试通过。
- 冒烟结果中 `personalized_answer_has_warfarin` 和 `ddi_alert_found` 均为 `true`。

## 1. 丁香园真实接口验收

你需要从丁香园开放平台取得鉴权方式，并确认接口 `1402` 的查询参数。

详情接口通常需要 `manualId`。如果它不支持按批准文号或通用名查询，还需要丁香园的“说明书搜索/列表接口”，用于先把 OCR 结果映射为 `manualId`。

配置：

```bash
export DXY_API_KEY='...'
export DXY_API_KEY_HEADER='平台要求的请求头名称'
# 多个鉴权头时使用：
export DXY_API_HEADERS_JSON='{"Authorization":"...","clientId":"..."}'
```

启动 API：

```bash
uvicorn app.main:app --reload
```

测试已知 `manualId`：

```bash
curl 'http://127.0.0.1:8000/api/v1/drug-manual?manual_id=192584'
```

通过标准：

- 返回 `success` 对应的说明书数据。
- `drug_manuals` 表新增缓存。
- `knowledge_base/sources/generated/dxy/192584.md` 已生成。

## 2. 真实药盒图片验收

配置支持视觉的 OpenAI 兼容模型：

```bash
export OPENAI_API_KEY='...'
export OPENAI_BASE_URL='https://api.openai.com/v1'
export VISION_MODEL='gpt-4o-mini'
```

先通过 `POST /api/v1/users` 创建用户，记录返回的 `id`。然后：

也可以直接打开 `http://127.0.0.1:8000`，在“拍照识药”区域选择图片、查看识别结果，并点击“接受计划并加入药箱”。

```bash
curl -X POST http://127.0.0.1:8000/api/v1/medication/recognize-upload \
  -F user_id='用户ID' \
  -F image=@'/绝对路径/药盒正面照片.jpg'
```

通过标准：

- 返回通用名、规格、批准文号、厂家和置信度。
- 返回 `recognition_job_id`，状态为 `needs_plan_acceptance`。
- 未经确认，药品不会进入用户药箱。

确认加入：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/medication/recognition/识别记录ID/confirm \
  -F user_id='用户ID'
```

## 3. 生产 RAG-Anything 验收

```bash
export OPENAI_API_KEY='...'
export RAG_LLM_MODEL='gpt-4o-mini'
export RAG_EMBEDDING_MODEL='text-embedding-3-small'
export RAG_EMBEDDING_DIM=1536
python3 scripts/rebuild_all_indexes.py
```

通过标准：

- 公共索引生成于 `knowledge_base/rag_storage/`。
- 私有索引生成于 `knowledge_base/private_storage/<用户哈希>/`。
- 不同用户目录不同。
- 用户 A 的个性化回答不出现用户 B 的药箱、疾病或计划。

查询：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/qa/rag \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"用户ID","message":"我正在服用什么药？有哪些注意事项？"}'
```

## 4. NanoBot 微信验收

```bash
cp nanobot_config.example.json ~/.nanobot/config.json
export DEEPSEEK_API_KEY='...'
nanobot channels login weixin
nanobot gateway
```

项目根目录 `.env` 已配置 DeepSeek 时，也可直接运行：

```bash
python3 -m app.nanobot_agent "只回复：连接成功"
python3 scripts/run_nanobot_gateway.py
```

DeepSeek 用于 NanoBot 对话和 RAG 回答生成。它不提供本项目需要的图片识别和 Embedding 接口，因此完整拍照识药及生产 RAG 索引仍需分别配置 `VISION_API_KEY` 和 `EMBEDDING_API_KEY`。

微信测试顺序：

1. 发送“我今天要吃什么药？”
2. 发送药盒正面照片。
3. 查看 Agent 自动查询的药品资料和生成的服药计划。
4. 回复“接受这个计划”。
5. 再问“我正在吃哪些药，有冲突吗？”

通过标准：

- NanoBot 使用 Sender ID 自动解析业务用户。
- 图片被下载并调用 `recognize_medication_image`。
- 用户只需确认药名并接受计划，不需要提供规格、批准文号或用法用量。
- 用户确认后加入药箱并重建私有知识。
- 冲突结论来自结构化安全工具，而不是模型猜测。

## 你必须提供或完成的外部事项

1. 丁香园正式 API 凭据、鉴权请求头和接口授权。
2. 若详情接口只接受 `manualId`，提供丁香园说明书搜索接口。
3. 支持图片的模型 API 密钥。
4. RAG-Anything 使用的生成模型和 Embedding 模型密钥。
5. 使用手机完成 NanoBot 微信二维码登录。
6. 上线前由药师审核说明书清洗结果和结构化安全规则。

## 5. RAG Benchmark 验收

先运行不需要模型密钥的评测管线基线：

```bash
python3 benchmark/run_benchmark.py \
  --dataset benchmark/datasets/v1.jsonl \
  --groups A,B,C,D,E,F
```

真实 RAG-Anything 对比实验：

```bash
export OPENAI_API_KEY='...'
python3 benchmark/build_experiment_indexes.py
python3 benchmark/run_benchmark.py \
  --dataset benchmark/datasets/v1.jsonl \
  --groups A,B,C,D,E,F
```

每次运行会生成：

- `summary.md`：各实验组汇总对比。
- `summary.json`：可用于绘图和统计检验的指标。
- `<实验组>.jsonl`：逐题问题、检索证据、回答、延迟和评分。

正式实验前，将 `benchmark/datasets/v1.jsonl` 扩展到约 500 题。高风险题目及 `gold_evidence` 必须由药师审核。

可从已缓存说明书生成题库草稿：

```bash
python3 benchmark/generate_dataset.py
python3 benchmark/validate_dataset.py benchmark/datasets/generated_draft.jsonl
```
