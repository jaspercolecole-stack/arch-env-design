---
name: arch-env-design
description: 建筑设计与环境（景观）设计全流程。做建筑方案、场地总图、景观/环境设计时用它：先读地块再定方法（16 类地块卡 + 场地七读），再从 72 个手法基因合成自己的主张（集百家之长），再立 design.json 单一真相源，再真算指标（容积率/密度/绿地率/退线/消防），再出 DXF / glTF / SVG / PDF 图纸与汇报册；出效果图时既给「本地确定性表现图」（轴测/鸟瞰/彩平，PIL 直出、与 design.json 一致），也给「AI 生图提示词 + 底图 + 质检」链路（对标 ChatGPT／即梦／MJ／FLUX，风格库参考建筑学长）；接入 AutoCAD（accoreconsole 批处理）、SketchUp（Ruby）、3ds Max（MAXScript）与 DXF/glTF/OBJ 等中立格式；按中国 GB/CJJ 与国际 IFC/IBC/LEED 双体系校核；内置 28 个真实案例、30 位大师 / 60 件名作的审美校准库与六维评分表。
whenToUse: 用户提出建筑方案设计、体量生成、总平面/场地设计、景观或环境设计、竖向与雨水组织、日照与消防校核、图纸出图（总平面/平面/剖面/分析图）、把模型或图纸导入 CAD/SketchUp/3ds Max、做设计汇报册或方案评审时；用户说「出效果图/渲染/表现图/鸟瞰/轴测/彩平」「用 AI 生图/ChatGPT/即梦/Midjourney 出图」「图不好看/不高级/没气质/排版乱/学学大师/参考建筑学长」，或问「这块地适合做什么/地块条件特殊/总图怎么起」，或说「集百家之长/融合多个大师/形成自己的方法」时也用它。
metadata:
  version: 0.7.1
  truth_source: design.json
  out_dir: <project>/out
---

# 建筑 + 环境设计

本文件只做路由。**不要在这里找方法细节**——按第 0 节的表跳到对应 reference。

## 运行环境（开工前 30 秒，必做）

脚本只要 Python 3.10+（numpy / Pillow / lxml 可选，缺了会退化），不需要任何外部转换器。

**下文所有 `python` 都是占位符**：先探测出一个真能跑的解释器，之后每条命令都用它替换。按顺序试，第一个 `--version` 退出码为 0 的胜出：

| 顺序 | 候选 | 备注 |
|---|---|---|
| 1 | `$env:DSH_PYTHON` | DSH 注入的解释器 |
| 2 | `$env:DSH_HOME\dsh-runtimes\*\dependencies\python\python.exe` | DSH 自带运行时，numpy / Pillow / lxml 齐备 |
| 3 | `py -3` / `python3` | 常规安装 |
| 4 | `python` | **只在 `python --version` 退出码为 0 时可用** |

Windows 头号坑：没装 Python 时 `python` 是 Microsoft Store 的占位符，`Get-Command python` 照样能找到它，但每次调用都以**退出码 9009** 结束、stderr 为空——看起来像「脚本没输出」，实际是解释器根本没启动。**永远先看退出码，再相信输出。**

```powershell
# 探测并打印可用解释器（PowerShell）
$cands = @($env:DSH_PYTHON) + @(Get-ChildItem "$env:DSH_HOME\dsh-runtimes\*\dependencies\python\python.exe" -ErrorAction SilentlyContinue | ForEach-Object FullName) + @('py','python3','python')
foreach ($c in $cands) { if (-not $c) { continue }; try { $v = & $c --version 2>&1; if ($LASTEXITCODE -eq 0 -and "$v" -match 'Python 3') { "PY=$c"; break } } catch {} }
```

拿到路径后，PowerShell 里写成 `& $PY scripts/core/design_io.py check design.json --json`，bash 里写成 `"$PY" scripts/...`。**不要因为一次 9009 就判定技能坏了。**

## 0. 先查这张表

