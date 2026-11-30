#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三看工具：把一张图变成「远看 / 灰度看 / 眯眼看」三张证据图，并给出客观统计。

用法：
    python visual_critique.py <image.png> [more.png ...] --out <dir> [--ratio 0.25] [--json]

产物（<out>/）：
    <stem>_thumb.png   缩略到原宽 25%，用于「远看 20m / 缩略图」层级测试
    <stem>_gray.png    灰度图，用于「图/底/强调是否分得开」测试
    <stem>_blur.png    高斯模糊，用于「眯眼看焦点」测试
    critique.json      每张图的尺寸、亮度、动态范围、墨量、量化色数、边缘密度、主色

只做客观测量，不替人打分；分数仍按 aesthetics.md §9 的六维表给，并附证据。
退出码：0 成功；2 参数/读图失败或缺少 Pillow。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from PIL import Image, ImageFilter, ImageOps
except Exception as exc:  # pragma: no cover - 只在缺 Pillow 时触发
    print(f"ERROR: 需要 Pillow（pip install pillow）：{exc}", file=sys.stderr)
    raise SystemExit(2)


def _configure_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _rgb_on_white(img: Image.Image) -> Image.Image:
    """把带 alpha 的图合成到白底，避免透明区域被当成黑色。"""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        base = Image.new("RGB", rgba.size, (255, 255, 255))
        base.paste(rgba, mask=rgba.split()[-1])
        return base
    return img.convert("RGB")


def _percentile(hist: list[int], pct: float) -> int:
    total = sum(hist)
    if total <= 0:
        return 0
    target = total * max(0.0, min(1.0, pct))
    cumulative = 0
    for value, count in enumerate(hist):
        cumulative += count
        if cumulative >= target:
            return value
    return 255


def _mean(hist: list[int]) -> float:
    total = sum(hist)
    if total <= 0:
        return 0.0
    return sum(i * c for i, c in enumerate(hist)) / total


def _stddev(hist: list[int], mean: float) -> float:
    total = sum(hist)
    if total <= 0:
        return 0.0
    var = sum(((i - mean) ** 2) * c for i, c in enumerate(hist)) / total
    return var ** 0.5


def _palette_stats(rgb: Image.Image, max_colors: int = 24, top: int = 5) -> tuple[int, list[dict]]:
    q = rgb.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)
    palette = q.getpalette() or []
    hist = q.histogram()
    total = max(1, rgb.width * rgb.height)
    items = []
    used = 0
    for idx in range(min(max_colors, len(hist))):
        count = hist[idx]
        if count <= 0:
            continue
        used += 1
        base = idx * 3
        if base + 2 >= len(palette):
            continue
        r, g, b = palette[base], palette[base + 1], palette[base + 2]
        items.append({
            "hex": f"#{r:02X}{g:02X}{b:02X}",
            "share": round(count / total, 4),
        })
    items.sort(key=lambda item: item["share"], reverse=True)
    return used, items[:top]


def _stats(path: Path) -> dict:
    with Image.open(path) as src:
        src.load()
        width, height = src.size
        mode = src.mode
        rgb = _rgb_on_white(src)

    gray = ImageOps.grayscale(rgb)
    hist = gray.histogram()
    total = max(1, width * height)
    mean = _mean(hist)
    p2 = _percentile(hist, 0.02)
    p5 = _percentile(hist, 0.05)
    p50 = _percentile(hist, 0.50)
    p95 = _percentile(hist, 0.95)
    p98 = _percentile(hist, 0.98)
    ink = sum(hist[:200]) / total          # 明显非白：<200
    nonwhite = sum(hist[:245]) / total     # 只要不是纸白：<245
    dark = sum(hist[:64]) / total
    light = sum(hist[225:]) / total

    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_density = _mean(edges.histogram())
    unique_colors, dominant = _palette_stats(rgb)

    return {
        "path": str(path),
        "width": width,
        "height": height,
        "aspect": round(width / height, 3) if height else None,
        "mode": mode,
        "mean_luma": round(mean, 1),
        "p2": p2,
        "p5": p5,
        "p50": p50,
        "p95": p95,
        "p98": p98,
        "dynamic_range": p98 - p2,
        "stddev": round(_stddev(hist, mean), 1),
        "ink_ratio": round(ink, 4),
        "nonwhite_ratio": round(nonwhite, 4),
        "dark_ratio": round(dark, 4),
        "light_ratio": round(light, 4),
        "unique_colors_q": unique_colors,
        "edge_density": round(edge_density, 2),
        "dominant_colors": dominant,
    }


