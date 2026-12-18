---
name: webnovel-bone-atlas
description: 把长篇小说拆解为结构化世界档案，并生成可交互的单页设定地图集。适用于梳理人物与势力关系、境界体系、伏笔台账、地理层级、章节节奏与空间示意；支持抽取、校验、跨书对比、书内问答、疑点复核、多格式导出与阅读进度投影。当用户提供小说文本或书目录并要求整理设定、追踪伏笔、绘制世界地图、查询剧情或生成设定集时使用。
agent_created: true
version: 1.0.0
author: 灵感引擎工坊
---

# 拆书画骨

把小说文本整理为可检索、可验证、可发布的世界档案，并生成一份可双击打开的单页地图集。

## 适用场景

- 整理长篇作品的人物、势力、器物、境界、地点、概念与章节脉络。
- 追踪伏笔埋设与回收，统计沉默时长并标记超期线索。
- 按原文证据建立地理层级与示意地图，查看区域、路线、势力面与时态变化。
- 在写作过程中按阅读进度查看当时可知的世界状态，避免提前接触后文信息。
- 跨作品对比叙事指标，导出设定集、伏笔清单、静态站或单页档案。

## 工作方式

先确认用户要处理的是文本还是已有书目录，再按目标选择流程。完整抽取过程见
`references/analyze.md`；其余流程按需要读取对应参考文档，不必一次全部载入。

| 目标 | 参考文档 |
|---|---|
| 从文本建立档案 | `references/analyze.md` |
| 查询书内信息 | `references/ask.md` |
| 核对数据疑点 | `references/audit.md` |
| 对比两本书 | `references/compare.md` |
| 导出设定集 | `references/export.md` |
| 绘制与审计地图 | `references/map.md` |
| 地点层级判定 | `references/place-taxonomy.md` |
| 档案字段与规则 | `references/schema.md` |
| 空间数据与地图字段 | `references/schema-spatial.md` |
| 视觉与质量约定 | `references/style-and-qa.md` |
| 页面交互与按域加载 | `references/web-contract.md` |

## 一本书的目录

所有内容集中在一本书的目录中，后续命令只认这个目录。

```
书目录/
├── source.txt              原始文本
├── chapters/               分章结果
├── realms.json             境界体系
├── out/batch-*.json        分批抽取的候选数据
├── atlas/                  唯一权威档案（切片存储）
├── spatial.json            可选：空间证据与地图布局输入
├── anomalies.json          可选：疑点索引
└── index.html              构建产物：单页地图集
```

`atlas/` 是唯一数据目录。旧格式的顶层 `data.json` 需先迁移，迁移后不再读取。

## 常用流程

```bash
# 分章
python scripts/chunk.py --book <书目录> --src <书目录>/source.txt

# 建立境界体系并检查
python scripts/realms.py --book <书目录> scan
python scripts/realms.py --book <书目录> write

# 校验批次并合并
python scripts/lint_batch.py --book <书目录> --all
python scripts/merge.py --book <书目录>

# 校验档案并生成页面
python scripts/validate.py --book <书目录>
python scripts/build.py --book <书目录>
```

所有命令均支持 `--help` 查看该命令的参数；通用输出开关见下文。

## --json 契约

两个通用开关适用于全部命令：

| 开关 | 作用 |
|---|---|
| `--json` | 成功路径输出结构化结果。字段随命令不同，均含 `ok`、`status`、`command`、`book`。 |
| `--json-errors` | 把终止消息改为 JSON 输出到标准输出，便于程序读取；不传时错误文案与退出码保持原样。 |

错误结果的统一字段：

- `ok`：布尔值，表示是否成功。
- `status`：成功为 `ok`，失败为 `error`。
- `command`：命令名。
- `book`：书目录路径，未指定时为 `null`。
- `error.code`：数字退出码。
- `error.message`：终止消息。

`--json-errors` 由统一入口处理，不出现在单个命令的 `--help` 中。

## 关键约定

- **证据优先**：实体、关系、伏笔与空间描述都应能回溯到章节或段落坐标；引文必须与原文逐字一致。
- **境界全局唯一**：整本书只建立一套可比体系，定义句须含等级量词，不能逐批各自命名。
- **地点层级按类型**：`level` 表达地理类型（L1 地域 / L2 区域 / L3 地点 / L4 细节），不是父级深度；同一分支内保持一致。
- **伏笔状态按进度派生**：超期阈值按已分析章数计算，下限五十章。
- **阅读进度投影**：`project.py` 生成按章截断的副本；静态单页仍包含完整数据，真正不发布后文需由发布端生成截断副本。
- **示意地图不承担测绘**：坐标为叙事导航用途，不表示真实方位、比例或经纬度。

## 素材与页面

`assets/atlas-kit/` 提供地图底件，`assets/template/` 提供页面骨架、样式与交互。
构建时素材按清单内联或外链，页面支持三种交付形态：单文件、素材外链、按域加载。

## 署名与许可

灵感引擎工坊 · 版本 1.0.0。按 Apache License 2.0 分发，详见 `LICENSE` 与 `NOTICE`。
