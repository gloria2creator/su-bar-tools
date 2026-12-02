# 生产级 Skill 评测标准 v3.5（双层验收：对齐 Agent Skills 开放规范 + 冷启动实战盲测）

> **核心边界声明（必读）**：`scripts/audit_skill.py` 给出的 100 分是 **「第 1 层：工程就绪度分（Engineering Readiness）」**，只检验结构、渐进披露、规范合规、触发边界、防翻车护栏、断链、卫生、Token 预算与安全合规，**不代表业务内容本身的含金量**。
> - **静态高分软封顶（`[GRADE-CAP]`）**：纯静态扫描最高仅评到 **A+（未附回执封顶）**；传入 `--eval-receipt` 时，脚本会离线校验文件非空、含目标 Skill 名、无空白占位符且解析到 3 项有效实测得分（合计 ≥ 12/15），通过后评级标注为 **S / S+（附已填回执·未自动重跑模型）**。
> - **反空壳灌水护栏（`[DENSITY]`）**：若无外置文档/脚本且正文过短（<25 非空行或 <500 字），静态分直接封顶 64 分（C 级），防止关键词堆砌刷分。
> - **扫描覆盖上限透明声明**：默认对 `references/` 与 `scripts/` 各最多扫描 **30 份文件**（递归深度上限 6 层，跳过 `.git`/`node_modules`/`__pycache__`）；其中 AST 语法、越界防护、静默吞错、有界执行、子进程与按脚本 CLI 参数漂移检查**仅适用于 Python（`.py`）脚本**，非 Python 脚本仅做文本级路径/密钥/命令扫描；每次体检报告均会明确输出已扫描与未扫描范围。

## 对齐的官方规范与公开参考来源
本标准结合了跨厂商开放规范与公开开源项目实践（仅作标准与方法论参考，不作为运行时依赖，本工具不含其源码）：

