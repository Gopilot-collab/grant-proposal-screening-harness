# Grant-Proposal Screening Harness（基金申请书形式审查 Harness）

配套论文《Validated Strictness vs. Accumulated Noise: When Recursive Agent Improvement Transfers and When It Backfires》的开源工件：一个 13k 行的 LLM agent 递归改进框架（harness2）+ 一套基金申请书形式审查规则库 + 版本化金标 + 全部评测/裁决工具。

## 出于课题保密要求

- 本仓库**不包含任何申报书原文**：原始 PDF、`proposal_text.txt`、`appendix_text.txt` 均不随仓库发布（**data on request**，联系方式见论文）。
- 任务数据已完全匿名化：样本 ID 为 `doc01`–`doc20`，不含申请人姓名、单位、项目编号；全文不出现具体基金类型。
- 所有 API key 均不在仓库中（框架通过环境变量读取密钥，见 `harness2/.env.example`）。

## 仓库结构

```
├─ screen.py                  统一入口：PDF + 大模型 + API key 一键 49 条规则
│                             审查；--export-task 导出 harness2 任务目录
├─ audit2_0/                  自建基金申请书审核流水线（audit2.0）：49 条规则的
│                             6 模块化审查（preprocess/pipeline/postprocess），
│                             Web UI + API，批量评测 runner；密钥经 .env 注入
│                             （仓库不含 .env，模板见 .env.example）
├─ harness2/                  13k 行框架：求解器执行、递归改进谱系（seq/agg）、
│                             库管理、judge 判分、盲选选择器（论文 §3.2）
│   ├─ harness2/              核心 Python 包
│   ├─ docs/                  BENCHMARKS / EXPERIMENTS / SETUP 文档
│   ├─ scripts/               安装与基准运行脚本
│   ├─ tests/                 测试
│   └─ third_party/           基准 runner 与补丁
├─ rules/
│   ├─ RULES.txt              49 条形式审查规则（脱敏版，规则权威源）
│   └─ TASK_INSTRUCTIONS.txt  求解器任务说明（脱敏版）
├─ rubrics/                   20 份任务的 RUBRICS（匿名化，逐条金标判定与权重）
├─ gold/                      版本化金标（匿名化）
│   ├─ gold_labels_v3_anon.csv   原始单标注者标注（980 条）
│   ├─ gold_labels_v4_anon.csv   + test4 争议 14 条裁决回填
│   ├─ gold_labels_v5_anon.csv   + 训练集争议裁决（保守口径）
│   └─ gold_labels_v6_anon.csv   + test4 残余争议 20 条回填（test4 争议全部裁决完毕）
├─ tools/
│   └─ check_rules_sync.py    规则一致性守护（rules/ ⇄ audit2_0 prompt，CI 可用）
├─ scripts_evaluation/        论文评测协议的脚本化实现（见下）
└─ README.md
```

## scripts_evaluation/ — 论文评测协议的脚本

| 脚本组 | 内容 | 论文对应 |
|---|---|---|
| `gold_audit_worklist.py` | 争议池挖掘：从 base 与改进轮的判定分歧圈定争议条目（无需金标） | §5.1 步骤 1 |
| `make_gold_v4/v5/v6.py` | 金标版本链构建：裁决结果并入金标并标记修订来源 | §5.1 步骤 3 |
| `recalc_v4/v5/v6.py`、`final_summary.py` | 各金标版本下的精度重算（FP/FN 分离） | §4.1–4.3 |
| `judge_test4.py` | RUBRICS judge 判分入口 | §3.3 |
| `test4_rule_diff.py` | 判定集合关系与韦恩图（S ⊆ A 证据） | §4.3 |
| `consistency_metrics.py` | 三票一致性与多数票口径 | §4.3 |
| `verify_evidence.py` | 证据真实率核验（引用原文与 PDF 逐字比对） | 图 8② |
| `make_blind_iaa.py` | 盲判 IAA 工作单生成（74 争议 + 126 分层对照） | §6 |
| `gen_residual_page.py` | 交互式裁决台生成（证据展开、实时重算） | §5.1 |
| `make_figs*.py` | 论文全部图表的复算脚本 | 图 1–9 |

注：脚本中的数据路径为 `<REPO_ROOT>` / `<RESULTS_ROOT>` 占位，运行前按本地环境调整；`grant_audit`/`grant_pkg` 对应论文中的任务域与数据包。

## 使用方式

### 快速开始：审你自己的申报书（3 行命令）

提交**申报书 PDF + 大模型提供商 provider + API key** 即可，无需手工渲染文本、无需建任务目录：

```bash
cd audit2_0 && uv sync && cd ..          # 安装依赖（或 pip install openai pypdf pymupdf httpx）

# 内置提供商（混元 / 豆包 / 阿里）
python screen.py --pdf 你的申报书.pdf --provider ali --api-key sk-xxx

# 任意 OpenAI 兼容提供商（DeepSeek / 智谱 / Moonshot / OpenAI / xAI / 硅基流动 …）
python screen.py --pdf 你的申报书.pdf --provider custom \
    --base-url https://api.deepseek.com --model deepseek-chat --api-key sk-xxx
```

