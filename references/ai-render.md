# AI 生图：把「一次成图」做成流程

> 这份文件解决一个问题：**方案已经定了，怎么在 10 分钟内拿到能上版面的表现图**。
> 它不讨论「AI 能不能做设计」——设计在 `design.json` 里已经定死了，这里只负责把它翻译成图。

---

## 0. 两条腿，别混着用

| 路线 | 工具 | 擅长 | 不擅长 | 什么时候用 |
|---|---|---|---|---|
| **A 本地确定性出图** | `scripts/render/archviz.py`（PIL + numpy） | 轴测、彩平、体块关系、指标一致（同一份 design.json）、可复现、无版权风险 | 照片级材质、复杂配景、人视氛围 | 汇报册要「图说得准」的时候；甲方要改十版的时候 |
| **B 外部 AI 生图** | ChatGPT / 即梦 / MJ / FLUX / Nano Banana / SD | 照片级、氛围、竞赛感、水彩/拼贴/模型等风格 | 结构保真（会自己编楼层、改窗、挪体量）、可复现性差 | 汇报册要「图说得动人」的时候；竞赛展板 |

**铁律**：B 的产出必须能被 A 和 `design.json` 验伪。凡是「图很漂亮但层数不对/水面没了/绿地变广场」的图，一律退回，不许进汇报册。

本技能的默认流水线：

```
design.json ──► prompt.py ──► 外部模型出 4 张 ──► qa.py 打分 ──► art-direction.md 复检 ──► 进册
      └──────► archviz.py ──► 轴测/彩平（锁死事实）──► 作为 img2img 底图 ──► 上面那条
```

---

## 1. 模型矩阵（2026-11 口径）

| 模型 | 文字/版式 | 结构保真 | 中文语义 | 参考图 | 一句话定位 |
|---|---|---|---|---|---|
| **ChatGPT / GPT-Image 2.5** | 中 | 中高（改图强） | 好 | ≤10 | 最听「约束句」的模型，适合白模转写实、逐轮精修 |
| **即梦 Seedream 4.x/5** | 中 | 中（智能参考好用） | **最强** | ≤10，强度 0–100 | 中文长句 + 组图 + 局部重绘闭环，出图性价比最高 |
| **Midjourney v7/v8** | 弱 | 中（Edit Model 强） | 弱 | ≤4 | 审美上限最高，参数化控制（`--sref/--oref/--ow`） |
| **FLUX.1 / Pro** | 弱 | 中 | 中 | ≤4 | caption 驱动，短句堆叠稳，适合批量风格试错 |
| **Nano Banana Pro** | **最强** | 中高 | 好 | ≤14 | 总平标注、分析图、汇报板排版首选 |
| **SD + ControlNet** | 弱 | **最强**（MLSD/Depth） | 弱 | 4 | 唯一有真负面词与 CFG；可本地、可复现 |

选型口诀：**要准 → SD+MLSD 或 GPT 改图；要快 → 即梦；要美 → MJ；要字 → Nano Banana。**

---

## 2. 七个参数（借建筑学长的控制面板）

建筑学长真正好用的不是模型，而是把「可控性」做成了七个能看见的旋钮。我们在命令行里照抄：

| 参数 | 取值 | 我们怎么设 |
|---|---|---|
| 底图类型 | 精细模型 / 体块模型 / 室内 / 景观 / 各类线稿 / 城市鸟瞰 | 有 SU 白模选「体块模型」；只有 CAD 选「线稿」；纯文字直接跳过 |
| 轮廓提取 | Linear / Invert / Depth / Softedge / MLSD / Canny | 建筑线条选 **MLSD**；有机景观选 Softedge；改材质选 Depth |
| 设计领域与风格 | 见 §5 风格库 | 汇报=写实/商业；竞赛=竞赛低饱和/拼贴；概念=水彩/线稿/模型 |
| 创意描述 | 自由文本 | 用 `prompt.py --extra` 追加，别在主体段乱插形容词 |
| **底图符合度** | 0–1 | 精渲 **0.6–0.8**；鸟瞰拉满；改图拉到最低（0.3 以下） |
| 材质锁定 | 低/中/高 | 已有材质方案设「高」；概念阶段设「低」让它发挥 |
| 尺寸 | 1K/1.5K/2K/4K | 出图 ≥2K；低于 2K 人脸和文字必崩 |