| 用户说 | 先做这一件事 | 读哪份 |
|---|---|---|
| 「做个方案」「这块地能盖多少」 | 先读地、判主导矛盾，再立 `design.json`，算指标，最后谈形式 | `references/site-methods.md` + `references/workflow.md` §概念 |
| 「这块地怎么做」「地块条件特殊」「总图怎么起」 | 做场地七读 → 判主导矛盾与地块类型（1 主 ≤1 辅）→ 写一句场地命题 → 再立数 | `references/site-methods.md` + `scripts/site/site_metrics.py` |
| 「找参考」「学谁的手法」 | 先明确要解决的场地/类型问题，再按手法标签检索案例，取 2–3 个先例 | `references/cases.md` + `scripts/cases/find.py` |
| 「学大师」「找空间语汇」「提升气质」 | 先选 1–3 位大师，每位只拿一个动作，并写清失效条件 | `references/masters.md` |
| 「集百家之长」「融合多位大师」「形成自己的方法」 | 先立一句主张，再从 72 个动作撒网→3 策略→1 主 2 辅→六测试 | `references/synthesis.md` + `assets/synthesis-card-template.md` |
| 「图面/版面不好看」「排版乱」 | 先查网格、字阶、层级、强调色，再动图 | `references/graphic-design.md` |
| 「算容积率/密度/绿地率/退线/消防/日照」 | 真算，不许估 | `references/codes-cn.md` + `scripts/core/design_io.py` |
| 「出总平面/平面/剖面/分析图」 | 先定比例与线宽层级，再落图元 | `references/drawing-standards.md` |
| 「出效果图 / 渲染 / 表现图 / 鸟瞰 / 轴测 / 彩平」 | 先定视角与光，再选走本地确定性出图还是外部 AI；本地出图直接读 design.json | `references/art-direction.md` + `scripts/render/archviz.py` |
| 「用 AI 生图 / ChatGPT / 即梦 / MJ 出图」「参考建筑学长」 | 一条命令跑闭环（底图→提示词→出图→质检→重试）；无 API 时出操作卡 | `references/ai-render.md` + `scripts/render/ai_loop.py`（+ `prompt.py` / `qa.py`） |
| 「导 DXF 给 CAD」 | 先确认图层名与导出器一致 | `references/interoperability.md` |
| 「在 SketchUp 里推敲体量」 | 走 glTF/OBJ 中性交换 | `references/interoperability.md` |
| 「3ds Max 出效果图/动画」 | 走 glTF/OBJ + MAXScript 批处理 | `references/interoperability.md` |
| 「做**建筑展板** / 竞赛交图 / 投标 A1」 | 先有主图、总平、立面、指标，再套版式引擎；图解只用强调三色 | `references/board.md` + `scripts/render/board.py` |
| 「画**节点详图** / 构造大样 / 墙身 / 收口」 | 先选节点类型，跑 detail.py 出 1:20 分层+引线+尺寸；改做法改节点参数，不要手画 | `references/details.md` + `scripts/render/detail.py` |
| 「做汇报册 / PPT / 评审」 | 先有指标表和图纸，再定美术指导五问 | `references/report-deck.md` + `references/graphic-design.md` |
| 「这方案好不好看 / 给方案打分」 | 三看 + 六维评分 + 五条否决，逐条给证据 | `references/aesthetics.md` §9–§10 |
| 「国际项目 / LEED / IBC」 | 先判断该走哪套体系 | `references/codes-intl.md` |
| 「交付前自查」 | 跑清单脚本 | `references/checklist.md` + `scripts/check/checklist.py` |

## 1. 六条铁律

1. **先读地，后立数。** 先写 `site-reading.md`（C00）：七读证据、主导矛盾、地块类型（1 主 ≤1 辅）、一句场地命题、主动作、五条不可逆决策。没有 C00，不许进入 `design.json` 的体量与功能排布。
2. **先 design.json，后出图。** 没有 `design.json` 就不许生成任何图纸或模型——否则图和数必然对不上。
3. **每次出图必须视觉自检。** 除了写 SVG/PDF/DXF，必须再渲染一张 PNG，**亲自打开看图**：元素不重叠、图框标题栏在位、中文不出豆腐块、线宽层级可辨。没看过图不算出完。
4. **指标真算。** 容积率、密度、绿地率、建筑高度、层数由几何算出来。算不出来就报「缺口」，不许填一个看起来合理的数字。
5. **案例只借手法，不复制形式。** 引用案例必须同时说明借的是哪一层（组织逻辑/空间操作/材料策略/细部），不得把某案例的平面或立面照搬。
6. **不编造条文号。** 只写「规范名 + 指标名 + 限值」；具体条号不确定就写「以现行有效版本核对」。不确定的一律标 `[待核]`。

