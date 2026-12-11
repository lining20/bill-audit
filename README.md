# 财务单据智能风险审核系统

> 将报销单、付款申请单和发票凭证转换为可解释、可追溯的风险结论。模型负责把图片读成结构化字段，判断由确定性规则引擎完成，每条结论都能对应到原图中的具体字段。

一套可运行的全栈演示系统，基于 FastAPI、PostgreSQL 和 Vue 3，覆盖建单、凭证上传、视觉解析、规则评估、人工复核、报告归档的完整链路。

---

## 目录

- [这个系统解决什么问题](#这个系统解决什么问题)
- [界面预览](#界面预览)
- [演示身份](#演示身份)
- [快速开始](#快速开始)
- [功能清单](#功能清单)
- [技术栈](#技术栈)
- [整体架构](#整体架构)
- [目录结构](#目录结构)
- [规则引擎](#规则引擎)
- [测试与演示数据](#测试与演示数据)
- [API 概览](#api-概览)
- [已知限制](#已知限制)
- [文档索引](#文档索引)
- [说明](#说明)

---

## 这个系统解决什么问题

传统费用审核依赖人工翻阅单据：金额是否一致、发票是否重复报销、住宿是否超标、供应商是否失信，都靠经验和眼力判断，而且结论难以复盘。

系统把这项工作拆成两部分：

| 环节 | 执行方 | 产出 |
|---|---|---|
| 把图片变成字段 | 多模态大模型（视觉抽取） | `VoucherField`：字段名、值、归一化 bbox 和置信度 |
| 判断有没有风险 | 10 条确定性规则（纯 Python） | `RuleResult`：等级、结论文案和证据链 `evidence_refs` |

这样拆分的目的很直接：财务结论必须能回答「凭什么判为高风险」。规则确定后可以复现；模型只负责读图，出错最多是字段偏差，不会自行给出风险判定。

---

## 界面预览

截图来自 `tests/reset_demo.py --mode ready` 生成的演示数据。

### 单据台账（申请人视角）

![单据台账-申请人](docs/images/01-documents-applicant.png)

支持按编号、类型、部门、金额、风险和状态筛选。右上角可切换四个演示身份。

### 单据台账（管理员视角）

![单据台账-管理员](docs/images/02-documents-admin.png)

管理员可以看到「批量导入」和「新建单据」，左侧菜单按角色显隐。

### 风控总览

![风控总览](docs/images/03-dashboard.png)

指标卡、风险分布、高频风险 TOP、金额分布、待办任务和近期动态在同一页展示。

### 审核工作台

![审核工作台](docs/images/04-review-workbench.png)

三栏布局：单据详情、原始凭证与 OCR 字段、风险诊断与处置。点击风险项可定位并高亮原图中的证据位置。

---

## 演示身份

顶栏右上角提供四个演示身份。切换后菜单和按钮按角色显隐，操作人写入审计轨迹和单据快照。

| 身份 | 角色 | 可见菜单 | 落地页 |
|---|---|---|---|
| 张三 | 申请人（销售部） | 单据台账 | `/documents` |
| 陈静 | 财务初审（财务部） | 大盘、台账、工作台、报告 | `/review` |
| 赵敏 | 财务主管（财务部） | 大盘、台账、工作台、报告 | `/dashboard` |
| 周涛 | 系统管理员（信息部） | 大盘、台账、规则配置、健康 | `/rules` |

注意：这不是鉴权机制。身份信息只在前端表达，`actor` 由请求方自行上报，后端不做校验。它能防止误操作，不能防止冒充。生产环境需要补充登录、token 和角色校验，方案和边界见 `note/需求分档与开发计划.md` 7.9 节。

---

## 快速开始

### 前置要求

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | ≥ 3.13 | 项目 `requires-python` 要求 |
| PostgreSQL | ≥ 14（开发用 17.12） | 需要一个空库，启动时自动建表 |
| Node.js | ≥ 18 | 前端构建 |
| 模型 API | OpenAI 兼容接口 | 可选；不配置时凭证解析降级为 Fixture，无法识别真实图片 |

### 1. 安装依赖

```bash
# 后端（建议先建虚拟环境）
python3 -m venv .venv
.venv/bin/pip install fastapi "uvicorn[standard]" pydantic pydantic-settings sqlalchemy alembic psycopg[binary] python-dotenv python-multipart httpx openai pytest reportlab openpyxl jinja2 pillow

# 前端
npm --prefix frontend install
```

Windows 下把 `.venv/bin/pip` 换成 `.venv\Scripts\pip.exe`。

也可以执行 `pip install -e ".[docs]"`（`pyproject.toml` 已配置）。如果可编辑安装出现包发现问题，直接安装依赖并用 `PYTHONPATH` 指定项目根目录，功能一致。

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 PostgreSQL 连接信息和模型 API Key
```

| 变量 | 必填 | 说明 |
|---|---|---|
| `POSTGRES_HOST` | 是 | 数据库主机 |
| `POSTGRES_PORT` | 是 | 端口，默认 5432 |
| `POSTGRES_USER` | 是 | 用户名 |
| `POSTGRES_PASSWORD` | 是 | 密码 |
| `POSTGRES_DB` | 是 | 库名，建议 `bill_audit` |
| `STUDIO_MODEL_KEY` | 否 | 模型 API Key，缺失时凭证解析降级为 Fixture |
| `STUDIO_MODEL_URL` | 否 | OpenAI 兼容 `base_url` |
| `STUDIO_MODEL` | 否 | 模型名，默认 `deepseek-flash` |

`.env` 已在 `.gitignore` 中，不会提交。仓库中只保留 `.env.example` 模板。

### 3. 启动后端

```bash
cd bill_audit
PYTHONPATH=. .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动时自动执行 `Base.metadata.create_all()` 并补齐默认阈值配置，不需要手动建表或执行迁移。看到 `Application startup complete` 表示启动成功，接口文档地址为 <http://127.0.0.1:8000/docs>。

注意：`PYTHONPATH=.` 不能省略。项目未做可编辑安装，`app` 包不在 site-packages 中。从其他目录启动或注册为系统服务时，将 `PYTHONPATH` 设为项目根目录的绝对路径。

### 4. 启动前端

```bash
npm --prefix frontend run dev -- --host 127.0.0.1
```

打开 <http://127.0.0.1:5173>。默认身份为张三（申请人），落地页是单据台账。

### 5. 灌入演示数据

```bash
PYTHONPATH=. .venv/bin/python tests/reset_demo.py --mode ready
```

执行后会得到四张处于不同阶段的单据，包含高风险、待复核和已归档场景。

| mode | 效果 |
|---|---|
| `ready` | 4 张单据、凭证、规则结果和一份已归档报告，开箱可演示 |
| `fresh` | 只保留 4 张单据骨架，规则结果与报告清空 |
| `bare` | 只保留单据，用于从零跑端到端剧本 |

---

## 功能清单

| 模块 | 能力 |
|---|---|
| **单据台账** | 增删改查、明细行管理、状态机流转（草稿→已提交→审核中→通过/退回/驳回）、CSV 批量导入（脏数据逐行报错不中断）、版本快照与字段级 diff |
| **凭证识别** | 上传 PNG/JPG/PDF、调用多模态模型按 20 个字段的白名单抽取、像素 bbox 转为归一化坐标、原图锚点高亮、以图生单预填与人工核对 |
| **规则引擎** | 10 条规则（金额 4 条、标准 2 条、风险 3 条、完整性 1 条）、综合评级、证据链、规则版本号、幂等重评并保留人工标记 |
| **审核工作台** | 三栏协同：左侧单据字段、中间原图锚点联动、右侧规则结果与批注；支持逐条确认、忽略、退回补充、驳回和终审通过 |
| **报告中心** | 一键生成风险报告（PDF、Excel、HTML 三种格式同源渲染）、SHA-256 指纹归档、按单据查询审计轨迹 |
| **风控总览** | 指标卡、风险分布（五档）、高频风险排行、金额分布、待办任务和近期动态 |
| **规则配置** | 阈值在线调整（市价容差、查重窗口、大额线）、费用标准库、市场基准价、供应商名录 CRUD、审批流节点和配置变更审计 |
| **身份切换（演示）** | 4 个角色视角，菜单与按钮按角色显隐，操作人写入审计与快照 |

---

## 技术栈

**后端**

- Python 3.13、FastAPI、Pydantic v2、SQLAlchemy 2.0、psycopg 3
- PostgreSQL 17
- 报告导出：reportlab（PDF）、openpyxl（Excel）、Jinja2（HTML），三者共用同一个 `build_report()`
- 视觉抽取：`openai` SDK 对接 OpenAI 兼容接口，默认 DeepSeek `deepseek-flash`

**前端**

- Vue 3、Vite 6、Element Plus、Pinia、vue-router、axios、ECharts 5

---

## 整体架构

```mermaid
flowchart LR
    U["浏览器<br/>Vue 3 + Element Plus"] -->|"/api/* 代理"| API["FastAPI<br/>app/main.py"]

    API --> DOC["单据服务<br/>状态机 / 快照"]
    API --> VCH["凭证服务<br/>上传 / 解析"]
    API --> RUL["规则服务<br/>评估 / 证据链"]
    API --> REV["复核服务<br/>工作台 / 决策"]
    API --> RPT["报告服务<br/>PDF / Excel / HTML"]
    API --> CFG["配置服务<br/>阈值 / 三库"]

    VCH --> LLM["多模态模型<br/>deepseek-flash"]
    VCH --> FIX["Fixture 降级<br/>fixtures/*.json"]
    RUL --> ENGINE["规则引擎<br/>10 条规则 + 评级"]
    RPT --> SNAP["快照指纹<br/>SHA-256"]

    DOC --> PG[("PostgreSQL<br/>bill_audit")]
    RUL --> PG
    REV --> PG
    RPT --> PG
    CFG --> PG
```

一次审核的调用链：

```mermaid
sequenceDiagram
    participant A as 申请人
    participant S as 系统
    participant M as 多模态模型
    participant R as 规则引擎
    participant F as 财务复核

    A->>S: 建单 + 上传发票图片
    S->>M: 图片 + 字段白名单提示词
    M-->>S: JSON（字段 + bbox）
    S->>S: 白名单过滤 / 坐标归一化 / 落库
    A->>S: 提交单据
    S->>R: 触发评估
    R->>R: 10 条规则逐条计算
    R-->>S: 结果 + 综合评级 + 证据链
    F->>S: 工作台复核（锚点看图 / 批注 / 决策）
    S->>S: 归档报告 + 写审计轨迹
```

---

## 目录结构

```text
bill_audit/
├── app/
│   ├── main.py                 # 应用入口：建表自举、挂载路由
│   ├── config.py               # Pydantic Settings 读取 .env
│   ├── api/                    # 路由层，负责参数校验与异常映射
│   │   ├── documents.py        # 单据 CRUD / 明细 / 状态流转
│   │   ├── document_enhance.py # 批量导入 / 快照 / diff
│   │   ├── vouchers.py         # 上传 / 解析 / 以图生单
│   │   ├── rules.py            # 规则评估 / 结果查询
│   │   ├── reviews.py          # 工作台 / 批注 / 决策 / 审计
│   │   ├── reports.py          # 生成 / 预览 / 下载
│   │   ├── dashboard.py        # 风控总览聚合
│   │   ├── config.py           # 阈值 / 三库 / 变更审计
│   │   └── health.py           # 健康检查（应用 / 数据库 / 配置）
│   ├── db/
│   │   ├── base.py             # engine / SessionLocal / Base
│   │   └── models.py           # 13 张表
│   ├── rules/
│   │   ├── engine.py           # 注册表、RuleContext、评级、版本
│   │   ├── amount_rules.py     # 金额一致性 4 条
│   │   ├── risk_rules.py       # 标准与风险 3 条、市价 1 条
│   │   └── integrity_rules.py  # 完整性 1 条（凭证缺失 → 未核对）
│   ├── schemas/                # Pydantic 出入参
│   └── services/               # 业务逻辑（规则、报告、复核、快照、LLM 适配）
├── frontend/
│   └── src/
│       ├── views/              # 台账 / 详情 / 工作台 / 队列 / 报告 / 大盘 / 配置 / 健康
│       ├── components/         # 凭证面板、锚点查看器、规则结果面板、单据抽屉
│       ├── stores/identity.js  # 演示身份切换
│       └── api/                # 按领域拆分的 axios 封装
├── docs/
│   └── images/                 # README 中的界面截图
├── note/
│   ├── 需求分档与开发计划.md    # 需求分档、阶段排期、逐阶段交付记录
│   ├── 数据字典.md             # 13 张表的字段说明
│   └── 演示手册.md             # 现场演示脚本与话术
├── tests/                      # 分阶段流程测试、两套端到端演示回放、数据重置
├── fixtures/                   # 视觉解析降级用的固定响应，保证演示确定性
├── samples/bills/              # 7 张测试票据图片，覆盖各类风险场景
├── uploads/                    # 上传原图，运行期生成，已 gitignore
└── reports/                    # 导出的报告，运行期生成，已 gitignore
```

---

## 规则引擎

规则以装饰器注册，输入为 `RuleContext`（单据、明细、凭证字段和配置），输出为 `RuleResult`（等级、结论文案、证据和处置建议）。

| 编号 | 规则 | 判定依据 | 命中等级 |
|---|---|---|---|
| `AMT_DOC_VS_INVOICE` | 申报金额 vs 发票价税合计（多张求和） | 偏离 >5% 中度，否则提示 | 中度 / 提示 |
| `AMT_ITEMS_VS_TOTAL` | 明细合计 vs 单据总额 | 差 0.01 元即不符 | 中度 |
| `AMT_CONTRACT_PAYMENT` | 申请金额 vs 合同金额 × 付款比例 | 超出本阶段应付 | **严重** |
| `AMT_BATCH_DEDUP` | 批次内收款账号或单笔金额重复 | 重复出现 | 中度 |
| `STD_TRAVEL_LIMIT` | 住宿、交通、补贴 vs 费用标准库 | 超标 >50% 严重，否则中度 | 严重 / 中度 |
| `STD_MARKET_PRICE` | 明细单价 vs 市场基准价区间 | 超出容差（默认 ±20%，可配） | 中度 / 提示 |
| `DUP_INVOICE` | 发票代码与号码跨单据查重 | 命中其他单据即一票多报（窗口默认 90 天，可配） | **严重** |
| `ANOMALY_PATTERN` | 连号发票、非工作日大额、拆单 | 大额线默认 5,000（可配） | 中度 |
| `SUPPLIER_RISK` | 供应商名录经营异常、失信、账号变更 | 命中任一严重标签 | **严重** |
| `DOC_VOUCHER_MISSING` | 未附凭证，或凭证未解析出价税合计 | 金额类规则无法执行 | 提示 → 评级 `unverified` |

综合评级采用固定规则，不是打分：

```text
任一 severe                        → high
无 severe，中度 ≥ 2                → medium
无 severe，中度 = 1                → low
无实质命中，但缺凭证 / 缺金额      → unverified（未核对）
仅提示                             → low
无任何结果                         → none
```

`unverified` 仅在没有实质命中时生效。已查出供应商失信的单据仍为 `high`；完整性提示作为独立记录保留，不会相互遮挡。

设计要点：

- **证据链**：`evidence_refs` 保存 `VoucherField.id`，点击结论会跳到原图对应位置并高亮。
- **单条规则容错**：规则抛异常时只记录一条「规则执行异常」，不影响其余规则执行。
- **阈值可配置**：三项阈值存放在 `rule_configs` 表，配置页修改后下一次评估立即生效，变更写入审计。

---

## 测试与演示数据

所有测试脚本通过真实 HTTP 请求访问后端，不直接调用函数，覆盖前端可使用的路径。

```bash
# 端到端演示回放（推荐先跑）
PYTHONPATH=. .venv/bin/python tests/demo_scenario1.py   # 场景一：市场部大额技术服务费
PYTHONPATH=. .venv/bin/python tests/demo_scenario2.py   # 场景二：重复发票与阈值动态生效

# 分阶段流程测试
PYTHONPATH=. .venv/bin/python tests/test_s1_flow.py     # 台账与状态机
PYTHONPATH=. .venv/bin/python tests/test_s2_flow.py     # 凭证解析与锚点
PYTHONPATH=. .venv/bin/python tests/test_s3_flow.py     # 规则引擎
PYTHONPATH=. .venv/bin/python tests/test_s4_flow.py     # 复核工作台
PYTHONPATH=. .venv/bin/python tests/test_s5_flow.py     # 报告与审计
PYTHONPATH=. .venv/bin/python tests/test_risk_unverified.py  # 未核对评级
```

最近一次全量回归结果：

| 脚本 | 结果 |
|---|---|
| `test_s2_flow` | 19/19 |
| `test_s3_flow` | 23/23 |
| `test_s4_flow` | 39/39 |
| `test_s5_flow` | 42/42 |
| `test_risk_unverified` | 15/15 |
| `demo_scenario1` | 41/41 |
| `demo_scenario2` | 46/46 |

注意：`demo_scenario1.py` 执行完后会把数据库重置为 `bare` 终态。现场演示前需要重新执行 `reset_demo.py --mode ready`。

### 自备测试票据

```bash
PYTHONPATH=. .venv/bin/python tests/make_test_bills.py
```

脚本使用 Pillow 和系统中文字体生成 7 张 PNG 到 `samples/bills/`，每张包含不同的测试点：

| 文件 | 测试点 |
|---|---|
| `01_增值税专用发票_技术服务费_320000.png` | 常规大额、发票号 `12345678` |
| `02_增值税专用发票_连号_158000.png` | 连号发票（`12345679`） |
| `03_增值税普通发票_餐饮_4800.png` | 小额业务招待 |
| `04_差旅费报销单_住宿超标.png` | 住宿 1,200/晚，超过费用标准 |
| `05_对公付款申请单_580000.png` | 大额整数，含协议编号 `HT-2026-1108` |
| `06_市场推广服务协议_付款条款.png` | 合同金额与 40% 付款比例 |
| `07_重复发票_同号不同额_350000.png` | 与 01 同号不同额，触发重复与金额不符 |

这些票据会走真实模型调用，消耗额度且结果存在不确定性。文件名刻意不含「合同」，否则会被识别为固定 Fixture，测不到模型。

---

## API 概览

完整交互式文档：<http://127.0.0.1:8000/docs>

| 分组 | 端点 |
|---|---|
| 健康检查 | `GET /health`、`/health/db`、`/health/config` |
| 单据 | `GET/POST /documents`、`GET/PUT /documents/{id}`、`POST /documents/{id}/actions` |
| 明细 | `POST /documents/{id}/items`、`PUT/DELETE /documents/{id}/items/{item_id}` |
| 台账增强 | `POST /documents/batch-import`、`GET /documents/{id}/snapshots`、`GET /documents/{id}/diff` |
| 凭证 | `POST /vouchers/upload`、`POST /vouchers/{id}/parse`、`GET /vouchers/document/{doc_id}`、`POST /vouchers/prefill` |
| 规则 | `POST /rules/evaluate/{doc_id}`、`GET /rules/results/{doc_id}` |
| 复核 | `GET /reviews/{doc_id}/workbench`、`POST /reviews/{doc_id}/comments`、`POST /reviews/{doc_id}/decision`、`GET /reviews/{doc_id}/audit` |
| 报告 | `POST /reports/generate/{doc_id}`、`GET /reports`、`/{id}/preview`、`/{id}/pdf`、`/{id}/excel` |
| 大盘 | `GET /dashboard/summary` |
| 配置 | `GET /config/overview`、`GET/PUT /config/rules/{key}`、`GET /config/audit`、`GET/POST/PUT/DELETE /config/{kind}` |

`{kind}` 取值为 `standards`（费用标准）、`prices`（市场基准价）或 `suppliers`（供应商名录）。

---

## 已知限制

| 项 | 现状 | 影响 |
|---|---|---|
| **无鉴权** | 无登录、无 token、无角色校验 | 演示形态，生产需补方案 B |
| **不验发票真伪** | 只做票面自洽与跨单查重，未接税务查验平台 | 「无风险」不等于「发票是真的」 |
| **数电票查重会漏** | 20 位号码没有 `invoice_code`，`DUP_INVOICE` 会跳过 | 待修，约 20 分钟 |
| **PDF 凭证不解析** | 合同和 PDF 类走固定 Fixture | 接入真实 PDF 解析需要版面分析 |
| **报告字体依赖系统** | PDF 使用 macOS `STHeiti Medium.ttc` | Linux 部署需要替换字体路径 |
| **演示数据不可用于生产** | `tests/reset_demo.py` 会清空业务表 | 仅限演示库使用 |

后续工作包括：登录鉴权（方案 B）、发票验真适配器（mock、manual、api 三种实现）、数电票 XML/OFD 原件验签，以及前端代码分割以消除 chunk 体积告警。

---

## 文档索引

| 文档 | 内容 |
|---|---|
| [`note/需求分档与开发计划.md`](note/需求分档与开发计划.md) | 需求 P0/P1/P2 分档、S0~S8 阶段排期、逐阶段交付记录、验收对照表 |
| [`note/数据字典.md`](note/数据字典.md) | 13 张表的字段、类型、索引与枚举含义 |
| [`note/演示手册.md`](note/演示手册.md) | 现场演示顺序、脚本、话术与常见问答 |

仓库上传前确认 `.env` 未加入提交列表，且 `uploads/`、`reports/`、`.venv/`、`node_modules/`、`.workbuddy/` 已被忽略，然后按常规 `git add`、`git commit`、`git push` 操作即可。仓库中的 Mermaid 图可由 GitHub、GitLab、语雀、Typora 直接渲染；不支持 Mermaid 的平台会显示为代码块，不影响阅读。

---

## 说明

本项目用于演示和学习，未附带开源许可证。仓库中的单据、发票、供应商和人名均为虚构测试数据，`samples/bills/` 下的票据图片由脚本生成，不具备法律效力。
