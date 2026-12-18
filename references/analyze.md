# 拆书 · 把小说编译成设定地图集

本流程把一部已完结的中文长篇网络小说编译成一套可检索、可按阅读进度截断、可分发的设定地图集：

```text
output/{书名}/atlas/             结构化档案（按域分片 + manifest）
output/{书名}/anomalies.json    疑点索引（规则引擎生成）
output/{书名}/index.html        单文件地图集，双击打开
output/{书名}/project-N/        只看前 N 章的投影副本（由 project.py 按需生成）
```

核心交付是 `atlas/` 连同证据链；网页只是档案的一次投影。

> 长书（100 章以上，即 20 批以上）默认把批次分组交给 4–8 个执行者并行抽取，主执行者只负责分派、逐批核对和最后合并，产物与串行完全一致。只有一个批次时主执行者自己写。

---

## 什么时候用

用户给出一部小说文件（`.txt` / `.md` / `.epub`），并希望看清人物关系、整理设定、查询“某人在哪一章出现过”，或为跨书对比准备数据。

**不适用**：帮用户写小说、续写、改稿、去除机器腔。那是其他技能的事。

---

## 执行流程

按顺序执行，不要跳步，也不要自行更改流程。

### 第 0 步 · 前置检查

确认三件事，任何一项不满足就停下来告诉用户：

| 检查项 | 不满足时怎么做 |
| --- | --- |
| Python 3.10+ | 提示安装 |
| 目标文件存在且是文本 | 提示支持的格式 |
| 分析范围明确 | 全书，或指定前 N 章；长书先与用户确认 |

**不需要 API key。** 先跑 `chunk.py` 拿到真实章数与字数，按每批 10 章报告批次数和分析范围；不要估算费用，也不要编造固定耗时。

### 第 1 步 · 分章

```bash
python "<SKILL_DIR>/scripts/chunk.py" --book "output/{书名}" --src "<文件路径>"
```

纯字符处理，零模型调用。产出 `<书目录>/chapters/ch-0001.txt` … 与 `chunk-meta.json`（四位补零）。

写证据坐标前先用 `preview.py` 预览带段号的正文：段落 = 非空行，空行不计；章节文件不含标题行，因此 `p1` 是正文第一段，不是标题。

```bash
python "<SKILL_DIR>/scripts/preview.py" --book "output/{书名}" --ch 1-10
python "<SKILL_DIR>/scripts/preview.py" --book "output/{书名}" --ch 7 --chars 0   # 打印整章
```

**一本书只用一个目录。** 章节、批次、`atlas/`、页面全在 `output/{书名}/` 里，后续每个脚本都只传 `--book "output/{书名}"`，不再拼 `data.json` / `chapters/` / `out/` 的路径：

```text
output/{书名}/
├── chapters/ch-0001.txt …   分章原文
├── chunk-meta.json          分章元信息
├── out/batch-01.json …      抽取批次
├── atlas/                   档案（merge 产出：按域分片 + manifest）
└── index.html               单页地图集（build 产出）
```

书目录不存在会自动创建；`--book` 传成文件（如 `data.json`）会直接报错并给出正确写法。

支持多条目录规则自动投票：`第X章` / `第X节` / `第X卷` / `第X集` / `第X部` / `第X篇` / `Chapter N` / `一、` / `1.` 等；按命中数排序后逐条做章长校验，全都不中时按字数兜底。

**输入格式**：`.txt`（utf-8 / GBK / Big5 / utf-16 自动探测）、`.md`（`## 第X章` 这类标题也能认）、`.epub`（按 OPF spine 顺序读正文，带 DRM 的会明确报错）。三者直接给路径即可，不用预转换。

如果识别出的章数、写出章数或字数明显不对（比如整本只切出 1 章，或输出“写出章节 0”），停下来问用户章节格式或确认 `--min-chars`，不要猜。

三个已知边界，遇到时如实说明而不是当故障：

- **不足 3 章的文件**走固定字数兜底（3000 字一块），因为章号递增率无从判断。短篇、单篇属正常情况。
- **全本没有章节标题**（通篇混排）也走兜底，此时 `chapters` 是等长切片，伏笔的章号定位只能精确到切片。
- **低于 `--min-chars`（默认 300）的章会被直接丢弃**：不合并、不补位，章号保留原编号（可能出现 `ch-0001`、`ch-0003`），`chunk-meta.json` 的 `chapters_found` 与 `chapters_written` 会对不上。**只要写出至少一章，退出码仍是 0**；一章都没写出时退出码 1，终端和 `--json`（`ok: false`）都会给出提示。终端逐条列出被丢的章号与字数，`chunk-meta.json` 的 `skipped_chapters` 存完整清单。短章、样书或短篇加 `--min-chars 0`。

