# 仓库架构与开发者指南

> **定位说明**：仓库最高原则与不可妥协红线见根目录 [`AGENTS.md`](../AGENTS.md)；PR 审查与发布维护实操见 [`docs/maintainer-playbook.md`](maintainer-playbook.md)；阶段快照与维护者决策见 [`docs/STATUS.md`](STATUS.md) 与 [`docs/decisions.md`](decisions.md)。本文档属于仓库普通文档系统，提供目录结构、工具链环境、全量校验流水线以及新增一部中国法律的标准开发步骤。

---

## 一、目录结构与变更边界

```text
lean-cn-law/
├── corpus/                 # 官方规范性文本逐字原文 + manifest.json（仅通过 fetch_corpus.py 更新）
├── CnLaw/
│   ├── Kernel/             # 手写核心原语（Basic, Fault, Norm, Index），对齐 lexifina/lean-us-law
│   ├── Generated/          # scripts/build_skeleton.py 自动生成，严禁手改！
│   ├── Semantics/          # 手写深度语义建模与修法补丁定理（按法域分模块维护）
│   └── AxiomAudit.lean     # 全量公开定理 #print axioms 审计文件
├── scripts/
│   ├── civil_source_specs.json # 民法典及民事司法解释官方来源、文号、版本与 SHA-256 锁定配置
│   ├── civil_sources.py    # 民事司法解释规格加载与 fail-closed 完整性校验
│   ├── court_sources.py    # 最高法/政府官网限定正文抓取与 SHA-256 锁定器
│   ├── fetch_corpus.py     # 拉取官方条文并生成 SHA-256 清单
│   ├── parsers.py          # 多格式解析器（单文件、逐条目录及无条号批复）
│   ├── build_skeleton.py   # 生成 Lean 骨架、分块引用证明（allRefsOk_append）、reports/ 与 results/（含 --check）
│   ├── build_site.py       # 合成双语研究报告（实时计算定理与语料指标）与在线项目文档（含 --check）
│   ├── sync_contributors.py # 汇总提交、PR、Issue 及讨论与逐行审查评论的作者，刷新网站与双语 README 贡献者墙
│   ├── test_labor_corpus.py # 官网抓取范围及局部废止回归测试
│   ├── tests/              # 官网正文抽取、民事语料防篡改、贡献者同步与仓库基建单元测试
│   ├── lean_inventory.lean # 用 Lean 原生解析器及编译后声明元数据核对公开定理与审计清单
│   └── verify.py           # 一键全量校验脚本
├── reports/                # 骨架审计统计 JSON（自动生成）
├── results/                # 对齐 lexifina/lean-us-law SCHEMA.md 的结构化缺陷表（自动生成）
├── docs/                   # 中英双语研究文档、开发者指南与维护者手册（含 docs/en/）
├── site/                   # 中英双语在线门户、assets/{app.js, contributors.json}、分期报告与科普页面
├── Main.lean               # 可执行审计入口（lake exe cnlaw-audit）
├── LICENSE                 # Apache License 2.0
├── NOTICE                  # 官方规范性文本公有领域版权说明（著作权法第5条第1项）
├── .gitattributes          # 统一 LF 换行（防止 Windows CRLF 破坏 --check 与 lean-toolchain）
├── lakefile.toml           # Lake 构建清单（纯 Lean 4，无外部包依赖）
├── lake-manifest.json      # 锁定零外部包依赖清单
└── .github/                # CI 验证（ci.yml）、Pages 部署（pages.yml）、贡献者同步（contributors.yml）与 Issue/PR 模板
```

**严禁手改文件**：`CnLaw/Generated/*.lean`、`reports/skeleton_audit.json`、`results/*`、`site/research/*.html`、`site/docs/*.html`（除手写 `about-lean.html` 外）以及 `README.md` / `README_EN.md` 中 `<!-- contributors:start --> ... <!-- contributors:end -->` 之间的自动生成区块。

---

### 固定引用所用的文本版本

`CnLaw.CorpusPosition.pin` 接收已有的 `Loc`，在生成骨架中查找条号及款位，返回含语料 ID、清单 SHA-256、`ArticleId` 和条内路径的 `TextPosition`。刑法第十七条之一的条号是 `⟨17, 1⟩`、路径为 `[]`；第十七条第一款的条号是 `⟨17, 0⟩`、路径为 `[1]`。

