"""受控词表：跨入口共用的枚举值。

这些集合描述的是数据契约，不是某个入口的实现细节：校验口径与批次校验口径
必须取同一份，否则改一边就分叉。只收「取值只能是这几个」的字段；
层级推导这类规则不在这里。
"""

from __future__ import annotations

ENTITY_TYPES = {"character", "org", "item", "creature"}

RELATION_TYPES = {"kinship", "marriage", "romance", "service",
                  "mentorship", "alliance", "conflict", "social"}

CONCEPT_KINDS = {"worldview", "golden_finger", "technique",
                 "item_grade", "organization_rule", "prophecy"}

HOOK_TYPES = {"悬念", "反转", "冲突", "危机", "爽点", "无"}

EMOTIONS = {"爽", "压抑", "紧张", "温情", "悲", "平"}

# 地点的分支取值：陆地 / 海域 / 界域。缺省按陆地处理
GEO_BRANCHES = {"continent", "ocean", "realm"}
