# -*- coding: utf-8 -*-
"""archviz.py -- 表现图引擎：从 design.json 直接生成「能看」的建筑表现图。

定位
----
技术图纸（SVG/PDF/DXF）走 draw2d 原语层，回答「对不对」。
表现图（本模块）回答「像不像、说不说得清」，用于汇报册、评审、投标与
AI 生图的底图/参考图。三条铁律与图纸一致：先有 design.json、光向唯一、
每次出图必须亲眼看 PNG。

能力
----
- 轴测/鸟瞰（axo）：体量、屋面、立面开窗、投影、配景、人物、水面、渐变天空、
  大气退晕、胶片颗粒与暗角；四种风格 preset（dusk / noon / overcast / night / diagram）。
- 平面（plan）：彩平表现图，材质分区、软阴影、树冠、铺装网格、标注引线、指北针、
  比例尺、图例、标题条。
- 输出 PNG（默认 2560×1600，超采样 2×）+ 同名 .json 说明（参数、光向、比例尺）。

只用 Pillow + numpy；缺 numpy 时自动退化为无颗粒模式。

用法
----
    python scripts/render/archviz.py <design.json> --mode axo --out out/render/axo.png
    python scripts/render/archviz.py <design.json> --mode plan --style dusk --out out/render/plan.png
    python scripts/render/archviz.py <design.json> --mode axo --yaw 215 --pitch 28 --width 3200
"""

import argparse
import json
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    import numpy as np
except Exception:  # pragma: no cover - numpy 是可选依赖
    np = None

FONT_PATH = r"C:\Windows\Fonts\simhei.ttf"
FONT_CANDIDATES = [FONT_PATH, r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simsun.ttc"]

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# --------------------------------------------------------------------------
# 颜色与风格
# --------------------------------------------------------------------------
def hex_rgb(h):
    if isinstance(h, (tuple, list)):
        if len(h) >= 3:
            return (int(h[0]), int(h[1]), int(h[2]))
        return (136, 136, 136)
    h = (h or "#888888").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (136, 136, 136)


def rgb_to_hex(c):
    """(r,g,b) → '#RRGGBB'。"""
    r, g, b = [int(max(0, min(255, round(v)))) for v in c[:3]]
    return "#%02X%02X%02X" % (r, g, b)


def mix(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * t)) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(round(v * f)))) for v in c)


def rgba(c, a=255):
    return (c[0], c[1], c[2], int(max(0, min(255, a))))


STYLES = {
    "dusk": {
        "sky_top": "#5A6E8C", "sky_mid": "#C9A98C", "sky_horizon": "#F3C89A",
        "sun_alt": 20.0, "sun_az": 63.0, "sun_color": "#FFD9A0", "glow": 0.0,
        "ambient": 0.42, "shadow_alpha": 78, "haze": "#D9C3A8", "haze_max": 0.30,
        "ground": "#DCD2BF", "water": "#62838F", "green": "#8AA06F",
        "vignette": 0.30, "grain": 5.0, "sat": 1.02, "warm": 1.06,
        "label": "#F4EFE6", "label_bg": "#2A2A2A",
    },
    "noon": {
        "sky_top": "#7FAFD8", "sky_mid": "#BBD9EE", "sky_horizon": "#EAF3F8",
        "sun_alt": 58.0, "sun_az": 65.0, "sun_color": "#FFF6E2", "glow": 0.45,
        "ambient": 0.58, "shadow_alpha": 48, "haze": "#CFE0EC", "haze_max": 0.22,
        "ground": "#E4E2D8", "water": "#6E9DB4", "green": "#9CB884",
        "vignette": 0.18, "grain": 3.0, "sat": 0.98, "warm": 1.0,
        "label": "#20242A", "label_bg": "#FFFFFF",
    },
    "overcast": {
        "sky_top": "#C6CDD4", "sky_mid": "#DDE2E6", "sky_horizon": "#EEF0F1",
        "sun_alt": 42.0, "sun_az": 150.0, "sun_color": "#F2F4F5", "glow": 0.12,
        "ambient": 0.74, "shadow_alpha": 30, "haze": "#DDE3E7", "haze_max": 0.28,
        "ground": "#DEDCD4", "water": "#93AEB8", "green": "#A2B489",
        "vignette": 0.12, "grain": 4.0, "sat": 0.86, "warm": 0.99,
        "label": "#2A2F35", "label_bg": "#FFFFFF",
    },
    "night": {
        "sky_top": "#101B2E", "sky_mid": "#22344C", "sky_horizon": "#4A5D70",
        "sun_alt": 8.0, "sun_az": 70.0, "sun_color": "#FFC98A", "glow": 0.30,
        "ambient": 0.30, "shadow_alpha": 70, "haze": "#3A4A5C", "haze_max": 0.34,
        "ground": "#3C4249", "water": "#2C4657", "green": "#4C5C46",
        "vignette": 0.42, "grain": 7.0, "sat": 1.05, "warm": 1.0,
        "label": "#F2EDE4", "label_bg": "#14181D", "lit_windows": True,
    },
    "diagram": {
        "sky_top": "#FFFFFF", "sky_mid": "#FFFFFF", "sky_horizon": "#FBF9F5",
        "sun_alt": 55.0, "sun_az": 65.0, "sun_color": "#FFFFFF", "glow": 0.0,
        "ambient": 0.72, "shadow_alpha": 26, "haze": "#F4F1EA", "haze_max": 0.16,
        "ground": "#F6F3EC", "water": "#BFD8E2", "green": "#CBDCB4",
        "vignette": 0.0, "grain": 0.0, "sat": 0.9, "warm": 1.0,
        "label": "#33363B", "label_bg": "#FFFFFF", "flat": True,
    },
}

# 各风格补充的场地色（广场/道路/切土/屋面纹理强度）
_STYLE_EXTRA = {
    "dusk":     {"plaza": "#D5C8B0", "path": "#B6AC9B", "soil": "#463A30", "roof_grain": 0.5,
                 "glass": "#5F6C79", "plate": "#DFD5C2"},
    "noon":     {"plaza": "#E2DACA", "path": "#C4BEAF", "soil": "#5E5040", "roof_grain": 0.35,
                 "glass": "#8AA8BC", "plate": "#E9E6DC"},
    "overcast": {"plaza": "#DFDCD3", "path": "#C7C3B9", "soil": "#615A50", "roof_grain": 0.3,
                 "glass": "#A3B0B8", "plate": "#E6E4DD"},
    "night":    {"plaza": "#4A4640", "path": "#3E3B35", "soil": "#17130F", "roof_grain": 0.2,
                 "glass": "#2C3A48", "plate": "#3E444A"},
    "diagram":  {"plaza": "#F1EBDA", "path": "#DDD6C5", "soil": "#C6BEAD", "roof_grain": 0.15,
                 "glass": "#DDE7EC", "plate": "#F7F4EC"},
}
for _k, _v in _STYLE_EXTRA.items():
    STYLES[_k].update(_v)

STYLES["dusk"]["sun_alt"] = 20.0
STYLES["dusk"]["shadow_alpha"] = 78

PLATE_SHADOW = True   # 关掉可做纯白板底，用于对比出图


# --------------------------------------------------------------------------
# 字体与画布
# --------------------------------------------------------------------------
_FONTS = {}


def font(px):
    px = max(8, int(round(px)))
    if px in _FONTS:
        return _FONTS[px]
    f = None
    for p in FONT_CANDIDATES:
        if not os.path.exists(p):
            continue
        try:
            f = ImageFont.truetype(p, px)
            break
        except Exception:
            continue
    if f is None:
        f = ImageFont.load_default()
    _FONTS[px] = f
    return f


