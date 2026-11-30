#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""board.py — 建筑展板版式引擎（A1/A0，12 栏网格 + 图解系统 + 版式自检）。

和「汇报册」的区别：展板是一张画，靠主图、图解、图纸、文字在**同一版面**里咬合；
所以这里做布局引擎与图解系统，而不是一页页堆图。

用法
----
  python scripts/render/board.py examples/demo-campus/design.json \
      --size A1L --dpi 150 --out out/render/board-A1.png --audit

  # 复用已有渲染
  python scripts/render/board.py design.json --axo axo.png --plan plan.png --out board.png

产物：PNG（按 dpi 对应真实尺寸）+ 同名 PDF + 同名 JSON（区块坐标/字阶/色彩/自检）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archviz as A  # noqa: E402

from PIL import Image  # noqa: E402

PAGES = {"A1L": (841.0, 594.0), "A1P": (594.0, 841.0), "A0L": (1189.0, 841.0), "A2L": (594.0, 420.0)}

MARGIN = 18.0
GUTTER = 6.0
COLS = 12

PAPER = "#F3F0E9"
INK = "#22262B"
INK2 = "#5B6169"
INK3 = "#8A9099"
RULE = "#C9C3B6"
ACCENT = "#B4573C"
ACCENT2 = "#41626B"
ACCENT3 = "#8C9A6B"

T_H1, T_H2, T_H3, T_BODY, T_CAP = 11.0, 5.6, 3.4, 2.85, 2.4


def _rgba(hexstr, a=255):
    return A.hex_rgb(hexstr) + (a,)


class Board:
    """所有公开方法的坐标单位都是毫米；内部换算成像素。"""

    def __init__(self, size="A1L", dpi=150, ss=1):
        self.w_mm, self.h_mm = PAGES[size]
        self.size, self.dpi = size, dpi
        self.W = int(round(self.w_mm * dpi / 25.4))
        self.H = int(round(self.h_mm * dpi / 25.4))
        self.cv = A.Canvas(self.W, self.H, ss=ss, bg=_rgba(PAPER))
        self.colw = (self.w_mm - 2 * MARGIN - (COLS - 1) * GUTTER) / COLS
        self.blocks = []
        self.type_levels = 5

    # -- 单位 ---------------------------------------------------------
    def px(self, mm):
        return mm * self.dpi / 25.4

    def col_x(self, i):
        return MARGIN + (i - 1) * (self.colw + GUTTER)

    def cols_rect(self, c0, span, y0, y1):
        x0 = self.col_x(c0)
        return (x0, y0, x0 + span * self.colw + (span - 1) * GUTTER, y1)

    # -- 基元（mm 输入）------------------------------------------------
    def text(self, x, y, s, size=T_BODY, color=INK, anchor="lt"):
        self.cv.text(self.px(x), self.px(y), s, size=self.px(size), fill=_rgba(color), anchor=anchor)

    def text_w(self, s, size):
        return self.cv.text_width(s, self.px(size))

    def hline(self, x0, x1, y, color=RULE, w=0.4):
        self.cv.line([(self.px(x0), self.px(y)), (self.px(x1), self.px(y))],
                     fill=_rgba(color), width=max(1, round(self.px(w))))

    def vline(self, x, y0, y1, color=RULE, w=0.4):
        self.cv.line([(self.px(x), self.px(y0)), (self.px(x), self.px(y1))],
                     fill=_rgba(color), width=max(1, round(self.px(w))))

    def fill_rect(self, r, color, alpha=255):
        self.cv.rect(self.px(r[0]), self.px(r[1]), self.px(r[2]), self.px(r[3]),
                     fill=_rgba(color, alpha))

    def stroke_rect(self, r, color=RULE, w=0.35, alpha=255):
        self.cv.rect(self.px(r[0]), self.px(r[1]), self.px(r[2]), self.px(r[3]),
                     outline=_rgba(color, alpha), width=max(1, round(self.px(w))))

    def circle(self, x, y, r, color, alpha=255):
        self.cv.circle(self.px(x), self.px(y), self.px(r), fill=_rgba(color, alpha))

    def poly(self, pts, fill=None, outline=None, w=0.35):
        self.cv.poly([(self.px(x), self.px(y)) for (x, y) in pts],
                     fill=_rgba(fill) if fill else None,
                     outline=_rgba(outline) if outline else None,
                     width=max(1, round(self.px(w))))

    def line_pts(self, pts, color=INK2, w=0.5, alpha=255):
        self.cv.line([(self.px(x), self.px(y)) for (x, y) in pts],
                     fill=_rgba(color, alpha), width=max(1, round(self.px(w))))

    # -- 图片 ---------------------------------------------------------
    def image(self, path, r, fit="cover", inset=0.0):
        im = Image.open(path).convert("RGB")
        if inset > 0:
            iw, ih = im.size
            im = im.crop((int(iw * inset), int(ih * inset), int(iw * (1 - inset)), int(ih * (1 - inset))))
        x0, y0, x1, y1 = [int(round(self.px(v))) for v in r]
        tw, th = max(1, x1 - x0), max(1, y1 - y0)
        sw, sh = im.size
        s = max(tw / sw, th / sh) if fit == "cover" else min(tw / sw, th / sh)
        im = im.resize((max(1, int(sw * s)), max(1, int(sh * s))), Image.LANCZOS)
        if fit == "cover":
            left = (im.size[0] - tw) // 2
            top = (im.size[1] - th) // 2
            im = im.crop((left, top, left + tw, top + th))
            self.cv.img.paste(im.convert("RGBA"), (x0, y0))
        else:
            self.fill_rect(r, PAPER)
            dx = x0 + (tw - im.size[0]) // 2
            dy = y0 + (th - im.size[1]) // 2
            self.cv.img.paste(im.convert("RGBA"), (dx, dy))

    def register(self, name, r):
        self.blocks.append({"name": name, "rect_mm": [round(v, 2) for v in r]})


