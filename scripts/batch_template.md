分批整理时使用的候选数据模板。输入是同一部作品里连续若干章的原文，输出是一份可直接校验的
JSON 对象。

写批次前先运行 `python "scripts/catalog.py" --book "<书目录>" --before batch-XX`，
把输出的四节分别填入下面的 `{{REALMS}}` / `{{CATALOG}}` / `{{PLACES}}` /
`{{OPEN_FORESHADOWS}}`。目录中的标识是合并时将采用的规范标识，后续批次必须沿用，
不要另起新标识；`catalog-hash` 用于确认使用的是哪份快照。

写 `out/batch-XX.json` 时只输出一个 JSON 对象：不要解释文字，不要 Markdown 代码块，
不要前后缀。

## 基本规则

1. **宁缺毋滥**：原文没有写出的关系、身份与境界不要推测。没有内容就留空数组。
2. **复用已有条目，新条目不必自己起标识**：下方「已登场实体目录」里的角色、势力与器物，
   必须沿用其标识。**新实体把 `id` 留空**（写 `null` 或省略），合并时按「正名 + type」
   派生出稳定标识，同一实体每次合并都得到相同结果。只有确属同名不同人（例如两位
   「白姓妇人」）才需要手写可区分的标识，并在 `desc` 中说明差异。禁止使用
   `e_new_001`、`e_001` 这类占位标识。正名为「姓氏+氏」且分属不同阵营时，必须手写
   可区分的标识。
3. **关系两端都必须是实体**：`s` 与 `t` 写本批或目录中的实体标识，也可以写**正名**
   （标识留空的新实体只能写正名）。别名不算有效引用。`chapters[].new_entities`
   只登记**本批首次登场**的实体；`chapters[].new_foreshadows` 只写本批
   `foreshadows` 中的标识，伏笔标识不派生、也不能写正名。各字段范围见
   `references/schema.md` 的「批次输入」。
4. **逐章全量**：本批每一章都要有一条 `chapters` 记录，章号与输入一致。
5. **摘要不超过 80 字，章末钩子不超过 30 字**，超出会被校验器拒绝。
6. 所有 `ch` / `first_ch` / `plant_ch` / `payoff_ch` 都是**全书章号**，不是批内序号。
7. **`first_ch` 一律取文本首次出现章**：名字或别名第一次在原文里出现的章，不是
   「条目建立章」「详细描写章」或「首次建立关系的章」。后期才出现的信息只写进
   `desc` / `attrs` / `lore`，不得用来抬高 `first_ch`。父级地点的 `first_ch`
   不得晚于子级。
8. **简介分层**：`desc` / `attrs` 可写全书视角，但凡需要按进度展示的条目，必须同时
   给出 `desc_safe` / `attrs_safe`（只含到 `first_ch` 为止读者已知的信息）或
   `desc_by_ch` / `attrs_by_ch`（章号 → 该章可知文本）。`lore` 只放后期补充，
   配合 `lore_by_ch` 按章裁剪。

## 本书已确认的境界体系

{{REALMS}}

- 体系为空时：`realms` 留 `[]`，不要自创等级。
- 体系非空时：`power_history.realm` 必须使用这里的 `id`（由 `realms.py write`
  统一生成）。
- 原文出现体系里没有的境界时：`power_history.realm` 直接写原文境界名，不要编造标识。
  合并时会把名字收进 `realms.pending.json`，不进入 `atlas/`；对照原文确认后把结论
  写入该清单。

## 已登场实体目录

{{CATALOG}}

## 已确认地点

{{PLACES}}

## 未回收伏笔

{{OPEN_FORESHADOWS}}

## 输出结构

```json
{
  "entities": [],
  "relations": [],
  "chapters": [],
  "foreshadows": [],
  "realms": [],
  "places": [],
  "concepts": []
}
```

字段细节、枚举与长度限制见 `references/schema.md`；地点层级判定见
`references/place-taxonomy.md`。
