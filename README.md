# 智能数据分析师多智能体系统

**Plan-and-Solve × ReAct 驱动的端到端数据分析 Agent**

从一份 CSV / Excel 和一句自然语言需求，自动完成数据探查、质量诊断、清洗、统计分析、图表生成与 Markdown 报告撰写。

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-OpenAI--compatible-10A37F)
![Paradigm](https://img.shields.io/badge/paradigm-Plan--and--Solve%20%2B%20ReAct-6C5CE7)
![Status](https://img.shields.io/badge/status-prototype-yellow)

> 让规划负责“想清楚做什么”，让 ReAct 负责“每一步怎么做”；数值交给工具，结论交给报告。

## 项目简介

面对一份陌生的表格和一句分析需求，传统流程往往需要分析师反复写 SQL / Python：先看字段、再查缺失、清洗数据、选图表、算指标，最后整理成报告。

本项目把这条链路抽象成一个多智能体协作系统：

- **PlanAgent**：先通过工具探查数据结构与质量，再把用户目标拆解为 3—5 个有序子任务；
- **AnalysisAgent**：逐个执行子任务，在 ReAct 循环中按需调用真实工具，返回结构化发现；
- **ReportAgent**：汇总全部任务结果、质量报告与图表清单，撰写六章节 Markdown 报告；
- **ToolRegistry**：统一管理 6 类数据分析工具，所有调用返回标准 JSON。

系统采用 **Plan-and-Solve 作为外层编排、ReAct 作为内层推理循环**。外层负责长程任务的分解与顺序，内层负责单步的工具选择、观测反馈与结果收敛。清洗任务完成后，主流程会把后续任务自动切换到清洗后的数据文件；已有任务的发现摘要也会传递给后续 AnalysisAgent。

项目内置 2024 年区域销售示例数据，配置模型 API 后可复现完整流水线。

## 项目速览

| 维度 | 说明 |
| --- | --- |
| 项目定位 | 自然语言驱动的数据分析 Agent 原型 |
| 核心范式 | Plan-and-Solve 全局规划 + ReAct 工具推理 |
| 输入 | CSV / Excel 数据文件 + 分析目标 |
| 输出 | 任务计划、清洗数据、任务级结论、PNG / ECharts 图表、Markdown 报告、运行日志 |
| 模型接口 | 任意兼容 OpenAI Chat Completions 的服务 |
| 实现方式 | 原生 Python 实现，未依赖 LangChain / AutoGen 等 Agent 框架 |

## 效果预览

<p align="center">
  <img src="docs/images/region_sales.png" alt="各区域销售额汇总" width="52%" />
  <img src="docs/images/category_share.png" alt="各品类销售额贡献占比" width="36%" />
</p>

<p align="center"><i>示例数据上由系统自动生成的区域销售对比与品类贡献图。实际运行会同时输出 Matplotlib PNG 与 ECharts 交互 HTML。</i></p>


**外层：Plan-and-Solve**

1. **Plan**：PlanAgent 先调用 `data_loader` / `data_quality` 了解真实数据，再输出包含 `data_summary` 和 `tasks` 的 JSON，落盘为 `plan.json`。
2. **Analysis**：主流程按顺序为每个任务创建一个 AnalysisAgent。每个任务默认最多执行 8 步，调用清洗、统计、相关性和绘图工具，将结果写入 `analysis_results.json`。
3. **Report**：ReportAgent 接收用户目标、数据概况、质量报告、全部任务结果与图表清单，直接生成 Markdown 报告。

**内层：ReAct**

每次工具调用遵循统一文本协议。模型输出 `Action` 和合法 JSON 形式的 `Action Input`，代码执行工具后把结果作为 `Observation` 回填，直到模型返回 `Final Answer`。如果某一步出错，错误结果也会作为新的 Observation 回到模型，让它尝试换字段或简化方案，而不是直接中断整条流水线。

```text
Thought: 先确认清洗后数据的字段与类型。
Action: data_loader
Action Input: {"file_path": "outputs/cleaned_data.csv"}
Observation: {"success": true, "data": {...}}

Thought: 字段确认完成，开始生成区域销售对比图。
Action: chart_generator
Action Input: {"file_path": "outputs/cleaned_data.csv", "chart_type": "bar", "x": "region", "y": "sales_amount", "agg": "sum"}
Observation: {"success": true, "data": {"png_path": "outputs/charts/chart_1_bar.png", ...}}

Final Answer: {"task_id": "T2", "status": "success", ...}
```

## 工具与能力

所有工具继承 `BaseTool`，通过 `name`、`description`、`parameters`（JSON Schema）向模型声明能力，统一返回：

```json
{"success": true, "data": {}, "error": null}
```

| 工具 | 职责 | 主要能力 |
| --- | --- | --- |
| `data_loader` | 数据读取与结构探查 | CSV 多编码自动尝试、Excel 读取、字段类型、缺失 / 唯一值、样例与前 5 行 |
| `data_quality` | 数据质量诊断 | 缺失统计、重复行、IQR 异常值、常量列、疑似类型问题 |
| `data_cleaner` | 自动清洗 | 去重、缺失策略（`auto` / `drop` / `fill`）、类型转换、异常值截断或删除、输出清洗 CSV |
| `data_statistics` | 描述性统计 | 数值列统计量、类别列 Top 值频次、日期范围 |
| `correlation_analysis` | 相关性分析 | Pearson / Spearman 相关系数矩阵、强相关字段对与文字摘要 |
| `chart_generator` | 图表生成 | line / bar / pie / scatter / histogram / box，同时输出 PNG 和 ECharts HTML |

工具层承担确定性计算，模型只负责选择工具、组织参数、串联步骤和总结结论。当前实现不让模型直接生成并执行任意 Python 代码。

## 技术栈

| 层次 | 技术 / 组件 |
| --- | --- |
| 语言与运行 | Python 3.10+ |
| Agent 编排 | 原生 ReAct 循环、Plan-and-Solve 流水线、ToolRegistry |
| 模型接入 | OpenAI Python SDK（兼容 Chat Completions） |
| 数据处理 | pandas、numpy、openpyxl |
| 可视化 | matplotlib、ECharts 5 |
| 输出与配置 | Markdown、JSON、python-dotenv |

## 快速开始

### 环境要求

- Python 3.10+
- 一个兼容 OpenAI Chat Completions 的模型服务 API Key

### 安装

下载完打开就行了

pip install -r requirements.txt
```

### 配置模型

在main.py中填写：

```dotenv
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

将这三个值替换为你实际使用的模型服务配置即可。

### 生成示例数据

```bash
python scripts/make_sample_data.py
```

脚本会生成 `data/sample_sales.csv`：包含 180 条 2024 年基础订单，并注入 3 条重复记录、销售额 / 利润 / 客户年龄缺失值、一个极端销售额，用于验证质量诊断和清洗流程。原始文件共 183 行，字段如下：

`order_id`、`date`、`region`、`product_category`、`sales_amount`、`quantity`、`profit`、`customer_age`

### 运行分析

```bash
python main.py \
  --input data/sample_sales.csv \
  --goal "分析 2024 年各区域销售趋势、品类贡献结构，以及销售额与利润的关系"
```

以 PowerShell 为例，将命令写成一行：

```powershell
python main.py --input data/sample_sales.csv --goal "分析 2024 年各区域销售趋势、品类贡献结构，以及销售额与利润的关系"
```

终端会依次打印 `[1/3] PlanAgent`、`[2/3] AnalysisAgent`、`[3/3] ReportAgent` 的执行进度。运行耗时取决于模型响应速度与任务数量。

### 常见问题

- **PNG 图表中文显示为方框**：系统会尝试匹配 SimHei、Microsoft YaHei、PingFang SC、Noto Sans CJK 等字体，但需要操作系统实际安装。建议安装其中任意一款中文字体。
- **ECharts HTML 打开没有图形**：HTML 通过 CDN 引入 `echarts@5.4.3`，请确认本机可以访问该 CDN；离线环境可改为本地加载。
- **模型返回非 JSON 内容**：系统会做 JSON 抽取和兜底处理，但复杂任务仍可能出现解析失败，详见“已知限制”。

## 项目结构

```text
.
├── main.py                     # 命令行入口、主流程与 AnalysisState
├── agent_core.py               # ReAct 循环、响应解析、JSON 抽取
├── llm_client.py               # OpenAI 兼容客户端、重试与超时
├── config.py                   # 环境变量默认配置
├── requirements.txt
├── .env.example                # 环境变量示例
├── .gitignore
├── agents/
│   ├── prompts.py              # Plan / Analysis / Report 提示词
│   ├── plan_agent.py           # 规划与数据探查
│   ├── analysis_agent.py       # 单任务 ReAct 执行
│   └── report_agent.py         # 报告生成
├── tools/
│   ├── base.py                 # 工具基类、数据读取与序列化
│   ├── registry.py             # 工具注册、参数校验与异常捕获
│   ├── data_loader.py
│   ├── data_quality.py
│   ├── data_cleaner.py
│   ├── data_statistics.py
│   ├── correlation_analysis.py
│   └── chart_generator.py
├── scripts/
│   └── make_sample_data.py     # 示例数据生成脚本
├── docs/
│   └── images/                 # README 展示图
└── outputs/                    # 运行产物（运行时生成，不提交）
```

## 输出工件

一次完整运行会在 `outputs/` 下产生：

| 文件 | 内容 |
| --- | --- |
| `plan.json` | 数据概览、任务拆解结果、每个任务的目标与工具建议 |
| `analysis_results.json` | 各任务的 `findings`、`metrics`、图表路径、清洗后路径 |
| `cleaned_data.csv` | 清洗后的数据集，后续分析任务使用该文件 |
| `charts/*.png` | Matplotlib 静态图，适合嵌入报告 |
| `charts/*.html` | ECharts 交互图，可单独在浏览器打开 |
| `report.md` | 六章节中文分析报告 |
| `run_log.json` | 每个 ReAct 步骤的思考摘要、动作、参数、观测摘要与 token 用量 |

`run_log.json` 是可追溯性的核心产物。例如，一条分析日志大致如下：

```json
{
  "agent": "AnalysisAgent-T1",
  "step": 2,
  "thought": "诊断完成，执行清洗：删除重复行、中位数填充缺失、对销售额与利润做 IQR 截断。",
  "action": "data_cleaner",
  "action_input": {
    "file_path": "data/sample_sales.csv",
    "missing_strategy": "auto",
    "outlier_strategy": "clip"
  },
  "observation_summary": "{\"success\": true, \"data\": {\"rows_before\": 183, ...}}",
  "llm_usage": {"prompt_tokens": 1978, "completion_tokens": 261}
}
```

## 工程设计亮点

- **规划与执行解耦**：先产出显式计划，再分任务执行。计划文件独立落盘，便于检查任务覆盖范围、定位失败环节和后续扩展重试逻辑。
- **生成式模型与确定性计算分工**：模型决定“分析什么、调用哪个工具”，pandas / numpy 负责计算，避免让大模型直接口算数值。
- **原生 ReAct 容错闭环**：支持从代码块或混合文本中抽取 JSON；非法 `Action Input`、缺失参数、工具异常会转为 Observation 回传给模型；达到最大步数时强制输出 Final Answer。
- **失败隔离**：单个 AnalysisAgent 异常不会中断整条流水线，失败任务会被记录到结果中，报告阶段仍可继续生成。
- **上下文成本控制**：Observation 超过 4000 字符会截断，避免长工具输出挤占上下文；后续任务只接收前序任务的发现摘要与问题上下文。
- **状态协同**：`cleaned_path` 会更新 `current_path`，使后续任务默认使用清洗后的数据；任务之间的上下文传递由 `AnalysisState` 统一维护。
- **可插拔工具层**：新增工具只需实现 `BaseTool` 并在 `create_registry()` 中注册，无需修改 Agent 循环。
- **双引擎可视化**：同一份聚合结果同时生成 PNG 和 ECharts HTML；PNG 用于报告嵌入，HTML 保留交互查看能力。
- **模型服务解耦**：通过 OpenAI 兼容接口接入不同厂商模型，模型地址、名称和 Key 均由环境变量控制。
- **保留模型调用痕迹**：客户端支持指数退避重试与超时，并记录 token 用量；每次 ReAct 决策都会进入运行日志。

## 已知限制

当前仍是一个原型系统，定位为技术验证与作品展示，仍有以下边界：

1. **结构化输出稳定性依赖模型能力**：复杂任务可能生成不符合预期 schema 的 JSON，导致该任务失败或降级。当前通过 JSON 抽取、默认计划和单任务失败隔离处理，尚未引入 JSON Schema 强校验和自动修复重试。
2. **报告事实性仍需人工复核**：报告由 LLM 汇总生成，可能出现图表引用不准确、口径不一致或过度概括。当前主要依赖提示词约束和工具结果注入，缺少独立的事实校验层。
3. **分析深度有限**：暂不支持多表关联、SQLite / 数据库查询、时间字段（月 / 周）派生、回归建模和预测分析；图表聚合能力主要集中在常见的分组统计。
4. **交互与产品化能力有限**：目前是命令行工具，没有 Web 界面、REST API、流式输出和人工确认节点。
5. **生产级安全能力未补齐**：工具仅做参数校验与异常捕获，未实现文件路径沙箱、资源限制和权限隔离，不适合直接暴露为多租户在线服务。
6. **缺少自动化测试与量化评测**：目前主要依赖端到端案例验证，尚未建立工具单测、Agent 轨迹评测和报告质量评测集。

## 后续改进

- 为工具参数和 Agent 输出增加 JSON Schema 校验、自动修复与有限次重试。
- 增加报告事实校验：核对引用图表是否存在、关键数字是否与 `analysis_results.json` 一致。
- 支持日期派生字段（月 / 周 / 季度）、多维度交叉分析和更丰富的聚合方式。
- 补充单元测试与端到端回归测试，构建任务成功率、图表可用率、报告引用准确率等评测指标。
- 增加 Web UI 与 API，支持任务进度流式展示、图表在线预览和人工确认。
- 引入文件 / 命令执行沙箱，扩展多文件对比与数据库分析能力。