**一、跨平台官方规范（Agent Skills 开放生态）**
- [Agent Skills Open Specification (`agentskills.io`)](https://agentskills.io/specification)（行业通用底座：`name`/`description` 约束、6 个跨端通用 frontmatter 字段、`SKILL.md` < 500 行 / < 5,000 tokens 渐进式披露）
- [Anthropic Claude Skill Authoring Best Practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)（禁 XML 标签与保留词、第三人称描述、正斜杠路径与扁平引用）
- [OpenAI Codex / ChatGPT Skills](https://developers.openai.com/plugins/build/skills)（三层渐进式披露与可选 `agents/openai.yaml` 端侧策略）
- [Google Gemini CLI Agent Skills & Best Practices](https://geminicli.com/docs/cli/skills-best-practices/)（按需激活、最小权限范围与第三方脚本审查）

**二、公开开源标杆项目**
- [Agent-Reach](https://github.com/Panniantong/Agent-Reach)（跨平台一键安装与文档设计）
- [baoyu-skills](https://github.com/JimLiu/baoyu-skills)（可移植性与偏好扩展设计）
- [huashu-design](https://github.com/alchaincyf/huashu-design)（自我打磨环与渐进式参考库）
- [dsh-guizang-design](https://github.com/op7418/dsh-guizang-design)（双层文档与示范成品）
- [obra/superpowers](https://github.com/obra/superpowers)（可组合工作流规范）
- [mgechev/skillgrade](https://github.com/mgechev/skillgrade)（确定性校验与盲测评估思路）
- [thedaviddias/skill-check](https://github.com/thedaviddias/skill-check)（Skill 规范校验与评分思路）
- [marian2js/skill-doctor](https://github.com/marian2js/skill-doctor)（断链与触发质量诊断思路）

## 第一步：自动形态分诊（Archetype Triage）

| 形态 | 典型代表 | 核心护城河 |
|---|---|---|
| **`pipeline`（多步流水线型）** | `skillbar`、多阶段研究/内容生产流水线 | 分阶段推进、中间产物落盘、断点续跑与硬门禁 |
| **`tool`（脚本/工具执行型）** | 脚本驱动或 CLI 执行类 Skill | 可执行脚本/CLI、确定性输入输出、缺依赖降级 |
| **`knowledge`（规范/审美知识型）** | 设计规范、代码审查、写作品味类 Skill | 高密度判断准则、正反例对比、自检清单与反模式红线 |

## 第二步：8 维度 100 分打分细则（中英文通用）

| 维度 | 满分 | 达标硬指标（由 `audit_skill.py` 自动核验） |
|---|---:|---|
| **1. 规范元数据 + 触发边界** | 15 | 合规 YAML frontmatter（`name` 仅含小写字母/数字/单连字符、无首尾/连续 `-`、禁 XML 标签与 `anthropic`/`claude` 保留词、≤64 字且与目录同名；`description` 无 XML 标签且 ≤1024 字）；清晰触发条件；明确排除边界 |
| **2. 结构清晰 + 渐进式披露** | 15 | 清晰章节层级 + 表格/步骤清单；精简自包含（≤220 行）或合理外置 `references/` / `scripts/` / `data/` 并显式引用 |
| **3. 硬口径 + 量化判断标准** | 15 | 决策表/口径表、强约束规则（`严禁`/`必须`/`MUST`/`NEVER`）与可验证的量化指标/阈值 |
| **4. 反面案例 + 防翻车护栏** | 15 | 真实踩坑红叉/反模式清单（`❌`/`⛔`/`Don't`/`Anti-pattern`）+ 明确劝退/停止/人工确认/降级分支 |
| **5. 冷启动引导 + 具体示例** | 10 | 逐字话术引用块（`>`）或可复用代码/模板块；默认推荐项与清晰交付格式示例 |
| **6. 形态专属执行硬实力** | 15 | `pipeline` 查分阶段+状态续跑+门禁；`tool` 查脚本+CLI用法+异常降级；`knowledge` 查正反对比+清单原则+专业深度 |
| **7. 验收闭环 + 自我打磨环** | 8 | 明确交付前自检/复测/打磨环，以及下一步引导或测试集（`tests/` / `evals/`） |
| **8. 文档上手 + 跨端可移植** | 7 | 配套 `README.md` / 安装指引 + 跨 Agent 兼容（Claude/Codex/Gemini CLI/Cursor）或 `EXTEND.md` 扩展位 |

## 第三步：4 道硬扣分门禁 + 静态工程与跨端规范预警

| 门禁 / 预警 | 规则 | 检查范围与内容 |
|---|---|---|
| **`[LINKS]` 本地断链与越界** | 每处 `-3`（上限 `-9`） | 扫描 `SKILL.md` 中的本地 Markdown 链接，拦截指向不存在文件的断链或逃逸出仓库目录的非法引用 |
| **`[HYGIENE]` 目录卫生** | 每个孤儿文件 `-2`（上限 `-10`） | 智能兼容目录级渐进披露与 Python `import`；当小目录（≤10 文件）显式点名引用部分文件时，揪出未引用孤儿文件 |
| **`[BUDGET]` 体积与注意力预算** | 略长 `-3` / 严重超长 `-6` / `desc` 超限 `-2` | 按中英文双语估算 Token 与行数评估（`>380` 行或 `>4800` tokens 提醒；`>600` 行或 `>8000` tokens 重扣；`description > 1024` 字扣 `-2`） |
| **`[SAFETY]` 安全与提审合规** | 每命中一类 `-3`（上限 `-10`） | 扫描路径、密钥、高危命令；对前 30 份 **Python (`.py`)** 脚本做 AST 语法、S2 符号链接/授权根/覆盖写、`os.system`/`shell=True` 检测；查 S7 读写一致性与 C1 固定耗时承诺（安全 `subprocess` 仅出 `[SAFETY-WARN]` 不扣分） |
| **`[SPEC]` 开放规范严格校验** | `[WARN]` / 扣维度 1 分 | 对齐 `agentskills.io` + Anthropic 规范：拦截非法 `name`（首尾/连续 `-`、XML 标签、保留词）、`description` 含 XML 标签或英文第一/二人称、`compatibility > 500` 字 |
| **`[PORTABILITY]` 跨端兼容预警** | `[WARN]` 提示 | 检测非通用的单端私有 frontmatter 字段（6 个通用字段之外）以及 `SKILL.md` 相对路径中的 Windows 反斜杠 `\` |
| **`[SILENT-FAIL]` 静默吞错预警** | `[WARN]` 提示 | 对扫描范围内的 `.py` 脚本做 AST 检查，捕捉裸 `except: pass` / `except Exception: pass` |
| **`[BOUNDED]` 有界执行预警** | `[WARN]` 提示 | 对扫描范围内的 `.py` 脚本检查递归遍历是否缺排除目录/深度上限、网络调用是否缺 `timeout=` |
| **`[DRIFT]` CLI 参数漂移预警** | `[WARN]` 提示 | 按脚本名精准比对 `SKILL.md` 中各脚本的 `--flag` 与对应 `.py` 文件的 `add_argument()` |
| **`[DENSITY]` 反空壳灌水护栏** | 静态封顶 64 分 | 无外置资源且正文过短（<25 非空行或 <500 字）时封顶 C 级并预警 |