> 对应命令行：`prompt.py --base model --style realistic --model jimeng`，
> 建筑学长的六个旋钮在本技能里就是 `--base / --style / --model / --extra` + 输出里的
> `reference_strength / material_lock` 建议。

---

## 3. 提示词解剖：六段式（通用骨架）

顺序即权重，越靠前越难被忽略。

1. **用途与主体**：`建筑表现图：<项目名>，<类型>项目。主体：<栋号：高度、层数、尺寸、屋顶、材质>。`
   → 层数与高度必须写死，否则模型会按「看起来像几层」自己编。
2. **场地环境**：`用地 <面积> ㎡（<长>×<宽> m），<N> 处绿地，<N> 处水面，<N> 处广场，<N> 棵乔木。`
3. **时间与光线**：`日落黄金时刻，暖橙侧逆光，室内开始亮灯，天空渐变。`
   → 写物理不写情绪：`west-facing facade, late afternoon low sun, long shadows`。
4. **镜头**：`鸟瞰视角，四分之三俯视（约 35–45 度）` / `35mm tilt-shift, eye level, two-point perspective, verticals stay vertical`。
5. **材质与构造**：`清水混凝土（板缝可见）、玻璃幕墙（竖向铝梃）、金属屋面（咬合边）`。
   → 写**构造做法**，不写「高级质感」。再加一句 `subtle tonal variation, weathering streaks, no repeating tile pattern`。
6. **风格与画质 + 禁止项**：`照片级，自然色彩，35mm 胶片颗粒` / `画面中不出现文字、水印、logo…`

`prompt.py` 就是把这六段从 `design.json` 里自动填好，人只补第 5、6 段的审美偏好。

---

## 4. 各模型的话术差异（别把 MJ 的语法搬到即梦）

### 4.1 ChatGPT / GPT-Image
- 结构：**场景 → 主体 → 细节 → 约束**，开头写明用途。
- 允许 `no watermark / no extra text / no logos`，但主体仍要正向描述。
- 改图句固定：`change only X` + `keep everything else the same`，**每轮重贴保留清单**防漂移。
- 官方改图范式（白模/线稿转写实）：

```
Turn this drawing into a photorealistic image. Preserve the exact layout, proportions,
and perspective. Choose realistic materials and lighting consistent with the sketch intent.
Do not add new elements or text.
```

- 六段改图骨架：

```
Transform this 3D architectural view into a photorealistic render.
STRICT CONSTRAINT: keep the exact same camera angle, framing, geometry, proportions,
and window and door placement as the original image.
Do not add, remove, or move any architectural element.
Materials: ... / Lighting: ... / Environment: ... / Mood: ... / Quality: ...
```

- 机位：`35mm tilt-shift, eye level, two-point perspective, verticals stay vertical`；鸟瞰 `aerial, 45-degree`。
- 去 AI 味：`shot on 35mm film, fine grain, natural color balance, no HDR, no cinematic grade`。
- **不要写** `8K / ultra-detailed / masterpiece`。

### 4.2 即梦 Seedream
- 中文自然语言长句，一句一事；**没有负面词输入框**，禁止项写成句子：「画面中不出现文字、水印、人物、杂乱电线」。
- MJ 的 `--no`、`::`、`(词:1.2)` 在即梦**不生效**；权重靠「语序靠前 + 写具体 + 重复一次」。
- 参考图强度 0–100：45–65 保风格、70–90 保结构；线稿/白模选「边缘轮廓」。
- **彩平/总平必须写 `orthographic`**，否则出成带透视的轴测。
- 组图一次 ≤9 张比逐张重生成更一致（多视角同一方案）。
- 白模转写实模板：

```
SU 截图转写实摄影效果图，严格保持原始 SU 场景的几何结构、空间布局与物件位置形态。
<六段式…>
```

### 4.3 Midjourney
- `--ar 16:9 --stylize 100 --sref <风格图> --no text, watermark`
- 写实建筑 `--stylize 50–150`；过高会自作主张改体量。
- `--oref` 物体参考 + `--ow` 1–1000（默认 100，建议 <400）控制贴图强度。

### 4.4 FLUX
- 结构化 caption：媒介 → 主体 → 场景 → 光 → 构图 → 画质。
- 无负面词，把「不要 X」改写成「要有 Y」。

