# software-dev skill：跨工具使用说明

跨工具通用的软件开发工作流 Skill：以**仓库即记忆**（`AGENTS.md` + `docs/ai/`）、**三层渐进式知识路由**、**两级禁令与风险门控**补足大模型在长程工程中的结构性短板。

## 结构
```
SKILL.md                         # 主流程（常驻加载，目标 ≤110 行且 ≤5,500 字符）
references/
  handoff-memory.md              # docs/ai 记忆体系、模板、适配既有文档体系
  knowledge-base.md              # 知识库目录、三层路由、检索与沉淀
  decision-authority.md          # 自主 vs 问人、高风险域、两级禁令、提问方式与档位
  collaboration.md               # 多智能体/多会话并发与交接
  architecture-structure.md      # 架构设计与目录结构准则
  review-checklist.md            # 自审、复查、功能验收清单
  domain-finance.md              # 领域规则：财务/账务类
  domain-backend-api.md          # 领域规则：Web 后端与 API
  domain-db-migration.md         # 领域规则：数据库 Schema 与迁移
  domain-frontend.md             # 领域规则：前端与交互工程
  domain-embedded.md             # 领域规则：嵌入式与固件开发
  domain-mobile.md               # 领域规则：移动端应用开发（Android/iOS）
scripts/
  check-skill.py                 # 校验 skill 结构、字符/行数双门禁、frontmatter 与引用
  check-project-docs.py          # 项目侧校验模板：STATE/kb 行数、索引覆盖与 L2 头部
  sync-skill.py                  # 跨工具导出：skill 目录包 / 单文件规则 / Cursor .mdc
  test-scripts.py                # 脚本自动化回归测试（纯标准库 unittest，零污染）
```
渐进式披露：主文件只放流程与硬规则，细节按需读取。

## 快速上手

### 1. 导出到各开发工具（`scripts/sync-skill.py`）
所有脚本仅依赖 Python 3.10+ 标准库，无第三方依赖：
```bash
# 方式 A：导出完整 skill 目录包（自动排除 _dev/.git/__pycache__）
python scripts/sync-skill.py --format skill-dir --output /path/to/skills/software-dev

# 方式 B：导出单文件规则版（适用于 AGENTS.md / CLAUDE.md / copilot-instructions.md）并复制 references
python scripts/sync-skill.py --format single-file --output /path/to/repo/AGENTS.md --refs-dir .ai/software-dev/references --copy-refs

# 方式 C：导出 Cursor .mdc 规则版并预览（--dry-run 仅打印清单不写入）
python scripts/sync-skill.py --format cursor-mdc --output /path/to/repo/.cursor/rules/software-dev.mdc --copy-refs --dry-run
```

### 2. 在目标项目中校验交接文档与知识库（`scripts/check-project-docs.py`）
```bash
python scripts/check-project-docs.py /path/to/your-project
```
自动检查 `STATE.md` ≤60 行、`kb/` 索引无断链且全覆盖、L2 文档 frontmatter 字段齐全且 ≤150 行、UTF-8 无 BOM。

### 3. 校验本 Skill 自身与回归测试
```bash
python scripts/check-skill.py
python scripts/test-scripts.py
```

## 可移植性原则
- 格式：`SKILL.md` + YAML frontmatter（仅 `name`、`description`），不加私有字段。
- 正文只用能力描述，不写具体工具名。
- "记忆"写在目标项目仓库的 `AGENTS.md` + `docs/ai/`，不依赖任何工具的私有记忆功能，换工具、换模型、隔很久都能接上。

## 新增领域扩展
新建 `references/domain-<领域>.md`（≤40 行，编号硬规则 + 适合沉淀的 kb 文档），在 `SKILL.md` 的参考文件列表与 `README.md` 登记；项目的高风险域清单仍写在项目自己的 `PROJECT.md`。

## 维护
- 本目录为唯一源；各工具版本可由 `scripts/sync-skill.py` 生成。
- 每条规则对应一种已观察到的失败；用真实任务跨工具测试，记录失败再回写。
- 保持 `SKILL.md` 精简（字符 ≤5,500、行数 ≤110），新增细节优先放 `references/`，严禁横向堆叠超长复合句。
