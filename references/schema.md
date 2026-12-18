# 数据契约

面向**中文长篇网络小说**设计。不追求兼容古典小说——目标单一，字段才能贴紧网文的真实结构。

- 校验入口：`scripts/validate.py`；字段以当前脚本与数据实例为准
- 当前 `schema_version` 固定为 **`2.0`**（`validate.py` 硬校验，不是文档版本号）
- 这里仅说明各字段的含义，具体的素材条目数会变动，因此不在此固定记录
- 表格“必填”列的 `✓` 为必填，`—` 为可选

**章节索引**：顶层结构 → 读者向派生字段 → meta → volumes → realms（境界体系）→ entities（含 power_history）→ relations → chapters → foreshadows → knowledge → places → concepts → 校验规则。空间与地图（`spatial_relations` / `map_layout`）单独成文，见 [schema-spatial.md](schema-spatial.md)。批次（merge 的输入）见文末“批次输入”。

**题材差异**：玄幻 / 仙侠的 `realms` 必填；都市 / 悬疑可为空数组。但 `chapters` 和 `foreshadows` 对所有网文类型都必填——**没有伏笔的长篇网文不存在**，只是埋得深浅不同。

**字段演进要点**：`events` 已由 `chapters` 替代；`volumes` / `realms` / `chapters` / `foreshadows` / `knowledge` 为当前顶层字段。

---

## 顶层结构

投影后的档案可直接供 `build.py`、`validate.py` 与 `export.py` 使用；`_reader` 不写入文件，页面按 `coverage.chapters_done` 自行重算。别名只收录专称，泛称写进别名会让 `merge.py` 把不同角色合并。


```jsonc
{
  "meta":        { /* 元信息 */ },
  "volumes":     [ /* 分卷 */ ],
  "realms":      [ /* 境界 / 修为等级链 */ ],
  "entities":    [ /* 人物 / 势力 / 器物 / 异兽 */ ],
  "relations":   [ /* 实体之间的关系 */ ],
  "chapters":    [ /* 逐章摘要，全量覆盖 */ ],
  "foreshadows": [ /* 伏笔台账 */ ],
  "knowledge":   [ /* 三界认知：谁知道什么 */ ],
  "places":      [ /* 地点，支持层级 */ ],
  "spatial_relations": [ /* 空间关系，可选；每条带原文证据 */ ],
  "map_layout":  { /* 2D 示意坐标，可选；人工 / 自动近似摆放，非经纬度、非证据 */ },
  "concepts":    [ /* 世界观 / 金手指 / 功法 / 品阶 */ ]
}
```

---

## 投影派生字段（可选）

`atlas/` 是 merge 生成的最终产物、不要手改（下次 merge 会整体重建）；下面四个字段由脚本在生成产物时注入，**不是作者手写字段，也不进入** **`validate.py`** **的原始数据校验**。

| 字段 | 生成者 | 说明 |
| --- | --- | --- |
| `anomalies` | 疑点规则构建流程 | 疑点索引；对象结构见下方“疑点对象” |
| `_anomalyMeta` | `anomalies.py` / `build.py --with-anomalies` | 疑点统计、阈值、live 章、规则错误等；短样本另有 `disabled_reason` |
| `_mapLevels` | 地图分级计算流程 | 地图 M0–M4 分级；按层给 `direction_constraints` |
| `_reader` | 阅读进度流程 | `cutoff_ch / analyzed_ch / chapter_max / total_chapters / analysis_complete / is_spoiler_safe` |

**按章截断**：`filter_data(data, cutoff, redact_text=True)` 返回 UI 投影，只保留

- `first_ch <= cutoff` 的实体 / 地点 / 关系 / 概念 / 境界；
- `truth_ch/reader_known_ch <= cutoff` 的认知记录（没有真相章的不保留）；
- `plant_ch <= cutoff` 的伏笔（未来 `payoff_ch` 置 null）；
- `first_ch <= cutoff` 的地图节点 / 区域 / 路线 / stamp；
- 证据章不晚于 cutoff 的疑点。

不带章号、却可能写着后文的几类内容同样按进度处理：

- 关系的 `evidence` 只留已读章；证据全在未来的关系整条不保留（与空间关系同一规则）。页面不渲染关系证据，所以页面仍显示这条关系——这是两端唯一有意不同的地方。
- 伏笔的 `note` 按契约放的是回收期的真相：读者进度还没到回收章、且没读到最新分析章时，投影去掉未回收伏笔的 `note`；页面虽不渲染它，但搜索与实体面板会拿它做关键词匹配。
- `political_regions` 按势力实体的 `first_ch` 裁，控制的地点只留已读到的。
- `desc_by_ch` / `attrs_by_ch` / `lore_by_ch` 只保留已读章的键。

文字同样按进度裁：`entities / places / concepts / realms` 上的 `desc_safe` / `attrs_safe`（到 `first_ch` 为止可知）或 `desc_by_ch` / `attrs_by_ch`（章号 → 该章可知文本）优先于全书视角的 `desc` / `attrs`。`attrs` 被 safe 值整块替换时，两个**布局开关** `mainStamp` / `extent` 会从原始 `attrs` 回填保留（页面读的就是这两个键，见 [schema-spatial.md](schema-spatial.md) 与 [map.md](map.md)）：它们决定主图是否强制显示、区域面积怎么算，不属于剧透文本；其余键仍按 safe 值截断。以后新增同类布局键，要加进投影的 `LAYOUT_ATTR_KEYS` 白名单（`safeCopy` 就是按它回填的），否则会跟着 `attrs` 一起被替换掉。老数据只有全书简介时保留原文并写 `_text_safety.desc = "unbounded"`，UI 必须标“简介含全书信息”；`redact_text="strict"` 则直接隐藏这类文字，并去掉所有伏笔的 `note`。所以 `desc` 写成“后被用作阵眼”这类回收期口吻、又没给 `desc_safe`，读者从 `first_ch` 起就会读到后面才发生的事——`validate.py` 对此报“剧透”警告，修法是补 `desc_safe` / `desc_by_ch`，或把真相写进 `lore_by_ch`（按章裁掉未来部分）。实体没有 `note` 字段，写进去不会渲染。投影还会对可见地点做祖先闭包，补进来的节点带 `_structure_only=true` 且无文字，保证 `parent` 不悬空、路径能落到 L1。

