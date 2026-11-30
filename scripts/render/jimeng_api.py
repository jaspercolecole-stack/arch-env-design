#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""jimeng_api.py — 用火山方舟（Ark）Seedream 接口出图，走「底图 + 提示词」链路。

用法
----
  python scripts/render/jimeng_api.py base.png --prompt-file p.txt --out out/render/j1.png
  python scripts/render/jimeng_api.py base.png --prompt "……" --size 2K --n 4 --out out/render/
  python scripts/render/jimeng_api.py --probe          # 只测连通与鉴权，不出图

凭证（任选其一）
----------------
  环境变量  ARK_API_KEY
  env 文件  --env-file <path>，内含 ARK_API_KEY=...（也认 JIMENG_API_KEY）
  也支持 AK/SK 形态：ARK_ACCESS_KEY + ARK_SECRET_KEY（先走 Bearer id:secret 试探）

设计约束
--------
* 只用标准库，不装包。
* 不把 key 写进任何日志；--json 输出里对 key 做掩码。
* 单次请求失败不重试超过 --retries 次，错误原文照打，便于判断是鉴权、额度还是尺寸问题。
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"
DEFAULT_MODEL = "doubao-seedream-4-0-250828"


# ---------------------------------------------------------------- 凭证

def load_env_file(path: str) -> dict:
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def resolve_auth(args) -> tuple[str, str]:
    """返回 (header_value, mode)。

    优先 ARK_API_KEY（标准 Bearer）；若只有 AK/SK，则用 'AK:SK' 形式的 Bearer 试探，
    并在 probe 时把响应里的报错原文打出来——方舟的鉴权报错会直接说明期望哪种方式。
    """
    env = load_env_file(args.env_file)
    key = (args.api_key or os.environ.get("ARK_API_KEY")
           or os.environ.get("JIMENG_API_KEY") or env.get("ARK_API_KEY")
           or env.get("ARK_SECRET_KEY") or env.get("JIMENG_API_KEY") or "").strip()
    ak = (os.environ.get("ARK_ACCESS_KEY") or env.get("JIMENG_KEY_ID") or "").strip()
    sk = (os.environ.get("ARK_SECRET_KEY") or env.get("JIMENG_API_SECRET") or "").strip()
    if key:
        return key, "bearer"
    if ak and sk:
        return f"{ak}:{sk}", "aksk"
    raise SystemExit("缺少凭证：请设 ARK_API_KEY，或用 --env-file 指向含 ARK_API_KEY 的文件。")


def mask(s: str) -> str:
    if not s:
        return ""
    if len(s) <= 8:
        return s[0] + "***"
    return s[:4] + "***" + s[-4:]


# ---------------------------------------------------------------- 请求

def data_url(path: str) -> str:
    mime = mimetypes.guess_type(path)[0] or "image/png"
    with open(path, "rb") as f:
        b = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b}"


