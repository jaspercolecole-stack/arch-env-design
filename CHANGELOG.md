## 0.7.1 — 2026-12-01

**新增 `scripts/render/ai_loop.py`：AI 出图闭环。**

- 一条命令跑完：底图 → 提示词 → 调模型（火山方舟 `/images/generations`）→ 下载 → 质检 →（有 FAIL）按结论追加 ≤4 句修法重试一次 → 候选拼版。
- 失败即降级：401/403/404（key 有效但模型未开通、未建 `ep-` 接入点）自动改出 `ai-card.md` 操作卡（底图 + 提示词 + 参数 + 即梦/建筑学长/ChatGPT 点法 + 回填 `qa.py` 命令），退出码 2，不抛栈。
- `--dry-run` 只出底图与操作卡，产物完整，适合派活或省钱。
- 产物：`base-<view>.png`、`ai-01.png…`、`ai-loop.json`（每张的 qa 指标/判定/提示词/两轮 API 记录）、`ai-candidates.png`。
- 文档：`references/ai-render.md` 新增 §5c「一条命令跑完闭环」；`SKILL.md` §4.5-B 换成 `ai_loop.py` 主命令并保留拆开用法；§0 路由表与 §2 第 5 步产物同步。
- 验证：demo-campus 两种视角 dry-run 通过（底图 2048×1280、提示词 574/588 字）；接真实 key 时 404 正确降级为操作卡并 exit 2；`qa.py --sheet` 拼版通过。

## 0.7.0 — 2025-11-30

### 新增
- `scripts/render/detail.py`：**节点详图引擎**（1:20）。材料分层带 + 五种填充（dot / zigzag / soil / brick / line）+ 剖断 poché（深底白斜线）+ 引线（打点→折线→按高度堆叠，左右两列不交叉）+ 尺寸链，输出 A3/A2 图框与标题栏，PNG + JSON。
- 内置四节点：`eave` 屋面檐口、`pool` 水池收边、`curtain` 幕墙下收口、`steps` 室外台阶+散水；加节点只需在 `NODES` 里加一个返回 `layers/leaders/dims/mbox` 的函数。
- `references/details.md`：节点四件套、命令行、四个内置节点表、扩节点模板、画法纪律、边界（只到方案深度、没有 1:5/1:10、不含结构计算）。

### 修改
- `SKILL.md`：version 0.6.1 → **0.7.0**；§0 路由表加「画节点详图 / 构造大样」一行；新增 `### 4.7 节点详图`；§8 交付目录加 `detail.png / detail.json`；§9 出手门加「节点四件齐全 + 标注示意」；§10 禁做加「不要手画节点」「不要把示意节点当施工图」。

### 修复
- `detail.py` 两轮返工：① 坐标基准不一致（屋面层与结构板 z 基准错位）→ 统一 `z=0` 为完成面；② Canvas 内部已按超采样放大，外部再乘 `ss` 导致文字/线宽/引线列位置翻倍 → 位置与尺寸统一用纸面 px。

### 验证
- `py_compile` 通过；A3 四节点出图（3307×2339 @200dpi）人工看过：剖断/分层/引线/尺寸四件齐全，文字不重叠。

## 0.6.1 — 2025-11-30

### 新增
- `board.py --template comp`：竞赛版式（主图 + 区位/理念/功能分区/高度 + 总平/立面 + 剖面/材质/说明），
  12 栏骨架，含 `diagram_location`（区位示意）、`concept_strip`（理念三图标 + 口号条）、`material_swatches`（材质色板）。
- `archviz.py::render_section()`：横剖（poché 填充、楼板、树、人、±0.000 与高度标注）。

### 说明
- 主图仍是本地确定性渲染（轴测），照片级主图必须外部 AI 生图后替换 `out/render/board-hero.png`。

## 0.6.0 — 2025-11-30

### 新增
- `scripts/render/board.py`：建筑展板版式引擎（A1L/A1P/A0L/A2L）。12 栏网格、五套系统（网格/色板/字阶/图层/审计）、
  六件套版式（主图 axo + 总平 + 立面单元 + 四图解 + 指标 + 说明 + 体块生成四步），输出 PNG + PDF + audit json。