一次性产出独立副本：`python "<SKILL_DIR>/scripts/project.py" --book "output/{书名}" --cutoff 50`（投影 + 祖先闭包 + 文本策略 + coverage 重算 + 自动 validate）。产物是 atlas 形态的书目录，`build.py` / `validate.py` / `export.py` 可直接对它运行；`_reader` 不写入文件，页面会按 `coverage.chapters_done` 自行重算。

这是**前端投影**，不替代服务端鉴权；真正不发布未来内容时应用 `project.py` 生成静态副本。

**疑点对象**（每条必须有 `id`；除 `rule_error` 这类规则自身报错外，至少一条 `evidence`）：

```jsonc
{
  "id": "an_fs_001",
  "kind": "foreshadow_unresolved",
  "kind_cn": "伏笔未回收",
  "severity": "info",          // high / warning / info
  "confidence": "high",        // high / medium / low
  "title": "抽髓丸：第 20 章埋，第 73 章后未再提",
  "detail": "沉默 427 章，超过当前阈值 75 章",
  "chapter_range": [20, 73],
  "entities": ["f_chousuiwan"],
  "evidence": [
    {"coordinate": "ch20:p8", "quote": "……"},
    {"coordinate": "ch73", "quote": "第 73 章后再未出现"}
  ],
  "reader_note": "可能是作者有意留白；读者自行判断",
  "verified": false,
  "silent_chapters": 427
}
```

坐标规则：源数据有段落坐标时用 `chN[:pM]`；当前 `chapters` 只有摘要、没有段落表时，规则引擎会退化为 `chN` 章节级证据。**不允许伪造** **`pM`。** 无证据的条目不会进入索引，`rule_error`（规则自身报错）除外——它本来就没有原文证据。

**写法只有两种**：`chN` 或 `chN:pM`，不写 `chN:M`（缺 `p`）。`pM` 指该章第 M 个非空段落，空行不计；`chunk.py` 写章节文件时已剥掉标题行，因此 **p1 是正文第一个非空段落，标题行不参与计数**。规则与 `seek.py` 一致；书目录下有 `chapters/` 时，`validate.py` 会核对段落号是否越界，并把 `quote` 与该章原文逐字比对（去空白后包含即可），对不上给“证据”警告。用 `preview.py --ch 1-10` 可以直接打印带段号的正文。

原文证据统一是对象 `{"coordinate": "chN[:pM]", "quote": "原文片段"}`：`quote` 逐字摘录同一段原文，≤120 字、不含换行。**`pM` 必须是这句话所在的那一段**：越界（该章没有第 M 段）或指到别的段都是错误，会挡住 `merge` 与出图；`quote` 在整章里都找不到是警告。关系（`relations[].evidence`）必填数组；伏笔的 `plant_evidence` / `payoff_evidence` 是单个对象或 `null`；空间关系仍用 `{ "ch": 12, "quote": "…" }`（见 [schema-spatial.md](schema-spatial.md)）。没有 `chapters/` 原文时，段落与 `quote` 的核对自动跳过。

---

## meta

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `schema_version` | string | ✓ | 固定 `2.0`；其它值直接校验失败 |
| `title` | string | ✓ | 书名 |
| `author` | string | ✓ | 作者 |
| `genre` | string | ✓ | 题材：`玄幻` `仙侠` `都市` `悬疑` `历史` `言情` `名著` … |
| `platform` | string | — | 首发平台：`起点` `番茄` `晋江` `七猫` `其他` |
| `status` | enum | — | `连载中` / `完结` / `太监` |
| `source_file` | string | — | 源文件名（不含路径） |
| `chars` | int | ✓ | **已分析部分**正文字数（= 已切章节字数） |
| `chars_full` | int | — | 源文件全文去空白字数；找不到源文件时与 `chars` 相同 |
| `chapters` | int | ✓ | 总章数 |
| `analyzed_at` | string | ✓ | 内容哈希（16 位 hex），同输入重复 merge 不变；不再是时间 |
| `model` | string | ✓ | 抽取方式标记；当前由执行者原生抽取，固定 `"manual"` |
| `cost_cny` | number | — | 兼容字段；当前固定 `0`，不参与分析 |
| `elapsed_sec` | int | — | 耗时（秒） |
| `coverage` | object | ✓ | `{ chapters_done, chapters_skipped }` |
| `blurb` | string | — | 首页书籍简介；优先取 book 目录 `meta.json` 的 `blurb`，否则从 `front-matter.txt` 的“内容简介”提取，≤160 字 |
| `note` | string | — | 备注 |

**网文特有**：`genre` 和 `platform` 不是装饰。番茄读者要“3 章 1 小爽”，起点可以“前 50 万字铺伏笔”——**节奏评分标准必须按平台区分**，这两个字段是判定基准。

---

## volumes

```json
[{ "id": "v1", "name": "某宗门", "ch_start": 1, "ch_end": 120, "summary": "主角入门至筑基" }]
```

网文以“卷”为结构单位，卷纲是作者的核心资产。没有 `volumes`，节奏分析只能按全书平均，看不出“某一卷开始水了”。

---

## realms（境界体系）· 网文核心

境界不是一个数组，而是**三个问题**：这本书有几套互不可比的体系（`families`）、每套体系里谁比谁高（`realms[].rank`）、哪些东西看着像等级但根本不是修为（`excluded`）。