class Canvas:
    """RGBA 画布 + 超采样。所有坐标是「成品像素」，内部自动乘 ss。"""
    def __init__(self, w, h, ss=2, bg=(255, 255, 255, 255)):
        self.w, self.h, self.ss = int(w), int(h), int(ss)
        self.img = Image.new("RGBA", (self.w * ss, self.h * ss), bg)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def _p(self, pts):
        s = self.ss
        return [(x * s, y * s) for (x, y) in pts]

    def poly(self, pts, fill=None, outline=None, width=1.0):
        if not pts or len(pts) < 3:
            return
        self.d.polygon(self._p(pts), fill=fill, outline=outline,
                       width=max(1, int(round(width * self.ss))))

    def line(self, pts, fill, width=1.0, joint="curve"):
        if not pts or len(pts) < 2:
            return
        self.d.line(self._p(pts), fill=fill, width=max(1, int(round(width * self.ss))), joint=joint)

    def circle(self, cx, cy, r, fill=None, outline=None, width=1.0):
        s = self.ss
        self.d.ellipse([(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s],
                       fill=fill, outline=outline, width=max(1, int(round(width * s))))

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1.0):
        self.d.rectangle([x0 * self.ss, y0 * self.ss, x1 * self.ss, y1 * self.ss],
                         fill=fill, outline=outline, width=max(1, int(round(width * self.ss))))

    def text(self, x, y, s, size=14, fill=(0, 0, 0, 255), anchor="lt", spacing=0):
        self.d.text((x * self.ss, y * self.ss), s, font=font(size * self.ss),
                    fill=fill, anchor=anchor, spacing=spacing * self.ss)

    def text_width(self, s, size):
        return self.d.textlength(s, font=font(size * self.ss)) / self.ss

    def mask(self, pts):
        m = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(m).polygon(self._p(pts), fill=255)
        return m

    def fill_masked(self, pts, color, alpha=255, blur=0.0):
        if not pts or len(pts) < 3:
            return
        layer = Image.new("RGBA", self.img.size, rgba(color, 0))
        ImageDraw.Draw(layer).polygon(self._p(pts), fill=rgba(color, alpha))
        if blur:
            layer = layer.filter(ImageFilter.GaussianBlur(blur * self.ss))
        self.img.alpha_composite(layer, dest=(0, 0))

    def gradient_v(self, y0, y1, c0, c1, x0=0, x1=None):
        x1 = self.w if x1 is None else x1
        h = max(1, int(round((y1 - y0) * self.ss)))
        col = Image.new("RGB", (1, h))
        for i in range(h):
            t = i / max(1, h - 1)
            col.putpixel((0, i), mix(c0, c1, t))
        col = col.resize((max(1, int(round((x1 - x0) * self.ss))), h), Image.BILINEAR)
        self.img.paste(col, (int(round(x0 * self.ss)), int(round(y0 * self.ss))))

    def layer(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def composite(self, layer, blur=0.0):
        if blur:
            layer = layer.filter(ImageFilter.GaussianBlur(blur * self.ss))
        self.img.alpha_composite(layer, dest=(0, 0))

    def result(self):
        im = self.img.convert("RGB")
        if self.ss > 1:
            im = im.resize((self.w, self.h), Image.LANCZOS)
        return im

    def paint(self, layer):
        """在超采样图层上按成品像素坐标绘制的画笔（自动乘 ss）。"""
        return _Scaled(self, layer)


class _Scaled:
    def __init__(self, cv, layer):
        self.cv = cv
        self.img = layer
        self.d = ImageDraw.Draw(layer, "RGBA")

    def _p(self, pts):
        s = self.cv.ss
        return [(x * s, y * s) for (x, y) in pts]

    def polygon(self, pts, fill=None, outline=None):
        if pts and len(pts) >= 3:
            self.d.polygon(self._p(pts), fill=fill, outline=outline)

    def line(self, pts, fill=None, width=1.0):
        if pts and len(pts) >= 2:
            self.d.line(self._p(pts), fill=fill,
                        width=max(1, int(round(width * self.cv.ss))), joint="curve")

    def ellipse(self, box, fill=None, outline=None, width=1.0):
        s = self.cv.ss
        self.d.ellipse([box[0] * s, box[1] * s, box[2] * s, box[3] * s],
                       fill=fill, outline=outline, width=max(1, int(round(width * s))))

    def rectangle(self, box, fill=None, outline=None, width=1.0):
        s = self.cv.ss
        self.d.rectangle([box[0] * s, box[1] * s, box[2] * s, box[3] * s],
                         fill=fill, outline=outline, width=max(1, int(round(width * s))))


# --------------------------------------------------------------------------
# 相机
# --------------------------------------------------------------------------
class Cam:
    """正交轴测相机。depth 越大越靠近相机；绘制按 depth 升序（远→近）。"""

    def __init__(self, yaw_deg=225.0, pitch_deg=28.0):
        self.yaw = math.radians(yaw_deg)
        self.pitch = math.radians(pitch_deg)
        self.cy, self.sy = math.cos(self.yaw), math.sin(self.yaw)
        self.cp, self.sp = math.cos(self.pitch), math.sin(self.pitch)
        self.scale = 1.0
        self.ox = 0.0
        self.oy = 0.0

    def raw(self, x, y, z):
        u = x * self.cy - y * self.sy
        v = (x * self.sy + y * self.cy) * self.sp - z * self.cp
        depth = (x * self.sy + y * self.cy) * self.cp + z * self.sp
        return u, v, depth

    def project(self, x, y, z):
        u, v, d = self.raw(x, y, z)
        return (u * self.scale + self.ox, v * self.scale + self.oy), d

    def fit(self, pts, w, h, margin=0.055):
        """pts 是 [(x,y,z)]，算包围盒并定 scale/offset（像素/米）。"""
        us, vs = [], []
        for (x, y, z) in pts:
            u, v, _ = self.raw(x, y, z)
            us.append(u)
            vs.append(v)
        if not us:
            return
        span_u = max(us) - min(us) or 1.0
        span_v = max(vs) - min(vs) or 1.0
        pad_x = w * margin
        pad_y = h * margin
        self.scale = min((w - 2 * pad_x) / span_u, (h - 2 * pad_y) / span_v)
        self.ox = w / 2 - (min(us) + max(us)) / 2 * self.scale
        self.oy = h / 2 - (min(vs) + max(vs)) / 2 * self.scale

    def sun(self, alt_deg, az_deg):
        a = math.radians(alt_deg)
        z = math.radians(az_deg)
        return (math.cos(a) * math.cos(z), math.cos(a) * math.sin(z), math.sin(a))

    def sun_shade(self, normal, sun, ambient):
        lam = max(0.0, normal[0] * sun[0] + normal[1] * sun[1] + normal[2] * sun[2])
        return ambient + (1.0 - ambient) * (lam ** 0.85)

    def ground_shadow_offset(self, sun, z):
        if sun[2] <= 1e-3:
            return (0.0, 0.0)
        t = z / sun[2]
        return (-sun[0] * t, -sun[1] * t)


# --------------------------------------------------------------------------
# design.json 读取
# --------------------------------------------------------------------------
def load_design(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _pts(el):
    if not el:
        return []
    if isinstance(el, (list, tuple)) and el and isinstance(el[0], (list, tuple)):
        return [(float(p[0]), float(p[1])) for p in el]
    if not isinstance(el, dict):
        return []
    for k in ("polygon", "points", "boundary", "footprint"):
        v = el.get(k)
        if isinstance(v, list) and v and isinstance(v[0], (list, tuple)):
            return [(float(p[0]), float(p[1])) for p in v]
    return []


def site_boundary(d):
    return _pts(d.get("site", {}).get("boundary") or d.get("site", {}).get("boundary_pts"))


def all_trees(d):
    out = []
    for el in d.get("elements", []):
        if el.get("kind") == "tree":
            c = el.get("center") or el.get("position")
            if c:
                out.append({"x": float(c[0]), "y": float(c[1]), "r": float(el.get("radius") or 2.6),
                            "name": el.get("name", "")})
    for t in d.get("trees", []):
        pos = t.get("position") or t.get("center")
        if pos:
            cls = str(t.get("class", "")) + str(t.get("species", ""))
            r = 2.2
            if "乔" in cls:
                r = 3.0
            if "大" in cls or "香樟" in cls:
                r = 3.6
            out.append({"x": float(pos[0]), "y": float(pos[1]), "r": r, "name": t.get("species", "")})
    return out


def elements_of(d, kind):
    return [e for e in d.get("elements", []) if e.get("kind") == kind]


def material_color(d, name, fallback="#CCCCCC"):
    m = (d.get("materials") or {}).get(name) or {}
    return hex_rgb(m.get("color") or fallback)


def mass_roof_points(mass):
    return _pts(mass)


def mass_top(m):
    return float(m.get("base", 0.0)) + float(m.get("height", 6.0))


def design_facts(d):
    site = d.get("site", {})
    boundary = site_boundary(d)
    area = 0.0
    for i in range(len(boundary)):
        x1, y1 = boundary[i]
        x2, y2 = boundary[(i + 1) % len(boundary)]
        area += x1 * y2 - x2 * y1
    area = abs(area) / 2.0
    masses = []
    for m in d.get("masses", []):
        masses.append({
            "id": m.get("id"), "name": m.get("name") or m.get("id"),
            "height": float(m.get("height", 0)), "storeys": int(m.get("storeys") or 0),
            "roof": m.get("roof", "flat"), "material": m.get("material"),
            "color": "#%02X%02X%02X" % material_color(d, m.get("material")),
        })
    mats = []
    for k, v in (d.get("materials") or {}).items():
        mats.append({"name": k, "hex": v.get("color"), "roughness": v.get("roughness"),
                     "metalness": v.get("metalness")})
    kinds = {}
    for e in d.get("elements", []):
        kinds[e.get("kind")] = kinds.get(e.get("kind"), 0) + 1
    return {
        "name": (d.get("project") or {}).get("name", "未命名项目"),
        "type": (d.get("project") or {}).get("type", ""),
        "standards": (d.get("project") or {}).get("standards", "CN"),
        "location": (d.get("project") or {}).get("location", ""),
        "site_area": round(area, 2),
        "max_height": round(max([m["height"] for m in masses], default=0.0), 2),
        "masses": masses,
        "materials": mats,
        "elements": kinds,
        "trees": len(all_trees(d)),
        "palette": d.get("palette") or {},
    }


# --------------------------------------------------------------------------
# 几何工具
# --------------------------------------------------------------------------
def hull(points):
    pts = sorted(set((round(p[0], 6), round(p[1], 6)) for p in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def offset_poly(pts, dist):
    """简单法向偏移（凸多边形够用）。"""
    n = len(pts)
    if n < 3:
        return list(pts)
    out = []
    for i in range(n):
        p0 = pts[i - 1]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*e1) or 1.0
        l2 = math.hypot(*e2) or 1.0
        n1 = (e1[1] / l1, -e1[0] / l1)
        n2 = (e2[1] / l2, -e2[0] / l2)
        nx, ny = n1[0] + n2[0], n1[1] + n2[1]
        ln = math.hypot(nx, ny) or 1.0
        out.append((p1[0] + nx / ln * dist, p1[1] + ny / ln * dist))
    return out


def poly_area2(pts):
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


# --------------------------------------------------------------------------
# 场景绘制
# --------------------------------------------------------------------------
def _site_bbox(d, pad=8.0):
    pts = site_boundary(d)
    for m in d.get("masses", []):
        pts += [(p[0], p[1]) for p in _pts(m)]
    xs = [p[0] for p in pts] or [0, 50]
    ys = [p[1] for p in pts] or [0, 50]
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def _sky(cv, st, w, h, sun_screen=None):
    top = hex_rgb(st["sky_top"])
    mid = hex_rgb(st["sky_mid"])
    hor = hex_rgb(st["sky_horizon"])
    cv.gradient_v(0, int(h * 0.42), top, mid, 0, w)
    cv.gradient_v(int(h * 0.42), int(h * 0.82), mid, hor, 0, w)
    cv.gradient_v(int(h * 0.82), h, hor, mix(hor, (255, 255, 255), 0.14), 0, w)
    # 背景柔光：让模型从底色里浮出来
    if not st.get("flat"):
        gl = cv.layer()
        cv.paint(gl).ellipse(
            [w * 0.12, -h * 0.35, w * 0.88, h * 0.95],
            fill=rgba(mix(hor, (255, 255, 255), 0.55), 26))
        cv.composite(gl, blur=max(w, h) * 0.06)
    if st.get("glow", 0) > 0 and sun_screen:
        gl = cv.layer()
        gd = cv.paint(gl)
        cx, cy = sun_screen
        for i in range(26, 0, -1):
            r = i * max(w, h) * 0.012
            a = int(st["glow"] * 255 * 0.05 * (1 - i / 27.0))
            gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgba(hex_rgb(st["sun_color"]), a))
        cv.composite(gl.filter(ImageFilter.GaussianBlur(18)))
        # 不做硬边日轮，避免在轴测图里变成一个贴纸


def _plate_shadow(cv, cam, b, sun, depth):
    """板底投影：偏移少量 + 大模糊，落在背景上。"""
    if not PLATE_SHADOW:
        return
    dx, dy = cam.ground_shadow_offset(sun, depth)
    L = math.hypot(dx, dy)
    if L > 6.0:
        dx, dy = dx * 6.0 / L, dy * 6.0 / L
    sh = hull([(x, y) for (x, y) in b] + [(x + dx, y + dy) for (x, y) in b])
    lay = cv.layer()
    cv.paint(lay).polygon([cam.project(x, y, -depth)[0] for (x, y) in sh],
                          fill=(24, 21, 18, 70))
    cv.composite(lay, blur=max(5.0, depth * cam.scale * 1.2))


def _plate(cv, cam, d, st, sun, depth=1.8):
    """浮动场地板：轴向挤出 1.8m 的板 + 板底投影。轴测图的主构图骨架。"""
    b = site_boundary(d)
    if len(b) < 3:
        return
    if poly_area2(b) < 0:
        b = b[::-1]
    soil = shade(hex_rgb(st.get("soil", "#5E5040")), 1.0)
    ground = hex_rgb(st.get("plate", st["ground"]))
    if PLATE_SHADOW:
        _plate_shadow(cv, cam, b, sun, depth)
    # 2) 板侧：只画朝向相机的外侧边
    for i in range(len(b)):
        p1, p2 = b[i], b[(i + 1) % len(b)]
        nx, ny = p2[1] - p1[1], -(p2[0] - p1[0])
        ln = math.hypot(nx, ny) or 1.0
        nx, ny = nx / ln, ny / ln
        if nx * cam.sy + ny * cam.cy <= 0:
            continue
        quad = [(p1[0], p1[1], 0.0), (p2[0], p2[1], 0.0),
                (p2[0], p2[1], -depth), (p1[0], p1[1], -depth)]
        # 侧面按朝向微调明度，读得出厚度
        f = 0.72 + 0.20 * max(0.0, nx * cam.sy + ny * cam.cy)
        cv.poly([cam.project(*q)[0] for q in quad], fill=rgba(shade(soil, f), 255))
        # 分层土带
        for k in (0.34, 0.66):
            zz = -depth * k
            cv.line([cam.project(p1[0], p1[1], zz)[0], cam.project(p2[0], p2[1], zz)[0]],
                    fill=rgba(shade(soil, f * 0.92), 110), width=0.8)
    # 3) 顶面
    top_pts = [cam.project(x, y, 0)[0] for (x, y) in b]
    cv.poly(top_pts, fill=rgba(ground, 255))
    # 4) 10m 网格（裁到用地内）
    if not st.get("flat"):
        m = cv.mask(top_pts)
        lay = cv.layer()
        ld = cv.paint(lay)
        xs = [p[0] for p in b]
        ys = [p[1] for p in b]
        step = 10.0
        x = math.floor(min(xs) / step) * step
        while x <= max(xs):
            ld.line([cam.project(x, min(ys) - 2, 0)[0], cam.project(x, max(ys) + 2, 0)[0]],
                    fill=(255, 255, 255, 34), width=1.0)
            x += step
        y = math.floor(min(ys) / step) * step
        while y <= max(ys):
            ld.line([cam.project(min(xs) - 2, y, 0)[0], cam.project(max(xs) + 2, y, 0)[0]],
                    fill=(255, 255, 255, 34), width=1.0)
            y += step
        lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), m))
        cv.composite(lay)
    # 5) 板沿高光 + 用地质感
    cv.line(top_pts + [top_pts[0]], fill=rgba((255, 255, 255), 205), width=2.0)
    cv.line(top_pts + [top_pts[0]], fill=rgba(shade(soil, 0.7), 90), width=0.9)


