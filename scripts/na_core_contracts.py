"""全域契约常量：数据版本、枚举、阈值与退出码语义。

本模块只放「跨模块共享且必须稳定」的取值。字段语义说明在
``references/schema.md``；此处是代码侧的唯一真源。
"""

from __future__ import annotations

# ---- 数据版本 -------------------------------------------------------------

DATA_SCHEMA_VERSION = "2.0"
REALMS_SCHEMA_VERSION = 3
REALMS_SCAN_SCHEMA = "realms-scan/1"
REALMS_OVERRIDES_SCHEMA = "realms-overrides/1"
SPATIAL_SOURCE_FILE = "spatial.json"

# ---- 档案切片 -------------------------------------------------------------

SLICE_NAMES = (
    "chapters",
    "concepts",
    "entities",
    "excluded",
    "families",
    "foreshadows",
    "knowledge",
    "meta",
    "places",
    "realms",
    "relations",
    "spatial",
    "view_index",
    "volumes",
)

# 合并后重建时需要整体覆写的切片
REBUILT_SLICES = ("entities", "relations", "chapters", "foreshadows",
                  "places", "concepts", "realms", "families", "excluded",
                  "knowledge", "volumes", "meta", "spatial", "view_index")

# ---- 读者向投影 -----------------------------------------------------------

# 布局开关：按进度裁剪简介时必须从原始属性回填，不属于剧透文本
LAYOUT_ATTR_KEYS = ("mainStamp", "extent")

TEXT_SAFETY_SAFE = "safe"
TEXT_SAFETY_STRICT = "strict"
TEXT_SAFETY_RAW = "raw"
TEXT_SAFETY_MODES = (TEXT_SAFETY_SAFE, TEXT_SAFETY_STRICT, TEXT_SAFETY_RAW)

# ---- 伏笔沉默阈值 ---------------------------------------------------------

SILENCE_BASE_CHAPTERS = 50
SILENCE_SPAN_RATIO = 0.15


def silence_threshold(analyzed_chapters: int) -> int:
    """伏笔超期阈值：已分析章数的一成五，且不低于 50 章。"""
    return max(SILENCE_BASE_CHAPTERS, int(analyzed_chapters * SILENCE_SPAN_RATIO))


# ---- 文本长度上限 ---------------------------------------------------------

MAX_QUOTE_CHARS = 120
MAX_SUMMARY_CHARS = 80
MAX_HOOK_CHARS = 30
MAX_FORESHADOW_CONTENT_CHARS = 50
MAX_DESC_CHARS = 100
MAX_SPATIAL_VALUE_CHARS = 40
MAX_SPATIAL_NOTE_CHARS = 60
MAX_MAP_NOTE_CHARS = 120

# ---- 枚举 -----------------------------------------------------------------

ENTITY_TYPES = ("character", "org", "item", "creature")
RELATION_TYPES = ("kinship", "marriage", "romance", "service", "mentorship",
                  "alliance", "conflict", "social")
CONFIDENCE_LEVELS = ("high", "medium", "low")
FORESHADOW_STATUSES = ("planted", "paid")
HOOK_TYPES = ("悬念", "反转", "冲突", "危机", "爽点", "无")
EMOTIONS = ("爽", "压抑", "紧张", "温情", "悲", "平")
CONCEPT_KINDS = ("worldview", "golden_finger", "technique", "item_grade",
                 "organization_rule", "prophecy")
PLACE_BRANCHES = ("continent", "ocean", "realm")
PLACE_LEVELS = (1, 2, 3, 4)
REALM_ORIGINS = ("enum", "cardinal", "suffix", "manual", "migrated")
SEVERITIES = ("high", "warning", "info")
DELIVERY_MODES = ("single", "assets", "link")
EXPORT_FORMATS = ("fs", "md", "csv", "single", "site", "all")

SPATIAL_KINDS = ("direction", "distance", "contain", "adjacent", "portal",
                 "travel_path", "road", "river", "separated_by", "in_between")
SPATIAL_DIRECTIONS = ("north_of", "south_of", "east_of", "west_of",
                      "northeast_of", "northwest_of", "southeast_of", "southwest_of")
SPATIAL_CONTAIN_VALUES = ("north_part", "south_part", "east_part", "west_part",
                          "center", "edge", "northeast_edge")
SPATIAL_ADJACENT_VALUES = ("borders", "nearby")
ROUTE_KINDS = ("portal", "travel_path", "road", "river")
REGION_SHAPES = ("land", "sea", "void")
MARKER_KINDS = ("city", "sect", "secret", "danger", "place", "none")
STAMP_POLICIES = ("landmarks", "all", "containers", "none")
REGION_SIZINGS = ("stamp-count", "extent", "content", "authored")
DETAIL_MODES = ("pixel-field", "list")

# ---- 标识符前缀 -----------------------------------------------------------

ID_PREFIX_ENTITY = "e_"
ID_PREFIX_RELATION = "r_"
ID_PREFIX_FAMILY = "fam_"
ID_PREFIX_REALM = "r_"
ID_PREFIX_PLACE = "p_"
ID_PREFIX_CONCEPT = "c_"
ID_PREFIX_FORESHADOW = "f_"
ID_PREFIX_SPATIAL = "sr_"
ID_PREFIX_REGION = "r_"
ID_PREFIX_POLITICAL = "pr_"
ID_PREFIX_ROUTE = "rt_"
ID_PREFIX_ANOMALY = "an_"

# ---- 退出码与结构化外壳 ---------------------------------------------------

EXIT_OK = 0
EXIT_ATTENTION = 1
EXIT_USAGE = 2

STATUS_OK = "ok"
STATUS_NEEDS_ATTENTION = "needs_attention"
STATUS_ERROR = "error"

ENVELOPE_KEYS = ("ok", "status", "command", "book")
