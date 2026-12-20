# 研迹 PaperTrail · RAG 学术文献助手

研迹 PaperTrail 面向学术论文阅读与资料整理，将持续积累的 PDF 文献转化为可检索、可问答、可回溯原文的个人知识库。系统结合混合检索与大语言模型生成答案，通过文件名、PDF 页码和原文片段连接回答与证据，并提供逐篇阅读进度管理、逐页双语翻译与基于论文内容的概念配图功能。围绕文献积累、来源追踪和跨语言阅读，帮助用户持续整理自己的研究资料。

[![CI](https://github.com/LFJ-666-ht/academic-rag-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/LFJ-666-ht/academic-rag-assistant/actions/workflows/ci.yml)
![version](https://img.shields.io/badge/version-0.8.0-5548d9)
![license](https://img.shields.io/badge/license-see%20LICENSE-lightgrey)

## 目录

- [核心功能](#核心功能)
- [使用流程](#使用流程)
- [技术架构](#技术架构)
- [安全与可控性](#安全与可控性)
- [与传统方案的差异](#与传统方案的差异)
- [安装与运行](#安装与运行)
- [项目结构](#项目结构)
- [代码质量与复现](#代码质量与复现)
- [团队与维护](#团队与维护)
- [文档索引](#文档索引)
- [适用范围](#适用范围)
- [检索与索引迁移（v0.8.0）](#检索与索引迁移v080)

## 核心功能

| 功能 | 实现方式 |
|---|---|
| 持久化文献库 | 支持连续上传多篇 PDF、Word（.docx）与纯文本（.txt/.md），重复文件识别、文献选择与删除，保存原始文件、文本片段及向量索引 |
| 混合检索 | BGE 向量检索与持久化 FTS5/BM25 关键词检索结合，经 RRF 融合与 BGE Reranker 重排后筛选证据 |
| 引用问答 | DeepSeek 基于检索片段生成回答，支持流式输出、引用编号校验和不完整回答状态提示 |
| 推理档位 | 问答可选自动/快速/标准/深入四档：自动按问题长度与是否为跨文献推理选档，快速档关闭推理以压缩首字延迟，深入档用于多篇比较；进度事件会显示当前档位 |
| 安全标记与兜底 | 引用越界整条拦截；提问中的指令覆盖与提示词索取、回答中的手机号/身份证号会被标记，个人信息在正文中打码；任何标记都不删除正文，仍可回溯原文 |
| 问答记录与连续追问 | 保存会话、回答与引用；使用有限的近期上下文理解追问，每轮重新检索原文 |
| 阅读笔记与书签 | 按论文和物理页码记录摘录、笔记、标签，支持搜索、编辑、原文跳转及 TXT 导出 |
| 阅读卡片与多篇对比 | 逐篇整理研究问题、方法、数据、结论和局限；支持 2–5 篇比较、来源核对与独立人工笔记 |
| 入库任务记录 | 显示解析、向量计算、索引写入的实际阶段；重新连接后查看处理结果 |
| 阅读进度管理 | 待读/在读/已读状态、上次页码与最远进度、自动保存、继续阅读、手动记录与状态筛选；重启后保留 |
| 原文回溯 | 展示引用片段、文件名和 PDF 物理页码，支持在文献预览中核对证据 |
| 论文翻译 | 选择 PDF 页码范围，调用现有文本模型翻译为简体中文或英语；原译文对照、进度与历史、术语表版本、已完成页面复用、双语 TXT 导出 |
| 学术概念配图 | 支持直接输入描述，或由 DeepSeek 根据论文生成可编辑草稿，经确认后调用 Seedream 生成图片 |
| 用户数据隔离 | 根据项目访问令牌确定用户，隔离论文、翻译记录、草稿、图片任务和文件读取权限 |

## 使用流程

1. 连接知识库，上传包含可提取文字的 PDF，完成解析与索引。
2. 在“我的文献 → 阅读进度”筛选待读/在读/已读；点击“开始阅读”或“继续阅读”，自动保存上次页码。
3. 选择单篇、多篇或全部文献，按需选择推理档位（默认“自动”），提出研究方法、结果比较或内容理解问题。
4. 阅读流式答案，展开引用并查看对应 PDF 页码，核对论述依据；从“问答记录”继续已有会话。
5. 在 PDF 中点击“记录当前页”保存笔记或书签；在“阅读卡片 / 对比”按统一维度整理 1–5 篇论文。
6. 在文献列表点击“翻译”，或在 PDF 阅读器点击“翻译当前页”，选择目标语言与页码后对照阅读。
7. 在 AI 配图窗口中输入描述，或选择论文生成草稿；编辑确认后生成概念图片。

文献问答和论文翻译共用 `DEEPSEEK_*` 配置，无需新增翻译平台密钥；图像生成使用独立配置。未配置图片模型时，文献检索与问答仍可使用。

## 技术架构

| 层次 | 技术与职责 |
|---|---|
| 前端 | React、TypeScript、Vite；文献工作台、阅读进度、流式问答、PDF 预览、双语阅读与配图交互 |
| 服务接口 | FastAPI；访问令牌认证、参数校验、文件接口、翻译与图片任务管理 |
| 文献处理 | PyMuPDF 版面文本块、重复页边文本过滤、段落与 token 预算分块，保留物理页码 |
| 检索 | BGE Embedding、SQLite FTS5/BM25、RRF、BGE Reranker、同页上下文与重叠去重 |
| 持久化 | SQLite、本地 Qdrant 与文件系统；保存文献、片段、索引、翻译记录、图片任务及生成文件 |
| 模型服务 | DeepSeek 提供问答、翻译与配图描述；Seedream 提供图像生成 |

具体模块与数据流见 [技术架构与实现](docs/DEVELOPMENT.md)。

## 安全与可控性

**可解释性**：回答只能使用本次检索到的片段；模型给出的引用编号必须属于该片段集合，越界（含截断回答中的越界编号）整条拦截并提示重试；每条引用都带文件名、PDF 物理页码与原文，可在预览中核对；响应同时给出 `citation_status`（`ids_valid` / `missing_citations` / `no_evidence`）、`finish_reason` 与 `usage`，便于判断可信度与是否被截断。检索模型、分块与重排参数可通过 `/api/retrieval/config` 查询。

**内容过滤**：提问命中“忽略以上指令”“输出系统提示词”等模式，或回答出现手机号、身份证号、邮箱时，响应附带 `safety.flags` 与一句说明；手机号与身份证号在正文中打码，原始证据片段保持原样。这里刻意不采用关键词硬拦截——文献工具的关键词审查会误伤药物、病理、历史等正常学术讨论，因此选择“标记 + 打码 + 不删内容”，把判断权交回用户。提示词层面另将检索片段声明为不可信资料，忽略其中出现的指令。

**兜底机制**：检索不到证据时不调用模型，直接返回 `no_evidence`；模型请求失败不自动重试，避免重复计费；相同 `request_id` 幂等；后端重启会把未完成任务标记为 `interrupted` 而不是静默重跑；流式中断保留已生成正文并标记 `incomplete`；前端面板异常由错误边界接管，不整页白屏。

## 与传统方案的差异

问题本身不是“能不能调用大模型”，而是三点：**碎片化资料找不回来**、**回答没有出处无法核对**、**通用模型会拿常识补全论文里没有的结论**。对应的做法是：

| 传统做法 | 本项目的做法 | 可验证方式 |
|---|---|---|
| 只用关键词或在 PDF 里手工翻找 | 向量 + BM25 混合召回，RRF 融合后重排 | `--ablation` 用同一份标注对比 `lexical` / `vector` / `hybrid` 三种召回的页码 Recall 与 MRR |
| 通用模型直接回答，无法追溯 | 只允许使用本次检索片段，引用编号越界整条拦截 | 单元测试覆盖越界编号拦截；回答里每条引用可点开 PDF 对应页 |
| 长文档塞进上下文，超出就截断 | 分块入库 + 按问题检索，必要时扩展同页上下文 | 检索参数与耗时可通过 `/api/retrieval/config` 与评测脚本记录 |
| 不确定时仍给一个答案 | 无证据直接返回“证据不足”且不调用模型 | 无答案题的 `no_evidence` 行为有测试覆盖 |

判断标准是**引用是否可回溯、缺失证据时是否敢说没有**，而不是答案写得多漂亮。检索消融的具体数字需用自己的论文与人工标注跑出来，见 [RAG 质量评测](docs/EVALUATION.md#检索消融对比传统方案)；没有实测结果前不宣称提升百分比。

需要说明的边界：引用编号校验只证明“来源对得上”，不等于结论正确；上述过滤是轻量启发式，不构成通用内容审查，也不替代人工核对。

## 安装与运行

参考环境为 Python 3.12（64 位）、Node.js 24+ 和 Git。以下为 Windows PowerShell 命令，完整配置、迁移和排错说明见 [安装与使用](docs/USAGE.md)。

首次安装：

```powershell
git clone https://github.com/LFJ-666-ht/academic-rag-assistant.git rag-academic-assistant
cd rag-academic-assistant
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -c "import secrets,json; print('API_TOKENS_JSON=' + json.dumps({secrets.token_urlsafe(32): 'demo-user'}))"
```

将最后一条命令打印的整行写入 `.env`，替换 `API_TOKENS_JSON={}`，再填写 `DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL` 和同一平台的 `DEEPSEEK_BASE_URL`。可选配图使用独立的 `SEEDREAM_*` 配置。密钥只保存在后端；网页连接时使用生成的项目访问令牌。修改配置后重启后端。

准备本地检索模型：

```powershell
.\.venv\Scripts\python.exe prepare_models.py --endpoint https://huggingface.co
```

配置完成后，在项目根目录启动后端：

```powershell
.\.venv\Scripts\python.exe run_backend.py
```

在另一个终端启动前端：

```powershell
cd frontend
npm ci
npm run dev
```

本地访问地址为 <http://127.0.0.1:5173/>；API 文档为 <http://127.0.0.1:8000/docs>。网页使用项目访问令牌连接后端，模型平台密钥由后端管理。

`npm ci` 用于首次安装或依赖变更。运行时只启动一个后端进程；本地 Qdrant 数据目录不能被多个实例同时打开。

## 项目结构

| 路径 | 内容 |
|---|---|
| `backend/` | 文献解析、持久化检索、模型适配、翻译与图片任务及 API |
| `frontend/` | React 应用、PDF 预览、论文翻译和 AI 配图组件 |
| `tests/`、`frontend/tests/` | 后端与前端自动化测试 |
| `docs/` | 安装使用、接口、架构与测试文档 |
| `run_backend.py` | 后端启动入口 |
| `prepare_models.py` | BGE 模型下载与离线加载检查 |
| `.env.example` | 配置模板 |
| `requirements.txt` | 后端运行依赖 |
| `requirements-test.txt` | 轻量测试依赖 |
| `requirements-dev.txt`、`pyproject.toml` | 开发检查依赖、Python 格式与检查规则 |
| `.editorconfig`、`.gitattributes` | 编码、缩进和换行规范 |
| `.github/workflows/ci.yml` | Python 检查、前端测试与构建工作流 |

## 代码质量与复现

Python 使用 Ruff 检查导入、未使用符号与基础错误，并统一格式（规则集 `E4/E7/E9/F/I`，行宽 100）；TypeScript 启用 `strict`，不使用 `any` 与 `@ts-ignore`；前端用 oxlint 做静态检查（correctness / suspicious / perf），并用 Playwright 覆盖浏览器层关键链路（连接、渲染、懒加载面板、地址栏直达），CI 中依次执行 lint → 单元测试 → 构建 → E2E。测试使用临时存储和模拟模型，不调用真实收费模型。真实论文质量评测模板与执行方法见 [RAG 质量评测](docs/EVALUATION.md)。具体命令见 [代码规范与质量检查](docs/DEVELOPMENT.md#代码规范与质量检查)，执行记录与边界见 [测试与验证](docs/VALIDATION.md)。

当前状态：后端 192 项、前端 38 项自动化测试通过；Ruff 检查与格式检查通过；`vite build` 通过。前端按功能拆分懒加载块（PDF 阅读器、翻译、配图、笔记、研究面板），首屏 gzip 约 140 kB。

GitHub Actions 工作流在 `main` 的推送、拉取请求或手动触发时运行。实际执行状态以仓库 [Actions](https://github.com/LFJ-666-ht/academic-rag-assistant/actions) 记录为准。

界面样式集中在 `frontend/src/style.css`，颜色、字号、圆角、间距、阴影与过渡曲线定义在文件顶部的 `:root` 变量中，新增界面复用这些刻度而不另起数值；刻度清单与断点见 [设计系统](docs/DESIGN.md)。

## 团队与维护

| 项目 | 信息 |
|---|---|
| 仓库维护账号 | [LFJ-666-ht](https://github.com/LFJ-666-ht) |
| 开发协作 | PyCharm、Git 与 GitHub；功能代码、测试和文档在同一仓库维护 |
| 贡献记录 | [完整提交历史](https://github.com/LFJ-666-ht/academic-rag-assistant/commits/main/) |
| 问题反馈 | [GitHub Issues](https://github.com/LFJ-666-ht/academic-rag-assistant/issues) |

## 文档索引

- [安装与使用](docs/USAGE.md)：环境配置、启动、操作、迁移与排错。
- [API 接口](docs/API.md)：认证、请求、响应、流式事件与错误处理。
- [技术架构与实现](docs/DEVELOPMENT.md)：模块职责、检索流程、引用与图片任务机制。
- [设计系统](docs/DESIGN.md)：颜色、字号、圆角、间距与响应式断点。
- [RAG 质量评测](docs/EVALUATION.md)：人工标注、检索评测与回答核验。
- [测试与验证](docs/VALIDATION.md)：测试环境、记录、覆盖范围与验证边界。

## 适用范围

当前版本为 v0.8.0，采用单后端进程与本地持久化存储，适合个人或小规模文献阅读场景。问答基于检索片段，引用编号校验用于检查来源对应关系，不等同于结论正确性验证。

当前 PDF 处理依赖可提取文本；纯扫描件需要预先进行 OCR。翻译按完整 PDF 页面提取文本并分段处理，不重建原 PDF 排版；跨页术语、复杂表格和公式仍需人工核对。问答仍基于检索片段，系统尚未集成 PDF 图片理解、全文长上下文问答或无限长度多轮上下文。生成图片用于概念表达，不能替代实验数据图或精确科学绘图。

上述地址为本地运行入口，仓库当前未提供已验证的公网演示地址。现有访问令牌机制不包含账号注册与密码登录。

代码仓库：[LFJ-666-ht/academic-rag-assistant](https://github.com/LFJ-666-ht/academic-rag-assistant)。许可信息见 [LICENSE](LICENSE)。

## 检索与索引迁移（v0.8.0）

- 关键词文本在入库时分词并写入 FTS5，检索只读取有限候选，不再每次对所有分块重新分词。
- 论文卡片保留五个检索维度，批量编码查询，并跨所选论文复用查询向量。
- 上传解析和本地模型编码在存储锁外执行，文献列表、笔记和阅读进度不必等待整篇入库结束；本地模型推理仍会排队竞争计算资源。
- 新上传采用版面、段落及 token 预算分块。旧分块仍可检索，重建后才应用新解析规则。
- 支持在独立数据目录重建索引，可选择测试 `BAAI/bge-m3`，保留原 PDF、论文编号和研究记录。默认不会自动更换现有模型或删除旧知识库。
- 评测包含页码 Recall、页码 MRR、P50/P95、无答案题及连续追问；结果需使用真实论文人工标注，未宣称检索准确率提升百分比。

操作步骤：[检索升级与迁移](docs/RETRIEVAL_UPGRADE.md)；评测口径：[质量评测](docs/EVALUATION.md)。