def _water(cv, cam, d, st):
    for el in elements_of(d, "water"):
        poly = _pts(el)
        if len(poly) < 3:
            continue
        pts = [cam.project(x, y, 0)[0] for (x, y) in poly]
        base = hex_rgb(el.get("color") or st["water"])
        cv.poly(pts, fill=rgba(base, 255))
        # 波纹：沿 y 方向切横带
        ys = [p[1] for p in pts]
        y0, y1 = min(ys), max(ys)
        n = 14
        m = cv.mask(pts)
        lay = cv.layer()
        ld = cv.paint(lay)
        for i in range(n):
            yy = y0 + (y1 - y0) * (i + 0.5) / n
            a = 26 if i % 2 == 0 else 16
            ld.line([(min(p[0] for p in pts), yy), (max(p[0] for p in pts), yy)],
                    fill=rgba(mix(base, (255, 255, 255), 0.55), a), width=1.0)
        lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), m))
        cv.composite(lay)


def _flat_element(cv, cam, d, st, kind, fill_override=None, texture=None):
    for el in elements_of(d, kind):
        poly = _pts(el)
        if kind == "path":
            continue
        if len(poly) < 3:
            continue
        pts = [cam.project(x, y, 0)[0] for (x, y) in poly]
        surf = str(el.get("surface") or "")
        if fill_override:
            base = hex_rgb(fill_override)
        elif el.get("color"):
            base = hex_rgb(el.get("color"))
        elif surf == "asphalt":
            base = shade(hex_rgb(st.get("path", "#BCB2A1")), 0.92)
        else:
            base = hex_rgb(st.get(kind, st["ground"]))
        cv.poly(pts, fill=rgba(base, 255))
        if texture == "paving" and not st.get("flat"):
            _paving(cv, pts, base)
        elif texture == "grass":
            _grass(cv, pts, base)
        elif texture == "asphalt":
            cv.poly(pts, fill=rgba(shade(base, 0.98), 120))
        # 深色描边，读出地块边界
        cv.line(pts + [pts[0]], fill=rgba(shade(base, 0.72), 120), width=0.9)


def _paving(cv, pts, base):
    m = cv.mask(pts)
    lay = cv.layer()
    ld = cv.paint(lay)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    step = 16
    x = min(xs)
    while x < max(xs):
        ld.line([(x, min(ys)), (x, max(ys))], fill=rgba(shade(base, 0.9), 90), width=1.0)
        x += step
    y = min(ys)
    while y < max(ys):
        ld.line([(min(xs), y), (max(xs), y)], fill=rgba(shade(base, 0.9), 90), width=1.0)
        y += step
    lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), m))
    cv.composite(lay)


def _grass(cv, pts, base):
    m = cv.mask(pts)
    lay = cv.layer()
    ld = cv.paint(lay)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    rnd = random.Random(int(base[0]) * 7919 + int(base[1]))
    n = max(80, int((max(xs) - min(xs)) * (max(ys) - min(ys)) / 220))
    for _ in range(n):
        x = rnd.uniform(min(xs), max(xs))
        y = rnd.uniform(min(ys), max(ys))
        c = mix(base, (255, 255, 255), rnd.uniform(0.05, 0.22)) if rnd.random() < 0.5 else shade(base, 0.9)
        ld.ellipse([x, y, x + 2.2, y + 2.2], fill=rgba(c, 70))
    lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), m))
    cv.composite(lay)


def _paths(cv, cam, d, st):
    for el in elements_of(d, "path"):
        pts2 = _pts(el)
        if len(pts2) < 2:
            continue
        hw = float(el.get("width") or 6) / 2.0
        left, right = [], []
        for i, (x, y) in enumerate(pts2):
            if i == 0:
                dx, dy = pts2[1][0] - x, pts2[1][1] - y
            elif i == len(pts2) - 1:
                dx, dy = x - pts2[i - 1][0], y - pts2[i - 1][1]
            else:
                dx, dy = pts2[i + 1][0] - pts2[i - 1][0], pts2[i + 1][1] - pts2[i - 1][1]
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / ln * hw, dx / ln * hw
            left.append((x + nx, y + ny))
            right.append((x - nx, y - ny))
        poly = left + right[::-1]
        surf = str(el.get("surface") or "")
        base = hex_rgb(st.get("path", "#B9B3A6"))
        if surf == "asphalt":
            base = shade(base, 0.88)
        elif surf == "paving":
            base = mix(base, hex_rgb(st.get("plaza", "#D9CCB6")), 0.55)
        cv.poly([cam.project(x, y, 0)[0] for (x, y) in poly], fill=rgba(base, 255))
        cv.line([cam.project(x, y, 0)[0] for (x, y) in poly] + [cam.project(*poly[0], 0)[0]],
                fill=rgba(shade(base, 0.8), 120), width=0.8)


def _contours(cv, cam, d, st):
    for el in elements_of(d, "contour"):
        pts2 = _pts(el)
        if len(pts2) < 2:
            continue
        cv.line([cam.project(x, y, 0)[0] for (x, y) in pts2],
                fill=rgba(shade(hex_rgb(st["ground"]), 0.62), 120), width=1.0)


def _ellipse_poly(cx, cy, r, dx, dy, aspect=0.42, n=22):
    """沿 (dx,dy) 拉长的椭圆多边形，用于树影。"""
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    vx, vy = -uy, ux
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        c, s = math.cos(th), math.sin(th)
        pts.append((cx + ux * r * c + vx * r * aspect * s,
                    cy + uy * r * c + vy * r * aspect * s))
    return pts


def _shadow_polys(cv, cam, d, st, sun, clip=None):
    """建筑、树的地面投影 + 建筑接触阴影（AO），统一画在建筑之前。"""
    a = int(st["shadow_alpha"])
    core = cv.layer()      # 近处实影
    far = cv.layer()       # 远处扩散
    cd, fd = cv.paint(core), cv.paint(far)
    for m in d.get("masses", []):
        fp = _pts(m)
        if len(fp) < 3:
            continue
        h = mass_top(m)
        dx, dy = cam.ground_shadow_offset(sun, h)
        L = math.hypot(dx, dy)
        lim = 1.35 * h
        if L > lim > 0:
            dx, dy = dx * lim / L, dy * lim / L
        sh = hull(fp + [(x + dx, y + dy) for (x, y) in fp])
        poly = [cam.project(x, y, 0)[0] for (x, y) in sh]
        cd.polygon(poly, fill=(34, 30, 26, int(a * 0.70)))
        sh2 = hull(fp + [(x + dx * 1.18, y + dy * 1.18) for (x, y) in fp])
        fd.polygon([cam.project(x, y, 0)[0] for (x, y) in sh2], fill=(34, 30, 26, int(a * 0.55)))
    for t in all_trees(d):
        dx, dy = cam.ground_shadow_offset(sun, 6.0)
        L = math.hypot(dx, dy)
        if L > 9.0:
            dx, dy = dx * 9.0 / L, dy * 9.0 / L
        cx, cy = t["x"] + dx * 0.55, t["y"] + dy * 0.55
        r = t["r"] * 1.05
        poly = [cam.project(x, y, 0)[0] for (x, y) in _ellipse_poly(cx, cy, r, dx, dy)]
        cd.polygon(poly, fill=(34, 30, 26, int(a * 0.62)))
    # 接触阴影：紧贴体量的深色晕，让建筑「坐」在地上
    ao = cv.layer()
    ad = cv.paint(ao)
    for m in d.get("masses", []):
        fp = _pts(m)
        if len(fp) < 3:
            continue
        ad.polygon([cam.project(x, y, 0)[0] for (x, y) in fp], fill=(28, 24, 20, 110))
    if clip:
        msk = cv.mask(clip)
        for lyr in (core, far, ao):
            lyr.putalpha(Image.composite(lyr.getchannel("A"), Image.new("L", lyr.size, 0), msk))
    cv.composite(far, blur=max(3.0, cam.scale * 0.85))
    cv.composite(core, blur=max(1.2, cam.scale * 0.16))
    cv.composite(ao, blur=max(2.0, cam.scale * 0.20))


def _mass_faces(m, d):
    """返回 [(poly3d, normal, kind, extra)]，kind ∈ side/top/slope/ridge。"""
    fp = _pts(m)
    if len(fp) < 3:
        return []
    if poly_area2(fp) < 0:
        fp = fp[::-1]
    base = float(m.get("base", 0.0))
    top = mass_top(m)
    roof = (m.get("roof") or "flat").lower()
    rise = float(m.get("roof_rise") or 0.0)
    over = float(m.get("overhang") or 0.0)
    faces = []
    n = len(fp)
    for i in range(n):
        p1, p2 = fp[i], fp[(i + 1) % n]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        ln = math.hypot(dx, dy) or 1.0
        normal = (dy / ln, -dx / ln, 0.0)
        faces.append(([(p1[0], p1[1], base), (p2[0], p2[1], base),
                       (p2[0], p2[1], top), (p1[0], p1[1], top)], normal, "side", {"edge": i}))
    if roof == "gable" and rise > 0:
        xs = [p[0] for p in fp]
        ys = [p[1] for p in fp]
        rp = offset_poly(fp, over) if over else fp
        if (max(xs) - min(xs)) >= (max(ys) - min(ys)):
            xm = (max(xs) + min(xs)) / 2.0
            ridge = [(xm, min(ys) - over, top + rise), (xm, max(ys) + over, top + rise)]
            # 两个坡面 + 两个山墙
            left = [(x, y, top) for (x, y) in rp if x <= xm + 1e-9]
            right = [(x, y, top) for (x, y) in rp if x >= xm - 1e-9]
            if left:
                xl = min(p[0] for p in left)
                faces.append(([(xl, min(ys) - over, top), (xm, min(ys) - over, top + rise),
                               (xm, max(ys) + over, top + rise), (xl, max(ys) + over, top)],
                              (-1.0, 0.0, 0.55), "slope", {}))
            if right:
                xr = max(p[0] for p in right)
                faces.append(([(xr, min(ys) - over, top), (xm, min(ys) - over, top + rise),
                               (xm, max(ys) + over, top + rise), (xr, max(ys) + over, top)],
                              (1.0, 0.0, 0.55), "slope", {}))
            faces.append(([(min(xs), min(ys) - over, top), (max(xs), min(ys) - over, top),
                           (xm, min(ys) - over, top + rise)], (0.0, -1.0, 0.0), "gable", {}))
            faces.append(([(min(xs), max(ys) + over, top), (max(xs), max(ys) + over, top),
                           (xm, max(ys) + over, top + rise)], (0.0, 1.0, 0.0), "gable", {}))
        else:
            ym = (max(ys) + min(ys)) / 2.0
            faces.append(([(min(xs) - over, min(ys), top), (min(xs) - over, ym, top + rise),
                           (max(xs) + over, ym, top + rise), (max(xs) + over, min(ys), top)],
                          (0.0, -1.0, 0.55), "slope", {}))
            faces.append(([(min(xs) - over, max(ys), top), (min(xs) - over, ym, top + rise),
                           (max(xs) + over, ym, top + rise), (max(xs) + over, max(ys), top)],
                          (0.0, 1.0, 0.55), "slope", {}))
            faces.append(([(min(xs) - over, min(ys), top), (min(xs) - over, max(ys), top),
                           (min(xs) - over, ym, top + rise)], (-1.0, 0.0, 0.0), "gable", {}))
            faces.append(([(max(xs) + over, min(ys), top), (max(xs) + over, max(ys), top),
                           (max(xs) + over, ym, top + rise)], (1.0, 0.0, 0.0), "gable", {}))
    elif roof == "shed" and rise > 0:
        # 单坡：沿 y 抬升
        xs = [p[0] for p in fp]
        ys = [p[1] for p in fp]
        rp = offset_poly(fp, over) if over else fp
        faces.append(([(x, min(ys) - over, top) for (x, y) in rp if abs(y - min(ys)) < 1e-6]
                      + [(x, max(ys) + over, top + rise) for (x, y) in rp if abs(y - max(ys)) < 1e-6],
                      (0.0, -0.4, 0.9), "slope", {}))
        # 用 bbox 四角闭合更稳
        x0, x1 = min(xs) - over, max(xs) + over
        y0, y1 = min(ys) - over, max(ys) + over
        faces[-1] = ([(x0, y0, top), (x1, y0, top), (x1, y1, top + rise), (x0, y1, top + rise)],
                     (0.0, -0.4, 0.9), "slope", {})
    else:
        rp = offset_poly(fp, over) if over else fp
        if over:
            faces.append(([(x, y, top) for (x, y) in rp], (0.0, 0.0, 1.0), "top", {}))
        else:
            faces.append(([(x, y, top) for (x, y) in fp], (0.0, 0.0, 1.0), "top", {}))
    return faces


