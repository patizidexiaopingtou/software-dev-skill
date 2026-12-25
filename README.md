# software-dev skill：跨工具使用说明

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
  domain-finance.md              # 领域扩展示例：财务/账务类
scripts/
  check-skill.py                 # 校验 skill 结构、字符/行数双门禁、frontmatter 与引用
  check-project-docs.py          # 项目侧校验模板：STATE/kb 行数、索引覆盖与 L2 头部
```
渐进式披露：主文件只放流程与硬规则，细节按需读取。

## 可移植性原则
- 格式：`SKILL.md` + YAML frontmatter（仅 `name`、`description`），不加私有字段。
- 正文只用能力描述，不写具体工具名。
- "记忆"写在目标项目仓库的 `AGENTS.md` + `docs/ai/`，不依赖任何工具的私有记忆功能，换工具、换模型、隔很久都能接上。

## 安装（路径以各工具官方文档为准）
| 工具 | 做法 |
|---|---|
| 支持 skill 目录的工具 | 复制整个目录到其用户级或项目级 skills 目录 |
| 仅支持单文件规则的工具（AGENTS.md / Cursor rules / Copilot instructions） | 将 SKILL.md 正文放入规则文件，references 放在仓库中并在规则里写明路径 |

## 新增领域扩展
新建 `references/domain-<领域>.md`（规则编号列表 + 适合沉淀的 kb 文档），在 SKILL.md 的参考文件列表登记一行；项目的高风险域清单仍写在项目自己的 `PROJECT.md`。

## 维护
- 本目录为唯一源；各工具版本可由同步脚本生成。
- 每条规则对应一种已观察到的失败；用真实任务跨工具测试，记录失败再回写。
- 保持 SKILL.md 精简（字符 ≤5,500、行数 ≤110），新增细节优先放 references，严禁横向堆叠超长复合句。