### 4.5 Nano Banana Pro
- 五段式：Subject / Composition / Action / Location / Style。
- 文字与版式最强：**总平标注、分析图、汇报板**直接让它排；但标注内容要自己在提示词里给全。

### 4.6 SD + ControlNet
- 建筑首选 **MLSD**（直线约束），再叠 Depth；重绘幅度 0.35–0.55。
- 唯一有真负面词与 CFG：CFG 5–7。

---

## 5. 视角配方（`prompt.py --view`）

| view | 关键句 | 坑 | 配套底图 |
|---|---|---|---|
| `aerial` 鸟瞰 | `aerial three-quarter view at 40 degrees` + 人物 1.7m 参照 | 比例失真：两层楼按一层配景；体量被拉成「假城市」 | 白模鸟瞰 / SU 顶视 |
| `eye` 人视 | `35mm tilt-shift, eye level 1.6m, two-point perspective, verticals vertical` | 透视崩、竖线外倾 | 正立面定死 → 再出其他立面 |
| `axo` 轴测 | `axonometric, orthographic, no vanishing point`（说两遍） | 模型不认 orthographic，出成带透视的鸟瞰 | 本地 `archviz.py --mode axo` 出的图最好用 |
| `plan` 彩平 | `top-down orthographic plan, very light contact shadows, no long shadows` | 出成带透视的轴测；标注乱码 | 本地 `--mode plan` 或 CAD 线稿 |
| `section` 剖透视 | 写死剖切位置与层高 | 模型自己加层 | 剖面 DXF/SVG |
| `interior` 室内 | 写清主光从哪扇窗进来 | 层高失真、家具比例错 | SU 室内白模 |

**多视角一致**：同一张底图 + 同一段前缀 + 一次组图（≤9 张）→ 比逐张重生成稳定得多。

---

## 5b. 底图先行：照片级的第一性原理

AI 出不了「没给它看的几何」。文字再细也只约束风格，约束不了体量；
所以追求照片级时顺序是 **先有底图，再让模型只做「材质 + 光 + 配景 + 细节」**。

| 底图 | 从哪来 | 配哪个模型/开关 | 保真强度 |
|---|---|---|---|
| 白模（体块） | `archviz.py --mode base --base white` / SketchUp 截图 / 3ds Max 白模 | 即梦「智能参考·边缘轮廓」、建筑学长「建筑模型体块 + Linear」、GPT-image 直接传图 | 结构最稳，方案阶段首选 |
| 线稿 | `archviz.py --mode base --base line` / CAD 导出 | 即梦「边缘轮廓」、建筑学长「各类线稿 + MLSD」、SD ControlNet lineart | 轮廓准，材质全靠模型编 |
| 深度 | `archviz.py --mode base --base depth`（体块级近似） | SD ControlNet depth；即梦/建筑学长不建议用近似深度 | 仅专业链路 |

```bash
# eye 人视（55°）、aerial 鸟瞰（38°）；白模带楼层线与树，AI 能读层数与尺度
python scripts/render/archviz.py <design.json> --mode base --base white --view aerial --width 1600 --height 1000 --out out/render/base-aerial.png
python scripts/render/archviz.py <design.json> --mode base --base line  --view eye    --width 1600 --height 1000 --out out/render/base-eye-line.png
```

三步出片：① 先试 2–3 个机位（eye 默认偏 28° 看两个立面），机位错了后面全白做；② 白模 + 只写材质/时间/天气的短提示词，符合度 0.6–0.8，出 4 选 1；③ 把选中图当参考图再跑一轮，只加配景/人/光，`change only X` 且「不要改几何」。

文字、指北针、比例尺、指标表一律后期叠 —— 模型画这些 90% 会错且不可编辑。

## 5c. 一条命令跑完闭环（`ai_loop.py`）

散件串起来是五步，写成一个脚本就是一条命令：

```bash
python scripts/render/ai_loop.py <design.json> --view eye --n 2 --out-dir out/render
```

内部顺序（也是它打印的 5 行日志）：

| 步 | 动作 | 产物 |
|---|---|---|
| 1 | `render_base` 出几何底图 | `base-eye.png` |
| 2 | `prompt.build` 写提示词（六段式） | 提示词进 `ai-loop.json` |
| 3 | `POST /images/generations`（Ark），`image` 传底图 base64 | — |
| 4 | 下载 → `qa.judge` 逐张判定 | `ai-01.png…`、`ai-loop.json` |
| 5 | 有 FAIL 就按「质检结论 → 修法」表追加 ≤4 句，重试一次；拼候选版 | `ai-02-*.png`、`ai-candidates.png` |