### 第 2 步 · 定境界体系（抽取之前，整本只做一次）

```bash
python "<SKILL_DIR>/scripts/realms.py" --book "output/{书名}" write
```

**必须在分批抽取之前跑。** 10 章一批的视角看不到全书体系，各批各自编号，合并后必然错乱：某书前 100 章的实测中，10 个批次里 9 个 `realms` 为空，剩下 1 个把某一级排成了最低境界。先有权威表，每批的 `power_history` 才有同一个 `realm` id 可用。

`write` 一次产出四层：

| 文件 | 谁写 | 说明 |
| --- | --- | --- |
| `realms.scan.json` | 机器 | 本轮扫描结果，可整份重写；也是下一轮的比对参照 |
| `realms.overrides.json` | 执行者 / 人 | 人工结论，**不会被重扫覆盖**；不存在时按空处理 |
| `realms.json` | 合成 | 权威文件，merge 只读它 |
| `realms.pending.json` | merge 收位置，执行者写结论 | 抽取时遇到的体系外境界名，见下文 |

扫描给的是**可用初稿**，不是需要人再转一手的候选：

- 顺序来自**关系**（枚举句、上下位句、数词族），不来自内置境界序列。代码里没有境界词表。
- 体系分族：一套修为一个 `family`；外功、护体功法另建 `family`（`power_kind=external`），不混进主阶梯。
- `rank` 只是族内层次，**允许并列**（原文没写谁高谁低的，就不替作者决定），也允许不连续。
- `stages` 只从两种句式抽：「每一 X 又分 A、B、C」（全称句，挂给该族每一级）与「X 期分为 A、B、C」（点名句，只挂那一级）。抽不到就留空，不猜。
- 每条都带 `evidence`（坐标 + 引文），`check` 会验证引文真的能在原文里搜到。

然后是**人工确认**（推荐，不是闸门）：

```bash
python "<SKILL_DIR>/scripts/realms.py" --book "output/{书名}" review
```

`review` 按可疑度列出待确认项，每条给一句可执行建议。看到不对的就写 `realms.overrides.json`：

```json
{ "realms": [{ "name": "某名", "action": "exclude" },
             { "name": "某级", "action": "set_rank", "rank": 3 },
             { "name": "某级", "action": "set_stages", "stages": ["初","中","后"] }] }
```

改完跑 `realms.py --book "output/{书名}" synthesize` 重新合成，不需要重扫全文。确认过的条目写 `"action": "accept", "verified": true`。

**不要因为「前 N 章没有具名修士」删掉某几级。** 境界体系是世界设定，`power_history` 里暂时没人引用不代表它不存在。只有同义写法（同一境界的两种叫法）才合并。

**catalog 的境界段写「未生成」时，不产出权威文件**——可能是定义句的句式没命中（扫不到不代表没有），也可能是这本书确实没有修为设定（都市 / 悬疑 / 短篇常见）。对照原文确认过有的，先写 `realms.overrides.json` 再往下抽；确实没有的不要为凑结构硬造境界，`realms` 保持空数组即可。缺失权威文件时境界体系为空，抽取照常进行，不要从批次里凑一个体系出来。

**抽取时的体系外境界**：第 3 步才会读到“第 N 章某人到了某个境界”，这些境界未必在第 2 步的权威表里。遇到时照原文把名字写进 `power_history.realm`（不要编 id）；merge 会把认不出的名字收进 `realms.pending.json`（带实体、章号、备注、来源批次），并扣下相关条目不写进 `atlas/`。每批取目录时 `catalog.py` 的境界段也会列出还没结论的名字。对照原文复核后，在这个清单里给每个名字写 `status`：

- `realm`：确实是境界——补齐 `family` / `rank` / `stages`，再跑 `realms.py synthesize` 让它进入 `realms.json`，之后重跑 merge 才生效；
- `alias`：是已有境界的别名——写 `alias_of`（目标 id 或名字），重跑 merge 时相关条目改写到目标境界；
- `ignore`：不是境界——重跑 merge 时丢弃相关条目。

结论写在清单里不会丢：merge 重跑只刷新 `seen`，不动人工字段；条目也不删除，同一名字不会再当成新名字。脚本只负责召回，不替你判断一个名字是不是境界。