- `references/board.md`：展板方法与自检（与汇报册 report-deck.md 区分）。
- `scripts/render/archviz.py::render_elev()`：逐栋并排的立面单元（同比例尺、窗格、层间线、山墙、女儿墙）。
- `render_axo(..., bare=True)`、`render_plan(..., furniture=False)`：给版面用的无标题/无家具底图。

### 修复
- 超采样图层坐标未乘 ss 导致的「左上角模糊暗斑」（`Canvas.paint` + `_Scaled`）。
- `Cam.fit` margin 计算错误导致彩平只占 60% 画幅。
- 树画在建筑之后导致「树长在屋顶」（按深度分层先远后近）。
- 夜景屋面过亮（`lit_windows` 时整体压暗到 0.40）。

### 验证
- `board.py` 在 demo-campus 上出 A1L 110dpi（3642×2572）通过；`checks.all_ok` 见 board.json。
- 三个渲染脚本 `py_compile` 通过；`archviz.py` 与全局副本哈希一致。

# CHANGELOG

## 0.5.1 — 2026-11-30

主题：补齐「照片级」的前置条件——先给 AI 几何底图，再谈材质与氛围。

### 新增

- `archviz.py --mode base`：新增透视相机 `PCam`（look-at + 竖直 FOV，eye 默认 55°、aerial 38°），从 `design.json` 直出喂给 AI 的底图：
  - `--base white`：白模（板 + 体块 + 楼层线 + 树 + 细边），对应「白模转写实」与建筑学长「建筑模型体块」；
  - `--base line`：线稿（只描边，无填充），对应即梦「边缘轮廓」、建筑学长「线稿 + MLSD」、ControlNet lineart；
  - `--base depth`：体块级近似深度（按面平均深度灰阶），仅供 SD depth 试用。
  - `--view eye|aerial`：人视按「主体楼栋」定机位、方位偏 28° 以读出两个立面；鸟瞰自动退到装满画幅；输出同名 `.json`（机位、FOV、facts）。
- `references/ai-render.md` 新增 §5b「底图先行」：三种底图对照表、两条命令、三步出片（定机位 → 上材质 → 补氛围）、哪些必须后期叠。

### 修改

- `SKILL.md` §4.5 增加「A2. 喂 AI 的几何底图」小节与命令；三道门补一条：要照片级必须先出底图，纯文字直出不通过。
- 版本 0.5.0 → 0.5.1。

### 验证

- demo-campus 实跑：`base white aerial`（1400×900）、`base white eye`、`base line aerial` 均出图并逐张看过；白模可读出层数、体量、树位与场地形状，线稿轮廓干净。
- `py_compile` 通过；SKILL.md 与 CHANGELOG 的引用路径未变。

## 0.5.0 — 2026-11-28

主题：把「出效果图」从抽卡变成流程——本地锁事实，AI 出氛围，质检兜底。

### 新增

- `scripts/render/archviz.py`（约 1500 行）：本地确定性表现图引擎（PIL + numpy，不联网、无版权风险）。
  - 轴测：浮动场地板 + 正交投影 + 太阳方位/高度角 + 建筑投影与树影（核心/外圈两层 + 接触阴影 AO）+ 平/坡/单坡屋面 + 玻璃带与竖梃 + 三团树冠与树干 + 人尺度剪影 + 楼栋标注 + 暖调/颗粒/暗角后期。
  - 彩平：场地浮板 + 退线 + 材质分色屋面（玻璃分格/金属瓦楞/砾石+女儿墙）+ 比例尺 + 图例 + 指标表 + 指北针 + 总尺寸，场地外自动回到底图。
  - 5 套风格 preset（dusk/noon/overcast/night/diagram），PNG 同目录写 `.json` 参数与 design 事实；`Canvas.paint()` 处理超采样坐标，`Cam.fit/raw/sun/shadow` 为纯几何。