三条硬规则：

1. **失败也是产物**。401/403/404（key 有效但模型没开通、没建 `ep-` 接入点）不抛栈，自动降级成 `ai-card.md`：底图路径 + 整段提示词 + 参数 + 即梦/建筑学长/ChatGPT 三个平台的点法 + 回填 `qa.py` 的命令。人在网页端出图，回来照样能进质检。
2. **重试只加词，不改底图**。改底图等于换方案；改词只修「曝光/色偏/留白/绿化」这类可修项，最多一次，避免无限抽卡。
3. **`--dry-run` 永远只出卡**。没有 key、不想花钱、或者要给同事派活时用它，产物同样是完整的。

对应关系：`ai_loop.py`（闭环）→ `jimeng_api.py`（底层 HTTP）→ `prompt.py`（词）→ `qa.py`（判定）。任一层都能单独用。

## 6. 改图（img2img / 局部重绘）SOP

1. **先出底图**：本地 `archviz.py` 或 SU 白模截图（正交、无透视、光照平）。
2. **一次只改一处**：材质 → 光 → 配景 → 细节，每轮只动一个变量。
3. **每轮重贴保留清单**：`keep massing, floor count, window layout, camera identical`。
4. **参考强度**：保结构 70–90；只借风格 45–65；改图找「符合度」最低档。
5. **局部重绘**（蒙版）：黑=去除、白=保留；只重画蒙版内，蒙版外不动。
6. **同一会话**里连续改；换会话等于换记忆。
7. **先定正立面**，把它当参考图再出侧立面/鸟瞰，能显著减少「同一栋楼长不一样」。

---

## 7. 一致性清单（出图前 / 出图后）

**出图前（写进提示词）**
- [ ] 栋数、层数、最高点、屋顶形式已写死
- [ ] 开窗节奏（窗带/竖梃间距）已写死
- [ ] 场地面积与主要地面要素（绿地/水面/广场/道路）已写死
- [ ] 机位与焦距已写死（`35mm / 24mm / orthographic`）
- [ ] 时间与光位已写死（不写「氛围感」）
- [ ] 禁止项已写（文字/水印/多余楼层/塑料材质）

**出图后（`qa.py` + 肉眼）**
- [ ] 栋数与层数对得上 `design.json`
- [ ] 屋顶形式对得上（平/坡/金属）
- [ ] 配景比例：人 1.7m、树 8–12m、车 4.5m
- [ ] 画面里没有字；要字就空着后期叠
- [ ] 光影能读出体块进深，不是均匀发亮
- [ ] 无 HDR 光晕、无过饱和、无重复贴图
- [ ] `qa.py` 无 FAIL；WARN 有对应处理

---

## 8. 失败模式 → 改法（对照表）

| 症状 | 原因 | 改法 |
|---|---|---|
| 透视崩、竖线外倾 | 广角 + 模型自由发挥 | `two-point perspective, verticals remain vertical, 24mm tilt-shift`；上 MLSD |
| 比例失真（楼太矮/太高） | wide angle + 主体占画幅太小 | 删 wide angle，写 `35mm`，主体占画幅 55–65% |
| 楼层数被改 | 只写了高度没写层数 | 明写 `exactly N storeys, N rows of windows` |
| 文字乱码 | 模型硬画字 | 写 `no text`；需要字就空招牌后期叠字（引号+大写+逐字母也不稳） |
| 材质重复像瓷砖 | 贴图平铺 | `subtle tonal variation, weathering streaks, no repeating tile pattern` |
| 树像塑料、人像假人 | 配景默认审美 | `native irregular planting, wind-blown foliage`、`mid-stride, back to camera` |
| 过饱和、橙青调 | 默认「电影感」 | `muted natural grade, no HDR, no teal-orange cinematic grade, fine film grain` |
| 画面发灰/发闷 | 缺主光 | 指定光位；`strong directional light from the left, clear shadow edges` |
| 鸟瞰像沙盘 | 缺人尺度与近景 | 加前景树/人/水，`foreground planting framing the view` |
| 水面消失 | 机位看不到或描述缺失 | 提示词点明水的位置；换机位；`reflective shallow water in the courtyard` |
| 轴测出成透视 | 模型不认 orthographic | 说两遍 + 底图用本地轴测图；或 SD+MLSD |
| 彩平标注乱 | 让模型画字 | 只出无字彩平，标注在 `archviz.py`/Illustrator 里叠 |