`CorpusPosition.resolveAt` 按指定日期查询仓库已登记的效力时间窗。当前支持条与款；未知文本版本、缺少时间窗的条款和更深的路径返回 `unknownTarget`。例如《劳动争议司法解释（一）》第 32 条第 1 款的时间窗在 2025 年 9 月 1 日结束，第 2 款仍在窗内。[接口与机检算例](../CnLaw/Semantics/CorpusPosition.lean)

`CorpusPosition.pinPath` 在现行或历史文本中校验完整路径。例如《个人所得税法实施条例》第六条第一款第五项第四目的路径为 `[1, 5, 4]`，同项第五目返回空。生成器读取原文所印的项、目编号；“前条”按本版正文顺序解析。普通条和增设条使用同一 `ArticleId` 身份，旧的 Python 整数键和 Lean `Loc` 入口仍可使用。

并列条款引用支持“、”“和”“或者”“以及”“及”；省略条号的后续款位沿用最近的条号，遇到新法律名称则重新确定目标文本。例如建设工程施工合同解释（一）第 1 条第 2 款的引用链同时指向民法典第 153 条第 1 款和第 791 条第 2、3 款。[最高人民法院原文](https://www.court.gov.cn/zixun/xiangqing/282111.html)

相对款引用“前两款”“前三款”等按同条内紧邻在前的款展开；前序款数不足时保留未解析诊断，不截短范围或伪造有效引用。项中的引用沿用该项所属款的位置。解析器同时识别全角 `（一）` 与半角 `(一)` 项号，项仍归入前面的款。例如合同编通则解释第 16 条应为 3 款，第 1 款含 5 项，第 3 款“前两款”指向第 1、2 款。[最高人民法院原文](https://www.court.gov.cn/zixun/xiangqing/419382.html)

司法解释中与项号同形的小节标题由来源清单的 `section_headings` 明确记录原文和后继条号，解析时排除于条文款项之外。例如担保制度解释第 37、46、53 条前的三个小节标题，不能生成第 36 条 `[4, 1]`、第 45 条 `[3, 2]` 或第 52 条 `[2, 3]` 的项目路径。单文件语料要求登记标题完整且唯一，下一条必须匹配；逐条目录允许标题省略，但出现时仍核对位置与唯一性。未登记的正常项不受此规则影响，官方语料字节和摘要保持不变。[最高人民法院原文](https://www.court.gov.cn/zixun/xiangqing/282721.html)

`CorpusPosition.pinAt` 先查当日有效的文本版本，再定位该版的条款。《劳动合同法》2007 年文本第 57 条自 2008 年 1 月 1 日生效；即使在 2012 年 12 月 28 日修法决定公布后，直到 2013 年 6 月 30 日仍定位旧版。7 月 1 日起定位修正文本，第 57 条新增的四项可逐项查询。特定合同的过渡安排还需适用修改决定。旧版随清单的 `historical_editions` 获取、校验，现行覆盖统计只计 `corpora`。修法事件关联实际改动的四个条号，旧、新位置分别固定正文摘要。[修法决定](https://www.beijing.gov.cn/zhengce/zhengcefagui/qtwj/201307/t20130701_780700.html) · [事件记录](../corpus/edition_events.json)

全部现行文本都按清单中的版本生效日登记，即使尚未收录修法事件，也可以按日期定位；例如 2023 年修订《公司法》的版本起点为 2024 年 7 月 1 日，而非初次制定日或修订公布日。显式沿革事件继续决定旧版结束日期；未关联事件的历史档案不推定持续有效。版本定位只选择已收录的文本快照，不补造未知历史，也不替代条款级效力或个案时际适用判断。

通用时间与位置模块只依赖 `Kernel`。`Generated.EditionHistory` 从语料清单与事件生成数据，领域语义模块按需导入。新增历史版本时登记文本、效力日期和沿革关系，运行 `build_skeleton.py` 后核验；其他法律的语义模块无需调整。

沿革生成器会拒绝同一变化条目内重复的来源或目标位置，以及同一事件内重复的来源→目标关联（包括重复插入或删除）。不同关联仍可共享来源或目标，以支持拆分、合并及多对多变化；错误信息定位到事件和变化条目。此检查只保证已登记关联不重复，不证明映射完整或忠实于正式修改决定；空的事件变化列表也不被当作删除。

## 二、开发环境与一键校验流水线

- **锁定 Lean 工具链**：参见根目录 [`lean-toolchain`](../lean-toolchain)（纯 Lean 4 `v4.36.0`，无 Mathlib 外部包依赖；必须保持 UTF-8 无 BOM + LF `\n` 换行）。
- **Python 环境**：Python 3.10+（所有核心脚本仅依赖 Python 标准库，零第三方依赖）。
- **Windows / WSL 环境注意**：在 Windows 开发机上，Lean 工具链位于 WSL（`~/.elan/bin`），请通过 `python scripts/verify.py` 统一调用，**切勿并发启动多个 `lake build` 进程**以免触发 Lake 文件锁冲突。

每次提交或提请审查前，请在仓库根目录依次运行：

```sh
python scripts/build_skeleton.py --check
python scripts/build_site.py --check
python scripts/sync_contributors.py --check
python scripts/verify.py
```

`scripts/verify.py` 会按序执行 8 项核验：
1. 现行及历史语料整文件 SHA-256 核验（对比 `corpus/manifest.json`）；对 `fetch_corpus.SPECS` 中配置官方来源的文本，另行核对固定正文指纹及来源、版本元数据，并保留民事司法解释专项检查；
2. `scripts/tests/` 单元测试套件；
3. `build_skeleton.py --check` 与 `sync_contributors.py --check`（离线同步一致性检查）；
4. `scripts/test_*.py` 语料抓取回归测试；
5. 平衡词法注释与字符串剥离后的全量 Lean 源码扫描（断言零 `sorry` / `admit` / `native_decide` / 自定义 `axiom`）；
6. 枚举 `CnLaw/` 下所有源码模块及根目录 `CnLaw.lean`、`Main.lean`，以显式 Lake 目标编译，避免未被根模块导入的文件漏检；
7. 通过 `scripts/lean_inventory.lean` 的原生解析器与编译后声明元数据，核对显式公开 `theorem`、有效的 `#print axioms` 清单及 `SEMANTIC_FAULTS`；再运行 `lake exe cnlaw-audit` 输出实务算例；
8. `lake env lean CnLaw/AxiomAudit.lean`（逐项核对所有已登记声明的实际审计输出，包括不依赖公理的声明；空输出、缺项或畸形记录均失败，并断言依赖仅限 `{propext, Classical.choice, Quot.sound}`，零 `sorryAx` 与 `Lean.ofReduceBool`）。

定理清单以 Lean 给出的完整名称为准，支持跨行声明、Unicode 标识符、`«转义名称»`、命名空间和 `_root_`；`private theorem`、结构的证明字段投影及编译器生成的辅助定理不计入显式公开定理。源码中的每个显式公开声明都必须与编译后元数据的声明位置对应，缺少对应项会失败。当前支持标准声明及命名空间、section、mutual、`in` 等已列明的命令形式；自定义命令宏、`run_cmd` 和其他未支持的命令会明确报错，不会静默跳过。本检查不声称支持任意 Lean 元编程。

`CnLaw/AxiomAudit.lean` 是仅含导入、注释和 `#print axioms` 的审计清单；定义、字符串载体或其他命令均会被拒绝。使用完整声明名登记审计；Lean 原生解析器负责名称规范化，例如 `Example.«plain»` 与 `Example.plain` 相同，而 `Example.«a.b»` 与 `Example.a.b` 不同。实际输出按规范名称逐项核对。

官方正文指纹来自 `OfficialSource.expected_text_sha256`，离线核验直接比对本地正文，即使语料和 manifest 文件 SHA 一起更新，正文变化仍须与固定指纹一致。缺少应有的来源记录或指纹、正文分隔符异常，以及来源或版本元数据漂移都会失败；核验过程不访问网络。没有配置独立官方正文指纹的镜像文本继续接受整文件 SHA 和既有专项检查。

引用去重同时区分来源、目标、解析状态与错误诊断。同一端点的合法引用和非法引用分别保留，不同错误各有独立的机械发现 ID；同一诊断的重复引用仍合并。因此，调整两处引用的排列顺序不会把错误诊断隐藏在合法引用之后。

---

## 三、新增法规与第三阶段批量流水线开发

本仓库现已同时支持**单部法规专题精雕（5 步 Recipe）**与**第三阶段自动化批量流水线（M3.1–M3.5）**两条并行研发路径：

### 路径 A：单部法规或深度专题精雕（5 步 Recipe）

1. **收录权威原文**：在 `scripts/fetch_corpus.py`（或专项配置如 `scripts/civil_source_specs.json`）中注册新法律的权威来源、效力位阶（`norm_level`）、路径与生效日期，运行 `python scripts/fetch_corpus.py` 拉取文本并锁定 SHA-256。
2. **生成规范骨架**：在 `scripts/build_skeleton.py` 的 `MODULE_NAMES` 中添加映射并运行 `python scripts/build_skeleton.py`，自动生成条号连续性、括号配对、开放纹理统计及**分块 `allRefsOk_append` 交叉引用内核证明**（无需全局 `maxRecDepth`）。
3. **语义精装与边界定理（如适用）**：在 `CnLaw/Semantics/<LawName>.lean` 中编写可执行模型、性质定理、发现的漏洞定理以及**经证明消除漏洞的修法草案补丁定理**：
   - 金额统一用整数“分”（`Nat`），继承/比例份额用正分母有理数，杜绝浮点误差；
   - 对返回 `Option` 的规则函数，须做好防御性输入校验（如类别隔离、零值拦截）并补充 `none` 分支与边界值的全称量化定理。
4. **注册审计入口与结构化报表**：将新模块引入 `CnLaw.lean`、`Main.lean` 与 `CnLaw/AxiomAudit.lean`；若存在经严格证明的漏洞或规则盲区，将其登记入 `scripts/build_skeleton.py` 的 `SEMANTIC_FAULTS` 并重跑 `python scripts/build_skeleton.py`。
5. **双语文档同步与全量核验**：
   - 第三阶段的研究发现、修法建议和法条映射分别更新到 `docs/findings-for-public.md`、`docs/amendment-proposals.md`、`docs/legal-mapping.md` 及英文版的 `<!-- phase:v0.3 -->` 分区。第一、二期研究报告以 `v0.2.0` 标签中的文件为归档基准。
   - 不要在开发 PR 中混入 `site/public/` 图文公众报告；
   - 运行 `python scripts/build_site.py` 生成中英文第三期研究报告并检查已发布归档。
   - 依次跑通 `build_skeleton.py --check`、`build_site.py --check`、`sync_contributors.py --check` 与 `verify.py`。

### 路径 B：第三阶段批量流水线开发约束（M3.1–M3.5）

面向全国性法律全集、行政法规与两高司法解释的自动化批量工程（详见 [`docs/ROADMAP.md`](ROADMAP.md)），须遵守四条架构红线：

1. **分片与增量构建**：批量生成的 Lean 骨架与规范模块须按法律部门分包、每文件约 100–120 条分片，并沿用 64 条分块零 `maxRecDepth` 证明，禁止单文件巨石膨胀。
2. **第 1 层零大模型确定性扫描**：目录对账（对接 `lexifina/china-law` 与全国人大官方目录）、全网跨法互引、废止/重编条号检测、法定定义抽取与《立法法》位阶校验必须完全由确定性 Python 脚本与 Lean 内核完成，可 100% 离线复现。
3. **第 2 层 `Norm` IR 三道 Fail-Closed 防幻觉门禁**：LLM 批量抽取的类型化规范必须记录模型/Prompt/Schema 版本，经确定性编译器转成 Lean 时严格校验**路径存在于第 1 层骨架、引文与官方原文逐字一致、引用目标存在于结构索引**，未通过项一律丢弃并输出统计，绝不允许未经校验的生成内容进入证明层。
4. **第 3 层案例与裁判文书校准边界**：引入司法解释、指导性案例、人民法院案例库与公开脱敏裁判文书时，仅用于反向校准法条建模（纠偏过严假设）与佐证实务分歧（“同案不同判”），不得将其改造为自动化个案裁判打分工具。

`OpenTextureTag` 记录解析器在原文中命中的显性裁量用语，可供法学复核。即使条文没有命中，具体案件仍可能需要判断某项补贴是否计入工资。建模时把这类认定作为输入，再证明给定认定后适用的规则与法律后果。模型使用的解释、事实前提及其范围应写入法条映射。[开放纹理讨论 #20](https://github.com/lean-cn-law/lean-cn-law/issues/20)

#### 全国人大法律目录离线对账（M3.1）

将市场监管总局转载的目录网页原样保存为 `catalog.html`。脚本盘点截至 2026 年 3 月 12 日目录列出的 310 件法律（宪法及八个法律部门），保留目录的版本说明和标注的废止日期。转载页把生态环境法第 25 项《原子能法》的序号写成 5，脚本按人大原件第 27 页校正这一处编号。[总局转载页](https://www.samr.gov.cn/fgs/sjdt/art/2026/art_90e35faa8fc8479eb86162a3bcfaca14.html) · [人大原件第 27 页](https://www.npc.gov.cn/c2/c30834/202603/P020260316580245162685.pdf#page=27)

准备好本地 `lexifina/china-law` Git 仓库及下列完整提交后，在本仓库根目录离线运行。普通仓库和裸仓库均可使用。[上游验收快照](https://github.com/lexifina/china-law/tree/8cfb75cfc5f3fb8a27e225d57c8d5203f5c9c90f)

```sh
python scripts/reconcile_npc_catalog.py --catalog catalog.html --repo ../china-law \
  --commit 8cfb75cfc5f3fb8a27e225d57c8d5203f5c9c90f > npc-catalog-report.json
```

脚本按名称对账，忽略排版空白及名称开头的“中华人民共和国”。例如，《民法典》匹配 `法律/民法典`。除查找 `宪法/` 和 `法律/`，脚本还在 `决定/<年份>/` 查找目录首个记载年份下的同名文件，忽略名称开头的全国人大届次。`missing` 表示找不到同名候选，`ambiguous` 列出全部同名候选。目录对账为后续导入提供候选，适用版本和条文原文须另行复核。

`archive_sha256` 记录唯一匹配档案。按档案内相对路径的 UTF-8 字节顺序，每个 Git 文件依次贡献相对路径、一个零字节和原始文件内容的 32 字节 SHA-256，再对拼接结果计算档案摘要。单文件档案使用文件名作为相对路径。报告同时记录输入 HTML 的摘要及上游提交。相同输入生成字节一致的 UTF-8 JSON。

#### 明文定义抽取（M3.2）

在仓库根目录运行 `python scripts/extract_definitions.py`，离线生成 UTF-8 JSON。脚本扫描语料清单 `corpora` 中的编号条文，识别款首“本法／本办法／本编等所称……是指／包括”的直接表述。每条记录保留款文、同款下解析到的项文、条款定位、源文件行号及语料版本。清单已登记的款级废止信息随记录输出，无编号批复列入 `skipped_unnumbered`。

例如，《公司法》第 2 条可定位到“公司”，《刑法》第 91 条保留“公共财产”定义下的三项列举。`same_term_candidates` 列出两份以上语料中同字形术语的位置，供后续人工比较。首版覆盖上述款首句式，跨条隐含定义与术语含义仍需结合原文核对。[《公司法》](../corpus/company_law.md) · [《刑法》总则](../corpus/criminal_law_general.md)

---

## 四、常见工程排障与约定

- **换行符**：Windows 下编辑后务必确保文件为 LF（`\n`）换行，避免触发 `--check` 失败或破坏 WSL 下的 `lean-toolchain`。
- **PowerShell 脚本片段**：在 PowerShell 中运行多行 Python 检查脚本时，请使用单引号 Here-String 管道（`@' ... '@ | python -`），避免双引号被 Shell 剥离。
- **GFM 原始 HTML 块**：在 Markdown 文件中，原始 HTML 块（如 `<table>...</table>` 及其后的 `<!-- contributors:end -->`）之后必须保留至少一个空行，后续 Markdown 列表才能被 GitHub 正常渲染。
- **动态贡献者墙**：网站所有内容页通过 `site/assets/app.js` 自动读取 `site/assets/contributors.json` 渲染页脚头像，新增贡献者时无须手改任何 HTML 文件。

## 五、自动搜索边界反例

在 Python 虚拟环境中运行以下命令。第一条安装固定版本的 Z3，第二条重新搜索并对照已提交的 Lean 定理，第三条由 Lean 内核验证定理。修改搜索模型后，运行 `python scripts/search_boundaries.py` 更新定理文件。

```sh
python -m pip install -r scripts/search-requirements.txt
python scripts/search_boundaries.py --check
lake build
```

《立法法》第 27、44、52 条的搜索条件是赞成票超过出席人数的一半，同时未超过全体人数的一半。约束另取至少三分之二出席且有反对或弃权者的情形。最小人数例是全体 4 人、出席 3 人、赞成 2 人，在线性的整数约束中可以复现，无须指定会议规模。示例检验表决分母。年终奖示例在所有非负整数分上搜索，多发一分钱会使单独计税模型的税后净额降低的输入共有六个。求解器每找到一个输入，就排除它并继续搜索；Lean 独立证明每一对输入的净额关系。法学复核时应保留“居民个人符合单独计税条件并选择该方式”的前提。[2023 年《立法法》](../corpus/legislation_law.md) · [财政部、税务总局公告 2023 年第 30 号第一项及附表](https://fgk.chinatax.gov.cn/zcfgk/c102416/c5211524/content.html)

两个跨条文算例沿用相同的复现命令，分别核验期满续延的例外和旧继承模型中的互斥推定。[规则、事实和核验结果](rule-pairs.md)