def _window_quads(m, face_pts3d):
    """在竖直面上按层高与开间排窗；返回 [(quad3d, kind)]。"""
    p1, p2 = face_pts3d[0], face_pts3d[1]
    base = p1[2]
    top = face_pts3d[2][2]
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 3.0:
        return []
    storeys = int(m.get("storeys") or 0) or max(1, int(round((top - base) / 3.6)))
    fh = (top - base) / max(1, storeys)
    bay = 3.6
    cols = max(1, int(length // bay))
    margin = max(1.2, (length - cols * bay) / 2.0)
    ww = min(2.4, bay * 0.62)
    wh = min(max(1.4, fh * 0.55), fh - 0.9)
    sill = 0.9
    out = []
    ux, uy = dx / length, dy / length
    for c in range(cols):
        u0 = margin + c * bay + (bay - ww) / 2.0
        for s in range(storeys):
            v0 = base + s * fh + sill
            if v0 + wh > top - 0.2:
                continue
            q = [(p1[0] + ux * u0, p1[1] + uy * u0, v0),
                 (p1[0] + ux * (u0 + ww), p1[1] + uy * (u0 + ww), v0),
                 (p1[0] + ux * (u0 + ww), p1[1] + uy * (u0 + ww), v0 + wh),
                 (p1[0] + ux * u0, p1[1] + uy * u0, v0 + wh)]
            out.append(q)
    return out


def _draw_buildings(cv, cam, d, st, sun):
    artists = []
    for m in d.get("masses", []):
        base_col = material_color(d, m.get("material"), "#C8C2B6")
        glass = str(m.get("material") or "") in ("glass", "curtain", "glazing")
        for (pts3, normal, kind, extra) in _mass_faces(m, d):
            if kind == "side" and normal[0] * cam.sy + normal[1] * cam.cy <= 1e-6:
                continue  # 背面剔除
            proj = [cam.project(*p) for p in pts3]
            sp = [p[0] for p in proj]
            depth = sum(p[1] for p in proj) / len(proj)
            artists.append({"kind": kind, "pts": sp, "depth": depth, "normal": normal,
                            "color": base_col, "mass": m, "pts3": pts3, "glass": glass,
                            "extra": extra})
    artists.sort(key=lambda a: a["depth"])
    for a in artists:
        n = a["normal"]
        if a["kind"] == "slope":
            f = cam.sun_shade((n[0], n[1], 0.88), sun, st["ambient"])
        else:
            f = cam.sun_shade(n, sun, st["ambient"])
        col = shade(a["color"], 0.58 + 0.52 * f)
        if a["glass"]:
            col = mix(col, hex_rgb(st["sky_horizon"]), 0.40)
            col = shade(col, 0.95)
        if st.get("flat"):
            col = mix(a["color"], (255, 255, 255), 0.50)
        if st.get("lit_windows"):
            # 夜景：墙体与屋面压暗，只让窗光发亮
            col = shade(col, 0.40)
        cv.poly(a["pts"], fill=rgba(col, 255))
        a["col"] = col
        if st.get("flat"):
            pass
        elif a["kind"] == "side":
            _draw_facade(cv, cam, d, a, st, sun)
        else:
            _draw_roof(cv, cam, a, st)
        cv.line(a["pts"] + [a["pts"][0]], fill=rgba(shade(col, 0.60), 175), width=1.0)


def _draw_roof(cv, cam, a, st):
    """屋面质感：平屋面砾石+女儿墙；坡屋面沿坡铝镁锰瓦楞。"""
    pts3 = a["pts3"]
    col = a.get("col") or a["color"]
    if a["kind"] == "top":
        sp = a["pts"]
        xs = [p[0] for p in sp]
        ys = [p[1] for p in sp]
        if (max(xs) - min(xs)) < 6 or (max(ys) - min(ys)) < 6:
            return
        rnd = random.Random(int(abs(sum(p[0] + p[1] for p in sp))) % 99991)
        msk = cv.mask(sp)
        lay = cv.layer()
        ld = cv.paint(lay)
        n = max(60, min(1800, int((max(xs) - min(xs)) * (max(ys) - min(ys)) / 120)))
        for _ in range(n):
            x = rnd.uniform(min(xs), max(xs))
            y = rnd.uniform(min(ys), max(ys))
            s = rnd.uniform(0.6, 1.7)
            c = shade(col, rnd.uniform(0.88, 1.10))
            ld.ellipse([x, y, x + s, y + s], fill=rgba(c, 95))
        lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), msk))
        cv.composite(lay)
        # 女儿墙压顶线（内缩 0.45m）
        z = pts3[0][2]
        inner = offset_poly([(p[0], p[1]) for p in pts3], -0.45)
        if len(inner) >= 3:
            ip = [cam.project(x, y, z)[0] for (x, y) in inner]
            cv.line(ip + [ip[0]], fill=rgba(shade(col, 0.74), 150), width=0.9)
    else:
        if len(pts3) < 4:
            return
        p0, p1, p2, p3 = pts3[0], pts3[1], pts3[2], pts3[3]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p3[0] - p0[0], p3[1] - p0[1])
        L1, L2 = math.hypot(*e1), math.hypot(*e2)
        if L1 < 1e-6 or L2 < 1e-6:
            return
        if L1 >= L2:            # 沿长边分布、平行短边（两者都指向坡度方向）
            A0, A1, B0, B1, nseg = p0, p3, p1, p2, max(3, int(L1 / 1.4))
        else:
            A0, A1, B0, B1, nseg = p0, p1, p3, p2, max(3, int(L2 / 1.4))
        for i in range(1, nseg):
            t = i / nseg
            u = (A0[0] + (A1[0] - A0[0]) * t, A0[1] + (A1[1] - A0[1]) * t, A0[2] + (A1[2] - A0[2]) * t)
            v = (B0[0] + (B1[0] - B0[0]) * t, B0[1] + (B1[1] - B0[1]) * t, B0[2] + (B1[2] - B0[2]) * t)
            cv.line([cam.project(*u)[0], cam.project(*v)[0]],
                    fill=rgba(shade(col, 0.82), 110), width=0.8)


def _draw_facade(cv, cam, d, a, st, sun):
    """立面：整层玻璃带 + 竖梃 + 楼层线；夜景点亮成暖窗。"""
    m = a["mass"]
    if a["kind"] != "side":
        return
    p1, p2 = a["pts3"][0], a["pts3"][1]
    base = p1[2]
    top = a["pts3"][2][2]
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 3.0:
        return
    storeys = int(m.get("storeys") or 0) or max(1, int(round((top - base) / 3.9)))
    fh = (top - base) / max(1, storeys)
    ux, uy = dx / length, dy / length
    inset = max(0.7, min(2.2, length * 0.03))
    xa, xb = inset, length - inset
    if xb - xa < 1.5:
        return
    wh = min(max(1.5, fh * 0.46), fh - 1.0)
    sill = 1.00
    lit = st.get("lit_windows")
    glass_base = hex_rgb(st.get("glass", "#7A8894"))
    glass = hex_rgb("#F2C179") if lit else shade(mix(glass_base, hex_rgb(st["sky_horizon"]), 0.22), 0.90)
    wall_col = a.get("col") or a["color"]
    rnd = random.Random(int(abs(p1[0] * 71 + p1[1] * 37)) % 9973)
    for s in range(storeys):
        v0 = base + s * fh + sill
        if v0 + wh > top - 0.25:
            continue
        q = [(p1[0] + ux * xa, p1[1] + uy * xa, v0),
             (p1[0] + ux * xb, p1[1] + uy * xb, v0),
             (p1[0] + ux * xb, p1[1] + uy * xb, v0 + wh),
             (p1[0] + ux * xa, p1[1] + uy * xa, v0 + wh)]
        sp = [cam.project(*p)[0] for p in q]
        cv.poly(sp, fill=rgba(glass, 236))
        # 玻璃下半部反光提亮，上半部压暗，读得出面
        cv.poly([sp[0], sp[1], ((sp[1][0] + sp[2][0]) / 2, (sp[1][1] + sp[2][1]) / 2),
                 ((sp[0][0] + sp[3][0]) / 2, (sp[0][1] + sp[3][1]) / 2)],
                fill=rgba(mix(glass, (255, 255, 255), 0.22), 70))
        # 竖梃
        nb = max(1, int(round((xb - xa) / 3.9)))
        for j in range(nb + 1):
            xx = xa + (xb - xa) * j / max(1, nb)
            lo = (p1[0] + ux * xx, p1[1] + uy * xx, v0)
            hi = (p1[0] + ux * xx, p1[1] + uy * xx, v0 + wh)
            cv.line([cam.project(*lo)[0], cam.project(*hi)[0]],
                    fill=rgba(shade(wall_col, 0.70), 130), width=0.7)
        # 楼层线（窗台线）
        cv.line(sp[:2], fill=rgba(shade(wall_col, 0.58), 175), width=1.0)
        cv.line(sp[3:], fill=rgba(shade(wall_col, 0.86), 110), width=0.7)
    # 底层勒脚（墙脚暗带）
    foot = [(p1[0] + ux * xa, p1[1] + uy * xa, base),
            (p1[0] + ux * xb, p1[1] + uy * xb, base),
            (p1[0] + ux * xb, p1[1] + uy * xb, base + 0.35),
            (p1[0] + ux * xa, p1[1] + uy * xa, base + 0.35)]
    cv.poly([cam.project(*p)[0] for p in foot], fill=rgba(shade(wall_col, 0.62), 150))


def _draw_trees(cv, cam, d, st, sun, depth_test=None):
    """depth_test=(lo, hi)：只画深度落在该区间的树，用于建筑前后分层。"""
    items = []
    for t in all_trees(d):
        p, depth = cam.project(t["x"], t["y"], 0)
        if depth_test is not None and not (depth_test[0] <= depth <= depth_test[1]):
            continue
        items.append((depth, t, p))
    items.sort(key=lambda i: i[0])
    # 光照的屏幕方向（用于树冠高光）
    o, _ = cam.project(0, 0, 0)
    sp, _ = cam.project(sun[0] * 8, sun[1] * 8, sun[2] * 8)
    ldx, ldy = sp[0] - o[0], sp[1] - o[1]
    ln = math.hypot(ldx, ldy) or 1.0
    ldx, ldy = ldx / ln, ldy / ln
    for _, t, p in items:
        r = max(4.0, t["r"] * cam.scale)
        base = hex_rgb(st["green"])
        trunk_h = r * 1.15
        # 树干（带一点锥度：用两条线夹出）
        cv.line([(p[0], p[1]), (p[0] + r * 0.04, p[1] - trunk_h)],
                fill=rgba(shade(hex_rgb("#6A5744"), 0.9), 235), width=max(1.2, r * 0.13))
        cy0 = p[1] - trunk_h - r * 0.52
        blobs = [(-0.56, 0.26, 0.60, 0.90), (0.50, 0.18, 0.68, 0.94),
                 (0.02, -0.44, 0.64, 1.10), (-0.08, 0.02, 0.80, 1.00)]
        for (dx, dy, rr, f) in blobs:
            col = shade(base, f)
            if f > 1.0:
                col = mix(col, hex_rgb(st["sun_color"]), 0.14)
            cv.circle(p[0] + dx * r, cy0 + dy * r, rr * r, fill=rgba(col, 244))
        # 受光面高光
        cv.circle(p[0] + ldx * r * 0.34, cy0 + ldy * r * 0.34 - r * 0.10, r * 0.34,
                  fill=rgba(mix(base, (255, 255, 255), 0.30), 60))