只想看扫描结果不写文件用 `scan`（不带子命令等同 `scan`）；校验用 `check realms.json`（相对路径先在书目录里找）。

**旧书先迁移**：`realms.json` 没有 `schema_version: 3` 时，先跑

```bash
python "<SKILL_DIR>/scripts/migrate_realms.py" --book "output/{书名}"
```

迁移只搬结构：旧 `order` → `rank`、id 原样保留（`power_history` 零断链）、旧的 `_` 前缀人工键进 `meta` 与 `excluded`，产出上面三个文件（`overrides` 里全部是 accept，所以重扫也改不掉迁移结论）。

### 第 3 步 · 原生分批抽取

由执行者直接抽取（主执行者自己写，或按下文的并行分派交给其他执行者），不调用外部模型 API。

- **写每批之前先取权威目录**：`python "<SKILL_DIR>/scripts/catalog.py" --book "output/{书名}" --before batch-XX --out catalog.md`（`catalog.md` 落在**当前工作目录**，不在书目录）。它从已写批次做一次 dry-run merge，给出 merge 将会采用的实体 id / 正名 / 别名、地点 id / 名称 / 层级、未回收伏笔与境界体系；把输出的四节填进 `batch_template.md` 的 `{{REALMS}}` / `{{CATALOG}}` / `{{PLACES}}` / `{{OPEN_FORESHADOWS}}`，后续批次必须复用这些 id。长书要并行时，先串行写第 1 批，再冻结目录分派其余批次，不要每个执行者各取一份。
- 每批 10 章，只读 `chapters/ch-XXXX.txt` 的当前批次（四位补零），按 `<SKILL_DIR>/scripts/batch_template.md` 的模板写成 `out/batch-XX.json`。
- 写完立刻核对：`python "<SKILL_DIR>/scripts/lint_batch.py" --book "output/{书名}" --batch batch-XX`（批次名即可，章节目录与 `chunk-meta.json` 由书目录自动找到），错误必须当场修，非零退出码表示不可用；所有批次写完后用 `--all` 代替 `--batch batch-XX` 可一次复查全部批次。`--all` 还会跑**跨批一致性**：一个地点 id 对应多个地名、id 跨表重名、`parent` 解析不到（都是 error），以及一个地名用了多个 id（warning）。这些错误 `merge.py` 也会强制拦下，且**不能用 `--allow-lint-errors` 跳过**——批次里不改，合并就过不去。证据坐标与 `quote` 也在这里查（与 `validate.py` 同一套规则），不用等合并后的校验；`merge.py` 合并前会再复查一遍，有 error 直接拒绝合并。失败会自动追加到 `out/failures.jsonl`（`--no-log` 关闭），用 `failures.py --book "output/{书名}" stats` 看错误码分布——同一错误码反复出现在多个批次，说明该改 `batch_template.md` 而不是逐批手修。
- 批次的实体 id 先按本批命名，合并阶段由 `merge.py` 做正名 / 别名归并与 id 重映射；**地点 id 不一样**：merge 只按地名归并，同名地点用了新 id 时，子地点的 `parent` 引用会被重映射到保留的 id，但 id 本身会随批次顺序漂移。所以 `places[].id` 必须跨批唯一，别用 `p_new_001` 这种每批从头编的流水号，后续批次沿用 `{{PLACES}}` 里的首次 id（详见 `batch_template.md`）。
- **`places` 必须带 `level`（1–4）与 `branch`（`continent` / `ocean` / `realm`）**，判定规则见 [place-taxonomy.md](place-taxonomy.md)。这两个字段 merge 不会生成、也不会推导：整批漏写，地点志会退化成平铺、地图分层只剩骨架，而 `validate.py` 只给一条聚合警告。`lint_batch.py` 会为每个缺字段的地点打 warning，当场补。
- 已存在且章号完全对得上的批次直接跳过，支持断点续跑。
- 写到批次文件后丢弃原文，**不要一次把整本书塞进上下文**。
- 不写 `batch-XX.failed.json` 之类的失败留证文件；如果一批反复写不对，标记该批未完成并在最后报告。
- 续跑先看 `out/batch-*.json` 实际有哪些批次（文件名即批次号，`lint_batch.py --all` 能一次报出缺章与坏批）。`progress.json` 由 `merge.py` 写，**首次合并之前没有这个文件**，别拿它当抽取阶段的进度来源。

**并行抽取：长书默认，短书串行**