# --------------------------------------------------------------------------
# 图解：把一个世界坐标 pane 映射到版面毫米坐标
# --------------------------------------------------------------------------
class Pane:
    def __init__(self, board, r, pad=0.10):
        self.b = board
        self.r = r
        self.w_px = board.px(r[2] - r[0])
        self.h_px = board.px(r[3] - r[1])
        self.sc = (r[2] - r[0]) / max(1.0, self.w_px)   # 世界→毫米 的比例
        pts = [(x, y, 0.0) for (x, y) in A.site_boundary(self.d)] if hasattr(self, "d") else None
        self.cam = A.Cam(0.0, 90.0)

    def fit(self, d, pad=0.09):
        self.d = d
        pts = [(x, y, 0.0) for (x, y) in A.site_boundary(d)]
        self.cam.fit(pts, self.w_px, self.h_px, margin=pad)
        return self

    def P(self, x, y, z=0.0):
        p = self.cam.project(x, y, z)[0]
        return (self.r[0] + p[0] * self.sc, self.r[1] + p[1] * self.sc)

    def poly_world(self, pts, fill=None, outline=None, w=0.35):
        self.b.poly([self.P(x, y) for (x, y) in pts], fill=fill, outline=outline, w=w)

    def line_world(self, pts, color=INK2, w=0.4):
        self.b.line_pts([self.P(x, y) for (x, y) in pts], color, w)

    def site(self, fill=None, outline=RULE):
        self.poly_world(A.site_boundary(self.d), fill=fill, outline=outline, w=0.35)

    def label(self, text, size=T_CAP - 0.2, color=INK, center=None):
        if center:
            self.b.text(center[0], center[1] - size * 0.5, text, size, color, anchor="mm")
        else:
            self.b.text(self.r[0] + 2.0, self.r[1] + 1.4, text, size, color)


