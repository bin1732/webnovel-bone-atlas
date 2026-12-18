# 网页地图契约

合并后的数据对象里，顶层的 `map_layout` 是地图唯一的数据源；存储位置是 `atlas/spatial.json`（源是书目录下的 `spatial.json`）。网页只读这一块，不读图片里的文字。

## 顶层

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| `mode` | string | 固定 `"schematic"` |
| `canvas` | `[100,100]` | 固定 0–100 归一化画布，原点左上 |
| `note` | string | ≤120 字，必须含“示意”或“非经纬度”（只写“叙事导航”会告警、不阻断构建） |
| `regions` | array | 地图的大色块，1–3 个 |
| `nodes` | array | 地点节点，必须有真实 `places` id |
| `terrain` | object | 山脊、河流、湖泊、小岛 |
| `routes` | array | 路线 / 航路 / 传送门 |
| `atlas` | object | 题签、印章、标记、景物、配色 |

## regions

```json
{
  "id": "r_yueguo",
  "name": "越国",
  "shape": "land",
  "layer": "p_yueguo",
  "label_at": [18, 68],
  "polygon": [[5,8],[62,10],[66,34],[62,56],[8,76]]
}
```

- `id`：必填，`r_` 开头、区内唯一。
- `name`：必填，区域名（渲染在固定锚点或区域面视觉中心，放不下就隐藏、不换位；缺失时审计报错）。
- `shape`：`land` / `sea` / `void`。`sea` 与 `void` 是明显主体；`land` 只做极淡水洗，不画粗边。
- `layer`：点击层切换后，这个区域只在对应层显示；可为 `null`（全层显示）。只接受 **L1/L2** 的地点 id——`layer` 指层归属，不是包含关系；指向 L3+ 的区域不会渲染，`atlas_map.py audit` 直接报 error（要画某个城的面，请指向它的 L1/L2 祖先，或用 `nodes` / `stamps` 表达）。
- `polygon`：≥3 个 `[x,y]`，0–100。
- `label_at`：可选的固定锚点，不随视口挪位，仅 L1 生效；未给出时区域名取区域面的视觉中心。区域名只定一个位置：固定位与别的文字冲突、或缩放到放不下时直接隐藏，不换位、不做逐帧避让。
- 区域 `layer` 指向的入口节点只用于层归属，不再单独画点；区域面本身就是一级地区。

## nodes

```json
{ "place": "p_qingyunshan", "x": 31, "y": 31, "layer": "p_dongyu", "rank": 1, "label": true }
```

- `place`：必须出现在 `data.places`，且一个 place 只出现一次。
- `rank`：`1` 始终显示标签；`2` 在约 1.25× 以上出现；`3` 更深。
- `label: false`：不显示文字，但仍画标记；适合纯装饰节点。
- `layer`：该节点属于哪个层；层过滤时节点和 attach 建筑一起隐藏。

## terrain

| 字段 | 形状 |
| --- | --- |
| `ridges` | `{points:[[x,y]...], width, region, name}` |
| `rivers` | 同上，`width` 是线宽 |
| `lakes` | `{polygon:[[x,y]...], region}` |
| `islets` | **必须是对象** `{x,y,r}`，不能写成 `[x,y,r]` 数组 |

`terrain` 只表达氛围和叙事方位，不是精确地形测绘。

## routes

```json
{ "s": "p_jishiji", "t": "p_qingyunshan", "kind": "travel_path", "curve": [[21,48],[24,43],[28,38]], "label": "山路" }
```

- `s` / `t`：必须是 `places` id。
- `id`：可选；`map_layout.time_slices[].routes` 用它引用这条路线，不写 id 时该切片只能按节点可见性过滤。
- `kind`：`portal` / `travel_path` / `road` / `river`。
- `curve`：可选控制点，渲染时 Catmull-Rom 平滑；不表示可测量距离。

## atlas

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `title` | object | `{text,x,y,size,direction:"vertical" 或 "horizontal",sealCh}` |
| `seal` | object | `{ch,x,y,size,angle}`；`ch` 必须单字；省略 `x/y` 自动落在题签下方 |
| `compass` | object/false | `{x,y,size,opacity}`；`false` 关闭 |
| `disclaimer` | object | `{text,x,y}`；建议“示意舆图 · 方位与比例非精确” |
| `markers` | object | `{place_id: "city" / "sect" / "secret" / "danger" / "place" / "none"}` |
| `titleByLayer` | object | `{layer_id: {text,sealCh,...}}`；切层时替换题签 |
| `stamps` | array | manifest 中 web 资产的摆放 |
| `stampPolicy` | string | 主图自动配楼的范围：`landmarks`（默认）/ `all` / `containers` / `none`；见下“主图双尺度” |
| `maxPerRegion` | int | 同一 L2 下自动 + 显式的 L3 根 stamp 合计上限，默认 2 |
| `regionSizing` | string | 区域面积计算方式：`stamp-count`（默认）/ `extent` / `content` / `authored` |
| `regionRadius` | object | `{base, step, min, max}`，区域半径 r(n) 的参数 |
| `regionPadding` | number | 父级面并进子级面后的外扩量 |
| `detailView` | object | `{enabled, mode, stamps, grid, maxDepth}`，局部图抽屉 |
| `seaTexture` | bool | 默认 `false`，代码画海面；`true` 叠 `water_sea_01` 纹理 |
| `terrainStamps` | bool | 默认山脊用 `terrain_ridge_01` webp；`false` 回退代码墨线 |
| `palette` | object | 可覆盖颜色 token |

