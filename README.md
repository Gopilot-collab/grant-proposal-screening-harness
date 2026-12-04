# Grant-Proposal Screening Harness（基金申请书形式审查 Harness）

配套论文《Validated Strictness vs. Accumulated Noise: When Recursive Agent Improvement Transfers and When It Backfires》的开源工件：一个 13k 行的 LLM agent 递归改进框架（harness2）+ 一套基金申请书形式审查规则库 + 版本化金标 + 全部评测/裁决工具。

## 出于课题保密要求

- 本仓库**不包含任何申报书原文**：原始 PDF、`proposal_text.txt`、`appendix_text.txt` 均不随仓库发布（**data on request**，联系方式见论文）。
- 任务数据已完全匿名化：样本 ID 为 `doc01`–`doc20`，不含申请人姓名、单位、项目编号；全文不出现具体基金类型。
- 所有 API key 均不在仓库中（框架通过环境变量读取密钥，见 `harness2/.env.example`）。

## 仓库结构

```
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
│   ├─ RULES.txt              49 条形式审查规则（脱敏版）
│   └─ TASK_INSTRUCTIONS.txt  求解器任务说明（脱敏版）
├─ rubrics/                   20 份任务的 RUBRICS（匿名化，逐条金标判定与权重）
├─ gold/                      版本化金标（匿名化）
│   ├─ gold_labels_v3_anon.csv   原始单标注者标注（980 条）
│   ├─ gold_labels_v4_anon.csv   + test4 争议 14 条裁决回填
│   ├─ gold_labels_v5_anon.csv   + 训练集争议裁决（保守口径）
│   └─ gold_labels_v6_anon.csv   + test4 残余争议 20 条回填（test4 争议全部裁决完毕）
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

### 直接复用（审你自己的申请书）

1. 将你的申报书 PDF 渲染为文本（逐页标记 `===== 第 N 页 =====`），命名 `proposal_text.txt`（附件对应 `appendix_text.txt`）；
2. 把 `rules/RULES.txt`、`rules/TASK_INSTRUCTIONS.txt` 与文本放入任务目录；
3. 按 `harness2/docs/SETUP.md` 装配求解器，得到 49 条规则的逐条判定、证据定位与缺陷说明；
4. 复核策略：按票型从 3/3 到 1/3 排序复核"不符合"条目（论文 §4.2：3/3 票型多报约 75% 为真缺陷，1/3 接近噪声）。

### 复现论文数字

需要任务数据（doc01–doc20 的申报书文本渲染）——邮件联系作者按申请提供；配合本仓库的金标版本链（v3→v6）与 `scripts_evaluation/` 即可复现全部表格与图。

### 适用边界（重要）

递归改进的**训练期昂贵**（单任务族 $108 / 53 小时 / 72 rollout，改进轮算力 3–4× 裸跑）且产物不可跨任务族复用——本方案**不适合大规模、多领域的工程化部署**，适合小批量、垂直领域、单一功能的资产建设。**部署期的推理成本与裸跑完全相同**（harness 为静态规则库，挂载即用）。详见论文 §5.2。

## 引用

论文引用信息（待补充：BibTeX）。

## License

框架代码 License 见 `harness2/LICENSE`。