```json
{
  "id": "r_3f2a91",
  "family": "fam_01",
  "path": null,
  "name": "一阶",
  "rank": 1,
  "stages": ["初期", "中期", "后期"],
  "first_ch": 4,
  "desc": "",
  "aliases": [],
  "origin": "enum",
  "confidence": 0.9,
  "verified": false,
  "conflicts": [],
  "evidence": { "coordinate": "ch7:p9", "quote": "……" }
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | ✓ | 不透明字符串，**任何代码不许解析它的结构**；改名请用 `aliases` |
| `family` | string | ✓ | 指向 `families[].id`；跨族不可比 |
| `path` | string \| null | — | 族内并行命名空间（多途径、多分支流派）；非 null 时 `(family, path, rank)` 唯一 |
| `name` | string | ✓ | 境界名 |
| `rank` | int | ✓ | **族内层次**。不要求连续：边给不出先后时就是并列 |
| `stages` | string[] | ✓ | 小境界；每级自己定，**没有族级默认** |
| `first_ch` | int | — | 名字首次出现的章号 |
| `origin` | enum | ✓ | `enum` / `cardinal` / `suffix` / `manual` / `migrated`，说明这条是谁说的 |
| `confidence` | float | — | 按 `origin` 映射（0.3–1.0），**只用于排序注意力，不是准入门槛** |
| `verified` | bool | ✓ | 人核过为 `true`；`false` 即“机器猜的初稿” |
| `conflicts` | object[] | — | `{with, quote_a, quote_b, note}`；证据互相矛盾时记录，**不决议** |
| `evidence` | object | ✓ | `{coordinate, quote}`；`check` 会验证引文真的能在原文搜到 |
| `desc_safe` / `desc_by_ch` / `attrs_by_ch` | — | — | 读者向投影用的按章安全文本，与 v3 并存 |

### families（可比域）

```json
{ "id": "fam_01", "name": "甲体系", "power_kind": "realm",
  "first_ch": 7, "desc": "", "verified": true,
  "evidence": { "coordinate": "ch7:p9", "quote": "……" } }
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | ✓ | `fam_` 前缀，一旦生成永不变 |
| `name` | string | ✓ | 体系名，取自定义句里动词前的主语。定义句里取不到主语时叫“默认”（第二个起叫“默认2”），没有定义句的族叫“体系N” |
| `power_kind` | enum | ✓ | `realm` / `external` / `technique_tier` |
| `first_ch` | int | — | 该体系首次出现章；**展示顺序由它派生**，不另存 order |
| `verified` / `evidence` | | — | 同上 |

`power_kind` 决定这一族在页面上算什么：

- `realm`：修为阶梯，进主战力视图，参与 `battles.gap`；
- `external`：外功、护体功法这类**有层级但不与修为同源**的东西。它有自己完整的 rank，所以**建 family，不排除**——排除等于丢数据；
- `technique_tier`：功法层级，甘特图换色并标注。

### excluded（看着像等级、其实不是）

```json
{ "name": "渡劫失败", "kind": "event", "reason": "动作短语，非境界名",
  "origin": "suffix", "evidence": { "coordinate": "ch88:p3", "quote": "……" } }
```

`kind`：`noise`（误召回）/ `event`（事件）/ `item`（物品、丹药）/ `place`（地名、宗门）/ `technique`（功法层级）。

**分岔规则**：有等级序列 → 建 family（必要时 `power_kind=external`）；没有等级序列 → 进 `excluded`。这条规则是判定时的第一道分岔。

### rank 为什么不连续

`rank` 只表达“谁比谁高”，不表达“隔几级”。书里只写了 A 低于 B、没写 A 与 C 的关系时，A 和 C 就是并列的同一个 rank —— 编一个连续序号等于替作者决定设定。`check` 因此只校验“边方向与 rank 单调一致”，不校验连续性。**展示序号**另有其人（见下）。

### 三个文件：机器 / 人工 / 权威

| 文件 | 谁写 | 能不能覆盖 | 作用 |
| --- | --- | --- | --- |
| `realms.scan.json` | `realms.py write` | 可整份重写 | 机器这一轮看到的结果；也是比对的参照 |
| `realms.overrides.json` | 执行者 / 人 | **不能** | 人工结论：接受、排除、改 rank、拆族、补 stages |
| `realms.json` | `realms.py synthesize` | 由合成结果覆盖 | 权威文件，下游只认它 |
| `realms.pending.json` | merge 写 `seen`，执行者写结论 | `seen` 每次重算，其余字段保留 | 抽取时遇到的体系外境界名；`status` 取 `pending`/`realm`/`alias`/`ignore` |

合成规则：`scan` 全量 − `overrides` 里 exclude 的 + overrides 新增的 + overrides 覆盖同名字段（`family` / `path` / `rank` / `stages` / `desc` / `aliases` / `verified`）+ overrides 的 `power_history`。匹配键是 **name（含 aliases）**，不是 id —— 所以重扫换 id、迁移换 id，都不会打掉人工补丁。

`overrides` 只写差异，不写全量：

```json
{
  "schema": "realms-overrides/1",
  "families": [{ "name": "乙体系", "power_kind": "external", "action": "add" }],
  "realms": [
    { "name": "一阶", "action": "accept" },
    { "name": "九阶", "action": "set_rank", "family": "甲体系", "rank": 9 },
    { "name": "结合体", "action": "exclude" }
  ],
  "excluded": [{ "name": "渡劫失败", "kind": "event", "reason": "动作短语" }],
  "power_history": {}
}
```

`action`：`accept` / `exclude` / `set_rank` / `set_stages` / `set_family` / `set_path` / `add` / `set_desc` / `add_alias`。

### 境界体系必须全局定义，禁止逐批各自建立

**逐批抽取会系统性毁掉境界数据。** 每批只看 10 章，看不到体系全貌；各批各自编号，合并后必然错乱。某书前 100 章的实测中，10 个批次里 9 个 `realms` 为空，剩下 1 个把某一级排成了最低，且 105 个实体的 `power_history` 全空。

正确做法两步，**第一步要在分批抽取之前**：

| 步骤 | 工具 | 产出 |
| --- | --- | --- |
| 1. 全文扫描并分族定序 | `scripts/realms.py --book "<书目录>" write` | `realms.scan.json` + `realms.json`（可直接 merge） |
| 2. 人工确认（可选但推荐） | `realms.py review` → 改 `realms.overrides.json` → `realms.py synthesize` | 权威文件按人工结论更新 |

扫描早于抽取，是为了让每批的 `power_history.realm` 从一开始就用同一套 id。

### 初稿、待确认、订正

`write` 默认就写权威文件，不设“审核通过才写文件”的闸门：分批抽取必须立刻有 id 表可用，否则退回各批自创 id 的老坑。质量靠三件事控制，而不是靠拦住不写：

- **可核实**：每条都带坐标 + 引文，`check` 验证引文真的在原文里；编不出来。
- **可排序**：`confidence` 升序就是“先看哪条”；`review` 直接给待确认清单。
- **可增量**：订正只写 `overrides`，不用重扫 800 章；重扫也不会冲掉订正。