def _draw_people(cv, cam, d, st, n=None):
    rnd = random.Random(20261128)
    cands = []
    for el in elements_of(d, "path"):
        pts2 = _pts(el)
        for i in range(len(pts2) - 1):
            for _ in range(3):
                t = rnd.random()
                x = pts2[i][0] + (pts2[i + 1][0] - pts2[i][0]) * t
                y = pts2[i][1] + (pts2[i + 1][1] - pts2[i][1]) * t
                cands.append((x + rnd.uniform(-2, 2), y + rnd.uniform(-2, 2)))
    for el in elements_of(d, "plaza"):
        poly = _pts(el)
        if len(poly) < 3:
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        for _ in range(6):
            cands.append((rnd.uniform(min(xs), max(xs)), rnd.uniform(min(ys), max(ys))))
    if not cands:
        return
    n = n or min(24, len(cands))
    chosen = cands[:]
    rnd.shuffle(chosen)
    items = []
    for (x, y) in chosen[:n]:
        p, depth = cam.project(x, y, 0)
        items.append((depth, p))
    items.sort(key=lambda i: i[0])
    cloth = [(52, 56, 64), (74, 66, 58), (96, 92, 86), (44, 48, 54), (110, 98, 84)]
    for _, p in items:
        h = max(6.0, 1.78 * cam.scale)
        w = h * 0.21
        c = cloth[rnd.randrange(len(cloth))] if not st.get("flat") else (120, 124, 132)
        # 脚影
        cv.circle(p[0], p[1] + h * 0.02, w * 0.85, fill=rgba((25, 22, 20), 40))
        # 双腿
        cv.line([(p[0] - w * 0.30, p[1]), (p[0] - w * 0.16, p[1] - h * 0.42)],
                fill=rgba(c, 235), width=max(1.0, w * 0.46))
        cv.line([(p[0] + w * 0.30, p[1]), (p[0] + w * 0.16, p[1] - h * 0.42)],
                fill=rgba(c, 235), width=max(1.0, w * 0.46))
        # 躯干（微收腰的梯形）
        body = [(p[0] - w * 0.46, p[1] - h * 0.40), (p[0] + w * 0.46, p[1] - h * 0.40),
                (p[0] + w * 0.55, p[1] - h * 0.80), (p[0] - w * 0.55, p[1] - h * 0.80)]
        cv.poly(body, fill=rgba(c, 238))
        # 头
        cv.circle(p[0], p[1] - h * 0.88, h * 0.075,
                  fill=rgba(shade(c, 1.55) if not st.get("flat") else c, 240))


def _labels(cv, cam, d, st, w, h):
    items = []
    for m in d.get("masses", []):
        fp = _pts(m)
        if not fp:
            continue
        cx = sum(p[0] for p in fp) / len(fp)
        cy = sum(p[1] for p in fp) / len(fp)
        p, depth = cam.project(cx, cy, mass_top(m) + float(m.get("roof_rise") or 0.0))
        items.append((depth, p, m.get("id") or "?", float(m.get("height", 0))))
    items.sort(key=lambda i: i[0])
    size = max(9.0, min(14.0, w * 0.0048))
    for _, p, name, hh in items:
        s = f"{name}  {hh:.1f}m" if hh % 1 else f"{name}  {hh:.0f}m"
        tw = cv.text_width(s, size)
        bx0, by0 = p[0] - tw / 2 - 7, p[1] - size - 8
        bx1, by1 = p[0] + tw / 2 + 7, p[1] - 4
        lead = max(10.0, size * 1.4)
        cv.line([(p[0], by1), (p[0], by1 + lead)], fill=rgba((255, 255, 255), 120), width=0.9)
        cv.circle(p[0], by1 + lead, 1.6, fill=rgba((255, 255, 255), 190))
        cv.rect(bx0, by0, bx1, by1, fill=rgba((22, 22, 24), 178))
        cv.rect(bx0, by0, bx0 + 2.4, by1, fill=rgba(hex_rgb(st["sun_color"]), 210))
        cv.text(bx0 + 7, (by0 + by1) / 2, s, size=size, fill=(255, 255, 255, 242), anchor="lm")


def _finish(cv, st, w, h, title=None, sub=None):
    img = cv.img
    if np is not None and not st.get("flat"):
        arr = np.asarray(img.convert("RGB")).astype(np.float32)
        # 注意：arr 是超采样后的像素空间，颗粒/暗角按此尺寸算，最后一次性缩放
        # 暖调/饱和
        if st.get("warm", 1.0) != 1.0:
            arr[..., 0] *= st["warm"]
            arr[..., 2] *= (2.0 - st["warm"])
        if st.get("sat", 1.0) != 1.0:
            gray = arr.mean(axis=2, keepdims=True)
            arr = gray + (arr - gray) * st["sat"]
        # 暗角
        v = st.get("vignette", 0.0)
        if v > 0:
            yy, xx = np.mgrid[0:arr.shape[0], 0:arr.shape[1]]
            dx = (xx - arr.shape[1] / 2) / (arr.shape[1] / 2)
            dy = (yy - arr.shape[0] / 2) / (arr.shape[0] / 2)
            r = np.sqrt(dx * dx + dy * dy) / 1.414
            mask = 1.0 - v * (r ** 2.2)
            arr *= mask[..., None]
        # 颗粒
        g = st.get("grain", 0.0)
        if g > 0:
            noise = np.random.default_rng(7).normal(0, g, arr.shape[:2])[..., None]
            arr += noise
        arr = np.clip(arr, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, "RGB").convert("RGBA")
    # 标题（仍画在超采样画布上，坐标按成品像素给，cv.text 会乘 ss）
    if title:
        cv.img = img
        cv.d = ImageDraw.Draw(cv.img, "RGBA")
        W, H = cv.img.size
        lb = hex_rgb(st.get("label_bg", "#FFFFFF"))
        h2 = max(8, int(H * 0.20))
        col = Image.new("RGBA", (1, h2))
        for i in range(h2):
            t = i / max(1, h2 - 1)
            col.putpixel((0, i), rgba(lb, int(165 * (t ** 1.7))))
        cv.img.alpha_composite(col.resize((W, h2), Image.BILINEAR), dest=(0, H - h2))
        cv.d = ImageDraw.Draw(cv.img, "RGBA")
        size = max(13.0, w * 0.0100)
        x0 = w * 0.040
        cv.text(x0, h * 0.888, title, size=size, fill=rgba(hex_rgb(st["label"]), 245))
        if sub:
            cv.text(x0, h * 0.888 + size * 1.30, sub, size=size * 0.58,
                    fill=rgba(hex_rgb(st["label"]), 200))
        cv.line([(x0, h * 0.876), (x0 + w * 0.34, h * 0.876)],
                rgba(hex_rgb(st["label"]), 130), width=1.3)
        cv.line([(x0, h * 0.876), (x0 + w * 0.055, h * 0.876)],
                rgba(hex_rgb(st["sun_color"]), 220), width=2.2)
        img = cv.img
    return img.convert("RGB").resize((w, h), Image.LANCZOS)


# --------------------------------------------------------------------------
# 两种出图模式
# --------------------------------------------------------------------------
def render_axo(d, out, width=2560, height=1600, yaw=225.0, pitch=30.0, style="dusk",
               title=None, sub=None, ss=2, bare=False):
    st = dict(STYLES.get(style, STYLES["dusk"]))
    cv = Canvas(width, height, ss=ss)
    cam = Cam(yaw, pitch)
    sun = cam.sun(st["sun_alt"], st["sun_az"])
    # 拟合：用地 + 所有体量顶
    fit_pts = []
    for (x, y) in site_boundary(d):
        fit_pts.append((x, y, 0.0))
    for m in d.get("masses", []):
        for (x, y) in _pts(m):
            fit_pts.append((x, y, 0.0))
            fit_pts.append((x, y, mass_top(m) + float(m.get("roof_rise") or 0.0)))
    cam.fit(fit_pts, width, height, margin=0.075)
    # 太阳在屏幕上的位置：把光方向投影到屏幕
    sun_screen = None
    if st.get("glow", 0) > 0:
        o, _ = cam.project(0, 0, 0)
        sp, _ = cam.project(sun[0] * 100, sun[1] * 100, sun[2] * 100)
        dxs, dys = sp[0] - o[0], sp[1] - o[1]
        ln = math.hypot(dxs, dys) or 1.0
        cx = width / 2 + dxs / ln * width * 0.36
        cy = height / 2 + dys / ln * height * 0.30 - height * 0.16
        sun_screen = (max(width * 0.06, min(width * 0.94, cx)),
                      max(height * 0.07, min(height * 0.48, cy)))
    _sky(cv, st, width, height, sun_screen)
    _plate(cv, cam, d, st, sun)
    clip = [cam.project(x, y, 0)[0] for (x, y) in site_boundary(d)]
    _contours(cv, cam, d, st)
    _flat_element(cv, cam, d, st, "green", texture="grass")
    _flat_element(cv, cam, d, st, "plaza", texture="paving")
    _paths(cv, cam, d, st)
    _water(cv, cam, d, st)
    _shadow_polys(cv, cam, d, st, sun, clip=clip)
    # 树按深度分两层：比所有体量更远的树先画（被建筑遮挡），近的树后画
    mass_depths = []
    for m in d.get("masses", []):
        fp = _pts(m)
        if fp:
            cx = sum(p[0] for p in fp) / len(fp)
            cy = sum(p[1] for p in fp) / len(fp)
            mass_depths.append(cam.raw(cx, cy, 0)[2])
    far_limit = max(mass_depths) if mass_depths else float("inf")
    _draw_trees(cv, cam, d, st, sun, depth_test=(far_limit, float("inf")))
    _draw_buildings(cv, cam, d, st, sun)
    _draw_trees(cv, cam, d, st, sun, depth_test=(float("-inf"), far_limit))
    _draw_people(cv, cam, d, st)
    if not st.get("flat"):
        _labels(cv, cam, d, st, width, height)
    p = (d.get("project") or {})
    title = title or p.get("name", "")
    sub = sub or f"轴测表现 · {p.get('type', '')} · {p.get('location', '')} · {p.get('date', '')}"
    img = _finish(cv, st, width, height, title=("" if bare else title), sub=("" if bare else sub))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out, "PNG", optimize=True)
    meta = {"mode": "axo", "style": style, "yaw": yaw, "pitch": pitch,
            "sun_alt": st["sun_alt"], "sun_az": st["sun_az"],
            "scale_px_per_m": round(cam.scale, 4), "size": [width, height],
            "facts": design_facts(d)}
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return out