### 1.1 审美三条（与上面六条并列）

1. **一个项目一个签名动作。** 一条线、一个洞口、一种材料缝、一个色块，出现 ≥3 次才成为识别；只出现一次是装饰。
2. **一套系统贯穿。** 全套图/整本册只用一个网格、一套字阶、一个强调色；出现第二套就是失控。
3. **判断必须给对照物。** 「不好看/不高级/大气」不算评审；要么给可量关系（比例、图底、明度、缝宽），要么给大师动作与失效条件。

### 1.2 集百家三条（与上面并列）

1. **宽进严出。** 研究阶段可扫 10–20 位设计师、30–50 个动作；定稿只允许 3 个来源、3 个动作进入方案，其余留在探索记录。来源数量不等于设计深度。
2. **先立主张，再撒网。** 先写一句「我相信……因为这块地……所以……」，再去找支持或反驳它的动作；没有主张就开始拼，最后一定是风格拼贴。
3. **借来必变形。** 尺寸、材料、气候、功能、构造至少改一项；遮住来源名字，同行认不出原作，才算借成。来源只进附录，概念标题不写大师名。

## 2. 主流程（七步，逐段验收）

| 步 | 动作 | 通过判据 | 产物 |
|---|---|---|---|
| 1 立项 | 问清阶段（概念/方案/深化）、用地边界、功能、指标约束来源 | 能写出 1 页任务书 | 对话 |
| 2 读地与合成 | 场地七读；判主导矛盾与地块类型（1 主 ≤1 辅）；写场地命题；按 `synthesis.md` 撒网→3 策略→1 主 2 辅，写合成卡 | C00 每条判断有证据、命题含代价与失效；C00b 合成卡完成（来源 ≤3、动作 ≤3、有主张与不做什么） | `site-reading.md`、`synthesis-card.md`、`out/site-metrics.json` |
| 3 立数 | 写 `design.json`（project/site/masses/elements/materials/metrics） | schema 校验通过；体量/功能能验证 C00 命题与 C00b 主张 | `design.json` |
| 4 校核 | 跑指标与规范检查，列出缺口 | 无 UNVERIFIED 才能进下一步 | `out/metrics.json`、检查输出 |
| 5 成图 | 总平面 / 平面 / 剖面 / 分析图；需要表现图时再出轴测、彩平或 AI 生图 | 每张看过 PNG；三看通过；六维均分 ≥3.5；表现图另过 §4.5 三道门 | `out/*.svg` `out/*.pdf` `out/render/*.png` `out/render/ai-loop.json` |
| 6 建模 | DXF + glTF 导出，可回软件继续做 | 能被 CAD/查看器打开 | `out/design.dxf` `out/model.glb` |
| 7 交付 | 汇报册 + 设计说明书 + 缺口清单 | 12 页册子能讲完整故事；评分表与缺口清单附后 | `out/report.pdf`（可选） |

C00 模板见 `assets/site-reading-template.md`；C00b 合成卡模板见 `assets/synthesis-card-template.md`；阶段与决策点细节见 `references/workflow.md`。**不许跳过第 2–4 步直接出效果图。**

## 3. 单一真相源 design.json

所有导出器只读它，不各自维护几何副本。

最小可运行骨架（这份能直接通过 schema_lint 与 design_io check，长度单位米）：

```json
{
  "project": {"name": "示例项目", "type": "公建", "standards": "CN", "units": "m"},
  "site": {"boundary": [[0,0],[60,0],[60,40],[0,40]], "north_deg": 0,
           "setbacks": {"front": 6, "back": 6, "left": 6, "right": 6},
           "levels": [{"name": "室外地坪", "elevation": -0.15}]},
  "masses": [{"id": "A", "name": "教学楼 A", "footprint": [[8,8],[32,8],[32,28],[8,28]], "base": 0,
              "height": 12.6, "storeys": 3, "roof": "flat", "material": "concrete"}],
  "materials": {"concrete": {"color": "#D8D3C9", "roughness": 0.8, "metalness": 0.0}},
  "elements": [{"kind": "path", "name": "主路", "points": [[6,34],[54,34]], "width": 6, "surface": "asphalt"}]
}
```

