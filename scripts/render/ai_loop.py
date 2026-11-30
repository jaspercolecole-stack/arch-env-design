#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""AI 出图闭环：底图 → 提示词 → 调模型 → 下载 → 质检 →（不合格）改词重试一次。

为什么要有这一层
----------------
`archviz.py --mode base` 能给几何底图，`prompt.py` 能给提示词，`qa.py` 能质检，
但三者是散件，每次都要人肉串：出底图 → 开网页 → 粘词 → 下载 → 跑 qa → 手改词重来。
本脚本把它们串成一条命令，并把「失败」也做成产物：

- 有 API 且账号已开通模型 → 真出图 + 自动质检 + 自动重试；
- 没有 API / 未开通 / dry-run → 输出一张 `ai-card.md` 操作卡（底图 + 提示词 + 参数），
  人拿去即梦 / 建筑学长 / ChatGPT 网页端出图，回来跑 `qa.py` 即可。

用法
----
    # 有火山方舟 key（读 ARK_API_KEY 或 --env-file）
    python ai_loop.py <design.json> --view eye --n 2 --out-dir out/render

    # 没有 key：只出操作卡
    python ai_loop.py <design.json> --view eye --dry-run

产物（out-dir 下）
------------------
    base-eye.png          几何底图（喂模型用）
    ai-01.png ai-02.png   模型出图
    ai-loop.json          每张图的 qa 指标 / 判定 / 提示词 / 参数
    ai-candidates.png     候选拼版（挑图用）
    ai-card.md            仅在无 API 时生成的操作卡
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import archviz as A          # noqa: E402
import jimeng_api as J       # noqa: E402
import prompt as P           # noqa: E402
import qa as Q               # noqa: E402

API_PATH = "/images/generations"

# 质检结论 → 追加到提示词的中文修法（只加一句，避免词越改越长）
FIX = [
    ("高光溢出", "压低高光，天空保留云层层次，避免大面积死白"),
    ("暗部死黑", "提亮阴影，补充地面反射的间接光，暗部要能看出材质"),
    ("对比过平", "改用低角度侧光，让主光从画面侧后方来，形体转折要读得出"),
    ("对比过强", "降低对比，自然色调，不要 HDR 味"),
    ("饱和偏高", "降低饱和度，自然色彩，不要网红滤镜"),
    ("锐度偏低", "结构要清晰，材质纹理可辨，不要整张发虚"),
    ("色偏", "白平衡中性，不要整体偏黄或偏蓝"),
    ("留白过多", "收紧构图，主体占画幅 55–65%，减少空地"),
    ("绿地占比", "补足成片草坪与树阵，绿化是场地的骨架"),
    ("水面几乎没出现", "机位要能看到水面，水面有反射与波纹"),
    ("分辨率偏低", "输出 2048 以上，细节要经得起放大"),
]


def _ns(**kw):
    base = dict(view="eye", style="realistic", mood="afternoon", model="jimeng",
                base="model", extra="", lang="zh", ratio="3:2", stylize=None, ref=None)
    base.update(kw)
    return argparse.Namespace(**base)


# ------------------------------------------------------------------ 底图 + 提示词
def make_base(design, out_dir, view, base_kind, width, height):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"base-{view}.png")
    A.render_base(design, path, kind=base_kind, view=view, width=width, height=height, ss=1)
    return path


def make_prompt(design, view, style, mood, base_kind, extra=""):
    ns = _ns(view=view, style=style, mood=mood,
             base={"white": "model", "line": "line"}.get(base_kind, "model"), extra=extra)
    return P.build(design, ns)


# ------------------------------------------------------------------ 调用
def payload(model_id, bundle, base_path, size, n):
    body = {
        "model": model_id,
        "prompt": bundle["prompt"],
        "image": J.data_url(base_path),
        "size": size,
        "response_format": "url",
        "watermark": False,
    }
    if n > 1:
        body["sequential_image_generation"] = "auto"
        body["sequential_image_generation_options"] = {"max_images": int(n)}
    return body


def call_once(key, model_id, bundle, base_path, size, n, timeout, api_base=None):
    url = (api_base or J.DEFAULT_BASE) + API_PATH
    t0 = time.time()
    status, data = J.request_json(url, key, payload(model_id, bundle, base_path, size, n), timeout)
    dt = round(time.time() - t0, 1)
    items = (data.get("data") or []) if isinstance(data, dict) else []
    err = None
    if status != 200:
        err = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
        err = err or (data.get("raw") if isinstance(data, dict) else str(data))
    return {"status": status, "seconds": dt, "items": items, "error": err,
            "count": len(items)}


