"""地点层级的终端渲染与报告文件。

措辞是对外契约：上层流程会按这些行做筛选与判断，改动措辞会影响既有脚本。
"""

from __future__ import annotations

from pathlib import Path

NEIGHBOR_PREVIEW = 10
UNKNOWN_PREVIEW = 8


def print_audit(result: dict, quiet: bool = False) -> None:
    """审计统计；非安静模式下逐条列出结构问题与线索。"""
    print(f"地点层级审计：{result['total']} 个地点 · {len(result['roots'])} 个根"
          f" · 结构问题 {len(result['issues'])} · 较可能线索 {len(result['hints'])}"
          f" · 邻接参考 {len(result['neighbors'])}")
    print("  根：" + "、".join(f"{root['name']}(L{root['level']})"
                              for root in result["roots"]))
    if not quiet:
        for row in result["issues"]:
            print(f"  ✗ [{row['code']}] {row['place']}：{row['detail']}")
        for row in result["hints"]:
            print(f"  ? [{row['code']}] {row['place']}：{row['detail']}")
        if result["neighbors"]:
            names = "、".join(row["place"] for row in result["neighbors"][:NEIGHBOR_PREVIEW])
            print(f"  · 邻接/方向参考 {len(result['neighbors'])} 条（通常不是父级）：{names}"
                  + ("…" if len(result["neighbors"]) > NEIGHBOR_PREVIEW else ""))


def audit_report(result: dict, path: Path) -> None:
    """把审计结果写成 markdown。"""
    lines = ["# 地点层级审计报告", "",
             f"- 地点 {result['total']} · 根 {len(result['roots'])}"
             f" · 结构问题 {len(result['issues'])}"
             f" · 较可能线索 {len(result['hints'])}"
             f" · 邻接参考 {len(result['neighbors'])}", "",
             "## 根节点", ""]
    lines += [f"- {root['name']}（`{root['id']}`）L{root['level']}"
              for root in result["roots"]]
    lines += ["", "## 结构问题", ""]
    lines += ([f"- **{row['code']}** {row['place']}：{row['detail']}"
               for row in result["issues"]] or ["- 无"])
    lines += ["", "## 较可能线索（简介 / 首现 / 重名）", "",
              "> 简介只按「包含」语气和层级筛候选；是否改 `parent` 要回原文确认。", ""]
    if result["hints"]:
        lines += ["| 类型 | 地点 | 说明 |", "|---|---|---|"]
        for row in result["hints"]:
            lines.append(f"| {row['code']} | {row['place']} | {row['detail']} |")
    else:
        lines.append("- 无")
    lines += ["", "## 邻接 / 方向参考（通常不是父级）", ""]
    if result["neighbors"]:
        lines += ["| 地点 | 说明 |", "|---|---|"]
        for row in result["neighbors"]:
            lines.append(f"| {row['place']} | {row['detail']} |")
    else:
        lines.append("- 无")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def print_rows(rows, quiet: bool) -> None:
    """逐条推导结果；安静模式下不打印，只看退出码。"""
    if quiet:
        return
    for place, got, why, ok in rows:
        mark = "✓" if ok else "✗"
        level = got.get("level", "-")
        branch = got.get("branch", "-")
        print(f"  {mark} {place.get('id'):<26} {place.get('name', ''):<12} "
              f"L{level} {branch:<10} {why}")


def print_summary(todo, filled, unknown, broken, root_suspects, total) -> None:
    """待补概况与需要人工处理的三类地点。"""
    print(f"\n待补 {len(todo)} 个地点：可推导 {len(filled)} · 需人工判定 {len(unknown)}"
          f"（总 {total}）")
    if unknown:
        print("  需人工补 parent 或类型的地点：" +
              "、".join(f"{place.get('name')}({why})" for place, why in unknown[:UNKNOWN_PREVIEW]) +
              ("…" if len(unknown) > UNKNOWN_PREVIEW else ""))
    if broken:
        print("  层级结构错误：" +
              "、".join(f"{place.get('name')}({place.get('id')}) L{place['level']} 没有 parent"
                       for place in broken[:UNKNOWN_PREVIEW]) +
              ("…" if len(broken) > UNKNOWN_PREVIEW else ""))
    if root_suspects:
        print("  疑似缺父级的 L1 结构：" +
              "、".join(f"{place.get('name')}({place.get('id')})"
                       for place in root_suspects[:UNKNOWN_PREVIEW]) +
              ("…" if len(root_suspects) > UNKNOWN_PREVIEW else ""))


def write_derive_report(path: Path, data_path: Path, todo, filled, unknown,
                        broken, root_suspects, rows) -> None:
    """把逐条推导过程写成 markdown。"""
    lines = ["# 地点层级推导报告", "",
             f"- 数据：`{data_path.as_posix()}`",
             f"- 待补 {len(todo)} · 可推导 {len(filled)} · 需人工 {len(unknown)}"
             f" · 层级结构错误 {len(broken)} · L1 结构 {len(root_suspects)}", "",
             "| id | 名称 | 父级 | 推导 level | 推导 branch | 依据 | 状态 |",
             "|---|---|---|---|---|---|---|"]
    for place, got, why, ok in rows:
        lines.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
            place.get("id"), place.get("name"), place.get("parent") or "-",
            got.get("level", "-"), got.get("branch", "-"), why,
            "已推导" if ok else "需人工"))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"  报告 {path}")


def print_written(target, count: int) -> None:
    """写回结果。"""
    print(f"  写入 {target}")
    print(f"  推导结果写入 place_levels.overrides.json（{count} 条），下次 merge 会读回")
