#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""site_metrics.py -- 地块几何 / 指标 / 判读提示（只读 design.json）。

这不是「自动设计」，也不替代场地七读。它把 design.json 里已经有的边界、
退线、建筑、道路、广场、水面、树木、路径、等高线，换算成可复核的几何
证据，并给出「值得回到 site-methods.md 哪张卡」的提示。提示只用于提问。

用法
  python scripts/site/site_metrics.py <design.json>
  python scripts/site/site_metrics.py <design.json> --json
  python scripts/site/site_metrics.py <design.json> --json --out out/site-metrics.json
  python scripts/site/site_metrics.py <design.json> --md --out out/site-metrics.md

输出
  - 用地面积 / 周长 / 紧凑度 / 长短轴 / 长轴方位
  - 八向边界长度与占比（N/NE/E/SE/S/SW/W/NW）
  - 保守可建范围（最小退线内缩）与占比
  - 高差 / 坡度估算（site.context.relief_m 或 contours）
  - 乔木冠层面积与覆盖率、路径长度与密度
  - compute_metrics 的指标摘要
  - 判读提示（对应 site-methods.md 的类型卡）
  - warnings（缺失数据、几何异常）

依赖：只依赖标准库与同仓库 scripts/core/design_io.py。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

# 允许从 scripts/site/ 直接运行：把 scripts/core 放进 sys.path。
_CORE = Path(__file__).resolve().parents[1] / "core"
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

import design_io  # noqa: E402


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _f(v, nd=2):
    """数值格式化；None 显示为破折号。"""
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (int, float)):
        return ("{:,.%df}" % nd).format(float(v))
    return str(v)


def _pct(v):
    if v is None:
        return "—"
    return ("{:.1f}%".format(float(v) * 100.0))