`verified=false` 的条目在页面上以虚线、半透明显示，并标注来源（`enum` / `suffix` …），入口处显示“N 条待确认”——错误必须出现在用户会看的界面上，否则“等人指出”是空话。

### 校验

```bash
python "<SKILL_DIR>/scripts/realms.py" --book "output/{书名}" check realms.json
```

`check` 分三级：`error` 只留会让下游崩的（结构悬空、坐标格式错、引文查不到、章号未递增），其余一律 `warning`，**不阻塞 build**。“某词算不算境界”不该由脚本拦，该由页面呈现、人一句话推翻。

### 战斗力差 `battles.gap`

`gap` 只在**同一 `family` 且 `power_kind == realm`** 时填 `rank[a] - rank[b]`，跨族或跨类别填 `null` 并注明“不可比”。旧规则是“order 差”，v3 起不再有全局 order。

---

## entities

**id 怎么来**：新实体在批次里**可以不写 id**，merge 会按 `正名 + type` 派生（`e_` + 8 位 hex，同一实体每次合并都是同一个 id）。手写的可读 id 一律保留。只有“同名但确实是两个人”才需要人工区分（`e_bai_furen_a` / `e_bai_furen_b`）。**禁止 `e_new_001`、`e_001` 这类占位 id**——多个实体会共用它，merge 无从判断指谁，`lint_batch` 直接报错。

id 是**不透明句柄**：改名不改 id（用 `aliases`），也从 id 反推名字之外的含义。合并时主记录的选取靠“提及频次 > 首现章 > 批次序”，与 id 字面无关。

**为什么是 hash 而不是名字**：id 要满足 `^[a-z0-9_]+$`（`lint_batch` 直接校验），还要出现在 `merge_overrides.json` 的 merge/split 白名单和关系端点里当 join 键；中文名不能当键，拼音又会因多音字和拼写不统一让同一实体在不同批次拿到不同 id。hash 让“正名 + type”必然映射到同一个 id，不需要任何人记或约定。

**引用可以写正名**：`relations[].s` / `.t`、`chapters[].new_entities`、`chapters[].battles[].a` / `.b` 既能写实体 id，也能写**正名**——留空 id 的新实体只有名字可写，merge 会按“正名 → 最终 id”解析后写入。两点边界：

- **别名不参与解析**。写别名会报“不在本批实体中”：别名不是身份键，认了会把引用静默挂到别的实体上。改用正名或 id。
- **同批同名不同类型**时正名指不清，`lint_batch` 报 `entity_name_ambiguous`；把正名写全，确属两个不同实体就按上面“手写可区分 id”处理。

```json
{
  "id": "e_shenyan",
  "name": "沈砚",
  "type": "character",
  "group": "青岚宗",
  "parent": "e_qinglanzong",
  "aliases": ["砚哥", "沈师弟"],
  "desc": "……",
  "first_ch": 1,
  "last_ch": null,
  "attrs": { "性格": "谨慎", "金手指": "签到系统" },
  "power_history": [
    { "ch": 1,   "realm": "r_qi",    "stage": "三层", "note": "开局" },
    { "ch": 45,  "realm": "r_zhuji", "stage": "初期", "note": "服筑基丹" }
  ],
  "ranks": ["外门弟子", "内门弟子", "真传弟子"]
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | ✓ | `e_` 前缀，小写 + 下划线 |
| `name` | string | ✓ | 正名 |
| `type` | enum | ✓ | `character` / `org` / `item` / `creature` |
| `group` | string | ✓ | 阵营，决定节点颜色，建议 ≤ 10 种 |
| `parent` | string | — | **上级势力**（宗门下的分宗、分宗下的堂口），构成势力树 |
| `aliases` | string[] | ✓ | 别名（称号、外号、尊称），可为空 |
| `desc` | string | ✓ | 全书视角简介，≤ 100 字；投影时优先用安全层 |
| `first_ch` | int | ✓ | 名字 / 别名首次出现章，不是获得当前身份的章 |
| `last_ch` | int \| null | — | 最后出现章；`null` 表示仍未退场 |
| `attrs` | object | — | 全书视角自由键值 |
| `desc_safe` / `attrs_safe` | string / object | — | 到 `first_ch` 为止读者可知的简介 / 属性 |
| `desc_by_ch` / `attrs_by_ch` | object | — | 章号 → 该章可知文本（优先于 `_safe`） |
| `lore` / `lore_by_ch` | object | — | 全书视角补充设定；投影按章裁掉未来部分 |
| `power_history` | array | — | **战力时间线**，见下 |
| `ranks` | string[] | — | 仅 `org`：内部等级（宗主 / 长老 / 弟子），由低到高 |

> `aliases` 只装**专称**：本名、道号、外号、只属于这个人的尊称。组织职务与泛称（大长老、太上长老、掌门、族长、师兄、道友、老者、老怪物、冷艳女子、蒙面女子、某姓青年等）不是名字——两个不同角色都可能被这么叫，写进别名会让合并逻辑把两人连成一条，所属、境界、关系随之张冠李戴。这类别名不参与归并，`lint_batch.py` 会报 `entity_alias_generic` 警告，按原文里的专称改写。同一批次里同时出场的两个 id 也不会因共用别名归并。

### power_history（战力时间线）

```json
[{ "ch": 1, "realm": "r_qi", "stage": "三层", "note": "开局" }]
```

| 字段 | 说明 |
| --- | --- |
| `ch` | 达到该境界的章号，**不能回退**；同章允许多条（换境界或换小阶段各算一条） |
| `realm` | 对应 `realms[].id`；抽取批次里体系外的境界可写原文名字，merge 收进 `realms.pending.json` 并扣下不进 atlas |
| `stage` | 小阶段名，须在对应 `realms[].stages` 内 |
| `note` | 突破契机（“服筑基丹”） |

去重键是 `(ch, realm, stage)`：同章同境界同小阶段才算重复；小阶段不同是两条事实。人工时间线与批次条目同键时人工优先。

**这个字段能回答三个问题**：

1. 平均多少章升一级（节奏指标）
2. 第 N 章时某人是什么境界（战力对比）
3. 两章之间是否出现**境界倒退**（吃设定）

**名著不用这个字段**——网文的战力体系是核心设定，没它就没有“越级战胜”这种爽点结构。

---

## relations

**8 类封闭枚举**，不随版本变动。

```json
{ "s": "e_shenyan", "t": "e_suqing", "type": "mentorship",
  "label": "师徒", "weight": 0.9, "first_ch": 5, "confidence": "high",
  "evidence": [{ "coordinate": "ch05:p12", "quote": "李长老抬手，将他扶了起来" }] }