---

## 9. 风格库（借建筑学长的分类，落到命令上）

| 风格 | 用在哪 | `--style` | 提示词关键词 |
|---|---|---|---|
| 写实 / 专业 | 汇报、过稿 | `realistic` | photorealistic, restrained natural color |
| 超级写实 / 商业 | 地产、招商 | `commercial` | bright airy, clean reflections |
| 竞赛（低饱和） | 竞赛展板 | `competition` | desaturated grey-green & cream, negative space |
| 拼贴 | 概念叙事 | `collage` | cut-paper texture, flattened composition |
| 水彩 | 前期分析 | `watercolor` | transparent washes, paper grain |
| 线稿 | 分析图 | `ink` | varied line weights, sparse washes |
| 手工模型 | 体块推导 | `model` | cardboard model, studio top light |
| 轴测模型 | 剖轴测 | `axo-model` | monochrome massing, orthographic |
| 黑金暗调 | 夜景/室内 | `dark-gold` | deep background, warm gold rim light |
| 奶油 / 侘寂 | 室内/住宅 | `cream` | off-white & pale wood, diffuse light |

时间点用 `--mood`：`dawn / morning / noon / afternoon / dusk / blue-hour / overcast / night / rain / snow`。

---

## 10. 版权与商用红线（必须知道）

- **建筑学长**：用户协议原文「仅供学习交流使用，**禁止作为商业用途传播**」「图片版权均为原始所有者拥有」「不对是否侵权及用户如何使用负责」——与第三方「可商用」的说法冲突。**2B 项目用它出图前必须先解决授权**。
- **即梦**：生成内容权属给用户、协议无「禁止商用」，但平台获得全球免费非独家可再许可使用权；免费号带水印，商用按「会员 + 书面确认」；AI 标识不得遮挡。
- **Midjourney**：付费用户拥有资产，但年收入 >100 万美元的公司需 Pro/Mega 档。
- **SD / FLUX**：看具体权重许可（FLUX dev 非商用、schnell 可商用）。
- **通用底线**：不要把甲方未公开的总平/户型原图直接喂给在线模型；先在本地做去标识处理。

---

## 11. 与本技能其它部件的接口

```
design.json（单一真相源）
   ├─ prompt.py  → 提示词（六段式 + 模型话术 + 参数建议 + 复检清单）
   ├─ archviz.py → 本地轴测/彩平（可作 img2img 底图）
   ├─ qa.py      → 技术项 + 事实项打分、候选对比图、三看图
   └─ checklist.py → 方案/初设/施工图阶段校核（不管图，管设计）
```

出图后的「三看」仍按 `SKILL.md §4` 执行：缩略看构图、灰度看明暗、模糊看结构；
审美六维评分见 `references/aesthetics.md`，这张图要不要进册由它决定。

---

## 12. 快速命令

```bash
# 提示词（鸟瞰 · 竞赛风 · 黄昏 · 即梦）
python scripts/render/prompt.py design.json --view aerial --style competition --mood dusk --model jimeng --out out/render/prompt-aerial.txt

# 白模转写实（拿本地轴测当底图）
python scripts/render/archviz.py design.json --mode axo --style dusk --out out/render/axo.png
python scripts/render/prompt.py design.json --view axo --base model --model gpt-image --ref out/render/axo.png

# 出一批后打分 + 拼对比图
python scripts/render/qa.py out/render/cand-*.png --design design.json --sheet out/preview/candidates.png

# 本地确定性的那两张（必出）
python scripts/render/archviz.py design.json --mode axo  --style dusk --width 2560 --height 1600 --out out/render/axo.png
python scripts/render/archviz.py design.json --mode plan --style noon --width 2400 --height 1700 --out out/render/plan.png
```

---

## 13. 一句话总结

**结构靠 design.json，画面靠提示词，可信靠 qa.py 与复检清单。**
把这三件事拆开做，AI 生图才从「抽卡」变成「出图」。