- `scripts/render/prompt.py`：从 `design.json` 生成六段式提示词（主体/场地/光线/镜头/材质/风格与禁止项），按模型给参数建议（参考强度、材质锁定、比例、负面词），输出中文版/英文版/复检清单；CLI `--view/--style/--mood/--model/--base/--ref/--extra`。
- `scripts/render/qa.py`：AI 出图质检——尺寸、亮度、对比、过曝/欠曝、饱和度、色偏、锐度、边缘密度、留白率、绿地/水面占比；按 `design.json` 事实判 FAIL/WARN/OK；`--three-looks` 生成缩略/灰度/模糊，`--sheet` 拼候选对比图。
- `assets/prompt-library.json`：6 个模型、6 类视角、10 种光线、10 种风格、4 套负面词、建筑学长七参数。
- `references/ai-render.md`：两条腿分工、模型矩阵、七参数控制面板、六段式解剖、各模型话术、六类视角配方、改图 SOP、一致性清单、失败模式→改法、版权红线。
- `references/art-direction.md`：五个判断、构图、镜头、光位时间表、材料构造写法、配景尺度、色彩、后期、十二种廉价感、三看+六维、本地风格↔提示词对照。

### 修改

- `SKILL.md`：0.4.0 → 0.5.0。
  - description/whenToUse 增加「效果图/渲染/表现图/鸟瞰/轴测/彩平」「AI 生图/ChatGPT/即梦」「参考建筑学长」。
  - 路由表加两行（表现图、AI 生图）。
  - 第 5 步成图并入表现图，判据加 §4.5 三道门。
  - 新增 §4.5「表现图（轴测/彩平/AI 生图）」：两条腿、三条命令、三道门。
  - 交付目录加 `out/render/*.png|*.json|prompt-*.txt` 与 `out/preview/candidates.png`。
  - 出手门加「表现图三门」「AI 图与 design.json 事实一致」。
  - 禁做项加三条：AI 图不得直接交付、不得用 AI 图替代本地轴测/彩平、不许让模型画文字与比例尺。

### 验证

- `archviz.py` demo-campus：轴测 1600×1000（后改 2560×1600）、彩平 1600×1150（后改 2400×1700）均出图并逐张 `read_image` 复核。
- `prompt.py --list`：6 模型 / 6 视角 / 10 风格 / 10 光线全部可读；鸟瞰+竞赛+黄昏+即梦样例输出通过。
- `qa.py`：axo sharpness 450、plan 660；1600 宽判 FAIL 属预期（min_side 1400）。
- `py_compile`：archviz / prompt / qa 全过。

### 安装

- 工作区技能：`D:\自己\工作区\.dsh\skills\arch-env-design`
- 用户技能：`C:\Users\Zhao5\.dsh\skills\arch-env-design`（同一份同步）
- 构建源目录已不存在，本次直接改 `.dsh/skills` 两份副本。

## 0.4.0 — 2026-11-13

主题：集百家之长，最后只留一个主张；研究的宽度，定稿的窄度。

### 新增

- `references/synthesis.md`：从百家到自己的方法。
  - 三条铁律：宽进严出（研究 10–20 位 / 30–50 个动作，定稿 ≤3 来源 / 3 动作）、先立主张再撒网、借来必变形。
  - 五步合成法：立题→撒网（6 谱系，12–18 个动作，至少 1 非建筑、1 跨气候）→聚类 3 策略→收束 1 主 +2 辅→六测试。
  - 72 个手法基因，12 族 × 6：秩序与结构、地面与地形、边界与界面、光与气氛、材料与细部、水系与雨洪、植被与时间、流线与连接、剖面与竖向、东方空间、平面与信息、城市与运营。
  - 六种合成语法（层叠/框景/反转/缩放/翻译/减法）、合成卡 11 项、六个体检、三个完整示例、12 个反模式、12 条自检。
- `assets/synthesis-card-template.md`：C00b 合成卡模板（主张/矛盾/三个关系/输入动作/三策略/主动作+辅助/冲突裁决/不做什么/签名动作/失效核对/六测试/来源附录/签字）。

### 修改

- `SKILL.md`：0.3.0 → 0.4.0。
  - description/whenToUse 增加「集百家之长/融合多个大师/形成自己的方法」。
  - 路由表增加 synthesis.md + 合成卡模板。
  - 新增 §1.2「集百家三条」。
  - 第 2 步改为「读地与合成」，产物加 `synthesis-card.md`，判据加 C00b。
  - 交付目录、交付门、禁做项同步（研究可宽、定稿 ≤3、遮名测试、不写大师名）。