def request_json(url: str, header_value: str, payload: dict, timeout: int) -> tuple[int, dict]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("Authorization", f"Bearer {header_value}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}
    except Exception as e:  # 网络层
        return 0, {"raw": f"{type(e).__name__}: {e}"}


def download(url: str, out_path: str, timeout: int = 120) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r, open(out_path, "wb") as f:
            f.write(r.read())
        return True
    except Exception as e:
        print(f"  ! 下载失败 {url[:60]}… : {e}")
        return False


# ---------------------------------------------------------------- 主流程

def build_payload(args, prompt: str) -> dict:
    p = {
        "model": args.model,
        "prompt": prompt,
        "response_format": args.response_format,
        "watermark": bool(args.watermark),
    }
    if args.size:
        p["size"] = args.size
    if args.image:
        p["image"] = data_url(args.image) if not args.image.startswith(("http://", "https://")) else args.image
    if args.n and args.n > 1:
        p["sequential_image_generation"] = "auto"
        p["sequential_image_generation_options"] = {"max_images": int(args.n)}
    if args.seed is not None:
        p["seed"] = int(args.seed)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ark Seedream 出图（底图 + 提示词）")
    ap.add_argument("image", nargs="?", help="底图路径或 URL；纯文生图可省略")
    ap.add_argument("--prompt", help="提示词正文")
    ap.add_argument("--prompt-file", help="从文件读提示词（utf-8）")
    ap.add_argument("--out", default="out/render", help="输出文件或目录")
    ap.add_argument("--size", default="2K", help="2K / 4K / 2048x1536 …")
    ap.add_argument("--n", type=int, default=1, help="一次要几张（>1 用组图模式）")
    ap.add_argument("--model", default=os.environ.get("ARK_MODEL", DEFAULT_MODEL))
    ap.add_argument("--base-url", default=os.environ.get("ARK_BASE_URL", DEFAULT_BASE))
    ap.add_argument("--response-format", default="url", choices=["url", "b64_json"])
    ap.add_argument("--watermark", action="store_true")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--api-key")
    ap.add_argument("--env-file", default=os.environ.get("ARK_ENV_FILE", ""))
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--probe", action="store_true", help="只做一次最小请求看鉴权/额度")
    ap.add_argument("--list-models", action="store_true", help="列出账号可见的模型，不消耗额度")
    ap.add_argument("--kind", default="image", choices=["image", "video", "text"], help="--list-models 的过滤类别")
    ap.add_argument("--json", action="store_true", help="打印结构化结果")
    args = ap.parse_args(argv)

    header_value, mode = resolve_auth(args)

    prompt = args.prompt or ""
    if args.prompt_file:
        prompt = open(args.prompt_file, encoding="utf-8").read().strip()
    if not prompt and not (args.probe or args.list_models):
        raise SystemExit("缺少提示词：用 --prompt 或 --prompt-file。")

    url = args.base_url.rstrip("/") + "/images/generations"

    if args.list_models:
        req = urllib.request.Request(args.base_url.rstrip("/") + "/models")
        req.add_header("Authorization", f"Bearer {header_value}")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            print(f"列出模型失败 http={e.code} {e.read().decode()[:300]}")
            return 2
        rows = data.get("data", [])
        want = args.kind or "image"
        shown = 0
        for m in rows:
            outs = (m.get("modalities") or {}).get("output_modalities") or []
            if want and want not in outs:
                continue
            print(f"{m['id']:<36} {m.get('domain',''):<18} {m.get('status','')}")
            shown += 1
        print(f"-- 共 {shown} 个 {want} 模型（账号可见 {len(rows)} 个）")
        return 0

    if args.probe:
        payload = {"model": args.model, "prompt": "a white cube on a grey background",
                   "size": "1K", "response_format": "url"}
        code, body = request_json(url, header_value, payload, min(args.timeout, 90))
        print(f"POST {url}")
        print(f"model={args.model}  auth={mode}  key={mask(header_value)}")
        print(f"http={code}")
        print(json.dumps(body, ensure_ascii=False, indent=2)[:1200])
        return 0 if code == 200 else 2

    payload = build_payload(args, prompt)

    last = None
    for attempt in range(args.retries + 1):
        code, body = request_json(url, header_value, payload, args.timeout)
        last = (code, body)
        if code == 200 and body.get("data"):
            break
        msg = json.dumps(body, ensure_ascii=False)[:300]
        print(f"[{attempt + 1}/{args.retries + 1}] http={code} {msg}")
        if code in (400, 401, 403, 404):
            break  # 参数/鉴权错，重试没意义
        time.sleep(2 + attempt * 3)

    code, body = last
    if code != 200 or not body.get("data"):
        err = (body.get("error") or {})
        if err.get("code") == "InvalidEndpointOrModel.NotFound":
            print("提示：模型/接入点不存在或未开通。两种解法——")
            print("  1) 到火山方舟控制台「模型广场」为 Seedream 点开通，再用 --model 传模型 ID；")
            print("  2) 在控制台创建推理接入点，用 --model ep-xxxxxxxx 传接入点 ID。")
            print("  用 --list-models --kind image 可以看到账号可见的图像模型。")
        print("失败：见上面的 http/错误原文。")
        return 2

    # 保存
    out = args.out
    if out.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        base, ext = os.path.splitext(out)
        os.makedirs(os.path.dirname(base) or ".", exist_ok=True)
        template = base + "_{i}" + ext
    else:
        os.makedirs(out, exist_ok=True)
        template = os.path.join(out, "img_{i}.png")

    saved = []
    items = body["data"]
    for i, it in enumerate(items):
        path = template.format(i=i + 1)
        if it.get("url"):
            if download(it["url"], path):
                saved.append(path)
        elif it.get("b64_json"):
            with open(path, "wb") as f:
                f.write(base64.b64decode(it["b64_json"]))
            saved.append(path)

    result = {
        "ok": bool(saved),
        "saved": saved,
        "count": len(saved),
        "model": args.model,
        "auth": mode,
        "key": mask(header_value),
        "usage": body.get("usage"),
        "size": args.size,
        "image": args.image,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for p in saved:
            print(p)
    return 0 if saved else 3


if __name__ == "__main__":
    sys.exit(main())