def poly_center(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


FUNC_COLORS = [ACCENT, ACCENT2, ACCENT3, "#8E7B62", "#6E7F8C"]


def diagram_zoning(b, r, d):
    p = Pane(b, r).fit(d)
    p.site(fill="#EFEADF", outline="#8C8677")
    for i, m in enumerate(d.get("masses", [])):
        fp = A._pts(m)
        p.poly_world(fp, fill=FUNC_COLORS[i % len(FUNC_COLORS)])
        c = p.P(*poly_center(fp))
        name = str(m.get("name") or m.get("id") or "")
        short = name.replace("教学楼", "教学").replace("综合楼", "综合").replace("体育馆", "体育")
        area = abs(A.poly_area2(A._pts(m)))
        mid = str(m.get("id") or "")[:1]
        b.text(c[0], c[1] - 1.2, mid, T_H3, "#FFFFFF", anchor="mm")
        if b.text_w(f"{area:,.0f} ㎡", T_CAP - 0.5) < 26.0:
            b.text(c[0], c[1] + 4.2, f"{area:,.0f} ㎡", T_CAP - 0.5, "#F7F4EC", anchor="mm")


def diagram_circ(b, r, d):
    p = Pane(b, r).fit(d)
    p.site(fill="#F2EEE4", outline="#8C8677")
    for path in A.elements_of(d, "path"):
        pts = A._pts(path)
        wid = float(path.get("width", 3.0) or 3.0)
        bw = max(1.1, wid * 0.55)
        p.line_world(pts, "#FFFFFF", bw)
        p.line_world(pts, "#B9B2A2", 0.22)
        p.line_world(pts, "#FFFFFF", max(0.12, bw - 0.42))
    # 出入口箭头
    ents = d.get("entrances") or []
    for e in ents[:6]:
        xy = e.get("position") or e.get("at") or e.get("point")
        if not xy:
            continue
        c = p.P(float(xy[0]), float(xy[1]))
        b.circle(c[0], c[1], 1.5, ACCENT)
        b.line_pts([(c[0], c[1] - 6.5), (c[0], c[1] - 2.0)], ACCENT, 0.55)
        b.poly([(c[0] - 1.5, c[1] - 3.4), (c[0] + 1.5, c[1] - 3.4), (c[0], c[1] - 0.9)], fill=ACCENT)
    return p


def diagram_land(b, r, d):
    p = Pane(b, r).fit(d)
    p.site(fill="#EFEAE0", outline="#8C8677")
    for kind, col in (("plaza", "#D6CEBB"), ("green", "#B9C49E"), ("water", "#9FB6BF")):
        for el in A.elements_of(d, kind):
            p.poly_world(A._pts(el), fill=col, outline="#8C8677", w=0.2)
    for t in A.all_trees(d):
        c = p.P(t["x"], t["y"], 0.0)
        rr = max(1.4, min(4.6, float(t.get("r", 2.4)) * p.sc * 1.35))
        b.circle(c[0], c[1], rr, "#6F7B55")
        b.circle(c[0] - rr * 0.22, c[1] - rr * 0.22, rr * 0.42, "#8C9A6B")
    return p


def diagram_density(b, r, d):
    p = Pane(b, r).fit(d)
    p.site(fill="#F2EEE4", outline="#8C8677")
    ms = d.get("masses", [])
    hs = [A.mass_top(m) for m in ms] or [10.0]
    hmax = max(hs)
    for m in ms:
        h = A.mass_top(m)
        t = 0.0 if hmax <= 0 else (h / hmax)
        col = A.mix(A.hex_rgb(ACCENT3), A.hex_rgb(ACCENT), 0.15 + 0.75 * t)
        fp = A._pts(m)
        p.poly_world(fp, fill=A.rgb_to_hex(col))
        c = p.P(*poly_center(fp))
        b.text(c[0], c[1] - 0.6, f"{h:.0f}", T_H3, "#FFFFFF", anchor="mm")
        b.text(c[0], c[1] + 4.0, "m", T_CAP - 0.8, "#F7F4EC", anchor="mm")
    # 色带
    bx0, bx1 = r[2] - 4.2, r[2] - 1.8
    by0, by1 = r[1] + 8.0, r[3] - 14.0
    steps = 12
    for i in range(steps):
        t0 = i / steps
        col = A.mix(A.hex_rgb(ACCENT), A.hex_rgb(ACCENT3), t0)
        yy0 = by0 + (by1 - by0) * (1 - (i + 1) / steps)
        yy1 = by0 + (by1 - by0) * (1 - i / steps)
        b.fill_rect((bx0, yy0, bx1, yy1), A.rgb_to_hex(col))
    b.stroke_rect((bx0, by0, bx1, by1), "#8C8677", 0.2)
    b.text(bx0 - 1.2, by1 - 5.0, f"{hmax:.0f}", T_CAP - 0.8, INK2, anchor="rt")
    b.text(bx0 - 1.2, by0 + 5.0, "0", T_CAP - 0.8, INK2, anchor="rt")
    return p


# --------------------------------------------------------------------------
# 区块
# --------------------------------------------------------------------------
def draw_header(b, d, f):
    x0 = MARGIN
    b.text(x0, 16.0, str(f.get("name") or "未命名方案"), T_H1, INK)
    sub = " · ".join([s for s in [f.get("type"), f.get("location")] if s])
    b.text(x0, 27.0, sub, T_CAP, INK2)
    b.text(b.w_mm - MARGIN, 16.0, f"{b.size} · {b.w_mm:.0f}×{b.h_mm:.0f} mm", T_CAP - 0.3, INK3, anchor="rt")
    b.text(b.w_mm - MARGIN, 24.0, "建筑设计 ARCHITECTURAL BOARD", T_CAP - 0.6, INK3, anchor="rt")
    b.hline(MARGIN, b.w_mm - MARGIN, 33.0, INK, 0.5)
    b.fill_rect((MARGIN, 33.0, MARGIN + 22.0, 34.2), ACCENT)


def draw_metrics(b, r, d, f):
    x0, y0, x1, y1 = r
    b.text(x0, y0 - 4.4, "指标 / METRICS", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
    mt = d.get("metrics", {}) or {}
    try:
        site_area = float(mt.get("site_area") or f.get("site_area") or 0)
    except Exception:
        site_area = 0.0
    rows = [
        ("用地面积", f"{site_area:,.0f} ㎡"),
        ("容积率", f"{float(mt.get('far', 0) or 0):.2f}"),
        ("建筑密度", f"{float(mt.get('density', 0) or 0) * 100:.1f} %"),
        ("绿地率", f"{float(mt.get('greenRatio', 0) or 0) * 100:.1f} %"),
        ("最高高度", f"{float(f.get('max_height', 0) or 0):.1f} m"),
        ("建筑栋数", f"{len(d.get('masses', []))} 栋"),
    ]
    rowh = 92.0 / len(rows)
    yy = y0 + 9.0
    for i, (k, v) in enumerate(rows):
        b.text(x0, yy, k, T_CAP, INK2)
        b.text(x0 + 96.0, yy, v, T_H3, INK, anchor="rt")
        yy += rowh
        b.hline(x0, x1, yy - rowh * 0.28, RULE, 0.2)

    ly = y0 + 108.0
    b.text(x0, ly - 4.4, "图例 / LEGEND", T_CAP, INK2)
    b.hline(x0, x1, ly - 1.6, RULE, 0.35)
    items = [("建筑", "#B9B2A2"), ("广场铺装", "#D6CEBB"), ("绿地", "#B9C49E"),
             ("水面", "#9FB6BF"), ("道路", "#C9C3B6"), ("乔木", "#6F7B55")]
    for i, (name, col) in enumerate(items):
        cx = x0 + (i % 2) * 54.0
        yy2 = ly + 9.0 + (i // 2) * 9.6
        b.fill_rect((cx, yy2 - 2.6, cx + 8.0, yy2 + 0.4), col)
        b.stroke_rect((cx, yy2 - 2.6, cx + 8.0, yy2 + 0.4), "#8C8677", 0.2)
        b.text(cx + 10.5, yy2, name, T_CAP - 0.2, INK)
    b.register("metrics", r)


def draw_diagrams(b, d, items):
    for key, title, rect, fn in items:
        x0, y0, x1, y1 = rect
        b.text(x0, y0 - 4.4, title, T_CAP, INK2)
        b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
        fn(b, rect, d)
        b.register(key, rect)


def wrap_cn(b, text, size, maxw):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if b.text_w(cur + ch, size) > maxw and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def draw_text(b, r, d, f):
    x0, y0, x1, y1 = r
    b.text(x0, y0 - 4.4, "设计说明 / STATEMENT", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
    ms = d.get("masses", [])
    mt = d.get("metrics", {}) or {}
    heights = sorted({round(A.mass_top(m), 1) for m in ms}, reverse=True)

    blocks = [
        ("命题", f"{f.get('name') or '本案'}位于{f.get('location') or '场地'}，用地 "
         f"{float(f.get('site_area', 0) or 0):,.0f} ㎡。以「一院两轴」组织教学、实践与文体三组功能，"
         f"把体量压到 {max(heights) if heights else 0:.1f} m 以内，与周边肌理平接。"),
        ("空间", "院落沿主轴向序列展开：入口广场—共享门厅—中心庭院—运动场，"
         f"各栋以连廊相接，雨天可全程通行；容积率 {float(mt.get('far', 0) or 0):.2f}、"
         f"建筑密度 {float(mt.get('density', 0) or 0) * 100:.1f} %，留出连续的绿化界面。"),
        ("材料", "主体清水混凝土与陶土砖，局部金属屋面；立面按 3.9 m 层高做通长窗带，"
         "底层架空形成灰空间；色彩控制在暖灰、砖红、松绿三色以内。"),
    ]
    yy = y0 + 7.0
    size = T_BODY + 0.15
    for lead, body in blocks:
        b.text(x0, yy, lead, T_CAP, ACCENT)
        for ln in wrap_cn(b, body, size, (x1 - x0) - 12.0):
            b.text(x0 + 12.0, yy, ln, size, INK)
            yy += size * 1.55
        yy += 2.4
        if yy > y1 - 4.0:
            break
    b.register("text", r)


def draw_massing(b, r, d):
    """体块生成四步：场地 → 两栋 → 三栋 → 四栋+环境。"""
    x0, y0, x1, y1 = r
    n = 4
    gap = 2.4
    cw = ((x1 - x0) - gap * (n - 1)) / n
    b.text(x0, y0 - 4.4, "体块生成 / MASSING", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)

    ms = d.get("masses", [])
    hmax = max([A.mass_top(m) for m in ms] or [10.0])
    site = A.site_boundary(d)
    for k in range(n):
        cx0 = x0 + k * (cw + gap)
        cr = (cx0, y0, cx0 + cw, y1)
        b.stroke_rect(cr, RULE, 0.25)
        w_px = b.px(cw)
        h_px = b.px(y1 - y0)
        cam = A.Cam(225.0, 30.0)
        fit = [(x, y, 0.0) for (x, y) in site] + [(x, y, hmax) for (x, y) in site]
        cam.fit(fit, w_px, h_px, margin=0.13)
        sc = cw / max(1.0, w_px)

        def P(x, y, z):
            q = cam.project(x, y, z)[0]
            return (cx0 + q[0] * sc, y0 + q[1] * sc)

        b.poly([P(x, y, 0.0) for (x, y) in site], fill="#E3DED1")
        sub = ms[:k]
        for m in sorted(sub, key=lambda mm: -sum(cam.raw(x, y, A.mass_top(mm) / 2)[2]
                                                for (x, y) in A._pts(mm)) / max(1, len(A._pts(mm)))):
            fp = A._pts(m)
            h = A.mass_top(m)
            top = [P(x, y, h) for (x, y) in fp]
            base = [P(x, y, 0.0) for (x, y) in fp]
            for i in range(len(fp)):
                j = (i + 1) % len(fp)
                b.poly([base[i], base[j], top[j], top[i]], fill="#B9B2A2")
            b.poly(top, fill="#E9E4D6", outline="#6F6A60", w=0.25)
        b.text(cx0 + 1.8, y1 - 7.0, f"0{k + 1}", T_CAP - 0.2, INK3)
        lab = {0: "场地", 1: "置入", 2: "成院", 3: "合院"}[k]
        b.text(cx0 + cw - 1.8, y1 - 7.0, lab, T_CAP - 0.2, INK2, anchor="rt")
    b.register("massing", r)


def draw_footer(b):
    y = b.h_mm - MARGIN + 8.0
    b.hline(MARGIN, b.w_mm - MARGIN, y - 4.0, RULE, 0.3)
    b.text(MARGIN, y, "arch-env-design · board.py 版式引擎", T_CAP - 0.6, INK3)
    b.text(b.w_mm - MARGIN, y, "比例 1:500 · 单位 mm · 图示为方案示意，以施工图为准",
           T_CAP - 0.6, INK3, anchor="rt")


def audit(b, img):
    arr = img.convert("RGB").resize((240, 170))
    px = list(arr.getdata())
    n = len(px)
    paper = sum(1 for p in px if p[0] > 235 and p[1] > 232 and p[2] > 222)
    colors = len({(p[0] // 12, p[1] // 12, p[2] // 12) for p in px})
    checks = {
        "paper_ratio": round(paper / n, 3),
        "color_buckets": colors,
        "blocks": len(b.blocks),
        "in_page": all(0 <= r["rect_mm"][0] and r["rect_mm"][2] <= b.w_mm
                       and 0 <= r["rect_mm"][1] and r["rect_mm"][3] <= b.h_mm for r in b.blocks),
    }
    checks["all_ok"] = checks["in_page"] and 0.18 <= checks["paper_ratio"] <= 0.72 and colors >= 8
    return {"page_mm": [b.w_mm, b.h_mm], "dpi": b.dpi, "blocks": b.blocks, "checks": checks}



# --------------------------------------------------------------------------
# 竞赛版式（comp）的补充块
# --------------------------------------------------------------------------
MAT_ZH = {
    "concrete": "清水混凝土", "brick": "陶土砖", "brick_red": "红砖",
    "metal": "金属", "metal_roof": "金属屋面", "glass": "玻璃",
    "glass_curtain": "玻璃幕墙", "stone": "石材", "asphalt": "沥青",
    "grass": "草坪", "water": "水面", "gravel": "砾石", "steel": "钢", "timber": "木材",
}


def material_swatches(b, r, d):
    x0, y0, x1, y1 = r
    b.text(x0, y0 - 4.4, "材质与色彩 / MATERIAL", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
    mats = d.get("materials", {}) or {}
    items = list(mats.items())[:6]
    if not items:
        return
    n = len(items)
    cw = (x1 - x0) / max(1, n)
    rad = min(cw * 0.36, (y1 - y0) * 0.32)
    cy = y0 + (y1 - y0) * 0.44
    for i, (name, spec) in enumerate(items):
        cx = x0 + cw * (i + 0.5)
        col = (spec or {}).get("color", "#B9B2A2") if isinstance(spec, dict) else "#B9B2A2"
        b.circle(cx, cy, rad, col)
        b.circle(cx, cy, rad, None if False else col)
        # 外圈细线 + 内圈高光
        b.cv.circle(b.px(cx), b.px(cy), b.px(rad), outline=A.hex_rgb("#8C8677") + (255,),
                    width=max(1, round(b.px(0.25))))
        b.circle(cx - rad * 0.30, cy - rad * 0.30, rad * 0.42,
                 A.rgb_to_hex(A.mix(A.hex_rgb(col), (255, 255, 255), 0.28)))
        b.text(cx, cy + rad + 8.0, MAT_ZH.get(name, name), T_CAP + 0.1, INK, anchor="mm")
    b.register("material", r)


def diagram_location(b, r, d, f):
    x0, y0, x1, y1 = r
    b.text(x0, y0 - 4.4, "区位 / LOCATION", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
    cx = x0 + (x1 - x0) * 0.19
    cy = y0 + (y1 - y0) * 0.44
    R = min((x1 - x0) * 0.17, (y1 - y0) * 0.30)
    b.circle(cx, cy, R, "#E7E1D2")
    for frac in (0.82, 0.62, 0.42):
        b.cv.circle(b.px(cx), b.px(cy), b.px(R * frac),
                    outline=A.hex_rgb("#C9C3B6") + (255,), width=max(1, round(b.px(0.22))))
    b.circle(cx + R * 0.10, cy - R * 0.05, max(2.2, R * 0.13), ACCENT)
    b.text(cx + R * 0.10 + 6.0, cy - R * 0.05, "场址", T_CAP - 0.4, ACCENT, anchor="lm")
    tx = x0 + (x1 - x0) * 0.40
    b.text(tx, y0 + 11.0, "城市 · 片区 · 场地", T_CAP, INK2)
    for i, ln in enumerate(wrap_cn(b, str(f.get("location") or "滨水片区，紧邻城市主路与水系。"),
                                   T_BODY, (x1 - tx) - 1.0)[:7]):
        b.text(tx, y0 + 20.0 + i * (T_BODY * 1.55), ln, T_BODY, INK)
    b.register("location", r)


def concept_strip(b, r, d, f):
    x0, y0, x1, y1 = r
    b.text(x0, y0 - 4.4, "设计理念 / CONCEPT", T_CAP, INK2)
    b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
    cw = (x1 - x0) / 3
    rad = min(cw * 0.26, (y1 - y0) * 0.26)
    cy = y0 + (y1 - y0) * 0.34
    labels = ["渔港文化", "传统聚落", "海洋意象"]
    for i in range(3):
        cx = x0 + cw * (i + 0.5)
        b.circle(cx, cy, rad, "#E7E1D2")
        b.cv.circle(b.px(cx), b.px(cy), b.px(rad), outline=A.hex_rgb("#C9C3B6") + (255,),
                    width=max(1, round(b.px(0.22))))
        if i == 0:   # 船
            b.line_pts([(cx - rad * 0.5, cy + rad * 0.15), (cx + rad * 0.5, cy + rad * 0.15)], INK, 0.5)
            b.line_pts([(cx - rad * 0.35, cy + rad * 0.15), (cx - rad * 0.1, cy + rad * 0.5),
                        (cx + rad * 0.12, cy + rad * 0.5), (cx + rad * 0.34, cy + rad * 0.15)], INK2, 0.45)
            b.line_pts([(cx, cy + rad * 0.15), (cx, cy - rad * 0.45)], INK2, 0.45)
        elif i == 1:  # 屋顶
            b.poly([(cx - rad * 0.48, cy + rad * 0.34), (cx, cy - rad * 0.30), (cx + rad * 0.48, cy + rad * 0.34)],
                   fill=None, outline=INK2, w=0.45)
            b.line_pts([(cx - rad * 0.40, cy + rad * 0.34), (cx - rad * 0.40, cy + rad * 0.52)], INK2, 0.4)
            b.line_pts([(cx + rad * 0.40, cy + rad * 0.34), (cx + rad * 0.40, cy + rad * 0.52)], INK2, 0.4)
        else:         # 波浪
            for k in range(3):
                yy = cy - rad * 0.18 + k * rad * 0.28
                pts = []
                for t in range(11):
                    xx = cx - rad * 0.55 + (rad * 1.1) * t / 10
                    pts.append((xx, yy + (rad * 0.10) * __import__("math").sin(t * 1.2)))
                b.line_pts(pts, INK2, 0.45)
        b.text(cx, cy + rad + 5.6, labels[i], T_CAP - 0.2, INK, anchor="mm")
        if i < 2:
            b.text(cx + cw * 0.5, cy, "+", T_H3, INK3, anchor="mm")
    # 口号条
    bar = (x0, y1 - 12.0, x1, y1)
    b.fill_rect(bar, "#EDE7DA")
    b.text((x0 + x1) / 2, (bar[1] + bar[3]) / 2 + 2.6, "传承 · 融合 · 共生", T_H3, ACCENT, anchor="mm")
    b.register("concept", r)


def ensure(d, kind, path, w, h, style, reuse=False):
    if reuse and path and os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    if kind == "axo":
        A.render_axo(d, path, width=w, height=h, style=style, title="", sub="", ss=1, bare=True)
    elif kind == "elev":
        A.render_elev(d, path, width=w, height=h, ss=1, title="")
    elif kind == "section":
        A.render_section(d, path, width=w, height=h, ss=1, title="")
    else:
        A.render_plan(d, path, width=w, height=h, style="noon", title="", ss=1, furniture=False)
    return path

def build(d, size="A1L", dpi=150, out="board.png", axo=None, plan=None, style="dusk"):
    b = Board(size, dpi)
    f = A.design_facts(d)

    hero = b.cols_rect(1, 7, 44.0, 316.0)
    plan_r = b.cols_rect(1, 4, 326.0, 470.0)
    info_r = b.cols_rect(5, 3, 326.0, 470.0)
    elev_r = b.cols_rect(1, 7, 480.0, 570.0)
    d1 = b.cols_rect(8, 3, 44.0, 176.0)
    d2 = b.cols_rect(11, 2, 44.0, 176.0)
    d3 = b.cols_rect(8, 3, 182.0, 316.0)
    d4 = b.cols_rect(11, 2, 182.0, 316.0)
    text_r = b.cols_rect(8, 5, 326.0, 412.0)
    mass_r = b.cols_rect(8, 5, 446.0, 570.0)

    draw_header(b, d, f)

    axo_path = ensure(d, "axo", axo or "out/render/board-axo.png",
                      int(b.px(hero[2] - hero[0])), int(b.px(hero[3] - hero[1])), style,
                      reuse=bool(axo))
    b.image(axo_path, hero)
    b.stroke_rect(hero, INK, 0.3, 40)
    b.register("hero", hero)

    plan_path = ensure(d, "plan", plan or "out/render/board-plan.png",
                       int(b.px(plan_r[2] - plan_r[0])), int(b.px(plan_r[3] - plan_r[1])), style,
                       reuse=bool(plan))
    b.image(plan_path, plan_r, inset=0.02)
    b.stroke_rect(plan_r, INK, 0.3, 40)
    b.text(plan_r[0], plan_r[1] - 4.4, "总平面 / SITE PLAN  1:500", T_CAP, INK2)
    b.hline(plan_r[0], plan_r[2], plan_r[1] - 1.6, RULE, 0.35)
    b.register("plan", plan_r)

    # 立面单元（底排，2 栋×4 段）
    elev_path = os.path.join(os.path.dirname(os.path.abspath(plan_path)) or ".", "board-elev.png")
    A.render_elev(d, elev_path, width=int(b.px(elev_r[2] - elev_r[0])),
                  height=int(b.px(elev_r[3] - elev_r[1])) - 26, ss=1, title="")
    b.image(elev_path, (elev_r[0], elev_r[1] + 6.0, elev_r[2], elev_r[3]), fit="contain")
    b.stroke_rect((elev_r[0], elev_r[1] + 6.0, elev_r[2], elev_r[3]), INK, 0.3, 40)
    b.text(elev_r[0], elev_r[1] - 4.4, "立面单元 / ELEVATIONS  1:500", T_CAP, INK2)
    b.hline(elev_r[0], elev_r[2], elev_r[1] - 1.6, RULE, 0.35)
    b.register("elev", elev_r)

    draw_metrics(b, info_r, d, f)
    b.register("metrics", info_r)

    draw_diagrams(b, d, [
        ("zoning", "功能分区 / ZONING", d1, diagram_zoning),
        ("circ", "交通流线 / CIRCULATION", d2, diagram_circ),
        ("land", "景观结构 / LANDSCAPE", d3, diagram_land),
        ("density", "高度分布 / HEIGHT", d4, diagram_density),
    ])

    draw_text(b, text_r, d, f)
    b.register("text", text_r)
    draw_massing(b, mass_r, d)
    draw_footer(b)

    img = b.cv.result()
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out)
    pdf = os.path.splitext(out)[0] + ".pdf"
    img.save(pdf, "PDF", resolution=dpi)
    meta = audit(b, img)
    meta.update({"out": out, "pdf": pdf, "design": getattr(d, "__file__", None)})
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return img, meta


def build_comp(d, size="A1L", dpi=150, out="board-comp.png", style="dusk"):
    """竞赛版式：主图 + 区位/理念/分区/高度 + 总平/立面 + 剖面/材质/说明。"""
    b = Board(size, dpi)
    f = A.design_facts(d)
    draw_header(b, d, f)

    hero = b.cols_rect(1, 12, 40.0, 224.0)
    r_loc = b.cols_rect(1, 3, 238.0, 330.0)
    r_con = b.cols_rect(4, 3, 238.0, 330.0)
    r_zon = b.cols_rect(7, 3, 238.0, 330.0)
    r_hgt = b.cols_rect(10, 3, 238.0, 330.0)
    r_plan = b.cols_rect(1, 5, 342.0, 466.0)
    r_elev = b.cols_rect(6, 7, 342.0, 466.0)
    r_sec = b.cols_rect(1, 5, 476.0, 572.0)
    r_mat = b.cols_rect(6, 3, 476.0, 572.0)
    r_txt = b.cols_rect(9, 4, 476.0, 572.0)

    hero_path = "out/render/board-hero.png"
    os.makedirs(os.path.dirname(os.path.abspath(hero_path)) or ".", exist_ok=True)
    A.render_axo(d, hero_path, width=int(b.px(hero[2] - hero[0])),
                 height=int(b.px(hero[3] - hero[1])), yaw=232.0, pitch=24.0,
                 style=style, title="", sub="", ss=1, bare=True)
    b.image(hero_path, hero)
    b.stroke_rect(hero, INK, 0.3)
    b.register("hero", hero)

    diagram_location(b, r_loc, d, f)
    concept_strip(b, r_con, d, f)

    for key, title, rect, fn in (
        ("zoning", "功能分区 / ZONING", r_zon, diagram_zoning),
        ("density", "高度分布 / HEIGHT", r_hgt, diagram_density),
    ):
        x0, y0, x1, y1 = rect
        b.text(x0, y0 - 4.4, title, T_CAP, INK2)
        b.hline(x0, x1, y0 - 1.6, RULE, 0.35)
        fn(b, rect, d)
        b.register(key, rect)

    plan_path = ensure(d, "plan", "out/render/board-plan.png",
                       int(b.px(r_plan[2] - r_plan[0])), int(b.px(r_plan[3] - r_plan[1])), style)
    b.image(plan_path, r_plan, inset=0.02)
    b.stroke_rect(r_plan, INK, 0.3)
    b.text(r_plan[0], r_plan[1] - 4.4, "总平面 / MASTER PLAN  1:500", T_CAP, INK2)
    b.hline(r_plan[0], r_plan[2], r_plan[1] - 1.6, RULE, 0.35)
    b.register("plan", r_plan)

    elev_path = ensure(d, "elev", "out/render/board-elev.png",
                       int(b.px(r_elev[2] - r_elev[0])), int(b.px(r_elev[3] - r_elev[1])), style)
    b.image(elev_path, r_elev, fit="contain")
    b.stroke_rect(r_elev, INK, 0.3)
    b.text(r_elev[0], r_elev[1] - 4.4, "立面 / ELEVATION  1:500", T_CAP, INK2)
    b.hline(r_elev[0], r_elev[2], r_elev[1] - 1.6, RULE, 0.35)
    b.register("elev", r_elev)

    sec_path = ensure(d, "section", "out/render/board-section.png",
                      int(b.px(r_sec[2] - r_sec[0])), int(b.px(r_sec[3] - r_sec[1])), style)
    b.image(sec_path, r_sec, fit="contain")
    b.stroke_rect(r_sec, INK, 0.3)
    b.text(r_sec[0], r_sec[1] - 4.4, "剖面 / SECTION  1:500", T_CAP, INK2)
    b.hline(r_sec[0], r_sec[2], r_sec[1] - 1.6, RULE, 0.35)
    b.register("section", r_sec)

    material_swatches(b, r_mat, d)
    draw_text(b, r_txt, d, f)
    draw_footer(b)

    img = b.cv.result()
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out)
    pdf = os.path.splitext(out)[0] + ".pdf"
    img.save(pdf, "PDF", resolution=dpi)
    meta = audit(b, img)
    meta.update({"out": out, "pdf": pdf, "template": "comp"})
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return img, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="建筑展板版式引擎")
    ap.add_argument("design")
    ap.add_argument("--size", default="A1L", choices=list(PAGES))
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--out", default="board.png")
    ap.add_argument("--axo")
    ap.add_argument("--plan")
    ap.add_argument("--style", default="dusk")
    ap.add_argument("--template", default="default", choices=["default", "comp"])
    ap.add_argument("--audit", action="store_true")
    args = ap.parse_args(argv)

    d = A.load_design(args.design)
    if args.template == "comp":
        img, meta = build_comp(d, args.size, args.dpi, args.out, args.style)
    else:
        img, meta = build(d, args.size, args.dpi, args.out, args.axo, args.plan, args.style)
    print(json.dumps(meta, ensure_ascii=False, indent=2) if args.audit else args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