- `references/masters.md`：§0 第 2 条改为「研究可宽，定稿要窄」；新增 §10「从大师到自己的方法」。
- `references/workflow.md`：新增 §2.0b「合成（C00b）」；概念闸门加入 C00b 与合成卡一致性。
- `references/cases.md`：增加与 synthesis.md 的分工（先有主张，再找先例）。
- `references/aesthetics.md`：§8 增加「先合成，再校准」；§9 立意评分加入合成卡来源/动作数与遮名测试。
- `references/report-deck.md`：第 4 页概念生成必须与合成卡一致，来源进附录。
- `references/checklist.md`：§5/§6 补 synthesis 接口与人工检查项。

### 验证

- `schema_lint.py examples/demo-campus/design.json`：0 errors / 3 known warnings。
- `checklist.py --stage 方案`：19 项 PASS。
- `site_metrics.py`：demo-campus 面积 14,772 m²、紧凑度 0.6865、保守可建 12,272 m²（83.08%）、高差 2.0 m、坡度 1.65%、路径 171 m；nanshan-pocket-park 2,079 m²，提示 `pocket` + `ecological`。
- `py_compile`：site_metrics / visual_critique / checklist / schema_lint / design_io 全过。
- 17 个 Markdown 文件相对链接缺失 0。

### 安装

- 构建源：`D:\自己\工作区\arch-env-design-build\skill`
- 工作区技能：`D:\自己\工作区\.dsh\skills\arch-env-design`
- 用户技能：`C:\Users\Zhao5\.dsh\skills\arch-env-design`

新内容在下一个会话首次加载技能时生效；本会话已加载的旧指令不会热替换。

## 0.3.0 — 2026-11-13

主题：先读地，再定方法；一个地块一个主导矛盾。

### 新增

- `references/site-methods.md`：地块判读手册。
  - 场地七读；七类主导矛盾；五条不可逆决策；场地命题格式（矛盾 / 把 X 变成 Y / 代价 / 失效）。
  - 16 张地块卡：`infill / corner / waterfront / slope / historic / brownfield / pocket / linear / campus / residential / transit / rural / ecological / tabula / highrise / commercial`。
  - 六组方法库：边界、高差、水系、保留、连接、时间；11 项地块校核；12 个反模式。
- `assets/site-reading-template.md`：C00 模板（证据、类型 1 主 ≤1 辅、命题、主动作、五条不可逆、三图、指标、缺口）。
- `scripts/site/site_metrics.py`：地块几何与判读提示。
  - 面积/周长/紧凑度/长轴/八向边界、保守可建范围、高差与坡度、冠层/路径密度、指标摘要。
  - 提示只用于提问，不自动定类型；支持 `--json / --out / --md`。

### 修改

- `scripts/core/design.schema.json`：`site.context` 可选对象（types/adjacent/relief_m/slope_pct/water/heritage/climate/noise/soil/access/tenure/notes）。
- `SKILL.md`：0.2.0 → 0.3.0；五条铁律 → 六条（先读地，后立数）；六步 → 七步（立项→读地→立数→校核→成图→建模→交付）；路由、交付目录、交付门、禁做项同步。
- `references/workflow.md`：新增 §2.0「读地」与 C00；概念闸门加入 C00 和图-命题一致性；未立数时用 `site-skeleton.json` 先跑指标。
- `references/cases.md`：新增 §2.4「按地块类型索引」16 行；补与 site-methods 的分工。
- `references/report-deck.md`：第 2 页改为「场地判读」，要求七读→矛盾→类型→一句命题。
- `references/checklist.md`、`references/aesthetics.md`、`references/masters.md`：补「先读地再选大师」「立意含场地性」与 C00 分工。

### 验证

- `site_metrics.py`：demo-campus 面积 14,772 m²、紧凑度 0.6865、保守可建 12,272 m²（83.08%）、高差 2.0m、坡度 1.65%、路径 171m，提示为空；nanshan-pocket-park 2,079 m²，提示 `pocket` + `ecological`；C00 骨架（masses:[]）跑通且不误报生态。
- `schema_lint.py examples/demo-campus/design.json`：0 errors / 3 known warnings。
- `checklist.py --stage 方案`：19 项 PASS。
- `py_compile`：site_metrics / visual_critique / design_io / checklist / schema_lint 全过；14 个 Markdown 文件相对链接缺失 0。