def _bearing_label(deg):
    """0=N, 90=E；八向。"""
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return dirs[int((float(deg) + 22.5) // 45.0) % 8]


def _axis_label(deg):
    """0–180 的轴方位；0=N-S, 45=NE-SW, 90=E-W, 135=SE-NW。"""
    labels = ["N-S", "NE-SW", "E-W", "SE-NW"]
    return labels[int((float(deg) + 22.5) // 45.0) % 4]


def _clean_boundary(boundary):
    pts = design_io.as_pts(boundary)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _long_axis_deg(pts):
    """PCA 主轴方位（0=N, 90=E），返回 0–180。"""
    n = len(pts)
    if n < 2:
        return None
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - cx) ** 2 for p in pts)
    syy = sum((p[1] - cy) ** 2 for p in pts)
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in pts)
    if abs(sxx - syy) < 1e-9 and abs(sxy) < 1e-9:
        return 0.0
    theta = 0.5 * math.atan2(2.0 * sxy, sxx - syy)  # 与 +X 的夹角
    deg = (90.0 - math.degrees(theta)) % 180.0
    return round(deg, 1)


def _edge_stats(pts):
    """返回八向边界长度与占比；外法线按 CCW 多边形。"""
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    acc = {d: 0.0 for d in dirs}
    if len(pts) < 3:
        return {d: {"length_m": 0.0, "share": 0.0} for d in dirs}
    ccw = design_io.normalize_ccw(pts)
    total = 0.0
    for i in range(len(ccw)):
        x1, y1 = ccw[i]
        x2, y2 = ccw[(i + 1) % len(ccw)]
        dx, dy = x2 - x1, y2 - y1
        seg = math.hypot(dx, dy)
        if seg <= 1e-9:
            continue
        # CCW 多边形的外法线：(dy, -dx)
        nx, ny = dy / seg, -dx / seg
        bearing = (math.degrees(math.atan2(nx, ny)) + 360.0) % 360.0
        acc[_bearing_label(bearing)] += seg
        total += seg
    out = {}
    for d in dirs:
        out[d] = {
            "length_m": round(acc[d], 2),
            "share": round(acc[d] / total, 4) if total > 0 else 0.0,
        }
    return out


def _slope_class(pct):
    if pct is None:
        return None
    if pct < 3:
        return "平缓"
    if pct < 8:
        return "缓坡"
    if pct < 15:
        return "中坡"
    if pct < 25:
        return "陡坡"
    return "急坡"


def _as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# 分析
# ---------------------------------------------------------------------------
def analyze(design_path):
    design = design_io.load_design(design_path)
    warnings = []
    site = design.get("site") or {}
    boundary = _clean_boundary(site.get("boundary", []))
    if len(boundary) < 3:
        raise ValueError("site.boundary 少于 3 个点，无法计算地块几何")

    area = design_io.poly_area(boundary)
    perimeter = design_io.poly_perimeter(boundary)
    compactness = (4.0 * math.pi * area / (perimeter ** 2)) if perimeter > 0 else None
    minx, miny, maxx, maxy = design_io.bbox(boundary)
    width, depth = maxx - minx, maxy - miny
    aspect = (max(width, depth) / min(width, depth)) if min(width, depth) > 0 else None
    axis_deg = _long_axis_deg(boundary)

    # 退线：取最小退线做保守可建范围；只用于提示，不替代逐边退线。
    setbacks = site.get("setbacks") or {}
    sb_vals = [_as_float(v) for v in setbacks.values()] if isinstance(setbacks, dict) else []
    sb_vals = [v for v in sb_vals if v is not None and v >= 0]
    min_sb = min(sb_vals) if sb_vals else 0.0
    buildable = boundary
    buildable_area = area
    if min_sb > 0:
        inner = design_io.offset_polygon(boundary, min_sb)
        if inner:
            buildable = inner
            buildable_area = design_io.poly_area(inner)
        else:
            warnings.append(
                "按最小退线 %.2fm 向内偏移失败（边界可能过窄或凹角过多），"
                "保守可建范围未计算；请逐边核对退线。" % min_sb
            )
            buildable_area = None

    # 高差：优先 site.context.relief_m，其次 contours 的高程极差。
    ctx = site.get("context") or {}
    if not isinstance(ctx, dict):
        ctx = {}
    relief = _as_float(ctx.get("relief_m"))
    relief_source = "site.context.relief_m" if relief is not None else None
    if relief is None:
        elevs = []
        for el in design.get("elements", []) or []:
            if el.get("kind") == "contour":
                v = _as_float(el.get("elevation"))
                if v is not None:
                    elevs.append(v)
        if elevs:
            relief = max(elevs) - min(elevs)
            relief_source = "contours(elevation max-min)"
    slope_pct = _as_float(ctx.get("slope_pct"))
    if slope_pct is None and relief is not None and area > 0:
        # 粗略估算：高差 / sqrt(面积)，不是坡面真实坡度。
        slope_pct = relief / math.sqrt(area) * 100.0
        slope_source = "relief/sqrt(area)（粗估）"
    else:
        slope_source = "site.context.slope_pct" if slope_pct is not None else None

    # 乔木冠层：按 radius 圆面积求和，未扣重叠。
    trees = [el for el in (design.get("elements") or []) if el.get("kind") == "tree"]
    canopy = 0.0
    for t in trees:
        r = _as_float(t.get("radius", t.get("r")))
        if r and r > 0:
            canopy += math.pi * r * r

    # 路径：总长度与每公顷密度。
    paths = [el for el in (design.get("elements") or []) if el.get("kind") == "path"]
    path_len = 0.0
    for p in paths:
        pts = design_io.as_pts(p.get("points", []))
        if len(pts) >= 2:
            path_len += design_io.polyline_length(pts)

    metrics = design_io.compute_metrics(design, warnings)

    geometry = {
        "area_m2": round(area, 2),
        "perimeter_m": round(perimeter, 2),
        "compactness": round(compactness, 4) if compactness is not None else None,
        "bbox_width_m": round(width, 2),
        "bbox_depth_m": round(depth, 2),
        "bbox_aspect": round(aspect, 2) if aspect is not None else None,
        "long_axis_deg": axis_deg,
        "long_axis_label": _axis_label(axis_deg) if axis_deg is not None else None,
        "edge_exposure": _edge_stats(boundary),
        "setbacks": setbacks if isinstance(setbacks, dict) else {},
        "min_setback_m": round(min_sb, 2),
        "buildable_area_m2_conservative": round(buildable_area, 2) if buildable_area is not None else None,
        "buildable_ratio_conservative": (
            round(buildable_area / area, 4) if buildable_area is not None and area > 0 else None
        ),
        "relief_m": round(relief, 2) if relief is not None else None,
        "relief_source": relief_source,
        "slope_pct_estimate": round(slope_pct, 2) if slope_pct is not None else None,
        "slope_source": slope_source,
        "slope_class": _slope_class(slope_pct),
        "tree_count": len(trees),
        "canopy_area_m2": round(canopy, 2),
        "canopy_ratio": round(canopy / area, 4) if area > 0 else None,
        "path_count": len(paths),
        "path_length_m": round(path_len, 2),
        "path_density_m_per_ha": round(path_len / (area / 10000.0), 2) if area > 0 else None,
    }

    hints = _hints(area, compactness, aspect, relief, slope_pct, metrics, ctx, warnings)
    if not ctx:
        warnings.append("未提供 site.context；类型判读只能依赖几何/指标，请补七读证据。")

    return {
        "design": str(Path(design_path).resolve()),
        "site": {
            "area_m2": geometry["area_m2"],
            "perimeter_m": geometry["perimeter_m"],
            "north_deg": site.get("north_deg"),
        },
        "geometry": geometry,
        "metrics": metrics,
        "context": ctx,
        "hints": hints,
        "warnings": warnings,
    }


def _hints(area, compactness, aspect, relief, slope_pct, metrics, ctx, warnings):
    """把几何信号翻译成「回到哪张卡」的提示；不自动定类型。"""
    hints = []
    seen = set()

    def add(card, signal, question):
        if card in seen:
            return
        seen.add(card)
        hints.append({"card": card, "signal": signal, "question": question})

    if area < 3000:
        add("pocket", "用地 <0.3ha", "先判是口袋公园、夹缝开发还是街角；周边界面与用户是谁？")

    if compactness is not None and compactness < 0.45:
        add("linear", "边界紧凑度 <0.45（狭长/不规则）", "连续性靠什么维持？哪个断点最致命？")
    if aspect is not None and aspect >= 3:
        add("linear", "包围盒长宽比 ≥3", "节点放在哪里？每段是否同一套铺装/标识？")

    if (relief is not None and relief >= 5) or (slope_pct is not None and slope_pct >= 8):
        add("slope", "高差 ≥5m 或估算坡度 ≥8%", "人从最低点到最高点走几条坡？水往哪里排？")

    water_ratio = ((metrics.get("water_area") or 0) / area) if area > 0 else 0.0
    if ctx.get("water") or water_ratio >= 0.08:
        add("waterfront", "临水或水面占比 ≥8%", "设计洪水位是多少？哪些设施允许被淹？")

    # C00 骨架没有建筑/图元时，greenRatio 会按 100% 扣除法算，不能据此判生态。
    has_green_evidence = (metrics.get("footprint_area") or 0) > 0 or "explicit green" in (metrics.get("green_basis") or "")
    if (metrics.get("greenRatio") or 0) >= 0.5 and has_green_evidence:
        add("ecological", "绿地率 ≥50%", "保护/修复/利用怎么分区？哪些地方人不能进？")

    if (metrics.get("max_height") or 0) >= 24 or (metrics.get("max_stories") or 0) >= 8:
        add("highrise", "最大高度 ≥24m 或 ≥8 层", "塔楼/裙房/地面关系是什么？空中花园怎么到达？")
    elif area < 3000 and (metrics.get("density") or 0) >= 0.4:
        add("infill", "小地块 + 建筑密度 ≥40%", "主入口与消防车道能否在同一条窄边共存？")

    heritage = ctx.get("heritage")
    if heritage:
        add("historic", "site.context.heritage 非空", "哪些必须原样保留？新体量退到多远才不抢？")
    access = ctx.get("access") if isinstance(ctx.get("access"), dict) else {}
    if ctx.get("transit") or access.get("metro_m") is not None:
        add("transit", "site.context 提到地铁/公交", "一个老人从站台到地面，走几步、换几次电梯？")

    for t in ctx.get("types") or []:
        if isinstance(t, str) and t:
            add(t, "site.context.types 声明", "这是诊断还是标签？为什么不是其他类型？")

    return hints


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
def to_markdown(result):
    g = result["geometry"]
    m = result["metrics"]
    lines = []
    lines.append("# 地块指标：%s" % result["design"])
    lines.append("")
    lines.append("> 自动指标只用于提问与复核，不替代 `site-methods.md` 的七读与判断。")
    lines.append("")
    lines.append("## 一、基本")
    lines.append("")
    lines.append("| 项 | 值 |")
    lines.append("|---|---|")
    lines.append("| 用地面积 | %s m² |" % _f(g["area_m2"]))
    lines.append("| 周长 | %s m |" % _f(g["perimeter_m"]))
    lines.append("| 紧凑度 4πA/P² | %s |" % _f(g["compactness"], 3))
    lines.append("| 包围盒 | %s × %s m |" % (_f(g["bbox_width_m"]), _f(g["bbox_depth_m"])))
    lines.append("| 长宽比 | %s |" % _f(g["bbox_aspect"]))
    lines.append("| 长轴方位 | %s°（%s） |" % (_f(g["long_axis_deg"], 1), g["long_axis_label"] or "—"))
    lines.append("| 最小退线 | %s m |" % _f(g["min_setback_m"]))
    lines.append("| 保守可建面积 | %s m²（%s） |" % (
        _f(g["buildable_area_m2_conservative"]), _pct(g["buildable_ratio_conservative"])))
    lines.append("")
    lines.append("## 二、边界朝向")
    lines.append("")
    lines.append("| 朝向 | 长度 m | 占比 |")
    lines.append("|---|---:|---:|")
    for d in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]:
        e = g["edge_exposure"][d]
        lines.append("| %s | %s | %s |" % (d, _f(e["length_m"]), _pct(e["share"])))
    lines.append("")
    lines.append("## 三、指标摘要")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---:|")
    lines.append("| 建筑基底面积 | %s m² |" % _f(m.get("footprint_area")))
    lines.append("| 建筑面积 | %s m² |" % _f(m.get("building_area")))
    lines.append("| 容积率 | %s |" % _f(m.get("far"), 3))
    lines.append("| 建筑密度 | %s |" % _pct(m.get("density")))
    lines.append("| 绿地率 | %s |" % _pct(m.get("greenRatio")))
    lines.append("| 绿地面积 | %s m² |" % _f(m.get("green_area")))
    lines.append("| 道路面积 | %s m² |" % _f(m.get("road_area")))
    lines.append("| 广场面积 | %s m² |" % _f(m.get("plaza_area")))
    lines.append("| 水面面积 | %s m² |" % _f(m.get("water_area")))
    lines.append("| 最大高度 | %s m |" % _f(m.get("max_height")))
    lines.append("| 最大层数 | %s |" % _f(m.get("max_stories"), 0))
    lines.append("| 停车 | %s |" % _f(m.get("parking")))
    lines.append("")
    lines.append("## 四、地形与植被")
    lines.append("")
    lines.append("| 项 | 值 |")
    lines.append("|---|---:|")
    lines.append("| 高差 | %s m（%s） |" % (_f(g["relief_m"]), g["relief_source"] or "无数据"))
    lines.append("| 坡度估算 | %s%%（%s） |" % (_f(g["slope_pct_estimate"]), g["slope_class"] or "无数据"))
    lines.append("| 坡度来源 | %s |" % (g["slope_source"] or "—"))
    lines.append("| 乔木数量 | %s 株 |" % _f(g["tree_count"], 0))
    lines.append("| 冠层面积 | %s m² |" % _f(g["canopy_area_m2"]))
    lines.append("| 冠层覆盖率 | %s |" % _pct(g["canopy_ratio"]))
    lines.append("| 路径长度 | %s m |" % _f(g["path_length_m"]))
    lines.append("| 路径密度 | %s m/ha |" % _f(g["path_density_m_per_ha"]))
    lines.append("")
    lines.append("## 五、判读提示（不是结论）")
    lines.append("")
    if result["hints"]:
        for h in result["hints"]:
            lines.append("- **%s**：%s → %s" % (h["card"], h["signal"], h["question"]))
    else:
        lines.append("- 暂无强信号；请补 `site.context` 与七读证据，不要用默认类型。")
    lines.append("")
    lines.append("## 六、警告")
    lines.append("")
    if result["warnings"]:
        for w in result["warnings"]:
            lines.append("- %s" % w)
    else:
        lines.append("- 无。")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="计算地块几何/指标，并给出 site-methods 判读提示（只读 design.json）。"
    )
    ap.add_argument("design", help="design.json 路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--out", help="把 JSON 写到该路径（可与 --json 同用）")
    ap.add_argument("--md", help="把 Markdown 写到该路径")
    args = ap.parse_args(argv)

    try:
        result = analyze(args.design)
    except SystemExit:
        raise
    except Exception as exc:
        print("site_metrics: %s" % exc, file=sys.stderr)
        return 2

    md = to_markdown(result)
    if args.out:
        outp = Path(args.out)
        outp.parent.mkdir(parents=True, exist_ok=True)
        with open(outp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    if args.md:
        mdp = Path(args.md)
        mdp.parent.mkdir(parents=True, exist_ok=True)
        with open(mdp, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
            f.write("\n")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