```

`confidence`（可选，`high` / `medium` / `low`，缺省按 `medium`）**不参与任何校验判定**，只决定这条断言是否进人工复核队列：证据是间接推断（从称呼、站位猜关系）、或原文只有一句就下结论的，标 `low`。合并时同一关系取**最差**一档，避免低置信记录被高置信那条吃掉；不写则不出现在 `atlas/relations.json` 里，`failures.py stats` 会把它算作“未标注”。

**关系是无向边。** `s` / `t` 只表示两端是谁，不表示方向：度数两端各 +1、连线不画箭头、势力版图按无序对归并，都不区分谁是 `s`。合并时按“无序实体对 + `type`”去重——反着写（`A→B` 与 `B→A`）是同一条关系，不该出现两条；后续批次补的新证据并进 `evidence`，不会另起一条。取值规则：`weight` 取最大、`confidence` 取最差、`first_ch` 取最小、`evidence` 取并集。同一对实体可以有多条**不同类型**的关系（同门兼敌对），它们不会合并。

`evidence` 必填且不能是空数组（可多条），元素是 `{coordinate, quote}`：坐标只能写 `chN` 或 `chN:pM`，`quote` 逐字摘录该段原文（≤120 字、不含换行）。`validate.py` 会拒绝纯坐标字符串与多余字段，并在有原文时核对段落号与原文命中。

| type | 中文 | 判定 |
| --- | --- | --- |
| `kinship` | 血亲 | 血缘、宗族 |
| `marriage` | 婚姻 | 夫妻、道侣、婚约 |
| `romance` | 情感 | 爱慕、暧昧（不含已成婚 / 道侣） |
| `service` | 从属 | 主仆、上下级、门客 |
| `mentorship` | 师承 | 授业、传功 |
| `alliance` | 同盟 | 结盟、合作、恩义 |
| `conflict` | 敌对 | 仇怨、对抗、追杀 |
| `social` | 交游 | 同门、道友、泛交 |

**多关系叠加**：同一对实体可以同时有多种关系（同门兼敌对），每条都保留、人物面板逐条列出；图谱把它们按各自 `type` 的样式叠画在同一对节点之间，`weight` 只影响标签优先级与节点间的引力距离，不改线宽。同一对 + 同一 `type` 反着写的两条会在合并时并成一条（见上）。

**不要往这里塞伏笔或战斗记录**——那会污染这个封闭枚举，跨书对比直接失效。伏笔走 `foreshadows`，战斗见 `chapters[].battles`。

---

## chapters（逐章摘要）· 全量覆盖

```json
{
  "ch": 1,
  "title": "穿越成废物",
  "words": 3200,
  "volume": "v1",
  "summary": "沈砚穿越到某宗门杂役身上，激活签到系统……",
  "hook": "系统提示：七日内未签到，宿主将彻底死亡",
  "hook_type": "危机",
  "emotion": "压抑",
  "tension": 0.6,
  "new_entities": ["e_shenyan", "e_xitong"],
  "new_foreshadows": ["f_yupei"],
  "battles": []
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `ch` | int | ✓ | 章号 |
| `title` | string | ✓ | 章节标题（已清洗） |
| `words` | int | ✓ | 本章字数 |
| `volume` | string | — | 所属卷 id |
| `summary` | string | ✓ | 摘要，**≤ 80 字** |
| `hook` | string | — | 章末钩子，**≤ 30 字**；无钩子留空 |
| `hook_type` | enum | — | `悬念` `反转` `冲突` `危机` `爽点` `无` |
| `emotion` | enum | — | `爽` `压抑` `紧张` `温情` `悲` `平` |
| `tension` | number | ✓ | 0–1 情节强度 |
| `new_entities` | string[] | — | 本章首次登场的实体 |
| `new_foreshadows` | string[] | — | 本章埋下的新伏笔 |
| `battles` | array | — | 战斗记录，见下 |

### battles（战斗记录）

```json
[{ "a": "e_shenyan", "b": "e_wanghu", "result": "win",
   "gap": 2, "note": "越两个小境界取胜" }]
```

`a` / `b` 必须是 `entities` 里已有的 id，不能是同一个人；旧字段 `s` / `t` 已废弃，校验器会直接拒绝。`gap` = 双方境界的 `rank` 差（正数表示 a 更强）；**只在同一 `family` 且 `power_kind=realm` 时填数值，跨族填 `null`**。**这是检测“战力崩坏”的原始数据**：主角越 5 个境界打赢，要么是爽点设计，要么是崩了，需要作者自己判断。

### 派生指标（不存储，由 viewer / compare 现算）

| 指标 | 计算方式 | 平台基准 |
| --- | --- | --- |
| 章末钩子率 | `hook` 非空章数 / 总章数 | 番茄 ≥ 80%，起点 ≥ 60% |
| 爽点间隔 | 相邻 `emotion=爽` 章号差的中位数 | 番茄 3 章，起点 10 章 |
| 平均章字数 | `words` 均值 | 番茄 4000，起点 6000 |
| 情绪曲线 | 按章号绘制 `emotion` 序列 | — |

**这些是产品卖点，不是学术指标。**

**非全量分析**：`coverage.chapters_done` 记录**已分析的章数**，`chapters` 数组可以只存关键章。两者不一致时（`len(chapters) < chapters_done`），节奏指标必须标注“不完整”，也不能拿去跨书对比。

---

## foreshadows（伏笔台账）· 网文最痛的痛点

```json
{
  "id": "f_yupei",
  "content": "集市救下的乞丐塞给他一枚刻着云纹的玉佩",
  "plant_ch": 12,
  "plant_evidence": { "coordinate": "ch12:p8", "quote": "乞丐把一枚云纹玉佩塞进他手里" },
  "payoff_ch": 87,
  "payoff_evidence": { "coordinate": "ch87:p3", "quote": "苏清失声道：这是掌门信物" },
  "status": "paid",
  "thread": "身世之谜",
  "importance": 0.85,
  "note": "玉佩是某宗门掌门信物"
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | ✓ | `f_` 前缀 |
| `content` | string | ✓ | 埋了什么，**≤ 50 字**；只写 `plant_ch` 当时读者看得到的东西，回收期的真相放进 `note` |
| `plant_ch` | int | ✓ | 埋设章 |
| `plant_evidence` | object \| null | — | `{coordinate, quote}`；埋设段原文，坐标形如 `ch12:p8` |
| `payoff_ch` | int \| null | — | 回收章；未回收为 `null` |
| `payoff_evidence` | object \| null | — | `{coordinate, quote}`；回收段原文，未回收为 `null` |
| `last_mention_ch` | int \| null | — | 最后一次被提及的章，由 `scripts/mentions.py` 生成 |
| `keywords` | string[] | — | 指纹词，由 `scripts/mentions.py` 按正文重算并覆盖；手填只作参考 |
| `evergreen` | bool | — | 常驻设定：不进 overdue 统计，页面单列“常驻设定” |
| `status` | enum | ✓ | `planted` / `paid` / `overdue` / `dropped`。**派生字段**，但必须写成快照：缺失或与派生规则不符时校验直接报错，规则见下 |
| `thread` | string | — | 所属线索，便于分组查看 |
| `importance` | number | ✓ | 0–1，影响告警优先级 |
| `confidence` | enum | — | `high` / `medium` / `low`，缺省按 `medium`；只用于分流人工复核，不参与门禁 |
| `note` | string | — | 补充说明 |

**别把回收期写进 `content` / `desc`**：页面只按 `plant_ch` / `first_ch` 截断整条记录，**不会改写文本**。所以 `content` 写成“后来做了阵眼”“最终揭开是…”这类回收期口吻，读者在埋设章就会看到结局；实体 `desc` 同理，写成全书视角又没有 `desc_safe` 时，读者从 `first_ch` 起就会读到后面才发生的事。回收期的真相放 `note`（只参与关键词匹配、不渲染），或给实体补 `desc_safe` / `desc_by_ch`。`validate.py` 对“后来 / 后被 / 最终 / 结局 / 其实是 / 真相是”这类措辞报“剧透”警告（有 `desc_safe` 的实体不报）。

### status 判定规则

**`status` 是派生字段，不是源头数据。** 存储时写入的是快照，校验器会用下面的规则重算并比对，不一致直接报错。

| status | 条件 |
| --- | --- |
| `paid` | `payoff_ch` 非空，且与 `plant_ch` 不同 |
| `dropped` | 作者明确放弃（**唯一需要人工标注的状态**） |
| `overdue` | `payoff_ch` 为空 **且** `当前章 - 最后提及章 > 阈值` |
| `planted` | 其余情况 |

**只有明确的回收章才算** **`paid`。** 仅 `last_mention_ch` 更新、没有 `payoff_ch` 的，仍按沉默时长归入 `overdue` 或 `planted`；viewer 会把这类记作“最后提及 · 仅提及”，不会显示成已回收。

**判超期看“沉默时长”，不看“埋了多久”。** 这是伏笔判定的关键修正：

```text
span   = 当前章 - plant_ch        埋了多久
silent = 当前章 - last_mention_ch  多久没管它   ← 判定用这个
```

第 7 章埋、第 196 章还在提的主线伏笔，跨度 190 章但不是遗忘；而第 20 章埋、第 73 章后再没提的支线，沉默 127 章才是真问题。只按 span 判会把很多仍在推进的主线误判成超期；用 silent 后剩下的才是真该补的。

`last_mention_ch` 由 `scripts/mentions.py` 生成：从伏笔描述里提取实体名作关键词，按稀有度筛掉满篇都有的名字，再回全文定位每次提及的章号。

**阈值 = max(50, 已分析章数 × 0.15)**。全书分析时“已分析章数”就是总章数：1000 章的书阈值 150 章；120 回的名著阈值 50 回。只拆前 200 章时按 200 算，否则用总章数的 15% 会让所有坑永远不超期。

**这个阈值必须动态**。固定值对短书太松、对长书太紧，告警就没人看了。

**脚本侧必须统一调用** 伏笔规则模块里的阈值和状态派生；浏览器运行时必须同步同一套公式。曾经因为页面用全书章数、脚本用已分析章数，界面显示 0 条超期而导出文件写 37 条，同一个数据两套结论。

**为什么派生**：如果 `status` 是手写死的，作者每更新一章都要回头改一遍所有伏笔状态，必然漏。派生规则保证“当前章一推进，超期告警自动更新”。

### 这一张表是产品的核心卖点

作者打开报告，第一眼要看到的是“**你有 7 个伏笔超过阈值还没回收**”，而不是一张人物关系图。

关系图谱服务于读者的查阅体验，而线索台账面向创作者的写作管理，后者的实用价值更为突出。

---

## knowledge（三界认知隔离）

```json
{
  "id": "k_zhuansheng",
  "fact": "沈砚是穿越者，前世是程序员",
  "truth_ch": 1,
  "reader_known_ch": 1,
  "known_by": [
    { "entity": "e_shenyan", "ch": 1 },
    { "entity": "e_suqing", "ch": 156 }
  ]
}
```

| 字段 | 说明 |
| --- | --- |
| `truth_ch` | 客观真相确立的章（作者视角） |
| `reader_known_ch` | 读者何时知道 |
| `known_by` | 哪些角色在何时知道 |

**用途：检测“配角开天眼”。** 如果某角色在 `ch 30` 说出了 `truth_ch: 1` 但 `known_by` 记录他 `ch 50` 才知道的事，就是剧透穿帮。

这是 P1 功能，但**字段要先定**——后加会要求全量重跑。

---

## places

```json
{ "id": "p_qingniuzhen", "name": "青牛镇", "parent": "p_jingzhou",
  "level": 3, "branch": "continent",
  "desc": "……", "first_ch": 2, "attrs": { "所属": "七玄门" } }
```

网文常见多层级：大陆 → 区域 / 州 / 国 → 城池 / 山脉 / 坊市 → 宗门 / 家族 / 洞府。`parent` 链任意深，但**不能成环**。

`places` 只有 `parent` 包含关系，**没有坐标、方位、距离字段**。示意 2D 的布局坐标可以按包含关系随机 / 自动摆放，只用于叙事导航，不写回 `atlas/places.json`，也不写进地点数据。

### 地理层级 L1–L4

`level` 表示**地理类型**，不是 `parent` 深度；`branch` 表示一级分支。完整规则见 [place-taxonomy.md](place-taxonomy.md)。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `level` | int 1–4 | L1 大陆 / 海洋 / 界面；L2 区域 / 州 / 国；L3 城池 / 山脉 / 坊市 / 群岛；L4 宗门 / 家族 / 洞府 / 岛屿 / 秘境 |
| `branch` | enum | `continent` / `ocean` / `realm`；子地点继承 L1 |
| `virtual` | bool | 可选。无真实上位地名时使用的分支容器，不是剧情地点；`first_ch` 写 `0` |
| `map_layer` | bool | 可选。该地点仍是地图层根；地图层计算到这里停止上溯 |
| `geo_order` | int | 可选。同层 L1 的阅读顺序，不参与层级判定 |
| `desc_safe` / `attrs_safe` | string / object | 到 `first_ch` 为止可知的描述 / 属性，投影优先使用 |
| `desc_by_ch` / `attrs_by_ch` | object | 章号 → 该章可知文本，投影取 ≤ cutoff 的最大章 |
| `_structure_only` | bool | 派生。投影时为补齐祖先后链加入的节点，只有结构没有文字 |

**硬规则**：

- 除 L1 外必须有 `parent`；沿 `parent` 上溯必须终止在 `level=1` 的地点。**L1 不能空**。单一场景作品（短篇、都市单城、悬疑一镇）可以把唯一场景记为 L1 范围根，不必虚构上位大陆。
- `first_ch` 取地名 / 别名在原文**首次出现**的章，不是条目建立章或详写章；父级 `first_ch` 不得晚于子级。校验器会对此出警告，`mentions.py --book "<书目录>" places` 可反查原文首现章交叉核对。
- 子级 `level` 是地理类型，可以跨级（L3 城池直接挂 L1 大陆），不要为了补级虚构中间层；允许同级嵌套：国下挂州仍是 L2，岛上城池与岛同为 L3，宗门下堂口同为 L4。
- L1 用真实地名，**不追加“大陆”“海域”“秘境”等后缀**；分支由 `branch` 表达。
- 找不到地理上级时，先看所属势力有没有驻地地点（`entities[].attrs` 的 `驻地` / `山门` / `所在地`）：有就挂驻地，没有才挂最近已知 L1/L2。`parent` 只写地点 id，不写 `e_` 实体 id；同一个势力可以同时是 `entities` 里的组织和 `places` 里的驻地节点，二者靠名称与 `attrs.所属` 关联。
- L1 不能是宗门、洞府、殿阁、石室、屋舍这类 L4 结构；它们必须有地理父级，不能兜底成根节点。

---

## spatial_relations 与 map_layout（可选）

空间关系、地图成熟度分级、`map_layout` 示意坐标、`spatial.json` 结构与校验规则、禁忌，统一在 [schema-spatial.md](schema-spatial.md)；只在拆书产地图或排查地图问题时读，其余流程用不到。

---

## concepts

```json
{ "id": "c_xitong", "kind": "golden_finger", "name": "签到系统",
  "desc": "……", "first_ch": 1,
  "rules": ["每日签到得随机奖励", "连续签到有额外加成"],
  "limits": ["不能签到自己没有的东西"] }
```

`kind` 枚举：

| kind | 含义 | 例子 |
| --- | --- | --- |
| `worldview` | 世界规则 | 灵气复苏、位面法则 |
| `golden_finger` | 金手指 | 签到系统、老爷爷、重生记忆 |
| `technique` | 功法 / 技能 | 某玄功 |
| `item_grade` | 品阶体系 | 黄玄地天、凡品灵品仙品 |
| `organization_rule` | 组织规则 | 宗门贡献点制度 |
| `prophecy` | 预言 / 谶语 | 判词、天命 |

`rules` / `limits` 只对 `golden_finger` 必填——**金手指必须有代价，否则剧情没张力**。这一条能帮作者自查。

---

## 批次输入（`out/batch-*.json`）· 抽取阶段

上面的各节是 merge 的**产物**（`atlas/`）；这一节是 merge 的**输入**，字段写给抽取执行者看，引用字段的写法同时被 `lint_batch.py` 与 `merge` 执行。批次结构与写作要求另有 `scripts/batch_template.md`。

batch 是 merge 的输入，不是最终产物；字段语义与写作要求见 `scripts/batch_template.md`。引用字段能写什么由引用声明确定，本表由契约生成，不要手改。

### `entities` · 人物 / 势力 / 器物 / 异兽

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | str | — | 留空则按 name + type 派生；同名不同人才手写 |
| `name` | str | ✓ | 正名 |
| `type` | enum | ✓ | character / org / item / creature |
| `group` | str | — | 阵营；空按“其他” |
| `parent` | str \| null | — | 势力树的上级实体 id |
| `aliases` | list[str] | — | 专称；职务、泛称不要写 |
| `desc` | str | — | 全书视角，≤100 字 |
| `desc_safe` | str | — | 到 first_ch 为止可知的简介 |
| `attrs` | object | — | 属性；同名安全版 attrs_safe |
| `attrs_safe` | object | — | 读者此刻可知的属性 |
| `lore` | object | — | 后期补充，配合 lore_by_ch 按章裁掉 |
| `lore_by_ch` | object | — | 章号 → 该章可知文本 |
| `first_ch` | int | ✓ | 文本首次出现章，不是条目建立章 |
| `last_ch` | int \| null | — | 最后一次出现章 |
| `power_history` | list[object] | — | `{ch, realm, stage, note}` |
| `ranks` | list | — | 同类排名等补充 |

### `relations` · 实体之间的关系（无向）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `s` | ref | ✓ | 引用字段，见下方“引用字段” |
| `t` | ref | ✓ | 引用字段，见下方“引用字段” |
| `type` | enum | ✓ | kinship / marriage / romance / service / mentorship / alliance / conflict / social |
| `label` | str | — | 展示用短标签 |
| `weight` | number | — | 0–1；缺省 0.5 |
| `first_ch` | int | — | 这条关系首次成立 / 被提到的章 |
| `confidence` | enum | — | high / medium / low；缺省 medium |
| `evidence` | list[object] | ✓ | `{coordinate, quote}`，逐字摘录 |

### `chapters` · 逐章摘要（每章一条）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `ch` | int | ✓ | 全书章号，不是批内序号 |
| `title` | str | — | 章名 |
| `words` | int | ✓ | 本章字数 |
| `volume` | str | — | `v1` 形式 |
| `summary` | str | ✓ | ≤80 字 |
| `hook` | str | — | 章末钩子，≤30 字 |
| `hook_type` | enum | — | 悬念 / 反转 / 冲突 / 危机 / 爽点 / 无 |
| `emotion` | enum | — | 爽 / 压抑 / 紧张 / 温情 / 悲 / 平 |
| `tension` | number | — | 0–1 |
| `new_entities` | list[ref] | — | 本批首次登场，见下方“引用字段” |
| `new_foreshadows` | list[ref] | — | 本批伏笔 id，见下方“引用字段” |
| `battles` | list[object] | — | `{a, b, result, gap, note}`；a/b 是人物，见下方“引用字段” |

### `foreshadows` · 伏笔台账

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | str | ✓ | 显式 id，不派生；首次出现后逐批复用 |
| `content` | str | ✓ | 只写 plant_ch 当时读者看得见的东西，≤50 字 |
| `plant_ch` | int | ✓ | 埋设章 |
| `plant_evidence` | object | ✓ | `{coordinate, quote}` |
| `payoff_ch` | int \| null | — | 回收章；未回收为 null |
| `payoff_evidence` | object \| null | — | `{coordinate, quote}` |
| `status` | enum | — | planted / paid / overdue / dropped；由 merge 重算 |
| `thread` | str | — | 线索标签，内容相似度归并时用来区分 |
| `importance` | number | — | 0–1 |
| `confidence` | enum | — | high / medium / low |
| `keywords` | list[str] | — | 稀有专名；mentions.py 会重算覆盖 |
| `evergreen` | bool | — | 常驻设定，不计超期 |
| `note` | str | — | 回收期真相，不渲染 |

### `realms` · 境界体系（批次只写空数组）

批次里固定写 `[]`；体系由 `realms.py` 生成，不在这里新建境界。

### `places` · 地点（可复用）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | str | ✓ | `p_<地名 slug>`，跨批次唯一 |
| `name` | str | ✓ | 地名 |
| `parent` | str \| null | — | 地理上级的地点 id 或地名，不写实体 id |
| `level` | int | ✓ | 1–4，规则见 references/place-taxonomy.md |
| `branch` | enum | ✓ | continent / ocean / realm |
| `desc` | str | — | 全书视角 |
| `desc_safe` | str | — | 到 first_ch 为止可知的描述 |
| `first_ch` | int | — | 地名首次出现章 |
| `attrs` | object | — | `attrs.所属势力` 放势力归属 |
| `attrs_safe` | object | — | 读者此刻可知的属性 |
| `aliases` | list[str] | — | 别名 |

### `concepts` · 世界观 / 金手指 / 功法 / 品阶

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | str | ✓ | `c_<slug>` |
| `kind` | enum | ✓ | worldview / golden_finger / technique / item_grade / organization_rule / prophecy |
| `name` | str | ✓ | 概念名 |
| `desc` | str | — | 全书视角 |
| `desc_safe` | str | — | 到 first_ch 为止可知 |
| `first_ch` | int | — | 首次出现章 |
| `rules` | list[str] | — | 金手指必填 |
| `limits` | list[str] | — | 金手指必填：代价 |
| `aliases` | list[str] | — | 别名 |

### 引用字段

| 字段 | 范围 | 允许写法 | 说明 |
| --- | --- | --- | --- |
| `relations[].s` | 本批 + 目录 | id / 派生 id / 正名 | — |
| `relations[].t` | 本批 + 目录 | id / 派生 id / 正名 | — |
| `chapters[].battles[].a` | 本批 + 目录 | id / 派生 id / 正名 | 参战方必须是人物 |
| `chapters[].battles[].b` | 本批 + 目录 | id / 派生 id / 正名 | 参战方必须是人物 |
| `chapters[].new_entities` | 本批 | id / 派生 id / 正名 | 本批首次登场；跨批的已在前面批次登记过 |
| `chapters[].new_foreshadows` | 本批 | id | 本批伏笔，只认显式 id（不派生）；合并时按归并结果改写为最终 id |

别名一律不可引用（别名用于归并，不用于引用）；合并不动 id，旧 id → 最终 id 的重映射在 merge 阶段完成。

---

## 校验规则

1. 所有引用（`relations.s/t`、`chapters.new_entities`、`foreshadows.id` 被引用、`places.parent`、`entities.parent`、`power_history.realm`）必须存在
2. `id` 全局唯一，跨 entities / places / concepts / realms / foreshadows 不重复
3. `relations.type` 必须在 8 类内
4. `weight` / `tension` / `importance` 在 0–1
5. `realms[].family` 存在、`(family, path, rank)` 唯一、同族 `name` 唯一；`rank` 不要求连续
6. `power_history[].ch` 不能回退（同章允许多条），`realm` 必须在体系中，且 `stage` 属于对应 `realms.stages`；体系外名字由 merge 收进清单，不该出现在 atlas 里
7. `places.parent` 与 `entities.parent` 各自不能成环
8. `chapters[].ch` 唯一且都落在 1..chapters；全量分析时须覆盖 1..已分析章数，摘要摘录时允许断档（校验器给警告）
9. `foreshadows.payoff_ch` 若存在必须 ≥ `plant_ch`
10. `coverage.chapters_done + chapters_skipped == chapters`

空间关系（`spatial_relations`）与 `map_layout` 的校验规则见 [schema-spatial.md](schema-spatial.md) 的“validate 空间规则”（规则标签“空间”）与“validate 地图规则”。