### 安装

- 构建源：`D:\自己\工作区\arch-env-design-build\skill`
- 工作区技能：`D:\自己\工作区\.dsh\skills\arch-env-design`
- 用户技能：`C:\Users\Zhao5\.dsh\skills\arch-env-design`

## 0.2.0 — 2026-11-13

主题：把「审美」从否决清单升级为可生成、可校准、可评分的系统。

### 新增

- `references/masters.md`：大师与名作校准库。
  - 6 条主线：秩序与光、地形与场所、结构与表皮、景观与时间、东方空间、平面与字体。
  - 14 张深卡（康、斯卡帕、卒姆托、安藤、西扎、巴拉甘、王澍、刘家琨、凯利、奥多夫、计成、郭熙、奇肖尔德、米勒-布罗克曼）：命题 / 可迁移动作 / 失效条件 / 校准问句。
  - 24 位速查、16 个名作切片、东方六法转译、30 个校准问句、12 个反模式、引用卡模板、书单。
- `references/graphic-design.md`：图面与版面美学。
  - 汇报册 12 栏网格（960×540，56px 栏 + 16px 槽）、A1 图纸网格与标题栏。
  - 字阶、层级、60-30-10 色彩、图像裁切、图表语法、五种图纸版式、12 页叙事弧、中文排版、视觉识别、反模式、12 条自检。
- `scripts/check/visual_critique.py`：三看工具（Pillow）。
  - 输入 PNG/JPG，输出 `<stem>_thumb.png`（25%）、`<stem>_gray.png`、`<stem>_blur.png`。
  - `critique.json`：尺寸、均值/分位亮度、动态范围、墨量、量化色数、边缘密度、主色。
- `CHANGELOG.md`：本文件。

### 重写

- `references/aesthetics.md`：从「四条准则 + 五条否决」扩为 14 节。
  - 五层品质模型（立意/秩序/气氛/建造/传达）+ 第六维「克制」。
  - 生成法则：比例模数、图底构图、空间序列、光与气氛、材料细部、色彩植被。
  - 大师校准：最多 3 位 / 3 个动作，12 个校准问句，4 个改写示例。
  - 三看协议、3 秒测试、五秒三读、六维 1–5 评分标尺、修改优先级。
  - 保留并重编号五条否决（10.1–10.5）、评审话术、15 条自检、8 条伪论证。
- `SKILL.md`：version 0.1.1 → 0.2.0。
  - 路由表新增 masters / graphic-design / 评分入口。
  - 新增「审美三条」：一个签名动作、一套系统、判断给对照物。
  - 交付门新增三看、六维均分 ≥3.5、大师引用卡、网格/字阶/强调色一致性。
  - 禁做项新增名字堆砌、渲染掩盖、第二套系统、风格词论据。
- `references/report-deck.md`：新增 §3.5 美术指导五问（主张/焦点/网格/字阶/强调色）与三条版面纪律。
- `references/cases.md`：新增与 `masters.md` 的分工说明。

### 验证

- `examples/demo-campus/design.json`：`schema_lint.py` 0 errors / 3 known warnings；`checklist.py --stage 方案` 19 项 PASS。
- `visual_critique.py` 在 3 张 4967×3508 实测图纸上跑通，生成缩略/灰度/模糊与 `critique.json`。

### 安装

- 构建源：`D:\自己\工作区\arch-env-design-build\skill`
- 工作区技能：`D:\自己\工作区\.dsh\skills\arch-env-design`
- 用户技能：`C:\Users\Zhao5\.dsh\skills\arch-env-design`

新内容在下一个会话首次加载技能时生效；本会话的可用技能列表已刷新，但已加载的旧指令不会热替换。

### 来源纪律

大师卡与名作切片只写可核实的作品与年份；不确定处标 `[待核]`。引用大师不构成设计依据，必须落到「借哪条关系 + 在本项目改写了什么 + 失效条件核对」。书单见 `references/masters.md` §9。

## 0.1.1 — 基线

- 28 个真实案例、38 个受控标签。
- design.json 单一真相源；SVG/PDF/DXF/glTF 出图与导出。
- 中国 GB/CJJ 与国际 IFC/IBC/LEED 双体系校核。
- 四条审美准则与五条否决信号。