def save_items(items, out_dir, tag):
    paths = []
    for i, it in enumerate(items, 1):
        dst = os.path.join(out_dir, f"ai-{tag}-{i:02d}.png")
        if it.get("url"):
            if J.download(it["url"], dst):
                paths.append(dst)
        elif it.get("b64_json"):
            with open(dst, "wb") as f:
                f.write(base64.b64decode(it["b64_json"]))
            paths.append(dst)
    return paths


# ------------------------------------------------------------------ 质检 + 修词
def judge_all(paths, design, min_side):
    rows = []
    for p in paths:
        m = Q.metrics(p)
        issues = Q.judge(m, design, min_side=min_side)
        sev = "FAIL" if any(s == "FAIL" for s, _, _ in issues) else (
            "WARN" if any(s == "WARN" for s, _, _ in issues) else "OK")
        rows.append({"path": p, "severity": sev, "metrics": m,
                     "issues": [{"level": s, "what": w, "fix": a} for s, w, a in issues]})
    return rows


def fix_sentences(rows):
    seen, out = set(), []
    for r in rows:
        for it in r["issues"]:
            if it["level"] == "OK":
                continue
            for key, sent in FIX:
                if key in it["what"] and key not in seen:
                    seen.add(key)
                    out.append(sent)
    return out[:4]