def _write_views(path: Path, out_dir: Path, ratio: float) -> dict:
    with Image.open(path) as src:
        src.load()
        rgb = _rgb_on_white(src)

    width, height = rgb.size
    thumb_w = max(1, int(round(width * ratio)))
    thumb_h = max(1, int(round(height * thumb_w / max(1, width))))
    thumb = rgb.resize((thumb_w, thumb_h), Image.LANCZOS)
    gray = ImageOps.grayscale(rgb)
    radius = max(1, min(24, int(round(min(width, height) / 80))))
    blur = rgb.filter(ImageFilter.GaussianBlur(radius=radius))

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = path.stem
    paths = {
        "thumb": out_dir / f"{stem}_thumb.png",
        "gray": out_dir / f"{stem}_gray.png",
        "blur": out_dir / f"{stem}_blur.png",
    }
    thumb.save(paths["thumb"])
    gray.save(paths["gray"])
    blur.save(paths["blur"])
    return {
        "thumb": str(paths["thumb"]),
        "gray": str(paths["gray"]),
        "blur": str(paths["blur"]),
        "thumb_size": [thumb_w, thumb_h],
        "blur_radius": radius,
    }


def _print_table(rows: list[dict]) -> None:
    print("file | size | mean | p2-p98 | ink% | colors | edges")
    print("---|---|---|---|---|---|---")
    for row in rows:
        print(
            f"{Path(row['path']).name} | {row['width']}x{row['height']} | "
            f"{row['mean_luma']} | {row['p2']}-{row['p98']} | "
            f"{row['ink_ratio'] * 100:.1f}% | {row['unique_colors_q']} | "
            f"{row['edge_density']}"
        )
    print("\ndominant colors:")
    for row in rows:
        colors = ", ".join(f"{c['hex']} {c['share'] * 100:.0f}%" for c in row["dominant_colors"])
        print(f"- {Path(row['path']).name}: {colors}")


def main(argv: list[str] | None = None) -> int:
    _configure_stdout()
    parser = argparse.ArgumentParser(
        description="三看工具：缩略图/灰度图/模糊图 + 客观统计（不改原图）"
    )
    parser.add_argument("images", nargs="+", help="PNG/JPG 图片路径，可多张")
    parser.add_argument("--out", default="critique", help="输出目录（默认 ./critique）")
    parser.add_argument("--ratio", type=float, default=0.25, help="缩略图宽度比例（默认 0.25）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON，不打印表格")
    args = parser.parse_args(argv)

    if not 0.05 <= args.ratio <= 1.0:
        print("ERROR: --ratio 需在 0.05–1.0 之间", file=sys.stderr)
        return 2

    out_dir = Path(args.out)
    records = []
    for raw in args.images:
        path = Path(raw)
        if not path.is_file():
            print(f"ERROR: 找不到图片：{path}", file=sys.stderr)
            return 2
        try:
            stats = _stats(path)
            views = _write_views(path, out_dir, args.ratio)
        except Exception as exc:
            print(f"ERROR: 读图失败 {path}：{exc}", file=sys.stderr)
            return 2
        stats.update(views)
        records.append(stats)

    payload = {
        "tool": "visual_critique",
        "version": 1,
        "out_dir": str(out_dir),
        "images": records,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "critique.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_table(records)
        print(f"\nwrote: {out_dir / 'critique.json'}")
        print("next: 亲自 read_image 三张图；缩略看层级，灰度看明度，模糊看焦点")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