一条命令完成：PDF 前处理（抽文本 / 分章 / 图像检测）→ 6 模块 × 49 条规则 prompt → 大模型逐条判定（`符合` / `不符合` + 证据定位 + 缺陷说明）→ 终端输出 JSON。加 `--out report.json` 落盘。

常用参数：

| 参数 | 说明 |
|---|---|
| `--provider` | 大模型提供商：内置 `hunyuan` / `doubao` / `ali`；`custom` = **任意 OpenAI 兼容厂商**（国内外均可，配 `--base-url` + `--model`）；`local` = OpenAI 兼容本地端点。默认 `hunyuan` |
| `--api-key` | 对应提供商的 API key（也可用环境变量，键名见 `audit2_0/README.md`） |
| `--model` | 覆盖默认模型名（如 `glm-5.2`、`qwen3.8-max`、`deepseek-chat`） |
| `--base-url` | 提供商的 OpenAI 兼容端点（`custom` / `local` / `ali`） |
| `--out` / `--item-id` | 结果 JSON 落盘路径 / 任务标识 |
| `--dry-prompt` | 只跑前处理与 prompt 生成，不调用 LLM（自检） |
| `--export-task DIR` | 把 PDF 打包成 harness2 任务目录（见下） |

`custom` 提供商的常用端点速查（以各厂商最新文档为准）：

| 提供商 | `--base-url` | 示例 `--model` |
|---|---|---|
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| 智谱 AI | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-plus` |
| Moonshot（Kimi） | `https://api.moonshot.cn/v1` | `kimi-k2-0711-preview` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o` |
| xAI | `https://api.x.ai/v1` | `grok-4` |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` |

复核策略：按票型从 3/3 到 1/3 排序复核"不符合"条目（论文 §4.2：3/3 票型多报约 75% 为真缺陷，1/3 接近噪声）。跑 3 次取多数票即可实现投票（`scripts_evaluation/consistency_metrics.py` 提供三票一致性与多数票口径）。

### 与 harness2 的衔接（复现论文工作流）

`screen.py` 同时是部署管线与训练框架之间的桥。把你的申报书打包成 harness2 任务目录：

```bash
python screen.py --pdf 你的申报书.pdf --export-task tasks/my_doc
# 生成 tasks/my_doc/task_folder/{proposal_text.txt, appendix_text.txt,
#                                RULES.txt, TASK_INSTRUCTIONS.txt, 原PDF}
```

之后按 `harness2/docs/SETUP.md` 装配求解器（可挂载论文中学到的 harness 库）对该任务跑 49 条规则判定，与部署管线共用同一套规则编号（1–49）与证据定位格式。这一步免去了旧流程中"手工渲染文本 / 命名文件 / 建任务目录"的全部步骤。

### 复现论文数字

需要任务数据（doc01–doc20 的申报书文本渲染）——邮件联系作者按申请提供；配合本仓库的金标版本链（v3→v6）与 `scripts_evaluation/` 即可复现全部表格与图。

## 架构与耦合关系

```
申报书 PDF ──▶ audit2_0（部署管线）                     ──▶ 49 条判定 JSON
                前处理 → 6 模块 prompt → LLM
                     │ --export-task（任务目录导出）
                     ▼
                harness2（训练 / 递归改进框架）           ──▶ 学到的 harness 库
                     │                                       （部署期挂载回求解器）
                     │ 共享 49 条规则权威源 rules/
                     ▼
                scripts_evaluation（评测协议：判分 / 一致性 / 金标链 / IAA）
```

两个子系统是**相互调用的整体**，不是并列的两个仓库：

- **audit2_0 → harness2**：`screen.py --export-task` 用与部署管线相同的截断规则（正文至经费说明处、附件单独渲染、逐页标记）把任意 PDF 转成 harness2 任务，作为求解器的标准输入；
- **harness2 → audit2_0**：训练期学到的 harness（系统提示 + 技能库）在部署期挂载给求解器，输出与 audit2_0 相同的 49 条逐条判定（同规则编号、同证据格式），可直接用 `scripts_evaluation/` 的判分与一致性脚本评测；
- **`rules/` 是唯一规则权威源**：`tools/check_rules_sync.py` 守护 `rules/RULES.txt` 与 audit2_0 六个 prompt 模块的规则编号严格一致（恰好 49 条、模块划分 12/5/9/7/8/8），不一致即非零退出，可挂 CI 或 pre-commit。

```bash
python tools/check_rules_sync.py   # 规则一致性守护（CI 可用）
```

### 适用边界（重要）

递归改进的**训练期昂贵**（单任务族 $108 / 53 小时 / 72 rollout，改进轮算力 3–4× 裸跑）且产物不可跨任务族复用——本方案**不适合大规模、多领域的工程化部署**，适合小批量、垂直领域、单一功能的资产建设。**部署期的推理成本与裸跑完全相同**（harness 为静态规则库，挂载即用）。详见论文 §5.2。

## 引用

论文引用信息（待补充：BibTeX）。

## License

框架代码 License 见 `harness2/LICENSE`。