def render_plan(d, out, width=2400, height=1700, style="noon", title=None, ss=2, furniture=True):
    """彩平表现图：正射俯视 + 长投影 + 树冠 + 铺装 + 标注/指北针/比例尺/图例。"""
    st = dict(STYLES.get(style, STYLES["noon"]))
    st["ground"] = mix(hex_rgb(st["ground"]), (255, 255, 255), 0.35)
    cv = Canvas(width, height, ss=ss)
    cam = Cam(0.0, 90.0)
    sun = cam.sun(45.0, 225.0)
    fit_pts = [(x, y, 0.0) for (x, y) in site_boundary(d)]
    for m in d.get("masses", []):
        for (x, y) in _pts(m):
            fit_pts.append((x, y, 0.0))
    cam.fit(fit_pts, width, height, margin=(0.165 if furniture else 0.055))
    cv.gradient_v(0, height, mix(hex_rgb(st["ground"]), (255, 255, 255), 0.55),
                  hex_rgb(st["ground"]), 0, width)
    b = site_boundary(d)
    base_img = cv.img.copy()
    if b:
        cv.poly([cam.project(x, y, 0)[0] for (x, y) in b], fill=rgba(hex_rgb(st["ground"]), 255))
        cv.line([cam.project(x, y, 0)[0] for (x, y) in b] + [cam.project(*b[0], 0)[0]],
                fill=rgba(shade(hex_rgb(st["ground"]), 0.35), 235), width=2.2)
        # 退线
        sb = d.get("site", {}).get("setbacks") or {}
        if sb:
            dmin = min([float(v) for v in sb.values()] or [0])
            if dmin > 0:
                inset = offset_poly(b, -dmin)
                cv.line([cam.project(x, y, 0)[0] for (x, y) in inset] + [cam.project(*inset[0], 0)[0]],
                        fill=(200, 90, 70, 130), width=1.2)
    _contours(cv, cam, d, st)
    _flat_element(cv, cam, d, st, "green", texture="grass")
    _flat_element(cv, cam, d, st, "plaza", texture="paving")
    _paths(cv, cam, d, st)
    _water(cv, cam, d, st)
    st_plan = dict(st); st_plan["shadow_alpha"] = int(st["shadow_alpha"] * 1.25)
    _shadow_polys(cv, cam, d, st_plan, sun)
    # 场地外一律回到底图：浮板构图，避免地块溢出
    if b:
        try:
            from PIL import ImageOps
            site_pts = [cam.project(x, y, 0)[0] for (x, y) in b]
            inv = ImageOps.invert(cv.mask(site_pts))
            cv.img.paste(base_img, (0, 0), inv)
        except Exception:
            pass
    # 屋面：按材质分色（玻璃/金属/清水混凝土/砖）+ 女儿墙 + 屋面纹理
    ROOF_COLORS = {"glass": "#B7C6CC", "curtain": "#B7C6CC", "metal_roof": "#8B929A",
                   "metal": "#8B929A", "brick": "#C8B49F", "concrete": "#D7D1C4",
                   "stone": "#CFC7B6"}
    items = []
    for m in d.get("masses", []):
        fp = _pts(m)
        if len(fp) < 3:
            continue
        p0, dep = cam.project(sum(p[0] for p in fp) / len(fp), sum(p[1] for p in fp) / len(fp), 0)
        items.append((dep, m, fp))
    items.sort(key=lambda i: i[0])
    for _, m, fp in items:
        mat = str(m.get("material") or "")
        col = hex_rgb(ROOF_COLORS.get(mat) or st.get("roof", "#D7D1C4"))
        face = col
        z = mass_top(m)
        pts = [cam.project(x, y, z)[0] for (x, y) in fp]
        cv.poly(pts, fill=rgba(face, 255))
        if mat in ("glass", "curtain"):
            # 幕墙屋面：正交分格
            xs2 = [p[0] for p in pts]
            ys2 = [p[1] for p in pts]
            step = 2.6 * cam.scale
            x = min(xs2)
            while x < max(xs2):
                cv.line([(x, min(ys2)), (x, max(ys2))], fill=rgba(shade(face, 0.80), 120), width=0.8)
                x += step
            y = min(ys2)
            while y < max(ys2):
                cv.line([(min(xs2), y), (max(xs2), y)], fill=rgba(shade(face, 0.80), 120), width=0.8)
                y += step
        elif mat in ("metal_roof", "metal") or str(m.get("roof")) in ("gable", "shed"):
            # 金属屋面：顺坡瓦楞
            for i in range(len(fp)):
                a, b2 = fp[i], fp[(i + 1) % len(fp)]
                cv.line([cam.project(a[0], a[1], z)[0], cam.project(b2[0], b2[1], z)[0]],
                        fill=rgba(shade(face, 0.74), 170), width=1.1)
            inner = offset_poly(fp, -0.6)
            if len(inner) >= 3:
                ip = [cam.project(x, y, z)[0] for (x, y) in inner]
                cv.line(ip + [ip[0]], fill=rgba(shade(face, 0.82), 140), width=0.8)
        else:
            # 上人/砾石屋面：颗粒 + 女儿墙压顶
            rnd = random.Random(int(abs(sum(p[0] + p[1] for p in pts))) % 99991)
            xs2 = [p[0] for p in pts]
            ys2 = [p[1] for p in pts]
            msk = cv.mask(pts)
            lay = cv.layer()
            ld = cv.paint(lay)
            n = max(60, min(1400, int((max(xs2) - min(xs2)) * (max(ys2) - min(ys2)) / 90)))
            for _ in range(n):
                x = rnd.uniform(min(xs2), max(xs2))
                y = rnd.uniform(min(ys2), max(ys2)) 
                s = rnd.uniform(0.5, 1.4)
                ld.ellipse([x, y, x + s, y + s],
                           fill=rgba(shade(face, rnd.uniform(0.90, 1.06)), 90))
            lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), msk))
            cv.composite(lay)
            inner = offset_poly(fp, -0.45)
            if len(inner) >= 3:
                ip = [cam.project(x, y, z)[0] for (x, y) in inner]
                cv.line(ip + [ip[0]], fill=rgba(shade(face, 0.80), 150), width=0.9)
        cv.line(pts + [pts[0]], fill=rgba(shade(face, 0.60), 225), width=1.6)
        # 标注
        cx = sum(p[0] for p in fp) / len(fp)
        cy = sum(p[1] for p in fp) / len(fp)
        center = cam.project(cx, cy, 0)[0]
        area = abs(poly_area2(fp))
        label = f"{m.get('id', '?')}  {m.get('height', 0):.1f}m / {area:.0f}㎡"
        size = max(10.0, width * 0.0062)
        tw = cv.text_width(label, size)
        cv.rect(center[0] - tw / 2 - 8, center[1] - size * 0.85,
                center[0] + tw / 2 + 8, center[1] + size * 0.55,
                fill=rgba((255, 255, 255), 215))
        cv.text(center[0], center[1] - size * 0.15, label, size=size, fill=(40, 40, 44, 235), anchor="mm")
    _draw_trees(cv, cam, d, st, sun)
    _draw_people(cv, cam, d, st, n=18)
    # 图例 / 指北针 / 比例尺
    if furniture:
        _plan_furniture(cv, st, width, height, d, cam)
    p = (d.get("project") or {})
    if title is None:
        title = p.get("name", "")
    sub = f"彩色总平面 · 1:{max(100, int(round(1 / max(1e-9, cam.scale / 1000.0 * 1000))))} · {p.get('date', '')}"
    img = _finish(cv, st, width, height, title=title, sub=sub)
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out, "PNG", optimize=True)
    meta = {"mode": "plan", "style": style, "scale_px_per_m": round(cam.scale, 4),
            "size": [width, height], "facts": design_facts(d)}
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return out


def _plan_furniture(cv, st, w, h, d, cam):
    ink = (42, 44, 48, 238)
    faint = (42, 44, 48, 120)
    # 指北针
    cx, cy = w * 0.935, h * 0.095
    r = min(w, h) * 0.026
    cv.circle(cx, cy, r * 1.45, fill=(255, 255, 255, 215), outline=(60, 62, 66, 170), width=1.0)
    cv.poly([(cx, cy - r), (cx - r * 0.30, cy + r * 0.55), (cx, cy + r * 0.24)], fill=ink)
    cv.poly([(cx, cy - r), (cx + r * 0.30, cy + r * 0.55), (cx, cy + r * 0.24)],
            fill=(128, 132, 138, 238))
    cv.text(cx, cy - r * 2.15, "N", size=max(11, w * 0.0072), fill=ink, anchor="mm")
    # 比例尺
    seg = 10.0 * cam.scale
    x0, y0 = w * 0.05, h * 0.052
    bh = max(4.0, h * 0.0042)
    for i in range(2):
        cv.rect(x0 + seg * i, y0, x0 + seg * (i + 1), y0 + bh,
                fill=ink if i == 0 else (255, 255, 255, 235),
                outline=ink, width=0.9)
    fs = max(8, w * 0.0040)
    cv.text(x0, y0 + bh + 5, "0", size=fs, fill=ink)
    cv.text(x0 + seg, y0 + bh + 5, "10", size=fs, fill=ink, anchor="mt")
    cv.text(x0 + seg * 2, y0 + bh + 5, "20 m", size=fs, fill=ink, anchor="rt")
    # 图例（左侧竖排）
    items = [("建筑", "#CFC9BD"), ("广场/铺装", st.get("plaza", "#D9CDBB")),
             ("绿地", st["green"]), ("水面", st["water"]),
             ("道路", st.get("path", "#B9B3A6")), ("乔木", "#6E8455")]
    lx, ly = w * 0.035, h * 0.115
    for i, (name, col) in enumerate(items):
        yy = ly + i * h * 0.032
        cv.rect(lx, yy, lx + w * 0.013, yy + h * 0.012, fill=rgba(hex_rgb(col), 248),
                outline=(96, 98, 102, 150), width=0.8)
        cv.text(lx + w * 0.019, yy + h * 0.006, name, size=max(9, w * 0.0042),
                fill=(52, 54, 58, 238), anchor="lm")
    # 指标表（左下）
    fa = design_facts(d)
    mt = d.get("metrics") or {}
    rows = [("用地面积", f"{fa['site_area']:.0f} ㎡")]
    if mt.get("far") is not None:
        rows.append(("容积率", f"{mt['far']:.2f}"))
    if mt.get("density") is not None:
        rows.append(("建筑密度", f"{mt['density'] * 100:.1f}%"))
    if mt.get("greenRatio") is not None:
        rows.append(("绿地率", f"{mt['greenRatio'] * 100:.1f}%"))
    mx, my = w * 0.035, h * 0.705
    cv.text(mx, my, "指标", size=max(10, w * 0.0048), fill=ink, anchor="ls")
    cv.line([(mx, my + 4), (mx + w * 0.038, my + 4)], fill=faint, width=0.9)
    for i, (k, v) in enumerate(rows):
        yy = my + h * 0.028 + i * h * 0.0245
        cv.text(mx, yy, k, size=max(9, w * 0.0042), fill=(74, 76, 80, 235), anchor="lm")
        cv.text(mx + w * 0.072, yy, v, size=max(9, w * 0.0042), fill=ink, anchor="rm")
    # 总体尺寸：宽度在场地下方，进深在场地右侧
    b = site_boundary(d)
    if len(b) >= 3:
        pts2 = [cam.project(x, y, 0)[0] for (x, y) in b]
        us = [p[0] for p in pts2]
        vs = [p[1] for p in pts2]
        x0, x1 = min(us), max(us)
        y0, y1 = min(vs), max(vs)
        yy = y1 + h * 0.045
        cv.line([(x0, yy), (x1, yy)], fill=faint, width=0.9)
        for xx in (x0, x1):
            cv.line([(xx, yy - h * 0.012), (xx, yy + h * 0.006)], fill=faint, width=0.9)
        cv.text((x0 + x1) / 2, yy - h * 0.008, f"{max(p[0] for p in b) - min(p[0] for p in b):.0f} m",
                size=max(9, w * 0.0042), fill=ink, anchor="mb")
        xx = x1 + w * 0.030
        cv.line([(xx, y0), (xx, y1)], fill=faint, width=0.9)
        for yy2 in (y0, y1):
            cv.line([(xx - w * 0.010, yy2), (xx + w * 0.004, yy2)], fill=faint, width=0.9)
        cv.text(xx + w * 0.010, (y0 + y1) / 2,
                f"{max(p[1] for p in b) - min(p[1] for p in b):.0f} m",
                size=max(9, w * 0.0042), fill=ink, anchor="lm")


# ---------------------------------------------------------------- AI 底图（白模/线稿/深度）

def _site_bbox(d):
    b = site_boundary(d)
    xs = [p[0] for p in b] or [0.0, 100.0]
    ys = [p[1] for p in b] or [0.0, 100.0]
    return min(xs), min(ys), max(xs), max(ys)


