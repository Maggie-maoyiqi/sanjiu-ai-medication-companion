# 华润三九 AI 用药伴侣 MVP

根据产品技术规格 v2.0 实现的可运行 MVP。Agent 使用 [HKUDS/nanobot](https://github.com/HKUDS/nanobot)，知识问答使用 [HKUDS/RAG-Anything](https://github.com/HKUDS/RAG-Anything)。覆盖药品识别、电子药箱、结构化安全检测、服药计划、提醒日志、服药确认、医嘱录入、问答、家人监护、副作用追踪和库存预警。Phase 2 电商、PDF、HIS 和血压血糖联动未包含。

> 本项目为课程/产品原型，不构成诊断或处方建议，不能替代医生和药师。

## 架构与交互

```text
微信用户
  → NanoBot Weixin Channel
  → 小九 Agent（nanobot_workspace）
  → MCP 用药工具（app/mcp_server.py）
  → FastAPI 业务服务 / RAG-Anything / 结构化安全规则
  → 药箱、服药计划与主动微信提醒
```

添加药品时，用户只需发送药名或药盒图片。系统负责查询规格、批准文号和说明书用法用量，生成计划后仅询问用户是否接受。

## 功能状态

| 功能 | 状态 |
|---|---|
| NanoBot 个人微信文字/图片接入 | 已完成 |
| 药盒 OCR 与药名识别 | 已完成，使用阿里云 OCR |
| 丁香园说明书详情查询与缓存 | 已完成；任意药品自动匹配仍需说明书搜索接口 |
| 自动生成计划、确认服药、主动微信提醒 | 已完成 |
| RAG-Anything 公共知识与用户私有知识 | 已完成 |
| DDI、安全路由、紧急转介 | 已完成 |
| 前后端工作台与 Benchmark | 已完成 |
| 公众号/服务号官方生产接入 | 待申请微信官方资质后实现 |

## 本地快速启动

要求：Python 3.11 或 3.12。推荐使用虚拟环境。

```bash
git clone <你的仓库地址>
cd sanjiu
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

打开 `http://127.0.0.1:8000` 使用演示页面，`http://127.0.0.1:8000/docs` 查看 API。

当前演示页面已升级为完整前后端测试工作台，可直接测试用户药箱、图片识药、个性化 RAG、安全路由和 Benchmark，无需连接微信。

运行测试：

```bash
python3 -m unittest discover -s tests -v
python3 scripts/smoke_test_agent.py
```

Docker 仅启动 API 与调度器：

```bash
docker compose up --build
```

## 环境变量

复制 `.env.example` 为 `.env`，至少配置：

```dotenv
# NanoBot 对话模型
DEEPSEEK_API_KEY=你的DeepSeek密钥
DEEPSEEK_BASE_URL=https://api.deepseek.com

# 真实药盒 OCR
ALIYUN_OCR_APPCODE=你的阿里云市场AppCode

# RAG-Anything Embedding
EMBEDDING_API_KEY=你的硅基流动密钥
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
RAG_EMBEDDING_MODEL=BAAI/bge-m3
RAG_EMBEDDING_DIM=1024

# 丁香园开放平台，按账号实际鉴权方式填写
DXY_API_KEY=
DXY_API_KEY_HEADER=X-API-Key
DXY_API_HEADERS_JSON={}
```

`.env`、微信登录状态、数据库、用户图片、会话记录和私有索引均已加入 `.gitignore`，不得提交到 GitHub。

## 药品知识库在哪里

- 原始知识文档：`knowledge_base/sources/`
- 已审核生产资料：`knowledge_base/sources/verified/`
- 开发演示资料：`knowledge_base/sources/demo/`
- RAG-Anything 图谱/向量索引：`knowledge_base/rag_storage/`
- MinerU 解析结果：`knowledge_base/parser_output/`
- 结构化安全规则：当前在业务数据库的 `drug_interactions`、`drug_disease_contraindications`、`drug_food_interactions` 表中

首次构建 RAG-Anything 索引：

```bash
export OPENAI_API_KEY=...
python3 scripts/build_knowledge_base.py knowledge_base/sources/verified
```

没有模型密钥时，系统会使用本地文档关键词检索作为开发降级方案；这不是完整 RAG-Anything 索引。

项目支持使用硅基流动生成 Embedding：

```bash
export EMBEDDING_API_KEY=你的硅基流动密钥
export EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
export RAG_EMBEDDING_MODEL=BAAI/bge-m3
export RAG_EMBEDDING_DIM=1024
```

### 丁香园说明书 API

项目已接入接口 `1402`。由于丁香园鉴权方式和具体查询参数需要以你的开放平台账号文档为准，均可通过环境变量配置：

```bash
export DXY_API_KEY=你的密钥
export DXY_API_KEY_HEADER=X-API-Key
# 若平台要求多个请求头：
export DXY_API_HEADERS_JSON='{"Authorization":"Bearer ...","X-Client-Id":"..."}'
```

查询后原始 JSON 会缓存到 `drug_manuals` 表，转换后的 RAG 文档生成于 `knowledge_base/sources/generated/dxy/`。

接口 `1402` 是说明书详情接口，且 `manualId` 为必填参数。拍照识药若要自动查询任意药品，还需要丁香园说明书搜索接口，将 OCR 得到的药名或批准文号转换为 `manualId`。

## 部署 NanoBot 到个人微信

项目通过 NanoBot Workspace + MCP 工具接入业务能力：

- Workspace：`nanobot_workspace/`
- NanoBot 配置示例：`nanobot_config.example.json`
- MCP 工具服务：`app/mcp_server.py`
- Python SDK 入口：`app/nanobot_agent.py`

### 1. 安装与配置

```bash
git clone <你的仓库地址>
cd sanjiu
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，至少填写 `DEEPSEEK_API_KEY`。真实拍照识药还需填写 `ALIYUN_OCR_APPCODE`。

配置文件 [nanobot_config.example.json](nanobot_config.example.json) 已完成以下连接：

- 启用 NanoBot `weixin` channel。
- 加载 `nanobot_workspace/` 中的小九 Agent 规则。
- 通过 stdio MCP 启动 `app.mcp_server` 并注册用药工具。

### 2. 验证文字 Agent

```bash
python3 -m app.nanobot_agent "二甲双胍什么时候服用？"
```

### 3. 扫码登录微信

必须在项目根目录执行，并使用项目配置：

```bash
nanobot channels login weixin --config nanobot_config.example.json
```

终端会输出登录二维码链接。使用手机微信确认登录，成功后本地生成 `weixin/account.json`。该文件包含登录状态，已被 Git 忽略，不得分享。

### 4. 启动三个服务

```bash
# 终端 1：前后端与 API
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# 终端 2：NanoBot 微信 Gateway
python3 scripts/run_nanobot_gateway.py

# 终端 3：主动服药提醒调度器
python3 -m app.scheduler
```

健康检查：

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:18790/health
```

### 5. 微信验收流程

1. 发送：`你好，请回复连接成功`
2. 发送：`帮我添加阿司匹林`
3. 查看系统自动生成的服药计划，回复：`接受这个计划`
4. 发送：`我今天的服药计划`
5. 发送药盒照片，验证 OCR、说明书查询和安全检测。
6. 将计划时间设置为临近时间，保持调度器运行，验证主动微信提醒与 `reminded_at`。

如果微信发送后没有回复，检查：

- `http://127.0.0.1:18790/health` 是否正常。
- Gateway 日志是否出现 `MCP server 'medication-companion': connected`。
- `.env` 中的 DeepSeek 密钥是否有效。
- `nanobot_config.example.json` 的 `allowFrom` 是否允许当前用户。空数组会静默丢弃消息。
- 微信登录是否过期；必要时使用 `--force` 重新扫码。

```bash
nanobot channels login weixin --force --config nanobot_config.example.json
```

### 6. 生产部署说明

个人微信 `weixin` channel 适合演示与内部测试。正式面向用户部署时，应申请微信公众号/服务号，使用 `/api/v1/wechat/webhook` 实现官方签名校验、消息加解密和模板/订阅消息推送，并将调度器部署为受进程管理器或 Kubernetes 管理的长期服务。

开发配置使用 `allowFrom: ["*"]`。生产环境必须改成指定用户 ID 白名单。

## 如何验收

完整分阶段步骤与通过标准见 [TESTING.md](TESTING.md)。

RAG 对比实验、题库生成和指标说明见 [benchmark/README.md](benchmark/README.md)。当前离线评测管线基线见 [benchmark/OFFLINE_BASELINE.md](benchmark/OFFLINE_BASELINE.md)。

无需真实密钥的离线验收：

```bash
python3 -m unittest discover -s tests -v
python3 scripts/smoke_test_agent.py
```

真实图片 API 验收：

```bash
uvicorn app.main:app --reload

curl -X POST http://127.0.0.1:8000/api/v1/medication/recognize-upload \
  -F user_id=你的用户ID \
  -F image=@/绝对路径/药盒照片.jpg
```

生产 RAG-Anything 索引验收：

```bash
export OPENAI_API_KEY=...
python3 scripts/rebuild_all_indexes.py
```

然后检查：

1. `knowledge_base/rag_storage/` 已生成公共索引。
2. `knowledge_base/private_storage/` 下每位用户拥有不同哈希目录。
3. `POST /api/v1/qa/rag` 能回答公共说明书问题，并正确提及当前用户药箱和计划。
4. 使用用户 A 查询时不得出现用户 B 的药品或计划。

## 实现边界

- 默认使用 SQLite，业务表和接口按 PostgreSQL 迁移友好方式组织；生产环境应迁移到托管 PostgreSQL，并使用正式 migration 工具。
- 内置少量经结构化整理的演示药品和相互作用数据，仅用于产品演示，不可作为临床数据库。上线前必须采购并接入有商用授权、经药师审校的药品知识库。
- `app/providers.py` 定义了 OCR、ASR 和消息推送适配边界；NanoBot 通过原生微信 channel 和 MCP 工具连接业务服务。
- RAG-Anything 只负责知识文档解析、图谱/向量检索和回答生成；DDI、禁忌和过敏结论仍由结构化安全规则产生。
- 安全检测来自确定性结构化规则；模型只可辅助识别、提取和表述，不可直接生成禁忌结论。
- 医嘱识别结果必须经用户确认后才会加入药箱。
- 严重症状不会建议用户自行停药；胸痛、呼吸困难、意识异常等场景明确引导拨打 120。

## 主要接口

完整接口见 `/docs`。微信接入可将公众号消息归一化后发送到 `POST /api/v1/wechat/webhook`。定时任务进程每分钟生成当日计划并标记逾期记录，也可由外部 CronJob 调用 `POST /internal/jobs/run`。

主动微信提醒由独立调度器执行：

```bash
python3 -m app.scheduler
```

它每分钟查找真实微信用户中已到时间、仍待确认且尚未提醒的任务，合并同一时段药品后主动发送，并在发送成功后写入 `medication_logs.reminded_at`。

## 上线前必做

1. 接入经授权药品知识库，并建立药师审核与版本追踪。
2. 将 SQLite 替换为 PostgreSQL，将单进程调度替换为带分布式锁的任务系统。
3. 实现微信签名校验、消息加解密、JWT/RBAC、审计日志、幂等键和隐私授权撤回。
4. 完成等保、个人信息保护、医疗器械属性评估、渗透测试和灾备演练。
5. 建立人工药师升级通道、模型评测集和安全事件响应流程。