每批 10 章是**正确性边界**，不是并发边界。100 章 / 20 批以上时把批次分给多个执行者并行抽取，产物与串行完全一致——实体 id 与别名由 merge 归并；地点 id 不会重映射，必须跨批唯一。只有一个批次时主执行者自己写，不为委派而委派。

- **一批只有一个写者。** 每个 `batch-XX.json` 只能由一个执行者写，避免并发覆盖；分派前先列出批次表。
- **指令必须自包含。** 给执行者的指令要带上：`<SKILL_DIR>` 完整路径、批次号与章节范围、`scripts/batch_template.md` 路径、输出路径、JSON 核对要求，以及“只读本批章节、不要读其他批次、不要调用外部 API”。
- **并行度 4–8。** 按机器和额度调，不要一章开一个执行者；执行者之间不共享上下文，命名不一致属正常，交给 merge 归并。
- **主执行者只做四件事。** 拆批次表并分派 → 逐批核对（JSON 可解析、章号齐全）→ 汇总进度并重跑失败批次 → 单点执行第 4 步 merge，不要并行 merge。
- **并行执行者同样受硬性约束。** 只读当前批次的 `chapters/`，写完就丢弃原文；整本塞进执行者的上下文等于没拆。

没有并行能力时按原样串行即可，流程和产物不变，只是慢一些。

`merge.py` 会自动固定 `meta.model=manual`、`meta.cost_cny=0`，不需要额外参数。

### 第 4 步 · 合并

```bash
python "<SKILL_DIR>/scripts/merge.py" --book "output/{书名}" --genre 仙侠 --platform 起点
```

**一次就够。** `merge.py` 会自己读第 2 步写的 `<book>/realms.json`，把体系注入并把 `power_history` 应用到实体上。

`merge.py` 做四件事：正名 + 别名归并（别名↔别名共用一个也归并；被合并掉的正名进 `aliases`）、关系重映射与去重、伏笔去重与 id 唯一化、按派生规则重算 `status`。合并前会逐批复查 lint，有 error 直接拒绝；目录里若有 `mentions.json` / `spatial.json`，提及轨迹、地点和示意坐标也会一并并入。

**关系按无向去重。** 同一对实体 + 同一 `type`，不管谁写在 `s`、谁写在 `t`，都并成一条：`weight` 取最大、`confidence` 取最差、`first_ch` 取最小、`evidence` 取并集。批次各自独立抽取，同一件事换个语序写、或后续批次补一条新证据，都不会多出一条关系——所以抽取时不必纠结 `s` / `t` 的先后，把新证据挂上去就行。

只写 `atlas/`，不再写全量 `data.json`；`validate.py` 直接从 atlas 加载全部域做校验。

**合并出口同时写 `atlas/`**：按域拆成 `meta.json` / `chapters.json` / `entities.json` / `relations.json` / `places.json` / `concepts.json` / `foreshadows.json` / `realms.json` / `knowledge.json` / `volumes.json` / `spatial.json`，并写带条数与校验和的 `manifest.json`。写入是原子切换，不会留下半成品。查询数据只读分片：

```bash
python "<SKILL_DIR>/scripts/slices.py" --book "output/{书名}" list
python "<SKILL_DIR>/scripts/slices.py" --book "output/{书名}" check
python "<SKILL_DIR>/scripts/slices.py" --book "output/{书名}" read entities --names "某角色" --fields id,name,first_ch
```

`read` 默认精简字段、默认 limit 20；不要为查一个人把整份档案读进上下文。

误并 / 漏并可写书目录下的 `merge_overrides.json`（merge 先读）：

```json
{"merge":[["e_a","e_b"]],"split":{"e_x":["e_y"]},"canonical":{"e_cluster":"e_wanted"}}
```

主记录默认按「出现频次 > 首现章早」选，`canonical` 可覆盖。每次 merge 还会写 `progress.json`。

**别名撞上他人正名时不归并。** 某个实体的 `aliases` 里出现另一个独立实体的正名（A 的别名写着 B 的正名）时，merge 不再顺着别名把 A 并进 B。这类归并在长书上会把无关人物整片吸进主角，且被吸掉的角色再也不会单独成条。默认改为记冲突、两条保持独立：终端打印前几条，`merge-log.json` 的 `summary.alias_name_conflicts` 给总数、`alias_conflicts` 给全部明细。确实是同一个人的，在 `merge_overrides.json` 的 `merge` 里显式写一对即可归并；目标条目本身没有 `desc`、或 `desc` 里点名了 owner（如“外人眼中的某某”）这类明显的别名桶，仍按原逻辑自动归并。