`titleByLayer` 的 key 必须是当前 `regions[].layer` 或 `nodes[].layer` 的真实层 id。

## stamps

```json
{ "asset": "arch_sect_gate_01", "attach": "p_qingyunshan", "w": 8.4, "opacity": 0.86, "markerOffset": 3.0 }
```

| 字段 | 规则 |
| --- | --- |
| `asset` | 必须是 manifest 中 `web: true` 的资产 id |
| `attach` | 可选；有则跟随节点；节点必须存在且有 `nodes` 项 |
| `x` / `y` | 无 `attach` 时必填，0–100 |
| `w` | 画布宽度百分比，默认按类型 6–14；`attach` 到节点时实际宽度 = `w` × 1.4，自动配图再乘 rank/L4 系数 |
| `opacity` | 0–1，默认 0.86 |
| `rotation` | 角度（度），正值为顺时针 |
| `flip` | 布尔，水平翻转 |
| `anchor` | `"center"` 用中心；否则用资产 pivot（默认 `[0.5,0.875]`） |
| `markerOffset` | 建筑类 stamp 把节点标记往下推的距离，避免建筑压住标记 |
| `order` | 绘制顺序，小的先画 |
| `offsetY` | 仅 `attach` 时有效，相对节点的纵向偏移 |
| `layer` | 无 `attach` 时按层过滤；有 `attach` 时以节点层为准 |

**隐藏层规则**：节点被当前层过滤时，`attach` 的 stamp 直接不画，绝不落到画布中心。

**显式优先规则**：`attach` 的条目任何层级都画，不受 `stampPolicy` 约束；所以显式给 L4 / 嵌套 L3 配图时审计只警告、不拦截，楼会照画。

## 主图双尺度

主图与局部图各回答一个问题，渲染侧的分工是固定的（取值与审计见 [schema-spatial.md](schema-spatial.md)）：

- 主图：L1 底形 + L2 区域面 + **L3 根**地标的 stamp；其余地点是几何符号。
- `stampPolicy: all` 是完整回退，主图保持双尺度之前的全部行为。
- 没有 stamp 的地点：方 = 城 / 镇 / 村，三角 = 宗门 / 殿 / 观，菱 = 秘境 / 洞府 / 遗迹，圆 = 岛 / 礁，点 = 普通地点；大小只看 `rank`，颜色只表达分支或势力。
- 区域面只跟可见 L3 根地标数走，不跟素材宽度走；手写的 `regions[].polygon` 在这里只当上限与兜底。
- 局部图抽屉只读 `places.parent` 与 `map_layout.nodes` 的坐标，不请求 `_assets` 里的任何素材。

## 网页资产

资产清单见 `atlas-kit/manifest.json`，代码只按 `web/type/role` 取用。

## 颜色 token

| token | 默认 |
| --- | --- |
| `ink` | `#3B332A` |
| `accent` | `#A66A45` |
| `seal` | `#A93828` |
| `paper` | `#E8DCC5` |
| `water` | `#6E8E96` |
| `route` | `#8A7254` |

## 示意 2D 的摆放边界

- `map_layout` 只表达 `places.parent` 的包含关系；原文没写方位时，节点可以随机 / 自动摆放，不必留空。
- 随机摆放必须做碰撞避让，不得压住建筑 stamp、题签或其他节点标签；同一份数据用固定种子，避免刷新跳位。
- 随机坐标不是原文方位证据：不写回 `places`，不显示比例尺 / 经纬网，罗盘只作装饰。

## 不要写进数据的东西

- 固定题签字样、固定印章字、固定路线文字：这些必须来自 `atlas.title` / `atlas.seal` / `routes[].label`。
- 某一本小说的专名：只放世界数据，不放渲染代码。
- 本产品中的舆图不提供真实经纬度、严格比例尺或写实海岸线，这些内容不在其职责范围内。

## link 形态的按域加载

`build.py --delivery link` 不再生成单个 `data.js`，而是按域拆开：

- `atlas-web/core.js` 只放 `meta` / `volumes` / `realms` / `knowledge` 与构建期算好的计数，并置 `window.ATLAS_LAZY = true`；
- `atlas-web/*.js` 是按域生成的包装，形如 `window.ATLAS_SLICES.entities = [...]`
- `index.html` 首屏只引 `atlas-web/manifest.js` 与 `atlas-web/core.js`，点击标签时由 `setView()` 注入缺失的域，加载完成后用 `rebuildIndexes()` 重建索引再渲染；
- 视图所需域是固定表：图谱 `entities + relations`，百科 `entities + places + concepts`，地点志 `entities + places`，地图 `entities + places + spatial`，版图 `entities + relations + places + spatial`，节奏 `chapters`，境界 `entities + relations`，伏笔 `foreshadows + entities + chapters`；搜索首次使用时加载全部域。

`single` / `assets` 形态仍内嵌全量数据，双击即可用，不受此契约影响。