必填项（缺一个 check 就报错）：`project` 的 `name / type / standards / units`（type ∈ 住宅·公建·校园·街区·滨水·公园，standards ∈ CN·INTL）；`site` 的 `boundary / north_deg / setbacks{front,back,left,right} / levels[{name,elevation}]`；每个 `masses[i]` 的 `id / footprint / base / height / roof / material`（roof ∈ flat·gable·shed；层数键是 **`storeys`**，不是 `stories`；可选的 `name / label_offset / overhang / roof_rise`）；`materials` 是**对象**（名字 → `{color, roughness, metalness}` 三个都要有）。

**地面要素写顶层 `elements`，不是 `site.roads`。** `kind` 只能取 `wall / slab / column / opening / path / tree / water / plaza / green / contour / stair`：道路 `{kind:"path", points, width, surface}`；水面／广场／绿地 `{kind:"water|plaza|green", polygon}`；乔木 `{kind:"tree", center, radius}`。写错位置不会被读取，绿地率与道路面积会因此失真。

`site.context` 是可选对象，用来把 C00 的七读结论落成结构化索引：`types / adjacent / relief_m / slope_pct / water / heritage / climate / noise / soil / access / tenure / notes`。不写也能校验，但 `site_metrics.py` 与评审会少证据；写了也不等于读完地，正文仍在 `site-reading.md`。

`project.units` 只接受 `"m"`——坐标与尺寸全部是米（毫米另用带 `_mm` 后缀的键，如 `dims_mm`、`module_mm`），坐标原点取用地西南角；绘制原语层 `draw2d.py` 内部固定用毫米，换算在导出时做。校验与指标：`python scripts/core/design_io.py check <design.json> --json`（输出 `metrics{site_area,building_area,footprint_area,far,density,greenRatio,max_height,stories}`）。`check` 的 `warnings` 会指出**写错位置的键**（如 `site.roads`）与**越出红线的图元**（含越界面积），看到就改，不要当噪声忽略。结构自检：`python scripts/core/schema_lint.py <design.json>`（纯标准库；退出码 0 通过 / 1 不合规并给字段路径 / 2 读不到文件；本校验器未实现的关键字——oneOf、patternProperties、minProperties 等——会以 warning 列出，**不静默通过**）。字段全表见 `scripts/core/design.schema.json`。

地块几何与判读提示：

```bash
python scripts/site/site_metrics.py <design.json> --json --out <project>/out/site-metrics.json
```

输出用地面积/周长/紧凑度/长轴/八向边界、保守可建范围、高差/坡度估算、冠层/路径密度、指标摘要与「回到哪张地块卡」的提示。**提示只用于提问，不能替代七读与判断。**

## 4. 出图与建模

出图前先完成 C00 场地判读（§2 第 2 步）；总平面必须能读出主入口、边界回应和主动作，读不出就是总图没做完。

出图只有一个原语层：`scripts/core/draw2d.py`（毫米单位），向下有三条同源后端——SVG、PDF、PNG。**不要绕过它自己拼 SVG。**

```bash
python scripts/core/svg_draw.py <design.json> --out <project>/out --sheets siteplan,plan,section
python scripts/core/to_pdf.py   <design.json> --out <project>/out
python scripts/core/dxf_export.py <design.json> --out <project>/out/design.dxf
python scripts/core/gltf_export.py <design.json> --out <project>/out/model.glb
```

出图前先定「图面类型 + 主图」（`references/aesthetics.md` §2、`references/graphic-design.md` §7）；出图后跑三看工具，再亲自 `read_image`：

```bash
python scripts/check/visual_critique.py <project>/out/preview/*.png --out <project>/out/preview/critique
```

缩略图看层级，灰度看明度，模糊图看焦点；统计只作证据，不替代眼睛。