**外貌类泛称不进别名索引。** “巨汉”“黑脸汉子”“锦衣中年修士”这种“修饰 + 人称”的复合写法不该成为把两个人连起来的边：两个无关角色各自都有“巨汉”作别名时，会在别名层串成一条链被一起合并。这类写法默认视为泛称，不参与别名归并。

书目录下若有可选的 `spatial.json`（`meta` / `places` / `spatial_relations`，及可选 `map_layout`，字段见 [schema-spatial.md](schema-spatial.md)），merge 会把其中 atlas 没有的地点 id 追加进 `places`（已存在则报冲突并跳过），`spatial_relations` 与 `map_layout` 原样写进 atlas 的 spatial 分片并校验引用的地点 id；没有该文件时，spatial 切片的 `spatial_relations` 为 `[]`，`map_layout` 缺失则 2D 回退拓扑。

境界体系以第 2 步的 `realms.json` 为准。合并输出里有一行“境界体系 N 级（来自 realms.json）”，数字对不上就是体系没写进去。抽取时写进 `power_history.realm` 的体系外名字会在这一步收进 `realms.pending.json`、扣下不写进 `atlas/`，并在终端报出待处理数量；到清单里写结论后重跑 merge 即可生效（见第 2 步“抽取时的体系外境界”）。

书名 / 作者 / 题材 / 平台 / 状态写在书目录的 `meta.json`：第一次 merge 传的标注会写入，之后重跑省略它们也不会被重置。要改就在命令行传一次，值会写回 `meta.json`；`atlas/meta.json` 每次都按“命令行 > `meta.json` > 默认”重算。合并输出里的“状态 …（来自 meta.json）”标明这次用的是哪来的值。

`--status` 默认「完结」：连载中的书第一次 merge 带 `--status 连载中`（或直接写进 `meta.json`）；都不给时终端会提示这是默认值，页头也会显示「完结」。

### 第 5 步 · 提及追踪（决定超期判得准不准）

```bash
python "<SKILL_DIR>/scripts/mentions.py" --book "output/{书名}" apply
```

这一步补 `last_mention_ch`：回全文找每条伏笔的指纹词最后一次出现在第几章。

**为什么必要**：只按“埋了多少章”判超期会大面积误报。第 7 章埋、第 196 章还在提的主线伏笔不该报警，第 20 章埋、第 73 章后再没提的才该。实测同一本书，只用埋设跨度判出 37 条超期，加上沉默时长后是 23 条，且剩下的是真问题。

指纹词的挑法：`mentions.py` 会从伏笔描述里取**出现的实体名**，按稀有度过滤掉“陆沉”这类满篇都有的名字，留 1–3 个只在少数章节出现的，并把结果**覆盖写回** `foreshadows[].keywords`。批次里手填的 `keywords` 不会被采用，只当抽取阶段的参考；描述里没有任何实体名时这条伏笔追不到，`last_mention_ch` 不写，判定退回埋设章，偏保守。

`apply` 会直接写回 `atlas/` 并重算 `status`，不用再跑一次 merge；只想看统计用 `report`，只反查地点首现章用 `places`。

### 地图视图（交给 map.md）

地图渲染单独放在 [map.md](map.md)。拆书阶段只负责生成合法的 `spatial_relations` 与 `map_layout`，不要在这里维护视觉参数、素材清单或标签字号。

- `spatial_relations` 的方向 / 距离 / 包含必须有原文证据，不得编造；没有原文句子就留空。
- `map_layout` 的字段规则（`mode` / `canvas` / `regions` / `nodes` / `terrain` / `routes` / `time_slices` / `atlas` / `stamps`）见 [schema-spatial.md](schema-spatial.md)。
- 示意 2D 的坐标可以随机 / 自动摆放，但只要求尊重 `places.parent` 包含关系；不写回 `places`、不当证据展示、不显示比例尺 / 经纬度，“旁边”“一天路程”不得折算成里数或像素。
- 地图的 atlas 配置、清单资产 + 9 类代码 / SVG 分工、层筛选、缩放 LOD、构建与浏览器核对，一律读 [map.md](map.md)；渲染规则以 [web-contract.md](web-contract.md) 为准。

### 第 6 步 · 校验

```bash
python "<SKILL_DIR>/scripts/validate.py" --book "output/{书名}"
python "<SKILL_DIR>/scripts/validate.py" --book "output/{书名}" --first-ch   # 有 chapters/ 时
```

