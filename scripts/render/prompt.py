#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提示词构建器：把 design.json 变成可直接粘进 ChatGPT / 即梦 / MJ / FLUX 的生图提示词。

设计原则
  1. 提示词的第一职责是「锁结构」：体量、层数、开窗、场地关系必须来自 design.json，
     而不是模型自己编。所以这里先把事实写成句子，再谈氛围。
  2. 不同模型的话术不一样（见 assets/prompt-library.json 的 models）：
     中文模型吃长句、英文模型吃短句 + 约束块、MJ 吃参数、SD 吃负面词。
  3. 输出里永远附带「一致性约束清单」和「回来复检的项」，因为一次成图率靠的是
     可检查的约束，不是更华丽的形容词。

用法
  python scripts/render/prompt.py examples/demo-campus/design.json --view aerial --style competition --mood dusk
  python scripts/render/prompt.py <design.json> --view eye --model jimeng --out prompt.txt
  python scripts/render/prompt.py --list
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
LIB_PATH = os.path.join(SKILL, "assets", "prompt-library.json")

DEFAULT_LIB = {"models": {}, "views": {}, "moods": {}, "styles": {},
               "negatives": {}, "edit_prefix": {}, "archref_params": {}}


def load_lib(path=LIB_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            lib = json.load(f)
    except Exception:
        lib = {}
    out = {k: dict(v) for k, v in DEFAULT_LIB.items()}
    out.update(lib)
    return out


def load_design(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 事实抽取
def _poly(m):
    for k in ("footprint", "polygon", "points"):
        v = m.get(k)
        if isinstance(v, list) and len(v) >= 3:
            if isinstance(v[0], dict):
                return [(float(p.get("x", 0)), float(p.get("y", 0))) for p in v]
            return [(float(p[0]), float(p[1])) for p in v]
    return []


def _area(poly):
    if len(poly) < 3:
        return 0.0
    s = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def _w(poly):
    xs = [p[0] for p in poly]
    return max(xs) - min(xs) if xs else 0.0


def _d(poly):
    ys = [p[1] for p in poly]
    return max(ys) - min(ys) if ys else 0.0


def design_facts(d):
    """只抽提示词真正需要的量：体量清单、场地面积、地面要素、树木。"""
    p = d.get("project") or {}
    site = d.get("site") or {}
    boundary = site.get("boundary") or []
    masses = []
    for m in d.get("masses", []) or []:
        poly = _poly(m)
        if not poly:
            continue
        h = float(m.get("height") or 0)
        st = float(m.get("storeys") or 0) or max(1, round(h / 3.9))
        masses.append({
            "id": m.get("id") or "?",
            "name": m.get("name") or "",
            "height": h,
            "storeys": int(st),
            "w": round(_w(poly), 1),
            "d": round(_d(poly), 1),
            "area": round(_area(poly)),
            "roof": m.get("roof") or "flat",
            "material": m.get("material") or "",
        })
    counts = {}
    for el in d.get("elements", []) or []:
        k = el.get("kind")
        if k:
            counts[k] = counts.get(k, 0) + 1
    trees = d.get("trees") or []
    if not trees:
        trees = [e for e in (d.get("elements") or []) if e.get("kind") == "tree"]
    return {
        "name": p.get("name") or "",
        "type": p.get("type") or "",
        "location": p.get("location") or "",
        "standards": p.get("standards") or "",
        "site_area": round(_area(boundary)) if boundary else 0,
        "site_w": round(_w(boundary)) if boundary else 0,
        "site_d": round(_d(boundary)) if boundary else 0,
        "masses": masses,
        "max_height": max([m["height"] for m in masses] or [0]),
        "counts": counts,
        "trees": len(trees),
        "materials": list((d.get("materials") or {}).keys()),
        "metrics": d.get("metrics") or {},
    }


# ---------------------------------------------------------------- 拼句子
ROOF_ZH = {"flat": "平屋顶", "gable": "双坡金属屋面", "shed": "单坡屋面",
           "hip": "四坡屋面", "saw": "锯齿屋面"}
ROOF_EN = {"flat": "flat roof", "gable": "gabled metal roof", "shed": "mono-pitch roof",
           "hip": "hipped roof", "saw": "sawtooth roof"}
MAT_ZH = {"concrete": "清水混凝土", "brick": "砖", "glass": "玻璃幕墙",
          "metal_roof": "金属屋面", "metal": "金属", "stone": "石材",
          "wood": "木", "plaster": "涂料", "tile": "面砖",
          "asphalt": "沥青路面", "grass": "草坪", "water": "水面",
          "gravel": "砾石", "steel": "钢", "timber": "木材",
          "glass_curtain": "玻璃幕墙", "brick_red": "红砖"}
TYPE_EN = {"住宅": "residential", "公建": "public", "校园": "campus",
           "街区": "urban block", "滨水": "waterfront", "公园": "park"}
MAT_EN = {"concrete": "board-formed concrete", "brick": "brick",
          "glass": "flush glazing with anodized aluminium mullions",
          "metal_roof": "weathered metal sheet", "metal": "anodized metal",
          "stone": "split-face stone", "wood": "timber slats",
          "plaster": "mineral plaster", "tile": "ceramic tile",
          "asphalt": "asphalt paving", "grass": "lawn", "water": "water",
          "gravel": "gravel", "steel": "steel", "timber": "timber"}


def subject_zh(f):
    if not f["masses"]:
        return "建筑群"
    bits = []
    for m in f["masses"][:6]:
        head = m["id"] if (not m["name"] or m["name"] == m["id"]) else f"{m['name']}（{m['id']}）"
        roof = ROOF_ZH.get(m["roof"], m["roof"])
        mat = MAT_ZH.get(m["material"], m["material"])
        if m["roof"] in ("gable", "shed", "hip", "saw") and m["material"] in ("metal_roof", "metal"):
            mat = ""
        tail = f"、{mat}" if mat else ""
        bits.append(f"{head}：{m['height']:.1f}m、约 {m['storeys']} 层、"
                    f"{m['w']:.0f}×{m['d']:.0f}m、{roof}{tail}")
    return "；".join(bits)


def subject_en(f):
    if not f["masses"]:
        return "a building complex"
    bits = []
    for m in f["masses"][:6]:
        bits.append(f"{m['name'] or m['id']} ({m['height']:.1f} m tall, {m['storeys']} storeys, "
                    f"{m['w']:.0f} by {m['d']:.0f} m, {ROOF_EN.get(m['roof'], m['roof'])}, "
                    f"{MAT_EN.get(m['material'], m['material'])})")
    return "; ".join(bits)


def site_zh(f):
    c = f["counts"]
    bits = []
    if f["site_area"]:
        bits.append(f"用地约 {f['site_area']} ㎡（{f['site_w']:.0f}×{f['site_d']:.0f} m）")
    if c.get("green"):
        bits.append(f"{c['green']} 处绿地")
    if c.get("water"):
        bits.append(f"{c['water']} 处水面")
    if c.get("plaza"):
        bits.append(f"{c['plaza']} 处广场铺装")
    if c.get("path"):
        bits.append(f"{c['path']} 条道路")
    if f["trees"]:
        bits.append(f"{f['trees']} 棵乔木")
    return "，".join(bits) if bits else "场地由建筑与硬质铺装围合"


def site_en(f):
    c = f["counts"]
    bits = []
    if f["site_area"]:
        bits.append(f"a {f['site_area']} sqm site ({f['site_w']:.0f} x {f['site_d']:.0f} m)")
    if c.get("green"):
        bits.append(f"{c['green']} planted areas")
    if c.get("water"):
        bits.append(f"{c['water']} water body" if c["water"] == 1 else f"{c['water']} water bodies")
    if c.get("plaza"):
        bits.append(f"{c['plaza']} paved plazas")
    if c.get("path"):
        bits.append(f"{c['path']} pedestrian paths")
    if f["trees"]:
        bits.append(f"{f['trees']} mature trees")
    return ", ".join(bits) if bits else "buildings enclosing paved courtyards"


SCALE_ZH = ("画面中安排 1.7m 高的人物作为尺度参照，人不要直视镜头；"
            "行道树 8–12m、小汽车 4.5m")
SCALE_EN = ("Include people at 1.7 m for scale, mid-stride, not looking at camera; "
            "street trees 8-12 m, cars 4.5 m long")


def base_clause_zh(base):
    return {
        "model": "底图是白色体块模型，严格保持其体量、层数与开窗位置，只增加材质、光影与环境",
        "line": "底图是线稿，严格按线稿生成建筑，不要新增或删除任何体块与窗洞",
        "photo": "底图是已有方案图，保留原有构图与体量，只做材质与氛围升级",
        "": "",
    }.get(base or "", "")


def base_clause_en(base):
    return {
        "model": ("The reference is a white massing model. Preserve its volumes, floor count and "
                  "window layout exactly; only add materials, light and context."),
        "line": ("The reference is a line drawing. Build exactly what the lines describe; do not add "
                 "or remove any volume or opening."),
        "photo": ("The reference is an existing design image. Keep its composition and massing, "
                  "upgrade only materials and atmosphere."),
        "": "",
    }.get(base or "", "")


def build(d, args):
    lib = load_lib()
    f = design_facts(d)
    view = lib["views"].get(args.view, {})
    mood = lib["moods"].get(args.mood, {})
    style = lib["styles"].get(args.style, {})
    model = lib["models"].get(args.model, {})
    neg = lib["negatives"]
    edit = lib["edit_prefix"]

    extra = (args.extra or "").strip()
    base = args.base or ""

    zh_parts = []
    if args.view in ("aerial", "axo", "plan"):
        zh_parts.append(f"建筑表现图：{f['name'] or '方案'}，{f['type'] or '建筑'}项目。")
    else:
        zh_parts.append(f"建筑表现图：{f['name'] or '方案'}。")
    if base:
        zh_parts.append(base_clause_zh(base) + "。")
    zh_parts.append(f"主体：{subject_zh(f)}。")
    zh_parts.append(f"场地：{site_zh(f)}。")
    if view.get("zh"):
        zh_parts.append(f"视角：{view['zh']}。")
    if mood.get("zh"):
        zh_parts.append(f"时间与光线：{mood['zh']}。")
    if style.get("zh"):
        zh_parts.append(f"风格：{style['zh']}。")
    mats_zh = "、".join(MAT_ZH.get(x, x) for x in f["materials"]) or "混凝土、玻璃、金属"
    zh_parts.append(f"材质与构造：{mats_zh}，"
                    f"材质要写清构造做法（板缝、幕墙竖梃、金属咬合边），不要重复贴图。")
    zh_parts.append(SCALE_ZH + "。")
    zh_parts.append(f"画质：{'高清建筑摄影质感' if args.model != 'jimeng' else '高清建筑摄影质感，2048 以上'}，"
                    f"自然色彩，不做过度调色。")
    if extra:
        zh_parts.append(extra.rstrip("。") + "。")
    zh_parts.append(neg["zh"] + "。")
    zh = "".join(zh_parts)

    en_parts = []
    tp = TYPE_EN.get(f["type"] or "", f["type"] or "architecture")
    en_parts.append(f"Architectural visualization of {f['name'] or 'the scheme'}, "
                    f"a {tp} project.")
    if base:
        en_parts.append(base_clause_en(base))
    en_parts.append(f"Subject: {subject_en(f)}.")
    en_parts.append(f"Site: {site_en(f)}.")
    if view.get("camera_en"):
        en_parts.append(f"Camera: {view['camera_en']}.")
    if mood.get("en"):
        en_parts.append(f"Light: {mood['en']}.")
    if style.get("en"):
        en_parts.append(f"Style: {style['en']}.")
    mats = [MAT_EN.get(m, m) for m in (f["materials"] or ["concrete", "glass"])]
    en_parts.append(f"Materials: {', '.join(mats)}; show real construction - board marks, mullions, "
                    f"standing seams - with subtle tonal variation and weathering streaks, no repeating tile pattern.")
    en_parts.append(SCALE_EN + ".")
    if style.get("grade_en"):
        en_parts.append(f"Grade: {style['grade_en']}.")
    if extra:
        en_parts.append(extra.rstrip(".") + ".")
    if model.get("negative_prompt"):
        en_parts.append("No text, no watermark, no logo, no distorted perspective, no leaning verticals, "
                        "no extra floors, no oversaturation, no HDR look, no fisheye.")
    en = " ".join(en_parts)

    # 按模型给最终提示词形态
    if args.model == "mj":
        prompt = en + " " + neg.get("mj", "")
        prompt += f" --ar {args.ratio or '16:9'} --stylize {args.stylize or 100}"
    elif args.model == "sd":
        prompt = en
    else:
        prompt = zh if (model.get("lang") == "zh" or args.lang == "zh") else en

    params = {
        "model": args.model,
        "model_label": model.get("label", args.model),
        "view": args.view,
        "style": args.style,
        "mood": args.mood,
        "resolution": "2048 以上（即梦低于 2K 人脸与文字会崩）" if args.model == "jimeng" else "长边 ≥ 2000 px",
        "aspect_ratio": args.ratio or ("4:3" if args.view == "aerial" else "3:2" if args.view == "eye" else "16:9"),
        "reference_strength": model.get("reference_strength") or (
            "70–90（保结构）" if base in ("model", "line") else "45–65（保风格）"),
        "negative_prompt": neg.get("sd") if args.model == "sd" else "（该模型无负面词输入框，禁止项已写进提示词正文）",
        "tips": model.get("tips", []),
    }
    checklist = [
        "体量对得上：栋数、层数、屋顶形式、最高点与 design.json 一致",
        "开窗对得上：窗带层数与竖梃节奏没被模型改写",
        "比例对得上：配景人 1.7m、树 8–12m、车 4.5m，没有把两层楼画成一层",
        "文字与标识：画面里不该有字；需要字就空着后期叠",
        "光影服务形体：主光方向能读出体块的进深与转折，而不是均匀发亮",
        "没有廉价感：无 HDR 光晕、无过饱和、无塑料材质、无重复贴图",
    ]
    return {
        "prompt": prompt,
        "prompt_zh": zh,
        "prompt_en": en,
        "negative": neg.get("en"),
        "params": params,
        "facts": f,
        "checklist": checklist,
        "edit_mode": bool(base) or bool(args.ref),
        "ref_images": args.ref or [],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="从 design.json 构建生图提示词（ChatGPT/即梦/MJ/FLUX）")
    ap.add_argument("design", nargs="?", help="design.json 路径")
    ap.add_argument("--view", default="aerial",
                    choices=["aerial", "eye", "axo", "plan", "section", "interior"])
    ap.add_argument("--style", default="realistic")
    ap.add_argument("--mood", default="afternoon")
    ap.add_argument("--model", default="gpt-image",
                    choices=["gpt-image", "jimeng", "mj", "flux", "nano-banana", "sd"])
    ap.add_argument("--base", default="", choices=["", "model", "line", "photo"],
                    help="底图类型：白模 model / 线稿 line / 已有图 photo")
    ap.add_argument("--ref", action="append", default=[], help="参考图路径（可多次）")
    ap.add_argument("--extra", default="", help="补充描述（会接在主体之后）")
    ap.add_argument("--lang", default="", choices=["", "zh", "en"])
    ap.add_argument("--ratio", default="")
    ap.add_argument("--stylize", type=int, default=0)
    ap.add_argument("--out", default="", help="写入文件（默认打印）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--list", action="store_true", help="列出模型/视角/风格/时间")
    a = ap.parse_args(argv)

    lib = load_lib()
    if a.list or not a.design:
        print("模型:", ", ".join(f"{k}({v.get('label', k)})" for k, v in lib["models"].items()))
        print("视角:", ", ".join(lib["views"]))
        print("风格:", ", ".join(f"{k}({v.get('label', k)})" for k, v in lib["styles"].items()))
        print("光线:", ", ".join(lib["moods"]))
        return 0

    d = load_design(a.design)
    out = build(d, a)
    if a.json:
        text = json.dumps(out, ensure_ascii=False, indent=2)
    else:
        lines = ["=" * 72, "提示词（直接粘贴）", "=" * 72, out["prompt"], "",
                 "-" * 72, "中文版（给中文模型 / 给同事看）", "-" * 72, out["prompt_zh"], "",
                 "-" * 72, "English", "-" * 72, out["prompt_en"], ""]
        if out["params"].get("negative_prompt"):
            lines += ["-" * 72, "负面词（SD 用）", "-" * 72, out["params"]["negative_prompt"], ""]
        lines += ["-" * 72, "参数建议", "-" * 72]
        for k, v in out["params"].items():
            if isinstance(v, list):
                v = "；".join(str(x) for x in v)
            lines.append(f"{k}: {v}")
        lines += ["", "-" * 72, "出图后逐条复检", "-" * 72]
        lines += [f"[ ] {c}" for c in out["checklist"]]
        text = "\n".join(lines)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + ("\n" if not text.endswith("\n") else ""))
        print(a.out)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