线宽按 `references/drawing-standards.md` §2 取：主层级 `0.70 / 0.35 / 0.18 / 0.09 mm`（相邻 2:1），`0.13 / 0.05 mm` 只是辅助值；代码里现成常量是 `draw2d.LW = {outline 0.70, secondary 0.35, detail 0.18, hatch 0.13}`，要 0.09/0.05 直接写数值并说明用途；DXF 图层名固定为 `A-SITE / A-WALL / A-GLAZ / A-COLS / L-PLNT / L-WATER / A-ANNO / A-DIMS`，改名前先读 `references/drawing-standards.md`（改了 CAD 侧就接不上）。

### 4.5 表现图（轴测 / 彩平 / AI 生图）

表现图分两条腿，**不要混着用**：

| 路线 | 工具 | 擅长 | 不擅长 |
|---|---|---|---|
| A 本地确定性 | `scripts/render/archviz.py` | 轴测、彩平、体块与指标一致、可复现、无版权风险 | 照片级材质、人视氛围 |
| B 外部 AI | `scripts/render/prompt.py` → ChatGPT/即梦/MJ/FLUX | 照片级、氛围、竞赛感、水彩/拼贴/模型 | 结构保真差、不可复现 |

**A. 本地出图（必出，锁死事实）**

```bash
python scripts/render/archviz.py <design.json> --mode axo  --style dusk --width 2560 --height 1600 --out <project>/out/render/axo.png
python scripts/render/archviz.py <design.json> --mode plan --style noon --width 2400 --height 1700 --out <project>/out/render/plan.png
```

- `--mode axo`：浮动场地板 + 轴测体量 + 树/人/阴影 + 楼栋标注；`--mode plan`：彩平 + 比例尺 + 图例 + 指标表 + 指北针 + 总尺寸。
- `--style` 取 `dusk / noon / overcast / night / diagram`；产出 PNG 同时写同名 `.json`（参数、`scale_px_per_m`、design 事实）。**出完必须 `read_image` 看**，与 §4 的三看同一标准。
- 它只读 `design.json`，不许在代码里另存一套几何；图上标注由代码叠，不交给模型画。

**A2. 喂 AI 的几何底图（要照片级，先有底图）**

```bash
python scripts/render/archviz.py <design.json> --mode base --base white --view aerial --width 1600 --height 1000 --out <project>/out/render/base-aerial.png
python scripts/render/archviz.py <design.json> --mode base --base line  --view eye    --width 1600 --height 1000 --out <project>/out/render/base-eye-line.png
```

- `--base` 取 `white`（白模，带楼层线/树，最适合「白模转写实」）、`line`（线稿，配边缘轮廓/MLSD）、`depth`（体块级近似深度）。
- `--view` 取 `eye`（人视 55°，自动偏 28° 看两个立面）或 `aerial`（鸟瞰 38°）；机位先定，错了后面全白做。
- 只靠文字提示词要照片级 = 碰运气；正确顺序是 **底图定几何 → 模型上材质 → 局部改图补氛围**。

**B. 外部 AI 生图（要氛围时用）**

```bash
# 一条命令跑完「底图 → 提示词 → 调模型 → 下载 → 质检 →（FAIL）改词重试一次」
python scripts/render/ai_loop.py <design.json> --view eye --n 2 --out-dir <project>/out/render

# 没有 API / 不想花钱：只出底图 + 操作卡（拿去即梦、建筑学长、ChatGPT 网页端出图）
python scripts/render/ai_loop.py <design.json> --view aerial --dry-run

# 也可以拆开用：只写词、只质检
python scripts/render/prompt.py <design.json> --view aerial --style competition --mood dusk --model jimeng --out <project>/out/render/prompt-aerial.txt
python scripts/render/qa.py <project>/out/render/cand-*.png --design <design.json> --sheet <project>/out/preview/candidates.png
```

- `ai_loop.py` 会写 `ai-01.png…`、`ai-loop.json`（每张的 qa 指标与判定）、`ai-candidates.png`（挑图拼版）。
- API 报 401/403/404（key 有效但模型未开通、没建 `ep-` 接入点）时**不会失败退出**，而是自动降级成 `ai-card.md` 操作卡，写明原因与三个平台的点法。
- 用 `--model-id` 指定模型或接入点；`--dry-run` 永远只出操作卡。