校验失败只报告具体哪条不合法，**不要自行“修一下”**。空间关系与地图的校验规则见 [schema-spatial.md](schema-spatial.md) 的“validate 空间规则”“validate 地图规则”。

`--first-ch` 用 `chapters/` 原文反查每个地点的实际首现章，与 `first_ch` 不一致的进“首现”警告（实测一本 800 章的书能翻出几十条，多数是把“建立条目章”当成了首现章）。逐条核对后回写 `first_ch`，不要整批替换。

“证据”类问题说明证据不可用：坐标写法不是 `chN` / `chN:pM`、章号越界、段落号超过该章段数、`quote` 为空 / 超 120 字 / 含换行，或 `quote` 不在该坐标指向的那一段，都是**错误**，会挡住 `merge` 与出图。`quote` 在第 N 章整章里都找不到才是警告——重新分章、文本版本差异都可能是原因，要人判断改坐标还是改文本。关系与伏笔的证据都必须是 `{coordinate, quote}`（伏笔可为 `null`）；只写坐标会被直接判错。这些要回原文修，不能改校验规则绕过。没有 `chapters/` 原文时（投影副本、只分发 `atlas/`）段落与 `quote` 相关的检查自动跳过。

### 第 7 步 · 地点层级审计（执行者主导）

`validate` 只能判 `parent` 结构是否合法，判不了地理关系对不对。这一步由执行者读简介和原文来判断，脚本只负责把事实和线索摊开：

```bash
python "<SKILL_DIR>/scripts/place_levels.py" --book "output/{书名}" audit --report "output/{书名}/place-audit.md"
python "<SKILL_DIR>/scripts/place_levels.py" --book "output/{书名}" check
```

`audit` 给三样东西：

- **根节点**：只有大陆 / 海域 / 界面 / 独立异空间可以当 L1。国家、岛屿、坊市、宗门、洞府、石室出现在根上，基本就是缺父级。单一场景作品（短篇、都市单城、悬疑一镇）可以把唯一场景作为全书地理范围根，按 L1 处理，不必虚构上位大陆。
- **结构问题**：断链、缺层级、L1 有父级、L2+ 缺父级、L4 结构当根。跨级（L3 直接挂 L1）是合法关系，不再算结构问题；子级类型低于父级只作提示，不阻断。
- **简介线索**：脚本扫 `desc`，把提到的其他地点、语气（包含 / 邻近）和当前父级一起列出来。“包含”语气是较可能线索，“邻接 / 方向参考”通常不是父级。脚本不判定、不写回。

逐条判断要回原文，不要只信简介：

1. 简介写“X 内 / X 中 / X 上 / 位于 X / 属于 X”→ X 可能是地理父级。
2. 简介写“X 附近 / 与 X 交界 / 相邻 / 隔 X / 通往 X”→ 邻居、方向或连接关系，不是父级。
3. `level` 是地理类型，不是 parent 深度：父级 `level` 可以跨级（L1 下直接挂 L3 城池），不要为了“补级”虚构中间层；同级嵌套要有明确包含关系（宗门下堂口、岛上城池、秘境分区）。
4. `attrs.所属` 是政治 / 势力归属，不是地理父级；势力有驻地地点时挂驻地，不挂实体 id。
5. 简介里提到但原文没写的，以原文为准；简介可能只是在说邻国、邻接或势力范围。
6. 首现倒挂（父级 `first_ch` 晚于子级）多数是父级地名出现得晚，回原文确认，不要为了让顺序好看改错章。

确认后把结论写进书目录的 `place_levels.overrides.json`（按地点 id 写 `level` / `branch` / `parent`），再按 `merge → place_levels write → audit → validate` 重跑。`place_levels write` 会把推导结果同时写进 atlas 和这个文件，供下次 merge 读回；**已有的条目一律不动**——所以执行者改过的结论不会被脚本覆盖。只改 `atlas/` 会被下次 merge 冲掉。拿不准的保持现状，在 `place-audit.md` 里记一句为什么不动。

`audit` 的退出码只反映结构问题；简介线索是给执行者判断的，不会因为没改而失败。`place_levels.py ... check` 才是出图前的硬门槛：退出码 1 表示有地点定不了级（缺父级容器、父级自己也缺，或把宗门 / 洞府 / 殿阁写成了 L1 根）。要一次补掉能确定的部分就把子命令换成 `write`（只写结构上无争议的推导，拿不准的留空并列进 `--report` 的清单），别为了让校验通过给地点硬凑深度。缺 `parent` 但 `attrs` 写了所属势力时，`write` 会查该势力在 `entities` 里的驻地（`驻地` / `山门` / `所在地`），驻地在 `places` 里就把父级回挂过去——势力可以同时是组织和地点，但 `parent` 只写地点 id。不带子命令时默认 `check`，只读。