class PCam:
    """透视相机。照片级必须有灭点，正交轴测只能当分析图。"""

    def __init__(self, eye, target, width, height, fov=38.0):
        self.eye = tuple(float(v) for v in eye)
        self.target = tuple(float(v) for v in target)
        self.cx, self.cy = width / 2.0, height / 2.0
        fx, fy, fz = (self.target[0] - self.eye[0], self.target[1] - self.eye[1],
                      self.target[2] - self.eye[2])
        L = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        self.fwd = (fx / L, fy / L, fz / L)
        # right = fwd × (0,0,1)
        rx = self.fwd[1] * 1.0
        ry = -self.fwd[0] * 1.0
        rz = 0.0
        R = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
        self.right = (rx / R, ry / R, rz / R)
        self.up = (self.right[1] * self.fwd[2] - self.right[2] * self.fwd[1],
                   self.right[2] * self.fwd[0] - self.right[0] * self.fwd[2],
                   self.right[0] * self.fwd[1] - self.right[1] * self.fwd[0])
        self.f = (height / 2.0) / math.tan(math.radians(fov) / 2.0)
        self.scale = 1.0      # 兼容用到 cam.scale 的旧代码

    def raw(self, x, y, z):
        vx, vy, vz = x - self.eye[0], y - self.eye[1], z - self.eye[2]
        a = vx * self.right[0] + vy * self.right[1]
        b = vx * self.up[0] + vy * self.up[1] + vz * self.up[2]
        c = vx * self.fwd[0] + vy * self.fwd[1] + vz * self.fwd[2]
        if c < 0.25:
            c = 0.25
        return (self.cx + a / c * self.f, self.cy - b / c * self.f, c)

    def project(self, x, y, z):
        u, v, d = self.raw(x, y, z)
        return (u, v), d


def _overflow(cam, pts, width, height, margin=0.86):
    us, vs = [], []
    for (x, y, z) in pts:
        u, v, _ = cam.raw(x, y, z)
        us.append(u)
        vs.append(v)
    sx = (max(us) - min(us)) / max(1e-6, width * margin)
    sy = (max(vs) - min(vs)) / max(1e-6, height * margin)
    off = max(0.0, -min(us) / max(1.0, width), -min(vs) / max(1.0, height),
              (max(us) - width) / max(1.0, width), (max(vs) - height) / max(1.0, height))
    return max(sx, sy, 1.0 + off)


def _photo_cam(d, view, width, height, fov=38.0, yaw=225.0):
    """透视机位：先按地块与体量自动退到「装满画面但不溢出」。"""
    x0, y0, x1, y1 = _site_bbox(d)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    diag = math.hypot(x1 - x0, y1 - y0) or 60.0
    ang = math.radians(yaw)
    pts = [(x, y, 0.0) for (x, y) in site_boundary(d)]
    for m in d.get("masses", []):
        for (x, y) in _pts(m):
            pts.append((x, y, mass_top(m)))
    if not pts:
        pts = [(cx, cy, 0.0)]
    if view == "eye":
        # 人视：按「主体楼栋」定机位（追整块场地会退成一张立面图）
        ms = [m for m in d.get("masses", []) if _pts(m)]
        if ms:
            m = max(ms, key=lambda q: abs(poly_area2(_pts(q))))
            fp = _pts(m)
            xs = [p[0] for p in fp]
            ys = [p[1] for p in fp]
            w_m = max(max(xs) - min(xs), max(ys) - min(ys)) or 20.0
            h_m = max(3.0, mass_top(m) - float(m.get("base", 0.0)))
            half_diag = 0.5 * math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 10.0
            mpts_sub = [(x, y, 0.0) for (x, y) in fp] + [(x, y, mass_top(m)) for (x, y) in fp]
            mx = (min(xs) + max(xs)) / 2.0
            my = (min(ys) + max(ys)) / 2.0
            tgt = (mx, my, float(m.get("base", 0.0)) + h_m * 0.55)
            D = 1.9 * max(w_m, h_m, half_diag * 1.15)
            D = min(max(D, 30.0), 340.0)
            # 别正对建筑角点：偏 28°，读得出两个立面
            a2 = ang + math.radians(28.0)
            eye = (mx + math.cos(a2) * D, my + math.sin(a2) * D, 1.7)
            return PCam(eye, tgt, width, height, fov)
        return PCam((cx + math.cos(ang) * diag * 0.8, cy + math.sin(ang) * diag * 0.8, 1.7),
                    (cx, cy, 9.0), width, height, fov)
    else:
        D, H = diag * 0.62, diag * 0.74
        cam = None
        for _ in range(10):
            eye = (cx + math.cos(ang) * D, cy + math.sin(ang) * D, H)
            cam = PCam(eye, (cx, cy, 4.0), width, height, fov)
            r = _overflow(cam, pts, width, height)
            if abs(r - 1.0) < 0.03:
                break
            k = min(3.0, max(0.35, r))
            D *= k
            H *= k
    return cam


def _base_items(d, cam):
    """可见的体量面，按深度从远到近排序（画家算法）。"""
    eye = getattr(cam, "eye", None)
    items = []
    for m in d.get("masses", []):
        for (pts3, normal, kind, extra) in _mass_faces(m, d):
            if eye is not None:
                mx = sum(p[0] for p in pts3) / len(pts3)
                my = sum(p[1] for p in pts3) / len(pts3)
                mz = sum(p[2] for p in pts3) / len(pts3)
                vx, vy, vz = eye[0] - mx, eye[1] - my, eye[2] - mz
                if normal[0] * vx + normal[1] * vy + normal[2] * vz <= 1e-6:
                    continue
            proj = [cam.project(*p) for p in pts3]
            sp = [p[0] for p in proj]
            depth = sum(p[1] for p in proj) / len(proj)
            items.append({"sp": sp, "depth": depth, "kind": kind,
                          "normal": normal, "pts3": pts3})
    items.sort(key=lambda a: -a["depth"])
    return items


def _base_plate(cv, cam, d, kind):
    b = site_boundary(d)
    if len(b) < 3:
        return
    top = [cam.project(x, y, 0)[0] for (x, y) in b]
    if kind == "line":
        cv.poly(top, fill=(255, 255, 255, 255), outline=(150, 150, 148, 255), width=1.0)
        return
    if kind == "depth":
        cv.poly(top, fill=(196, 196, 196, 255), outline=None)
        return
    # 白模：只画板面，SU 截图观感，不掺土带/阴影，避免误导模型
    cv.poly(top, fill=(221, 220, 215, 255), outline=(142, 140, 136, 255), width=1.0)



