# 拆书画骨

把一部长篇小说整理为结构化世界档案，并生成一份可双击打开的单页地图集。

地图素材与页面渲染全部随技能内置，运行时不依赖任何外部服务，也不需要 API 密钥。

![示意地图底件](assets/atlas-kit/resource_geo_l1_continent_ink_01.webp)

## 它能做什么

- **建立世界档案**：从原文抽取人物、势力、器物、境界、地点、概念与章节脉络，逐条保留证据坐标。
- **追踪伏笔**：记录埋设与回收，按已分析章数计算沉默时长，标出超期线索。
- **绘制示意舆图**：按原文证据建立地理层级与空间关系，渲染区域、路线、势力范围与时态切片。坐标为叙事导航用途，不表示真实方位或比例。
- **按阅读进度浏览**：生成按章截断的副本，只呈现读者当前可知的世界状态。
- **查询与复核**：在书内检索实体与线索，核对数据疑点，跨作品比较叙事指标。
- **多形态导出**：单文件页面、素材外链站点、设定集文本、表格与阅读投影副本。

## 快速开始

```bash
# 1. 分章
python scripts/chunk.py --book <书目录> --src <书目录>/source.txt

# 2. 建立境界体系
python scripts/realms.py --book <书目录> scan
python scripts/realms.py --book <书目录> write

# 3. 校验批次并合并
python scripts/lint_batch.py --book <书目录> --all
python scripts/merge.py --book <书目录>

# 4. 校验并生成单页地图集
python scripts/validate.py --book <书目录>
python scripts/build.py --book <书目录>
```

产物为 `<书目录>/index.html`，直接用浏览器打开即可。所有命令支持 `--help` 查看完整参数。

## 目录结构

| 路径 | 用途 |
|---|---|
| `SKILL.md` | 技能入口：适用场景、工作方式与关键约定 |
| `references/` | 分主题的规则与字段文档（分析、查询、审计、对比、导出、地图、空间、校验等） |
| `scripts/` | 22 个命令入口与内部模块 |
| `assets/atlas-kit/` | 内置地图素材与清单 |
| `assets/template/` | 页面骨架、样式与交互脚本 |

## 通用输出开关

| 开关 | 作用 |
|---|---|
| `--json` | 成功路径输出结构化结果 |
| `--json-errors` | 把终止消息改为机器可读的 JSON，便于程序读取 |

## 许可

灵感引擎工坊 · 版本 1.0.0。按 Apache License 2.0 分发，许可全文见 [LICENSE](LICENSE)，署名信息见 [NOTICE](NOTICE)。