- `--model` 取 `gpt-image / jimeng / mj / flux / nano-banana / sd`；`--base` 取 `model / line / photo`（有白模选 model，只有线稿选 line）；`--ref` 传底图路径。
- 输出五段：提示词 / 中文版 / English / 参数建议（含参考强度与材质锁定）/ 出图后逐条复检。
- 出图后先跑 `qa.py`（或直接用 `ai_loop.py` 的内置质检）出客观分与候选对比图，再按 `references/art-direction.md` §10 做三看与六维评分；**图面事实与 design.json 冲突的一律退回**（层数、栋数、水面、绿地）。
- 文字、指北针、比例尺、标注一律后期叠，不要让模型画。

**三道门**（表现图专用，缺一不算完成）：① 本地轴测与彩平必须存在且看过；② AI 图必须过 `qa.py` 且无 FAIL；③ 同一次汇报的时间点统一（全是黄昏或全是白天，不混）。**要「照片级」时另加一道：必须先出 `--mode base` 白模/线稿底图再喂模型，纯文字直出不算通过。**

风格、构图、光位、材料的判断标准见 `references/art-direction.md`；模型差异、提示词话术、改图 SOP 与版权红线见 `references/ai-render.md`。

### 4.6 展板（A1 横版，一张纸讲完一个方案）

```bash
python scripts/render/board.py <project>/design.json --size A1L --dpi 150 --out <project>/out/board.png
# 竞赛版式（主图 + 区位/理念/分区/高度 + 总平/立面 + 剖面/材质/说明）
python scripts/render/board.py <project>/design.json --template comp --size A1L --dpi 150 --out <project>/out/board-comp.png
```

- 版式：12 栏、`MARGIN=18mm`、`GUTTER=6mm`；六件套 = 主图 axo + 总平 + 立面单元 + 四图解 + 指标 + 说明。
- 五套系统：网格 / 色板（纸 `#F3F0E9`、墨 `#22262B`、强调 `#B4573C`·`#41626B`·`#8C9A6B`）/ 字阶（11·5.6·3.4·2.85·2.4 mm）/ 图层 / 审计。
- 图解四张：功能分区、交通流线、景观结构、高度分布；底图 `#EFEAE0`、描边 `#8C8677`，内容色必须深两档，否则打印发糊。
- 立面单元用 `archviz.py` 的 `render_elev()`：逐栋并排、同一比例尺、层间线 + 窗带 + 女儿墙。
- 出板前六条自检见 `references/board.md §7`；`board.json` 的 `checks.all_ok` 必须为 true。
- 不许用汇报册截图当展板；不许把图解画成施工图；不许主图带标题条（会与版面标题重复）。


### 4.7 节点详图（材料分层 + 引线 + 尺寸）

一个节点 = **剖断填充 + 材料分层 + 引线条文 + 尺寸链**，四项缺一不算节点。

```bash
python scripts/render/detail.py --list                                  # 看有哪些节点
python scripts/render/detail.py --node eave,pool,curtain,steps \
    --sheet A3L --dpi 200 --out <project>/out/detail.png                # A3 四格
```

- 内置节点：`eave` 屋面檐口（女儿墙+泛水+压顶）、`pool` 水池收边、`curtain` 幕墙下收口、`steps` 室外台阶+散水。
- 比例 1:20 固定；线宽 L1 0.70 / L2 0.35 / L3 0.18 / L4 0.09（纸面 mm），填充先画、轮廓后画，填充不得盖轮廓。
- 引线按目标高度排序后竖直堆叠，左右两列，不许交叉；尺寸只标「分层厚度 + 关键净空」。
- **每个节点必须带去重声明**：「示意节点，须按项目所在地做法与厂家资料复核」——这是纪律，不是免责。
- 扩节点：在 `NODES` 里加一个函数，返回 `layers`（`rect=(x0,z0,x1,z1)` + `fill/hatch/cut`）、`leaders`（目标点 + 两行条文）、`dims`、`mbox`，不用改排版。

## 5. 规范校核

