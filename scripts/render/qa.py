#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 出图质检：把「感觉不对」翻译成可复查的数字。

为什么需要它：AI 生图最大的风险不是丑，而是「看着漂亮但和方案不是一栋楼」。
所以这里的检查分两类——
  技术项：分辨率、曝光、对比、饱和、锐度、色偏（决定它能不能上版面）
  事实项：给了 design.json 就核对绿地率/水面的画面占比是否能对上（决定它是不是这栋楼）

用法
  python scripts/render/qa.py out/render/aerial.png
  python scripts/render/qa.py out/render/*.png --json
  python scripts/render/qa.py a.png b.png c.png d.png --sheet out/preview/candidates.png
  python scripts/render/qa.py aerial.png --design design.json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except Exception as e:  # pragma: no cover
    print("需要 numpy 与 Pillow：", e, file=sys.stderr)
    raise

FONTS = [r"C:\Windows\Fonts\simhei.ttf", "/System/Library/Fonts/PingFang.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size):
    for p in FONTS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _gray(arr):
    return arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114


def metrics(path):
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    g = _gray(arr)
    h, w = g.shape
    lum = float(g.mean())
    lum_std = float(g.std())
    hi = float((g > 0.985).mean())
    lo = float((g < 0.02).mean())
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = float(np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0).mean())
    # Hasler-Süsstrunk colorfulness
    rg = arr[..., 0] - arr[..., 1]
    yb = 0.5 * (arr[..., 0] + arr[..., 1]) - arr[..., 2]
    colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    # 锐度：拉普拉斯方差（在灰度上做 4 邻域）
    g255 = g * 255.0
    lap = (-4 * g255[1:-1, 1:-1] + g255[:-2, 1:-1] + g255[2:, 1:-1]
           + g255[1:-1, :-2] + g255[1:-1, 2:])
    sharp = float(lap.var())
    # 边缘密度 & 平静区比例
    gx = np.abs(np.diff(g, axis=1))
    gy = np.abs(np.diff(g, axis=0))
    edge = float((gx > 0.10).mean() + (gy > 0.10).mean()) / 2
    flat = float(((gx < 0.01).mean() + (gy < 0.01).mean()) / 2)
    # 色偏（相对灰轴）
    cast_r = float(arr[..., 0].mean() - arr[..., 1].mean())
    cast_b = float(arr[..., 2].mean() - arr[..., 1].mean())
    # 绿/蓝占比（粗略遮挡判断，用于和 design.json 的绿地率/水面比对）
    r, gg, b = arr[..., 0], arr[..., 1], arr[..., 2]
    greenish = float(((gg > r + 0.03) & (gg > b + 0.03) & (gg > 0.15)).mean())
    blueish = float(((b > r + 0.05) & (b > gg + 0.02) & (b > 0.25)).mean())
    return {
        "path": os.path.abspath(path),
        "w": w, "h": h, "aspect": round(w / h, 3),
        "megapixels": round(w * h / 1e6, 2),
        "luma_mean": round(lum, 3), "luma_std": round(lum_std, 3),
        "clip_high": round(hi, 4), "clip_low": round(lo, 4),
        "saturation": round(sat, 3), "colorfulness": round(colorful, 3),
        "sharpness": round(sharp, 1), "edge_density": round(edge, 3),
        "flat_ratio": round(flat, 3),
        "cast_r": round(cast_r, 3), "cast_b": round(cast_b, 3),
        "green_share": round(greenish, 3), "water_share": round(blueish, 3),
    }


def judge(m, d=None, min_side=1400):
    """返回 (severity, 问题, 建议)。severity: FAIL / WARN / OK。"""
    out = []
    if min(m["w"], m["h"]) < min_side:
        out.append(("FAIL", f"分辨率偏低（{m['w']}×{m['h']}）",
                    f"短边建议 ≥{min_side}；即梦请直接出 2048 以上，低分辨率下人脸与文字必崩"))
    if m["clip_high"] > 0.08:
        out.append(("WARN", f"高光溢出 {m['clip_high'] * 100:.1f}%",
                    "天空/水面糊成一片白 → 降曝光或改用侧光、加 ND 感的描述（soft highlights）"))
    if m["clip_low"] > 0.18:
        out.append(("WARN", f"暗部死黑 {m['clip_low'] * 100:.1f}%",
                    "阴影细节丢失 → 提环境光（ambient light, bounced light from the paving）"))
    if m["luma_std"] < 0.09:
        out.append(("WARN", "明暗对比过平", "形体读不出来 → 换低角度侧光，或让主光来自画面侧后"))
    if m["luma_std"] > 0.28:
        out.append(("WARN", "对比过强", "容易变成 HDR 味 → 降对比、加 soft natural grade"))
    if m["saturation"] > 0.52:
        out.append(("WARN", f"饱和偏高 {m['saturation']:.2f}",
                    "典型「网红 AI 味」→ 写 muted natural grade, no HDR, no cinematic grade"))
    if m["sharpness"] < 60:
        out.append(("WARN", f"锐度偏低（lap var={m['sharpness']:.0f}）",
                    "整张发虚 → 缩略图里先看结构是否清楚；必要时 2 倍放大后局部重绘"))
    if m["sharpness"] > 6000:
        out.append(("WARN", "锐化过度", "边缘出现白边 → 后期降 clarity；生成时别写 sharp focus 堆叠"))
    if abs(m["cast_r"]) > 0.10 or abs(m["cast_b"]) > 0.10:
        out.append(("WARN", f"色偏 R{m['cast_r']:+.2f} B{m['cast_b']:+.2f}",
                    "整体太黄/太蓝 → 指定 white balance 或改时间点（overcast / blue hour）"))
    if m["flat_ratio"] > 0.70:
        out.append(("WARN", f"留白过多 {m['flat_ratio'] * 100:.0f}%",
                    "画面发空 → 收紧构图，让主体占画幅 55–65%"))
    if d:
        gr = ((d.get("metrics") or {}).get("greenRatio"))
        if isinstance(gr, (int, float)) and gr > 0:
            want = float(gr)
            got = m["green_share"]
            # 鸟瞰/人视里绿地只占画面一部分，用宽松区间判断「有没有明显跑掉」
            if got < max(0.01, want * 0.12) and got < 0.08:
                out.append(("WARN", f"绿地占比 {got * 100:.1f}%（方案 {want * 100:.0f}%）",
                            "若这是总平/鸟瞰：提示词里点名「成片草坪与树阵」，或换更低更远的机位"))
        water = (d.get("metrics") or {}).get("waterRatio")
        if isinstance(water, (int, float)) and water > 0 and m["water_share"] < water * 0.2:
            out.append(("WARN", "水面几乎没出现", "方案里有水面 → 机位要能看到水，或在提示词里点明水面位置"))
    if not out:
        out.append(("OK", "技术项通过", "接着做「三看」：缩略看构图、灰度看明暗、模糊看结构"))
    return out


def three_looks(path, out_dir):
    """生成三看图：缩略 / 灰度 / 模糊。看得见问题比数值更直接。"""
    os.makedirs(out_dir, exist_ok=True)
    im = Image.open(path).convert("RGB")
    w, h = im.size
    small = im.resize((max(1, w // 4), max(1, h // 4)), Image.LANCZOS)
    small.save(os.path.join(out_dir, os.path.basename(path) + ".thumb.png"))
    ImageOps = __import__("PIL.ImageOps", fromlist=["ImageOps"])
    g = ImageOps.grayscale(im)
    g.save(os.path.join(out_dir, os.path.basename(path) + ".gray.png"))
    b = im.filter(ImageFilter.GaussianBlur(6))
    b.save(os.path.join(out_dir, os.path.basename(path) + ".blur.png"))
    return out_dir


def sheet(paths, out, cols=None, cell=620, label=True):
    n = len(paths)
    cols = cols or min(2, n) or 1
    rows = (n + cols - 1) // cols
    pad = 14
    W = cols * cell + pad * (cols + 1)
    H = rows * cell + pad * (rows + 1) + (34 if label else 0) * rows
    canvas = Image.new("RGB", (W, H), (246, 244, 240))
    dr = ImageDraw.Draw(canvas)
    f = font(16)
    for i, p in enumerate(paths):
        r, c = divmod(i, cols)
        x = pad + c * (cell + pad)
        y = pad + r * (cell + pad + 34)
        im = Image.open(p).convert("RGB")
        im.thumbnail((cell, cell), Image.LANCZOS)
        canvas.paste(im, (x + (cell - im.width) // 2, y))
        if label:
            tag = f"{i + 1}. {os.path.basename(p)}  {Image.open(p).size[0]}×{Image.open(p).size[1]}"
            dr.text((x, y + cell + 8), tag, font=f, fill=(48, 50, 54))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    canvas.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="AI 出图质检：技术项 + 事实项 + 候选对比")
    ap.add_argument("images", nargs="+", help="PNG/JPG 路径，支持通配符")
    ap.add_argument("--design", default="", help="design.json，用于核对绿地率/水面占比")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--sheet", default="", help="把多张候选拼成一张对比图")
    ap.add_argument("--three-looks", default="", help="生成三看图（缩略/灰度/模糊）到该目录")
    ap.add_argument("--min-side", type=int, default=1400)
    a = ap.parse_args(argv)

    paths = []
    for p in a.images:
        paths.extend(sorted(glob.glob(p)) or [p])
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        print("找不到图片", file=sys.stderr)
        return 2
    d = None
    if a.design:
        with open(a.design, encoding="utf-8") as f:
            d = json.load(f)

    results = []
    for p in paths:
        m = metrics(p)
        verdict = judge(m, d, a.min_side)
        worst = "OK"
        for sev, _, _ in verdict:
            if sev == "FAIL":
                worst = "FAIL"
                break
            if sev == "WARN":
                worst = "WARN"
        results.append({"metrics": m, "verdict": verdict, "status": worst})
        if a.three_looks:
            three_looks(p, a.three_looks)

    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            m = r["metrics"]
            print("=" * 70)
            print(f"{os.path.basename(m['path'])}  {m['w']}×{m['h']}  {m['megapixels']}MP  "
                  f"→ {r['status']}")
            print(f"  亮度 {m['luma_mean']:.2f} / 对比 {m['luma_std']:.2f} / 饱和 {m['saturation']:.2f} / "
                  f"锐度 {m['sharpness']:.0f} / 留白 {m['flat_ratio'] * 100:.0f}%")
            for sev, what, how in r["verdict"]:
                print(f"  [{sev}] {what} — {how}")
        print("=" * 70)
    if a.sheet:
        print(sheet(paths, a.sheet))
    return 0


if __name__ == "__main__":
    sys.exit(main())