### 第 8 步 · 构建视图

```bash
python "<SKILL_DIR>/scripts/build.py" --book "output/{书名}"
```

把 `atlas/` 内嵌进 `template/viewer.html`，再内联 `template/viewer.js` 与样式，产出单文件 `index.html`（名字固定，不传 `--name`）。仓库把渲染模块平铺在 `template/*.js`，构建时按文件名拼成 `template/viewer.js`；安装包里是合并后的单文件。

构建前会自动跑一次 `validate.py`，有错误会拒绝出图；确实需要临时预览才加 `--skip-validate`。

**页面只由走完的流程产出。** 两个前置条件不满足时 `build.py` / `export.py` 都直接拒绝、不写文件：`atlas/` 不存在（还没 merge），或 `atlas/` 比 `out/batch-*.json` 旧；只有确实要看半成品才加 `--allow-stale`，别用它当默认。

### 第 9 步 · 疑点索引与截断副本

疑点由 `anomalies.py` 生成；每条必须有 `evidence`，没有证据不进入索引，`rule_error` 这类规则自身报错除外。疑点复核见 [audit.md](audit.md)。

```bash
python "<SKILL_DIR>/scripts/anomalies.py" --book "output/{书名}"
python "<SKILL_DIR>/scripts/project.py" --book "output/{书名}" --cutoff N
```

`project.py --cutoff N` 生成只看前 N 章的冻结副本，写好副本再分发；页面里的进度条只是浏览器内投影，真正不发布未来内容必须靠冻结副本。

---

## 参数总表

所有脚本用同一个 `--book "<书目录>"` 指书；`--out` 多数是**目录**，`catalog.py` 与 `failures.py export` 例外，写的是文件。`--out` 的解析规则全脚本统一：**给了相对路径按当前工作目录解析**，不按书目录；完全不传时才是书目录下的默认位置（`export` 的 `export/`、`project.py` 的 `project-N/` 等）。

- `chunk.py --book "<书目录>" --src <原文>`：`--limit N`（`--range ch1-chN` 的简写）、`--range ch1-ch50`（两者不能同时用）、`--min-chars 300`、`--mode <模式名>`、`--quiet`。
- `preview.py --book "<书目录>" --ch <章号>`：`--chars 0` 打印整章。
- `lint_batch.py --book "<书目录>" --batch <批次名|路径>`：单批校验，输出 error/warning，退出码 1 表示必须修；失败会记进 `out/failures.jsonl`。
- `failures.py --book "<书目录>" stats|list|export`：读失败记录，按错误码给出“记录数 / 不同问题数”，并列出低置信断言（`export` 产出按码分组的 markdown 清单）。
- `merge.py --book "<书目录>"`：`--title`、`--author`、`--genre`、`--platform`、`--status`、`--elapsed`、`--allow-lint-errors`（批次校验有 error 也强行合并，不推荐）。前五项可省略，默认读 `<book>/meta.json`；命令行传了就覆盖并写回。
- `realms.py --book "<书目录>" [scan|write|synthesize|review|check]`：不带子命令 = `scan` 只打印；`write` 扫描并写出 `realms.scan.json` + 权威 `realms.json`；`synthesize` 只按 scan + overrides 重新合成；`review` 列待确认项；`check <体系文件>` 分级校验（缺 atlas 时只校验体系文件）。
- `migrate_realms.py --book "<书目录>"`：迁移旧结构境界体系。
- `mentions.py --book "<书目录>" [scan|report|apply|places]`：默认 `scan`；`report` 加打印统计（`--min-silent` 默认 50）；`apply` 写入 `last_mention_ch`；`places` 反查地点首现章。
- `place_levels.py --book "<书目录>" [check|write|audit]`：默认 `check`（有地点定不了级退出码 1）、`write`（写入可确定的推导）、`audit`（只读辅助审计：导出根节点、结构问题与简介线索，交执行者判断）；前两者通用 `--report <md>`（逐条推导清单，供复核）、`--quiet`，`audit` 也接受 `--report <md>` / `--quiet`。
- `anomalies.py --book "<书目录>"`：`--out <目录>`（默认书目录）、`--live`、`--cutoff`、`--list`。
- `project.py --book "<书目录>" --cutoff N`：`--out <目录>`（默认 `<book>/project-N`，不能是书目录本身）、`--text safe|strict|raw`（默认 safe）、`--name <文件>`（另存一份单文件 JSON，默认只出 `atlas/`）、`--skip-validate`。
- `build.py --book "<书目录>"`：`--out <目录>`（默认书目录）、`--delivery single|assets|link`（默认 single）、`--template`、`--with-anomalies`、`--strict`、`--skip-validate`、`--allow-stale`（atlas 比批次旧时仍构建）。`--name` 仅用于另存副本；发布入口固定 `index.html`，不要用它改入口名。同目录若残留旧的 `atlas.html`，构建只提示不删除。
- `export.py --book "<书目录>" --format fs|md|csv|single|site|all`：`--out <目录>`、`--allow-stale`（同上）。
- `slices.py --book "<书目录>"`：子命令 `list` / `check` / `read <域> --names … --fields …`；`migrate` 迁移旧 `data.json`。
- `atlas_map.py` 与 `map_levels.py` 另需 `--project-root "<SKILL_DIR>"`，字段与用法见 [map.md](map.md)。