```bash
python scripts/check/checklist.py <design.json> --stage 方案 --json
```

输出 PASS / FAIL / WARN / **UNVERIFIED** 四类。**UNVERIFIED 必须逐条处理**：要么补数据，要么写进交付说明的「缺口清单」，不许静默略过。规范体系、指标体系、处置顺序见 `references/codes-cn.md`；国际项目见 `references/codes-intl.md`。

## 6. 软件接入

优先级：**中立格式（DXF/glTF/OBJ/IFC）> 命令行自动化 > 手工点击**。GUI 点击不可复现，不要作为主路径。

| 软件 | 自动路径（已实测语法） | 手工路径 |
|---|---|---|
| AutoCAD 2026 | `accoreconsole.exe /i <input.dwg> /s <script.scr>`（`/s` 必填；可加 `/isolate` `/readonly`） | 打开 `out/design.dxf` |
| SketchUp 2025 | 无真无头模式：`SketchUp.exe -RubyStartup <boot.rb>` 会开窗口，只能进程内建模 | 导入 `out/model.glb` 人工确认 |
| 3ds Max 2022 | `3dsmaxbatch.exe -mxs "<expr>" -listenerLog <log>`（**不是** `3dsmaxcmd.exe`，那个只做渲染） | 导入 OBJ |

三条实测结论，别写反：

- `accoreconsole` 的输入是**图形文件**不是脚本，脚本走 `/s`。零 Python 依赖，是这台机器上最可靠的一环。
- **没有 ODA 转换器就读不了 DWG**：DWG 是本机交换层的外部限制，一律用 DXF R12 文本（`AC1009`）当交换格式。`scripts/core/dxf_export.py` 就是为此只用 ASCII 手写。
- SketchUp 的 Ruby API 依附 `Sketchup.active_model`，二进制里没有任何批处理开关——不要承诺「SketchUp 无头批处理」。

命令模板、脚本落点与坑（编码、单位、坐标系）见 `references/interoperability.md`。软件不在本机时**不要假装成功**：产出中立格式，并告诉用户在哪个软件里打开。

## 7. 撰写机的环境事实（示例，不是你的机器）

以下是本技能最初被写出来时的机器实测，**换台机器请重新探测**（见开头「运行环境」），别把它们当成通用前提：

- 该机上 Python 只有 DSH 自带运行时可用（3.12；有 numpy/Pillow/lxml；**不许 pip 安装**）；裸 `python` 是 Store 占位符。
- 已装：AutoCAD 2026、SketchUp 2025、3ds Max 2022、Photoshop 2021。**没有** Blender/Revit/Rhino/FreeCAD。
- **没有** LibreOffice / Ghostscript / poppler / ImageMagick；Edge headless 在本沙箱不可用（命名管道被拒）。**因此禁止调用任何外部程序做格式转换**，PDF 一律由纯 Python 生成。
- 中文字体只用 `C:\Windows\Fonts\simhei.ttf`（普通 TTF）；`msyh.ttc`、`simsun.ttc` 是 TTC，不要直接嵌。
- 文本文件 UTF-8 无 BOM。

## 8. 交付目录

```
<project>/
  design.json
  site-reading.md          # C00 场地判读（七读/矛盾/类型/命题/不可逆决策），模板见 assets/site-reading-template.md
  synthesis-card.md        # C00b 合成卡（主张/输入动作/3 策略/1 主 2 辅/六测试），模板见 assets/synthesis-card-template.md
  out/
    metrics.json           # python scripts/core/design_io.py metrics design.json --json > out/metrics.json
    site-metrics.json      # python scripts/site/site_metrics.py design.json --json --out out/site-metrics.json
    design.dxf  model.glb
    siteplan.svg plan.svg section.svg
    siteplan.pdf plan.pdf section.pdf
    render/*.png           # 表现图：axo.png plan.png（本地必出）+ 外部 AI 候选
    render/*.json          # 表现图参数与 design 事实快照（archviz.py 自动写）
    render/prompt-*.txt    # AI 生图提示词（prompt.py 输出）
    preview/*.png          # 视觉自检产物，必须存在
    preview/critique/*.png # 三看产物（缩略/灰度/模糊），必须看过
    preview/candidates.png # 多张 AI 候选的对比图（qa.py --sheet）
    detail.png / detail.json  # 节点详图（1:20，detail.py；四个内置节点）
    aesthetic-review.md    # 六维评分 + 三看记录 + 大师引用卡（方案/深化必交）
    report.pdf             # 汇报册（可选；链路见 references/report-deck.md，本技能不保证一键出册）
    README.md              # 交付说明：做了什么、缺口是什么
```