# ------------------------------------------------------------------ 操作卡
def write_card(path, design, bundle, base_path, reason, out_dir, design_path=""):
    f = bundle["facts"]
    pa = bundle["params"]
    lines = [
        f"# AI 出图操作卡 · {f.get('name') or '方案'}",
        "",
        f"> 生成原因：{reason}",
        "",
        "## 1. 底图",
        "",
        f"`{base_path}` —— 已按 design.json 的体量/层数/屋顶生成，喂模型时用「图生图 / 智能参考」。",
        "",
        "## 2. 你的提示词（整段复制）",
        "",
        "```text",
        bundle["prompt"],
        "```",
        "",
        "## 3. 参数",
        "",
        f"- 视角：{pa['view']} / 风格：{pa['style']} / 光线：{pa['mood']}",
        f"- 尺寸：{pa['resolution']}",
        f"- 比例：{pa['aspect_ratio']}",
        f"- 参考强度：{pa['reference_strength']}",
        f"- 负面词：{pa['negative_prompt']}",
        "",
        "## 4. 三个平台怎么点",
        "",
        "### 即梦（免费额度，推荐）",
        "1. 图片生成 → 图生图 → 上传上面的底图",
        "2. 参考方式选「边缘轮廓」（保结构）或「智能参考」（保风格，强度 45–60）",
        "3. 比例 3:2（人视）/ 4:3（鸟瞰），清晰度 2K 以上",
        "4. 粘贴提示词 → 生成 4 张 → 挑 1–2 张下载",
        "",
        "### 建筑学长",
        "1. AI 渲染（高级版）→ 底图类型「建筑模型体块」",
        "2. 轮廓提取选 MLSD 或 Softedge；设计领域选建筑 / 校园",
        "3. 底图符合度 0.6–0.8（鸟瞰拉满），材质锁定「中」",
        "4. 粘贴提示词 → 出图",
        "",
        "### ChatGPT（GPT-image）",
        "1. 上传底图，附一句：",
        "   `Turn this white massing model into a photorealistic architectural render. "
        "Keep the exact camera angle, geometry, floor count, and window rhythm.`",
        "2. 再粘提示词正文；一次只改一处，别每轮重写全部",
        "",
        "## 5. 出图后回填质检",
        "",
        "```bash",
        "python scripts/render/qa.py <你下载的图>.png "
        f"--design {design_path or 'design.json'} --three-looks",
        "```",
        "",
        "## 6. 逐条复检（出图后对着看）",
        "",
    ]
    lines += [f"- [ ] {c}" for c in bundle["checklist"]]
    os.makedirs(out_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


# ------------------------------------------------------------------ 主流程
def run(args):
    design = P.load_design(args.design)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    base_path = make_base(design, out_dir, args.view, args.base, args.base_width, args.base_height)
    bundle = make_prompt(design, args.view, args.style, args.mood, args.base)
    print(f"[1/5] 底图  {base_path}")
    print(f"      提示词 {len(bundle['prompt'])} 字")

    card = os.path.join(out_dir, "ai-card.md")

    # 无 key / dry-run：直接出操作卡，不算失败
    try:
        key, mode = J.resolve_auth(args) if not args.dry_run else ("", "none")
    except SystemExit as e:
        key, mode = "", f"none ({e})"
    if args.dry_run or not key:
        why = "dry-run（--dry-run）" if args.dry_run else f"没有可用凭证：{mode}"
        p = write_card(card, design, bundle, base_path, why, out_dir, args.design)
        print(f"[2/5] 跳过 API —— {why}")
        print(f"      操作卡 {p}")
        _write_report(out_dir, {"mode": "card", "reason": why, "base": base_path,
                                "prompt": bundle["prompt"], "params": bundle["params"]}, [])
        return 0

    # 真调
    print(f"[2/5] 调模型 {args.model_id} × {args.n}")
    res = call_once(key, args.model_id, bundle, base_path, args.size, args.n, args.timeout, args.api_base)
    if res["status"] != 200:
        why = f"API {res['status']}：{res['error']}"
        if res["status"] in (401, 403, 404):
            why += "（key 有效但模型未开通 / 未建接入点 → 去火山方舟模型广场开通，或改 --model-id ep-xxxx）"
        p = write_card(card, design, bundle, base_path, why, out_dir, args.design)
        print(f"      ✗ {why}")
        print(f"      已回退为操作卡 {p}")
        _write_report(out_dir, {"mode": "card", "reason": why, "base": base_path,
                                "prompt": bundle["prompt"], "params": bundle["params"],
                                "api": _slim(res)}, [])
        return 2

    paths = save_items(res["items"], out_dir, "01")
    print(f"[3/5] 下载 {len(paths)} 张（{res['seconds']}s）")
    rows = judge_all(paths, design, args.min_side) if paths else []
    for r in rows:
        print(f"      {os.path.basename(r['path'])}  {r['severity']}  "
              f"{'; '.join(i['what'] for i in r['issues'] if i['level'] != 'OK') or 'OK'}")

    rounds = [{"round": 1, "prompt": bundle["prompt"], "api": _slim(res), "results": rows}]

    # 不合格 → 改词重试一次
    bad = [r for r in rows if r["severity"] == "FAIL"]
    if bad and not args.no_retry:
        add = fix_sentences(bad)
        extra = "；".join(add)
        print(f"[4/5] 有 FAIL，改词重试：+{extra}")
        bundle2 = make_prompt(design, args.view, args.style, args.mood, args.base, extra=extra)
        res2 = call_once(key, args.model_id, bundle2, base_path, args.size, args.n, args.timeout, args.api_base)
        if res2["status"] == 200:
            paths2 = save_items(res2["items"], out_dir, "02")
            rows2 = judge_all(paths2, design, args.min_side)
            rounds.append({"round": 2, "prompt": bundle2["prompt"], "api": _slim(res2), "results": rows2})
            rows = rows + rows2
            paths = paths + paths2
        else:
            rounds.append({"round": 2, "prompt": bundle2["prompt"], "api": _slim(res2), "results": []})
    else:
        print("[4/5] 无需重试")

    if paths:
        sheet_path = os.path.join(out_dir, "ai-candidates.png")
        try:
            Q.sheet(paths, sheet_path, cols=min(4, len(paths)))
            print(f"[5/5] 候选拼版 {sheet_path}")
        except Exception as e:
            sheet_path = None
            print(f"[5/5] 拼版失败（不影响出图）：{e}")
    else:
        sheet_path = None

    _write_report(out_dir, {"mode": "api", "base": base_path, "prompt": bundle["prompt"],
                            "params": bundle["params"], "model": args.model_id,
                            "size": args.size, "n": args.n, "rounds": rounds,
                            "sheet": sheet_path,
                            "results": rows}, rows)

    ok = [r for r in rows if r["severity"] != "FAIL"]
    print(f"\n完成：{len(paths)} 张，{len(ok)}/{len(rows)} 无 FAIL")
    return 0 if ok else 1


def _slim(res):
    """报告里只留状态与张数——b64 原图会把 json 撑到几十 MB。"""
    return {"status": res.get("status"), "seconds": res.get("seconds"),
            "images": res.get("count", len(res.get("items") or [])), "error": res.get("error")}


def _write_report(out_dir, meta, rows):
    path = os.path.join(out_dir, "ai-loop.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="AI 出图闭环：底图 → 提示词 → 模型 → 质检 → 重试")
    ap.add_argument("design", help="design.json 路径")
    ap.add_argument("--view", default="eye", choices=["eye", "aerial"])
    ap.add_argument("--base", default="white", choices=["white", "line"])
    ap.add_argument("--style", default="realistic")
    ap.add_argument("--mood", default="afternoon")
    ap.add_argument("--model-id", default=os.environ.get("ARK_MODEL", "doubao-seedream-4-0-250828"))
    ap.add_argument("--size", default="2K")
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--base-width", type=int, default=2048)
    ap.add_argument("--base-height", type=int, default=1280)
    ap.add_argument("--out-dir", default="out/render")
    ap.add_argument("--api-key")
    ap.add_argument("--env-file", default=os.environ.get("ARK_ENV_FILE"))
    ap.add_argument("--api-base", default=os.environ.get("ARK_API_BASE", J.DEFAULT_BASE))
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--min-side", type=int, default=1400)
    ap.add_argument("--no-retry", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="只出底图与操作卡，不调 API")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rc = run(args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
