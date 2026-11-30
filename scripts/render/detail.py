"""节点详图引擎：材料分层 + 填充图案 + 引线 + 尺寸链。

    python scripts/render/detail.py --list
    python scripts/render/detail.py --node eave,pool,curtain,steps --sheet A3L --out out/detail.png

约定（对应 references/drawing-standards.md）：
- 模型坐标 mm，x 向右，z 向上，z=0 为完成面 / 屋面结构面。
- 出图 1:20：剖断线 L1 0.70、可见线 L2 0.35、标注线 L3 0.18、填充 L4 0.09（纸面 mm）。
- 画序：填充 → 轮廓 → 引线 → 尺寸；填充不得盖轮廓。
- 引线分左右两列、按目标 z 排序后竖直堆叠，不交叉。
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archviz as A
from PIL import Image

INK = (34, 38, 43)
INK2 = (88, 84, 78)
INK3 = (140, 135, 127)
PAPER = (247, 244, 237)

C_CONC = (208, 202, 192)
C_BRICK = (186, 120, 94)
C_INSU = (233, 208, 150)
C_SOIL = (178, 162, 138)
C_GRAVEL = (200, 194, 182)
C_METAL = (152, 158, 164)
C_GLASS = (188, 210, 216)
C_WATER = (170, 198, 206)
C_WOOD = (180, 144, 100)
C_SEAL = (74, 70, 64)
C_PAVE = (196, 186, 168)


class Sheet:
    def __init__(self, w_mm, h_mm, dpi=150, ss=2):
        self.w_mm, self.h_mm, self.dpi, self.ss = w_mm, h_mm, dpi, ss
        self.W = int(round(w_mm * dpi / 25.4))
        self.H = int(round(h_mm * dpi / 25.4))
        self.cv = A.Canvas(self.W, self.H, ss=ss, bg=PAPER + (255,))

    def px(self, mm):
        return mm * self.dpi / 25.4

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        img = self.cv.result()
        img.save(path)
        return img


class Pane:
    """模型 mm → 纸面 px；k 为一比一的缩放系数。"""

    def __init__(self, sheet, rect_px, mbox, pad=0.84):
        self.sh = sheet
        self.cv = sheet.cv
        x0, y0, x1, y1 = rect_px
        mx0, mz0, mx1, mz1 = mbox
        self.k = min((x1 - x0) * pad / max(1e-6, mx1 - mx0),
                     (y1 - y0) * pad / max(1e-6, mz1 - mz0))
        self.ox = (x0 + x1) / 2 - (mx0 + mx1) / 2 * self.k
        self.oz = (y0 + y1) / 2 + (mz0 + mz1) / 2 * self.k

    def P(self, x, z):
        return (self.ox + x * self.k, self.oz - z * self.k)

    def _w(self, mm):
        return max(1, int(round(self.sh.px(mm))))

    def poly(self, pts, fill=None, hatch=None, spacing=6.0, angle=45.0, lw=0.70,
             outline=INK, hatch_color=C_SEAL):
        px = [self.P(x, z) for (x, z) in pts]
        if fill:
            self.cv.poly(px, fill=fill + (255,))
        if hatch:
            self.hatch(px, hatch, max(2.5, spacing * self.k), angle, hatch_color)
        if outline is not None:
            self.cv.poly(px, fill=None, outline=outline + (255,), width=self._w(lw))

    def rect(self, x0, z0, x1, z1, **kw):
        self.poly([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], **kw)

    def line(self, p1, p2, color=INK, lw=0.18):
        self.cv.line([self.P(*p1), self.P(*p2)], fill=color + (255,), width=self._w(lw))

    def hatch(self, px, pattern, step_px, angle, color):
        cv = self.cv
        xs = [q[0] for q in px]
        ys = [q[1] for q in px]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        lay = cv.layer()
        ld = cv.paint(lay)
        col = color + (255,)
        wpx = max(1, int(round(self.sh.px(0.10) * cv.ss)))
        step = max(3.0, step_px)
        diag = math.hypot(x1 - x0, y1 - y0)

        if pattern == "dot":
            yy = y0
            row = 0
            while yy <= y1:
                xx = x0 + (step / 2 if row % 2 else 0)
                while xx <= x1:
                    ld.ellipse([xx - wpx, yy - wpx, xx + wpx, yy + wpx], fill=col)
                    xx += step
                yy += step
                row += 1
        elif pattern == "zigzag":
            amp = max(2.0, step * 0.42)
            stepx = max(5.0, step * 1.5)
            yy = y0
            while yy <= y1:
                pts, xx, up = [], x0 - amp, True
                while xx <= x1 + amp:
                    pts.append((xx, yy + (0 if up else amp)))
                    xx += stepx
                    up = not up
                ld.line(pts, fill=col, width=wpx)
                yy += amp * 1.7
        elif pattern == "soil":
            yy = y0
            while yy <= y1:
                ld.line([(x0, yy), (x1, yy)], fill=col, width=wpx)
                yy += step * 1.5
            yy = y0
            row = 0
            while yy <= y1:
                xx = x0 + (step if row % 2 else 0)
                while xx <= x1:
                    ld.line([(xx, yy), (xx + step * 0.5, yy - step * 0.6)], fill=col, width=wpx)
                    xx += step * 1.4
                yy += step * 1.5
                row += 1
        elif pattern == "wood":
            yy = y0
            while yy <= y1:
                ld.line([(x0, yy), (x1, yy)], fill=col, width=wpx)
                yy += step * 0.9
        elif pattern == "brick":
            yy = y0
            row = 0
            while yy <= y1:
                ld.line([(x0, yy), (x1, yy)], fill=col, width=wpx)
                xx = x0 + (step if row % 2 else 0)
                while xx <= x1:
                    ld.line([(xx, yy), (xx, min(y1, yy + step))], fill=col, width=wpx)
                    xx += step * 1.8
                yy += step
                row += 1
        else:
            rad = math.radians(angle)
            dx, dy = math.cos(rad), math.sin(rad)
            n = int(diag * 2 / step) + 2
            for i in range(-n, n + 1):
                cc = i * step
                cx = (x0 + x1) / 2 - dy * cc
                cy = (y0 + y1) / 2 + dx * cc
                L = diag * 1.6
                ld.line([(cx - dx * L, cy - dy * L), (cx + dx * L, cy + dy * L)],
                        fill=col, width=wpx)
        m = cv.mask(px)
        lay.putalpha(Image.composite(lay.getchannel("A"), Image.new("L", lay.size, 0), m))
        cv.composite(lay)

    def labels(self, items, col_x_mm, side="r", size_mm=2.5, line_gap_mm=1.35, min_gap_mm=4.4,
               max_h_mm=None):
        sh = self.sh
        s_px = sh.px(size_mm)
        gap = sh.px(line_gap_mm)
        stride = sh.px(min_gap_mm)
        items = sorted(items, key=lambda t: -t[0][1])
        if max_h_mm:
            room = sh.px(max_h_mm) - s_px
            stride = max(sh.px(2.9), min(stride, room / max(1, len(items))))
            gap = min(gap, max(sh.px(0.9), gap * 0.8))
        ys, prev = [], None
        for target, lines in items:
            need = s_px + gap * (len(lines) - 1)
            ty = self.P(*target)[1] - s_px * 0.35
            if prev is not None and ty < prev + stride:
                ty = prev + stride
            ys.append(ty)
            prev = ty + max(stride, need)
        cx = sh.px(col_x_mm)
        for (target, lines), ty in zip(items, ys):
            tx, ty0 = self.P(*target)
            self.cv.line([(tx, ty0), (cx, ty0)], fill=INK2 + (255,), width=self._w(0.13))
            self.cv.line([(cx, ty0), (cx, ty + s_px * 0.32)], fill=INK2 + (255,), width=self._w(0.13))
            self.cv.circle(tx, ty0, max(1.2, sh.px(0.55)), fill=INK2 + (255,))
            ax = cx + (sh.px(1.6) if side == "r" else -sh.px(1.6))
            for i, ln in enumerate(lines):
                self.cv.text(ax, ty + i * (s_px + gap), ln, size=s_px,
                             fill=INK + (255,), anchor="lt" if side == "r" else "rt")

    def dim_h(self, x0, x1, z, text, off_mm=5.0, size_mm=2.3):
        sh = self.sh
        a, b = self.P(x0, z), self.P(x1, z)
        yy = a[1] + sh.px(off_mm)
        self.cv.line([(a[0], yy), (b[0], yy)], fill=INK3 + (255,), width=self._w(0.13))
        for x in (a[0], b[0]):
            self.cv.line([(x, yy - sh.px(1.2)), (x, yy + sh.px(1.2))],
                         fill=INK2 + (255,), width=self._w(0.13))
            self.cv.line([(x, a[1]), (x, yy)], fill=INK3 + (255,), width=self._w(0.09))
        self.cv.text((a[0] + b[0]) / 2, yy - sh.px(0.7), text,
                     size=sh.px(size_mm), fill=INK + (255,), anchor="mb")

    def dim_v(self, z0, z1, x, text, off_mm=5.0, size_mm=2.3):
        sh = self.sh
        a, b = self.P(x, z0), self.P(x, z1)
        xx = a[0] - sh.px(off_mm)
        self.cv.line([(xx, a[1]), (xx, b[1])], fill=INK3 + (255,), width=self._w(0.13))
        for y in (a[1], b[1]):
            self.cv.line([(xx - sh.px(1.2), y), (xx + sh.px(1.2), y)],
                         fill=INK2 + (255,), width=self._w(0.13))
            self.cv.line([(a[0], y), (xx, y)], fill=INK3 + (255,), width=self._w(0.09))
        self.cv.text(xx + sh.px(1.2), (a[1] + b[1]) / 2, text,
                     size=sh.px(size_mm), fill=INK + (255,), anchor="rm")


# --------------------------------------------------------------------------
# 节点目录（模型 mm，z=0 为完成面）
# --------------------------------------------------------------------------
def node_eave():
    layers = [
        dict(rect=(0, -200, 900, 0), fill=C_CONC, hatch="dot", spacing=7, cut=True),
        dict(rect=(0, 0, 700, 30), fill=C_GRAVEL, hatch="dot", spacing=6),
        dict(rect=(0, 30, 700, 110), fill=C_INSU, hatch="zigzag", spacing=9),
        dict(rect=(0, 110, 700, 130), fill=C_CONC, hatch="dot", spacing=9),
        dict(rect=(0, 130, 700, 134), fill=C_SEAL, hatch=None),
        dict(rect=(0, 134, 700, 174), fill=C_CONC, hatch="dot", spacing=6),
        dict(rect=(700, 0, 900, 600), fill=C_BRICK, hatch="brick", spacing=9, cut=True),
        dict(rect=(680, 600, 920, 650), fill=C_CONC, hatch="dot", spacing=7, cut=True),
        dict(rect=(712, 174, 726, 430), fill=C_METAL, hatch="line", spacing=4),
        dict(rect=(900, 0, 916, 600), fill=C_PAVE, hatch="line", spacing=6),
    ]
    leaders = [
        ((800, 625), ["压顶 50 厚 C25", "外挑 20，下做滴水线"]),
        ((800, 430), ["砖砌女儿墙 200", "MU10 砖，M5 砂浆"]),
        ((908, 300), ["外饰面 16", "1:2.5 水泥砂浆 + 涂料"]),
        ((719, 300), ["SBS 卷材泛水", "上翻 250，收头压条钉牢"]),
        ((520, 155), ["细石混凝土保护层 40", "内配 φ4@150 钢筋网"]),
        ((420, 70), ["挤塑聚苯板 80", "XPS，B1 级"]),
        ((300, 15), ["找坡层 30（2%）", "LC5.0 轻集料混凝土"]),
        ((280, -100), ["现浇钢筋混凝土屋面板 200", "C30，双层双向配筋"]),
    ]
    dims = [((0, -200), (900, -200), 9.0, "900"),
            ((700, 0), (700, 600), 6.0, "600")]
    return dict(name="屋面檐口 / EAVE", layers=layers, leaders=leaders, dims=dims,
                mbox=(-70, -250, 1000, 700))


def node_pool():
    layers = [
        dict(rect=(-40, -600, 260, 0), fill=C_SOIL, hatch="soil", spacing=10),
        dict(rect=(260, -600, 410, 380), fill=C_CONC, hatch="dot", spacing=7, cut=True),
        dict(rect=(230, 380, 440, 430), fill=C_CONC, hatch="dot", spacing=7, cut=True),
        dict(rect=(410, 330, 1000, 380), fill=C_GRAVEL, hatch="dot", spacing=7),
        dict(rect=(410, 380, 1000, 410), fill=C_PAVE, hatch="line", spacing=6),
        dict(rect=(0, 0, 260, 380), fill=C_WATER, hatch="line", spacing=11),
        dict(rect=(300, -600, 320, 380), fill=C_SEAL, hatch=None),
    ]
    leaders = [
        ((335, 405), ["压顶 210×50", "外挑 30，R3 倒角"]),
        ((335, 200), ["池壁 150 厚 C30", "抗渗等级 P6"]),
        ((310, -200), ["防水层 2 厚聚氨酯", "上翻至压顶下口"]),
        ((700, 395), ["铺装 30 厚", "1:3 干硬性砂浆"]),
        ((700, 350), ["级配碎石 50", "压实系数 0.95"]),
        ((100, 200), ["水面 / 设计水位", "溢流口低于压顶 30"]),
    ]
    dims = [((260, -600), (410, -600), 9.0, "150"),
            ((260, 0), (260, 380), 6.0, "380")]
    return dict(name="水池收边 / POOL EDGE", layers=layers, leaders=leaders, dims=dims,
                mbox=(-90, -650, 1050, 480))


def node_curtain():
    layers = [
        dict(rect=(0, -200, 1200, 0), fill=C_CONC, hatch="dot", spacing=7, cut=True),
        dict(rect=(470, 0, 530, 900), fill=C_METAL, hatch="line", spacing=5, cut=True),
        dict(rect=(530, 0, 542, 900), fill=C_GLASS, hatch="line", spacing=16),
        dict(rect=(470, 0, 620, 60), fill=C_METAL, hatch="line", spacing=4),
        dict(rect=(530, 60, 660, 140), fill=C_INSU, hatch="zigzag", spacing=9),
        dict(rect=(530, 140, 660, 155), fill=C_SEAL, hatch=None),
        dict(rect=(542, 0, 560, 40), fill=C_SEAL, hatch=None),
        dict(rect=(660, 0, 1200, 40), fill=C_PAVE, hatch="line", spacing=6),
    ]
    leaders = [
        ((500, 760), ["铝立柱 60×160", "6063-T5，氟碳喷涂"]),
        ((536, 640), ["中空玻璃 12+12A+12", "超白，可见光透过率 70%"]),
        ((595, 100), ["防火岩棉 100", "耐火极限 1.5 h"]),
        ((600, 45), ["镀锌钢板 1.5 托板", "与结构用膨胀螺栓固定"]),
        ((300, -100), ["楼板 200 厚", "C30，板边做滴水"]),
    ]
    dims = [((470, 900), (542, 900), 9.0, "72"),
            ((470, 0), (470, 900), 8.0, "900")]
    return dict(name="幕墙下收口 / CURTAIN SILL", layers=layers, leaders=leaders, dims=dims,
                mbox=(-80, -260, 1280, 980))


def node_steps():
    layers = [
        dict(rect=(-320, -520, 900, -220), fill=C_SOIL, hatch="soil", spacing=10),
        dict(rect=(-320, -220, 900, -140), fill=C_GRAVEL, hatch="dot", spacing=7),
        dict(rect=(0, -140, 300, 10), fill=C_CONC, hatch="dot", spacing=8, cut=True),
        dict(rect=(300, -140, 600, 160), fill=C_CONC, hatch="dot", spacing=8, cut=True),
        dict(rect=(600, -140, 900, 310), fill=C_CONC, hatch="dot", spacing=8, cut=True),
        dict(rect=(0, 10, 300, 40), fill=C_PAVE, hatch="line", spacing=6),
        dict(rect=(300, 160, 600, 190), fill=C_PAVE, hatch="line", spacing=6),
        dict(rect=(600, 310, 900, 340), fill=C_PAVE, hatch="line", spacing=6),
        dict(rect=(-320, -140, 0, -110), fill=C_PAVE, hatch="line", spacing=6),
    ]
    leaders = [
        ((450, 175), ["踏步 300×150", "面层 30 厚花岗岩"]),
        ((450, 40), ["C25 混凝土台阶", "内配 φ8@200 钢筋"]),
        ((150, 25), ["平台面层", "30 厚火烧板"]),
        ((-160, -125), ["散水 1:5", "宽 320，每 6 m 设分格缝"]),
        ((150, -180), ["级配碎石 80", "压实系数 0.95"]),
        ((450, -380), ["原土夯实", "压实系数 0.93"]),
    ]
    dims = [((0, -140), (900, -140), 9.0, "900"),
            ((300, -140), (300, 160), -9.0, "300")]
    return dict(name="室外台阶 / STEPS", layers=layers, leaders=leaders, dims=dims,
                mbox=(-380, -560, 960, 400))


NODES = {"eave": node_eave, "pool": node_pool, "curtain": node_curtain, "steps": node_steps}


# --------------------------------------------------------------------------
# 出图
# --------------------------------------------------------------------------
def draw_sheet(keys, out, sheet="A3L", dpi=150, cols=2, title=None):
    PAGE = {"A3L": (420, 297), "A3P": (297, 420), "A2L": (594, 420), "A4L": (297, 210)}
    w_mm, h_mm = PAGE[sheet]
    sh = Sheet(w_mm, h_mm, dpi=dpi, ss=2)
    cv = sh.cv
    P = sh.px

    m = 10.0
    cv.poly([(P(m), P(m)), (P(w_mm - m), P(m)), (P(w_mm - m), P(h_mm - m)), (P(m), P(h_mm - m))],
            fill=None, outline=INK + (255,), width=max(2, int(P(0.5) * 2)))

    tb_h = 16.0
    tb_y = h_mm - m - tb_h
    cv.poly([(P(m), P(tb_y)), (P(w_mm - m), P(tb_y)), (P(w_mm - m), P(h_mm - m)), (P(m), P(h_mm - m))],
            fill=None, outline=INK + (255,), width=max(1, int(P(0.35) * 2)))
    cv.line([(P(w_mm - m - 80), P(tb_y)), (P(w_mm - m - 80), P(h_mm - m))],
            fill=INK + (255,), width=max(1, int(P(0.35) * 2)))
    cv.text(P(m + 4), P(tb_y + 6.0), title or "节点详图 / CONSTRUCTION DETAILS",
            size=P(5.0), fill=INK + (255,), anchor="lm")
    cv.text(P(m + 4), P(tb_y + 11.8), "arch-env-design · detail.py · 1:20",
            size=P(2.2), fill=INK3 + (255,), anchor="lm")
    cv.text(P(w_mm - m - 4), P(tb_y + 6.0), "A3 · 420×297 mm",
            size=P(2.4), fill=INK3 + (255,), anchor="rm")

    n = len(keys)
    cols = max(1, min(cols, n))
    rows = math.ceil(n / cols)
    gx, gy = 6.0, 8.0
    ax0, ax1 = m + 6.0, w_mm - m - 6.0
    ay0, ay1 = m + 8.0, tb_y - 6.0
    pw = (ax1 - ax0 - gx * (cols - 1)) / cols
    ph = (ay1 - ay0 - gy * (rows - 1)) / rows

    meta = {"sheet": sheet, "dpi": dpi, "nodes": []}
    for i, key in enumerate(keys):
        spec = NODES[key]()
        r, c = i // cols, i % cols
        x0 = ax0 + c * (pw + gx)
        y0 = ay0 + r * (ph + gy)
        cv.poly([(P(x0), P(y0)), (P(x0 + pw), P(y0)), (P(x0 + pw), P(y0 + ph)), (P(x0), P(y0 + ph))],
                fill=None, outline=(206, 200, 188, 255), width=max(1, int(P(0.2) * 2)))
        cv.text(P(x0 + 2.5), P(y0 + 5.0), spec["name"], size=P(3.6),
                fill=INK + (255,), anchor="lm")
        cv.text(P(x0 + pw - 2.5), P(y0 + 5.0), "1:20", size=P(3.0),
                fill=INK3 + (255,), anchor="rm")
        cv.line([(P(x0 + 2.0), P(y0 + 8.0)), (P(x0 + pw - 2.0), P(y0 + 8.0))],
                fill=(206, 200, 188, 255), width=1)

        rect = (P(x0 + 4.0), P(y0 + 11.0), P(x0 + pw * 0.52), P(y0 + ph - 6.0))
        pn = Pane(sh, rect, spec["mbox"], pad=0.92)
        for L in spec["layers"]:
            x0m, z0m, x1m, z1m = L["rect"]
            if L.get("cut"):
                pn.rect(x0m, z0m, x1m, z1m, fill=(124, 118, 110), hatch="line",
                        spacing=11, angle=45, hatch_color=(246, 243, 236))
            else:
                pn.rect(x0m, z0m, x1m, z1m, fill=L.get("fill"), hatch=L.get("hatch"),
                        spacing=L.get("spacing", 7), angle=L.get("angle", 45))
        pn.labels(spec["leaders"], col_x_mm=x0 + pw * 0.555, side="r",
                  max_h_mm=ph - 22.0)
        for d in spec["dims"]:
            if d[0][0] == d[1][0]:
                pn.dim_v(d[0][1], d[1][1], d[0][0], d[3], off_mm=d[2])
            else:
                pn.dim_h(d[0][0], d[1][0], d[0][1], d[3], off_mm=d[2])
        meta["nodes"].append({"node": key, "name": spec["name"], "scale": "1:20"})

    img = sh.save(out)
    meta["out"] = out
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return img


def main(argv=None):
    ap = argparse.ArgumentParser(description="节点详图引擎")
    ap.add_argument("--node", default="eave,pool,curtain,steps")
    ap.add_argument("--sheet", default="A3L", choices=["A3L", "A3P", "A2L", "A4L"])
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--out", default="out/detail.png")
    ap.add_argument("--title")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        for k, fn in NODES.items():
            print(k, "—", fn()["name"])
        return 0
    keys = [k.strip() for k in a.node.split(",") if k.strip() in NODES]
    if not keys:
        print("unknown node; try --list", file=sys.stderr)
        return 2
    draw_sheet(keys, a.out, a.sheet, a.dpi, a.cols, a.title)
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