**不覆盖用户已有文件**；同名文件先备份成 `*.bak`。

## 9. 出手前的门

交付前逐条确认，任何一条不成立就先修再交：

- [ ] `design.json` 存在且 schema 校验通过
- [ ] C00 场地判读完成：七读有证据、一句命题含代价/失效、地块类型 1 主 ≤1 辅、主动作 1 个、五条不可逆决策已拍板
- [ ] C00b 合成卡完成：一句主张、来源 ≤3、动作 ≤3、1 主 +2 辅、3 条「不做什么」、六测试有记录
- [ ] 总平面能读出主入口、边界回应、主动作；主动作离开这块地是否仍成立（成立则降为辅助）
- [ ] `checklist.py` 没有未处理的 FAIL；UNVERIFIED 已进缺口清单
- [ ] 每张图都有对应的 PNG，且**你看过**
- [ ] 表现图三门成立：本地轴测与彩平已出且看过；AI 图过了 `qa.py` 无 FAIL；一次汇报内时间点统一
- [ ] AI 图与 `design.json` 的事实一致（栋数、层数、屋顶形式、水面/绿地没被模型改掉）
- [ ] 三看已做：缩略图、灰度图、1:1 图都看过；图/底/强调仍分得开
- [ ] 六维审美评分均分 ≥3.5、至少两维 ≥4、无任一维 1 分（概念阶段可标 `[待评]`）
- [ ] 研究阶段可宽；定稿大师/来源 ≤3、动作 ≤3，写明了借的命题、落到哪个动作、失效条件核对、改写了什么
- [ ] 全套图/整本册共用一套网格、一套字阶、一个强调色；签名动作出现 ≥3 次
- [ ] 节点详图四件齐全：剖断填充、材料分层条纹、引线条文、尺寸链；且标了「示意节点，须按项目做法复核」
- [ ] DXF 能被打开，图层名与约定一致
- [ ] 案例引用写明了借的是哪一层手法
- [ ] 交付说明里写清了「哪些是算出来的、哪些是假设的、哪些还没做」

## 10. 不要做的事

- 不要把地块当白纸、直接套类型模板；先读地，再谈风格
- 不要在总图未定主入口/标高/保留清单前就排功能、做造型
- 不要用 `site.context` 或自动指标代替七读证据与现场判断
- 不要在指标不成立时用渲染图打动用户（那是意向不是方案）
- 不要把「参考了某案例」写成「照某案例做的」
- 不要用大师名字、风格词（极简/侘寂/高级灰/大气）代替具体动作
- 不要用渲染图、滤镜、氛围图掩盖空间或指标问题
- 不要把 AI 生成的图直接当交付：层数、栋数、水面绿地被模型改掉的图一律退回
- 不要用「AI 生图」代替本地轴测与彩平——那两张是事实，AI 图只是氛围
- 不要让模型画文字、指北针、比例尺；标注一律后期叠
- 不要在一份册子/一套图里用第二套网格、字阶或强调色
- 不要把「留白多/材料少/光影有灵魂」当成审美论据
- 不要给不确定的规范编号编一个年份
- 不要在没看图的情况下宣布出图完成
- 不要为了跑通而静默跳过失败的步骤
- 不要把「集百家」做成百家宴；研究可宽，定稿只留 1 个主动作 + 2 个辅助
- 不要在概念标题、图名或封面上写大师名字；来源只进附录
- 不要用「融合」代替主张；没有一句主张就不许撒网
- 不要手画节点详图：分层、填充、引线、尺寸都由 `detail.py` 生成，手画必然线宽/字高不统一
- 不要把示意节点当施工图交出去：没有厂家资料与当地做法复核，节点只能到「方案深度」