# --------------------------------------------------------------------------
# 正立面（给展板用）
# --------------------------------------------------------------------------
def render_elev(d, out, width=2400, height=None, ss=2, style="noon",
                title=None, bare=True, which=None):
    """立面单元：逐栋并排画正立面（同一比例尺），带窗格/山墙/层间线/编号。"""
    st = dict(STYLES.get(style, STYLES["noon"]))
    _ms0 = list(d.get("masses", []))
    if which:
        _ms0 = [m for m in _ms0 if str(m.get("id")) in which]
    if not _ms0:
        return None
    _fps0 = [_pts(m) for m in _ms0]
    _ws0 = [max(q[0] for q in fp) - min(q[0] for q in fp) for fp in _fps0]
    _hm0 = max(mass_top(m) for m in _ms0) + 2.0
    _n0 = len(_ms0)
    _pad0 = 0.035
    _gap0 = (width * (1 - 2 * _pad0)) / _n0 * 0.16
    _unit0 = (width * (1 - 2 * _pad0) - _gap0 * (_n0 - 1)) / _n0
    _s0 = min(min(_unit0 / max(0.1, w) for w in _ws0) * 0.92, (height * 0.66) / _hm0) if height else \
          min(_unit0 / max(0.1, w) for w in _ws0) * 0.92
    if height is None:
        height = int(_hm0 * _s0 + 150)
    cv = Canvas(width, height, ss=ss)
    cv.poly([(0, 0), (width, 0), (width, height), (0, height)], fill=(243, 240, 233))

    ms = list(d.get("masses", []))
    if which:
        ms = [m for m in ms if str(m.get("id")) in which]
    if not ms:
        return cv.result()

    fps = [_pts(m) for m in ms]
    widths = [max(q[0] for q in fp) - min(q[0] for q in fp) for fp in fps]
    hmax = max(mass_top(m) for m in ms) + 2.0

    pad = 0.035
    n = len(ms)
    gap = (width * (1 - 2 * pad)) / n * 0.16
    unit = (width * (1 - 2 * pad) - gap * (n - 1)) / n
    zbase = height - 74
    s = min(min(unit / max(0.1, w) for w in widths) * 0.92, (zbase - 46) / hmax)

    glass = st.get("glass", "#5F6C79")

    for k, (m, fp, wm) in enumerate(zip(ms, fps, widths)):
        cx = pad * width + k * (unit + gap) + unit / 2
        u0, u1 = cx - wm * s / 2, cx + wm * s / 2
        h = mass_top(m)
        v0, v1 = zbase, zbase - h * s

        base_col = material_color(d, m.get("material", "concrete"))
        wall = shade(base_col, 0.96)
        cv.poly([(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                fill=rgba(wall, 255), outline=rgba(shade(wall, 0.52), 235), width=1.4 * ss)

        roof = str(m.get("roof", "flat"))
        rise = float(m.get("roof_rise", 0) or 0) or h * 0.22
        if roof in ("gable", "pitched"):
            cv.poly([(u0, v1), (u1, v1), ((u0 + u1) / 2, v1 - rise * s)],
                    fill=rgba(shade(base_col, 0.90), 255),
                    outline=rgba(shade(wall, 0.45), 235), width=1.4 * ss)

        floors = int(m.get("storeys") or 0) or max(1, int(round(h / 3.9)))
        fh = h / max(1, floors)
        bays = max(2, int(round(wm / 3.7)))
        for f in range(floors):
            zc = f * fh + fh * 0.53
            wh = min(max(1.5, fh * 0.48), fh - 0.9)
            for bi in range(bays):
                xc = min(q[0] for q in fp) + (bi + 0.5) * wm / bays
                ww = min(2.5, wm / bays * 0.60)
                a0 = u0 + ((xc - ww / 2) - min(q[0] for q in fp)) * s
                a1 = u0 + ((xc + ww / 2) - min(q[0] for q in fp)) * s
                b0 = zbase - (zc - wh / 2) * s
                b1 = zbase - (zc + wh / 2) * s
                cv.poly([(a0, b0), (a1, b0), (a1, b1), (a0, b1)],
                        fill=rgba(mix(hex_rgb(glass), (255, 250, 240), 0.42), 255))
            cv.line([(u0, zbase - f * fh * s), (u1, zbase - f * fh * s)],
                    rgba(shade(wall, 0.74), 140), width=0.9 * ss)

        cv.line([(u0, v1), (u1, v1)], rgba(shade(wall, 0.42), 255), width=1.8 * ss)
        cv.line([(u0, v1 - 1.6 * ss), (u1, v1 - 1.6 * ss)], rgba(shade(wall, 0.55), 180), width=0.8 * ss)

        label = f"{m.get('id', '')}"
        cv.text(cx, zbase + 26 * ss, label, size=max(12, width * 0.0062),
                fill=rgba((34, 38, 43), 240), anchor="mm")
        cv.text(cx, zbase + 52 * ss, f"{h:.1f} m · {floors}F", size=max(10, width * 0.0046),
                fill=rgba((110, 116, 122), 235), anchor="mm")

    cv.line([(pad * width * 0.35, zbase), (width - pad * width * 0.35, zbase)],
            rgba((78, 74, 68), 255), width=2.2 * ss)

    if title:
        cv.text(pad * width, height * 0.075, title, size=max(12, width * 0.0068),
                fill=rgba((34, 38, 43), 240))
    img = cv.result()
    # 裁掉上下多余留白（标签仍在框内）
    top = int(zbase - hmax * s - 26 * ss)
    bot = int(zbase + 66 * ss)
    left = int(pad * width * 0.72)
    right = int(width - pad * width * 0.72)
    img = img.crop((max(0, left), max(0, top), min(img.width, right), min(img.height, bot)))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out)
    return img



def render_section(d, out, width=2400, height=900, ss=2, style="noon",
                   title=None, cut_y=None, bare=True):
    """横剖：沿场地中线切开，剖面填充（poché）+ 楼板 + 树 + 人 + 标高。"""
    st = dict(STYLES.get(style, STYLES["noon"]))
    cv = Canvas(width, height, ss=ss)
    cv.poly([(0, 0), (width, 0), (width, height), (0, height)], fill=(243, 240, 233))

    ms = list(d.get("masses", []))
    if not ms:
        return cv.result()
    b = site_boundary(d)
    ys = [q[1] for q in b]
    y0 = (min(ys) + max(ys)) / 2 if cut_y is None else float(cut_y)
    xs = [q[0] for q in b]
    x0, x1 = min(xs), max(xs)
    hmax = max(mass_top(m) for m in ms)

    pad = 0.05
    s = min((width * (1 - 2 * pad)) / max(1.0, (x1 - x0)), (height * 0.62) / (hmax * 1.25))
    gl = height - height * 0.20

    def P(x, z):
        return (pad * width + (x - x0) * s, gl - z * s)

    # 地面剖面（土）
    cv.poly([P(x0, 0), P(x1, 0), P(x1, -2.2), P(x0, -2.2)], fill=rgba((214, 205, 190), 255))
    cv.line([P(x0, 0), P(x1, 0)], rgba((70, 66, 60), 255), width=2.2 * ss)

    cut = []
    for m in ms:
        fp = _pts(m)
        my0, my1 = min(q[1] for q in fp), max(q[1] for q in fp)
        if not (my0 - 0.5 <= y0 <= my1 + 0.5):
            continue
        cut.append((min(q[0] for q in fp), max(q[0] for q in fp), m))

    for mx0, mx1, m in sorted(cut, key=lambda t: t[0]):
        h = mass_top(m)
        base = float(m.get("base", 0) or 0)
        (u0, v0), (u1, v1) = P(mx0, base), P(mx1, base + h)
        cv.poly([(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                fill=rgba((92, 88, 82), 255), outline=rgba((40, 38, 34), 255), width=1.4 * ss)
        # 楼板
        floors = int(m.get("storeys") or 0) or max(1, int(round(h / 3.9)))
        for f in range(1, floors):
            zz = base + h * f / floors
            cv.line([P(mx0, zz), P(mx1, zz)], rgba((243, 240, 233), 190), width=1.0 * ss)
        # 屋顶
        roof = str(m.get("roof", "flat"))
        rise = float(m.get("roof_rise", 0) or 0) or h * 0.22
        if roof in ("gable", "pitched"):
            cv.poly([(u0, v1), (u1, v1), ((u0 + u1) / 2, v1 - rise * s)],
                    fill=rgba((74, 70, 64), 255), outline=rgba((40, 38, 34), 255), width=1.4 * ss)
        cv.text((u0 + u1) / 2, v1 - 22 * ss, str(m.get("id", "")), size=max(11, width * 0.0062),
                fill=rgba((34, 38, 43), 240), anchor="mm")

    # 树（剖面树干 + 冠）
    for t in all_trees(d):
        if abs(float(t.get("y", 0)) - y0) > 4.5:
            continue
        c = P(float(t.get("x", 0)), 0.0)
        rr = max(4.0, float(t.get("r", 2.4)) * s * 0.85)
        cv.line([c, (c[0], c[1] - rr * 1.5)], rgba((96, 88, 72), 255), width=2.0 * ss)
        cv.circle(c[0], c[1] - rr * 2.1, rr, fill=rgba((124, 138, 100), 255))
        cv.circle(c[0] - rr * 0.3, c[1] - rr * 2.4, rr * 0.55, fill=rgba((146, 158, 118), 255))

    # 人（尺度）
    hpx = max(9.0, 1.72 * s * 1.15)
    for k in range(6):
        px = pad * width + (width * (1 - 2 * pad)) * (0.12 + 0.135 * k)
        if abs(px - (width / 2)) < 40 * ss:
            continue
        cv.circle(px, gl - hpx * 1.62, hpx * 0.20, fill=rgba((70, 66, 62), 235))
        cv.line([(px, gl - hpx * 1.42), (px, gl - hpx * 0.35)], rgba((70, 66, 62), 235), width=max(2, hpx * 0.34))
        cv.line([(px, gl - hpx * 0.05), (px - hpx * 0.22, gl)],
                rgba((70, 66, 62), 220), width=max(1, hpx * 0.14))
        cv.line([(px, gl - hpx * 0.05), (px + hpx * 0.22, gl)],
                rgba((70, 66, 62), 220), width=max(1, hpx * 0.14))

    # 标高线
    cv.line([(pad * width * 0.6, gl), (width - pad * width * 0.6, gl)],
            rgba((70, 66, 60), 255), width=2.0 * ss)
    cv.text(pad * width, gl + 26 * ss, "±0.000", size=max(10, width * 0.0044),
            fill=rgba((90, 86, 80), 235))
    # 高度标注（最高栋）
    if cut:
        mx0, mx1, mm = max(cut, key=lambda t: mass_top(t[2]))
        hh = mass_top(mm)
        du = P(mx1, 0)[0] + 26 * ss
        cv.line([(du, gl), (du, gl - hh * s)], rgba((110, 105, 96), 220), width=1.0 * ss)
        cv.line([(du - 6 * ss, gl), (du + 6 * ss, gl)], rgba((110, 105, 96), 220), width=1.0 * ss)
        cv.line([(du - 6 * ss, gl - hh * s), (du + 6 * ss, gl - hh * s)],
                rgba((110, 105, 96), 220), width=1.0 * ss)
        cv.text(du + 8 * ss, gl - hh * s / 2, f"{hh:.1f} m", size=max(10, width * 0.0042),
                fill=rgba((70, 66, 60), 235), anchor="lm")
    if title:
        cv.text(pad * width, 30 * ss, title, size=max(12, width * 0.0068),
                fill=rgba((34, 38, 43), 240))
    img = cv.result()
    top = int(gl - hmax * s - 34 * ss)
    bot = int(gl + 40 * ss)
    img = img.crop((0, max(0, top), img.width, min(img.height, bot)))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    img.save(out)
    return img


def render_base(d, out, kind="white", view="aerial", width=1600, height=1000, ss=2,
                fov=None, yaw=225.0):
    """生成喂给 AI 的底图：white=白模 / line=线稿 / depth=体块深度。"""
    if fov is None:
        fov = 55.0 if view == "eye" else 38.0
    cam = _photo_cam(d, view, width, height, fov, yaw)
    cv = Canvas(int(width), int(height), ss=ss)
    if kind == "line":
        cv.rect(0, 0, width, height, fill=(255, 255, 255, 255))
    elif kind == "depth":
        cv.rect(0, 0, width, height, fill=(255, 255, 255, 255))
    else:
        cv.gradient_v(0, height, (246, 247, 249), (233, 234, 232), 0, width)
    _base_plate(cv, cam, d, kind)

    items = _base_items(d, cam)
    depths = [a["depth"] for a in items] or [1.0, 100.0]
    dmin, dmax = min(depths), max(depths)
    span = max(1e-6, dmax - dmin)

    for a in items:
        sp = a["sp"]
        if kind == "line":
            cv.poly(sp, fill=None, outline=(64, 64, 62, 235), width=1.1)
            continue
        if kind == "depth":
            t = (a["depth"] - dmin) / span
            g = int(230 - 205 * t)
            cv.poly(sp, fill=(g, g, g, 255), outline=None)
            continue
        n = a["normal"]
        if a["kind"] in ("top", "slope"):
            col = (252, 252, 250, 255)
        elif n[0] * 0.7 + n[1] * 0.7 > 0:
            col = (243, 243, 240, 255)
        else:
            col = (228, 228, 223, 255)
        cv.poly(sp, fill=col, outline=(92, 92, 90, 190), width=0.9)
        if a["kind"] == "side" and len(a["pts3"]) >= 4:
            mb = a.get("mass") if isinstance(a, dict) else None
            p1, p2 = a["pts3"][0], a["pts3"][1]
            zs = [p[2] for p in a["pts3"]]
            z0, z1 = min(zs), max(zs)
            hh = z1 - z0
            n_fl = max(1, int(round(hh / 3.9)))
            if hh > 6.0:
                for i in range(1, n_fl):
                    zz = z0 + hh * i / n_fl
                    cv.line([cam.project(p1[0], p1[1], zz)[0],
                             cam.project(p2[0], p2[1], zz)[0]],
                            fill=(150, 150, 146, 120), width=0.7)

    # 树：白模画球、线稿画圆、深度按距离填灰
    for t in all_trees(d):
        p, dep = cam.project(t["x"], t["y"], 0.0)
        rc = max(2.0, t["r"] * (cam.f if isinstance(cam, PCam) else cam.scale) / max(1.0, dep))
        ch = t["r"] * 2.2
        pc, _ = cam.project(t["x"], t["y"], ch)
        pbase, _ = cam.project(t["x"], t["y"], 0.0)
        if kind == "line":
            cv.line([(pbase[0], pbase[1]), (pc[0], pc[1])], fill=(90, 90, 88, 220), width=0.8)
            cv.circle(pc[0], pc[1], rc, fill=None, outline=(64, 64, 62, 220), width=1.0)
        elif kind == "depth":
            g = int(230 - 205 * min(1.0, max(0.0, (dep - dmin) / span)))
            cv.circle(pc[0], pc[1], rc, fill=(g, g, g, 255))
        else:
            cv.line([(pbase[0], pbase[1]), (pc[0], pc[1])],
                    fill=(150, 148, 142, 255), width=max(1.0, rc * 0.12))
            cv.circle(pc[0], pc[1], rc, fill=(203, 208, 194, 255),
                      outline=(120, 122, 112, 220), width=0.9)

    img = cv.result() if not hasattr(cv, "result") else cv.result()
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out)
    meta = {"mode": "base", "base": kind, "view": view, "fov": fov,
            "width": width, "height": height,
            "eye": list(cam.eye), "target": list(cam.target),
            "facts": design_facts(d),
            "note": "喂给 AI 的几何底图：与 design.json 同源；不要在此图上叠文字。"}
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="从 design.json 生成建筑表现图（轴测/彩平）")
    ap.add_argument("design", help="design.json 路径")
    ap.add_argument("--out", help="输出 PNG 路径（默认 <design 目录>/render/<mode>.png）")
    ap.add_argument("--mode", choices=["axo", "plan", "base"], default="axo")
    ap.add_argument("--base", choices=["white", "line", "depth"], default="white",
                    help="仅 --mode base：white 白模 / line 线稿 / depth 体块深度")
    ap.add_argument("--view", choices=["eye", "aerial"], default="aerial",
                    help="仅 --mode base：人视 / 鸟瞰（透视）")
    ap.add_argument("--fov", type=float, default=None, help="仅 --mode base：竖直角（eye 默认 55°，aerial 38°）")
    ap.add_argument("--style", default=None,
                    help="dusk|noon|overcast|night|diagram（默认 axo=dusk, plan=noon）")
    ap.add_argument("--yaw", type=float, default=225.0, help="轴测方位角（度，默认 225 西南向）")
    ap.add_argument("--pitch", type=float, default=30.0, help="轴测俯角（度，默认 30）")
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--ss", type=int, default=2, help="超采样倍数（1/2/3）")
    ap.add_argument("--title", default=None)
    ap.add_argument("--json", action="store_true", help="只打印 facts，不出图")
    a = ap.parse_args(argv)
    d = load_design(a.design)
    if a.json:
        print(json.dumps(design_facts(d), ensure_ascii=False, indent=2))
        return 0
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.design)), "render",
                                ("axo" if a.mode == "axo" else
                                 "plan" if a.mode == "plan" else
                                 "base-" + a.base) + ".png")
    if a.mode == "axo":
        render_axo(d, out, width=a.width or 2560, height=a.height or 1600,
                   yaw=a.yaw, pitch=a.pitch, style=a.style or "dusk",
                   title=a.title, ss=a.ss)
    elif a.mode == "plan":
        render_plan(d, out, width=a.width or 2400, height=a.height or 1700,
                    style=a.style or "noon", title=a.title, ss=a.ss)
    else:
        render_base(d, out, kind=a.base, view=a.view, width=a.width or 1600,
                    height=a.height or 1000, ss=a.ss, fov=a.fov, yaw=a.yaw)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