**批次边界与续跑不是脚本参数**：每批约 10 章、已完成批次跳过，属于执行者的工作方式——读 `progress.json`（由 merge 生成）决定从哪批继续。不要把不存在的 `--batch-size` / `--resume` 传给脚本，会报 `unrecognized arguments`。

---

## 硬性约束

1. **不要把整本原文塞进上下文。** 抽取由执行者按批（约 10 章）读取 `chapters/` 下的单章文件，写完批次 JSON 就丢弃原文。哪怕用户要求“你先读一遍整本”，也拒绝并解释：百万字读不进上下文，分批才可靠。
2. **不要内嵌原文到产物。** `index.html` 只含结构化数据，原文用坐标引用（`ch03:p12`）。
3. **不要跳过校验。** 数据不合法时 viewer 会崩，用户只会看到白屏。
4. **不要自己编造人物关系。** 抽取不到就留空，宁可图谱稀疏，也不要幻觉。
5. **证据方位不编造；示意 2D 可随机摆放。** `spatial_relations` 只吃带原文证据的 `direction` / `distance` / `contain` / `adjacent`；没有原文句子就留空，证据不足的层留在拓扑。`map_layout` 只表达 `places.parent` 包含关系，原文没写方位时可以随机 / 自动摆放，但必须避开建筑 stamp、题签和其他节点标签；示意坐标不写回 `places`，也不当成证据坐标展示。

---

## 失败处理

| 情况 | 处理 |
| --- | --- |
| 分章数明显错误 | 停下问用户章节格式 |
| 有短章被丢弃 | 看终端列出的章号，确认是否为原文真有短章；是就 `--min-chars 0` 重跑 |
| 单批 JSON 不合法 | 重写该批；连续失败则标记未完成，最后报告“共 N 批失败” |
| 别名消解召回率低 | 报告给用户，人工补 aliases 后重跑 merge |
| 两个角色被并成一条 | 查两侧是否共用职务 / 外貌 / 姓氏描述别名（大长老、老怪物、冷艳女子、某姓青年等）：这类别名已不参与归并；同批次共现的记录也不会被别名连起来。若仍被并，多为正名完全相同，`split` 拆不开，需改名或用限定名区分。重跑后看 `merge-log.json` 的 `realm_conflicts` 是否还剩两套修为值 |
| 境界顺序不对 | `realms.py review` 找可疑项，在 `realms.overrides.json` 写 `set_rank`，再 `realms.py synthesize`；不要手改 `realms.json`（下次合成就没了） |
| 中途中断 | 已完成批次保留，重跑只补缺失 / 未完成批次 |
| 校验失败 | 报告具体字段，不自行修改 |

---

## 已知限制（要主动告知用户）

- 疑点报告在已分析不足 100 章时会写入 `disabled_reason`（阈值 50 章大于最长沉默），首页会提示「0 条不等于没有问题」。

- 超长篇的耗时取决于执行者、机器和章节长度，不提供固定分钟数
- 别名消解在人物超过 500 个时准确率会下降
- 古文 / 半文言作品的实体抽取质量明显低于现代白话
- 第一版不支持 epub 里的图片和注释
- 若只分析了部分章节，超期判定以这部分章数为基准，不可套用全书口径；沉默区间的统计终点同样停在当前已拆到的位置
- 约 20% 的伏笔描述匹配不到实体名，退化成按埋设章判定，会偏保守
