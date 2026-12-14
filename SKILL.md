---
name: editable-relationship-schematic
description: 将科研文字、草图和表格整理为带出处的实体表与关系表，区分包含、并列、时序、上下游和因果，保留方向、比例与单位；生成带稳定对象 ID 的分层可编辑 SVG、真实 PNG/PDF，支持局部修改、边集合比较及反向箭头、交叉、脱框和小尺寸可读性检查。适用于科研机制图、流程图、实验设计图和技术路线图的新建或局部编辑。
---

# 可编辑关系科研示意图

## 先选原稿路径（Astra 1.1）

读取 case.json、task.md、environment/resources.yaml 和附件本体，按 output_contract 逐项列出要交付的文件、字段和禁止改动项。先保存可用初稿，再核对每一项。程序输出的 output_contract 是原始约定副本，执行者还需在 result.json 按原键、类型填写真实结果，不能只回显约定。

- 有原始 SVG 要改时，先在副本定位唯一 id。仅对可信、自包含、无外部引用的静态 SVG 执行以下命令。不要运行生成器覆盖原稿。补丁是 JSON 数组，如 [{"id":"N","field":"text","before":"Alpha","after":"Beta","source":"task.md L4"}]。支持 text 或 tspan 叶节点的 text 以及已有的 fill、stroke、d、marker-end 属性。每项注明原指令位置，路径端点或图例同步修改需分别授权。无 ID 时保留原件，先为目标副本加 ID 并单独记录差异。
  
  python /skills/weekly-skill/scripts/patch_svg.py /app/work/source.svg /app/work/patch.json /app/output/revision1

  目标目录必须不存在。original.svg 保留原字节，edited.svg 保留 XML 结构，序列化可能改变前缀及空白。audit.json 记录哈希、逆操作验证、像素差异边界及 PDF 字体。重开两版 PNG/PDF，查看 difference.png，检查差异是否越过授权区域，尤其共享样式、标记、文字盖线。空差异、旧值不符或异常退出均须排查。将审核、来源、版本、case_id、文件路径、局限及逐项契约结果写入 /app/output/result.json，此分支不自动代填。非 SVG 原稿优先用其原生编辑工具，缺工具时保留原件并明确复刻范围。
- 从材料新建机制图时，优先查原始图注、正文实验条件与数据行。逐边写明作用者、靶点、方向、条件和证据，区分直接效应与间接推断。明确抑制用 inhibition（T 端），明确激活用 activation（箭头），相关性不能升级为因果。冲突或缺证时在图外列出待核项。导出后逐条由端点反读回来源。
- 定量图不能把 weight 当坐标。直接读取原表，按行号保留原值、单位、缺失、组别和误差定义。用可用绘图库独立作图（Matplotlib 设置 svg.fonttype 为 none、pdf.fonttype 为 42，为数据系列设 gid），图例从同一映射生成，交付脚本与数据映射。抽查极值、零点与每组一个点，复算轴变换和误差方向。不要编造重复数。
- 检查最终印刷宽度，按像素宽度除以英寸计算有效 DPI。默认生成器按 2 倍像素导出，原稿补丁按 3.125 倍。期刊另有要求时从 SVG 按指定像素重新渲染。检查中文缺字、字体嵌入、最小线宽、颜色模式和灰度辨认。未做 ICC 转换不得声明 CMYK 合规。保留足够时间进行实际渲染与逐项核验。

## 目标与边界

把实际材料转换为可审计的实体—关系模型，再确定性地绘制和导出。材料解释与绘制分离：执行 agent 负责有依据的语义抽取，脚本负责模式校验、布局、局部补丁、边差异、渲染和检查。不得按论文题名、领域标签或示例补造实体、关系、数值或来源。

成品包括原始模型与最终模型、实体表、关系表、原始及最终分层 SVG/PNG/PDF、来源清单、变更记录、边集合差异、导出检查和 `result.json`。SVG 中实体、分组、关系和图例分别位于命名图层，对象 ID 在模型、表格和各格式间一致。

## 输入发现

默认安装位置为 `/skills/weekly-skill`，默认输入为 `/input/case.json` 与 `/input/task.md`，工作目录为 `/app/work`，交付目录为 `/app/output`。脚本不依赖安装目录中的可写状态，也不依赖本机绝对路径。

1. 读取 `case.json` 和 `task.md`，完整保留 `case_id` 与原始 `output_contract`。逐项列出必需格式、编辑范围、禁止改动项、尺寸和命名要求。
2. 读取 `case.json` 指向的实际材料及输入目录中的文字、Markdown、CSV/TSV、JSON、图片和 PDF。图片或 PDF 草图须由具备相应读取能力的 agent 观察；不得把文件存在当作内容已理解。
3. 优先使用 `--model` 指定的规范化模型。自动测试也接受 `case.json` 内的 `schematic` 或 `model` 对象，或 `model_path`。没有模型时，脚本只生成来源清单和失败结果，状态为 `failed`，错误码为 `MODEL_REQUIRED`。
4. 局部编辑来自 `--edit`、`case.json` 的 `edit` 对象或 `edit_path`。编辑操作必须引用稳定 ID；未指定对象不得改写。

## 从材料建立模型

先建立来源定位，再填写 `entities`、`groups`、`relations`。模型结构详见 `references/model_schema.md`，可运行样例见 `examples/minimal_case.json`。

- **实体**：使用稳定 `id`，记录原文标签、类型、可选相对比例 `scale` 和单位 `unit`。每个实体至少有一个来源；来源包含材料路径与页码、图表、行列或行号等定位，短引文仅保留必要片段。
- **分组与包含**：`groups` 用 `parent` 表达嵌套，实体的 `group` 表达归属。`contains` 关系与分组归属必须一致，绘制为分组边界而非额外箭头。
- **并列**：`parallel` 表示同级并列，无方向；不得擅自改成因果或时序。
- **时序**：`sequence` 表示先后顺序，箭头从先发生者指向后发生者。
- **上下游**：`upstream` 与 `downstream` 按材料明示方向记录；`source` 和 `target` 是箭头方向的唯一依据，不能按阅读顺序猜测。
- **因果**：`causal` 仅用于材料明确支持的原因到结果关系；相关性、伴随或流程先后不得自动提升为因果。
- **比例与单位**：`scale` 仅表达材料要求的相对视觉比例，不得由数值大小虚构；`unit` 原样保留。关系强度与实体大小是不同字段。
- **冲突**：保留冲突来源和限定词。无法判定的关系不要进入确定模型；写入结果的不确定性或局限。

建议先写 `/app/work/model.json`，再执行脚本。草图仅表达空间关系时，可将明确的位置或比例写入模型，但仍需来源定位。标签尺寸由布局器按固定节点框和换行处理，不能让一次文字修改重排全部对象。

## 执行顺序

1. 建立材料、契约、编辑范围和禁止改动项检查表，保存到工作目录。
2. 规范化并校验模型：唯一 ID、端点存在、分组无环、包含关系一致、关系类型合法、来源完整、比例和单位类型正确。
3. 无编辑时复制原始模型为最终模型；有编辑时先保留原始快照，再仅应用白名单补丁。
4. 首次布局按递归分组边界排列实体，预留标题、图例、分组标题和关系标签空间。编辑阶段复用原始布局，重算关系路径但不移动未修改实体或分组。
5. 尽早导出原始及最终 SVG，再由同一 SVG 导出 PNG 和 PDF。不得用空白占位图、仅改扩展名或把光栅图嵌入 SVG 冒充分层矢量图。
6. 比较修改前后关系集合，列出新增、删除、端点变化、标签/类型/方向变化和反向关系。检查未修改实体及分组的坐标是否保持一致。
7. 检查 SVG 结构、真实 PNG/PDF、边端点与箭头、路径交叉、对象脱框、文本溢出和小尺寸字号。失败可修复时仅修复受影响部分并复验。
8. 生成实体表、关系表、来源与变更记录以及 `result.json`，核对所有交付路径可打开。

## 最小调用

```bash
python -m pip install -r /skills/weekly-skill/requirements.txt
python /skills/weekly-skill/scripts/run.py \
  --model /app/work/model.json
```

显式局部编辑：

```bash
python /skills/weekly-skill/scripts/run.py \
  --model /app/work/model.json \
  --edit /app/work/edit.json
```

本地重定位测试可覆盖四个路径参数：

```bash
python scripts/run.py \
  --input-dir examples/minimal_input \
  --work-dir checks/work/normal \
  --output-dir checks/output/normal
```

命令退出码：`0` 表示成功或带明确局限的部分完成；`2` 表示输入、模型或导出失败。即使失败也尽量写 `/app/output/result.json`，保留原始 `output_contract`、错误和已完成文件。

## 局部编辑接口

编辑 JSON 的 `operations` 支持：

- `update_entity`：按 `id` 修改 `label`、`unit` 等白名单字段；
- `update_group`：按 `id` 修改 `label`；
- `update_relation`：按 `id` 修改 `source`、`target`、`type`、`label`、`unit`、`weight`；
- `add_relation` / `remove_relation`：按完整对象或稳定 ID 增删关系。

示例见 `examples/minimal_edit.json`。不允许通过编辑操作替换整个模型、批量清除来源或重编号未修改对象。修改关系后仍使用相同 ID；交换端点会作为 `reversed` 明确报告，不会静默接受。

## 失败分支

- 缺少输入：记录 `INPUT_NOT_FOUND`，不生成科学内容。
- 缺少模型：`MODEL_REQUIRED`，要求执行 agent 先从实际材料建立模型。
- 模式或引用错误：`MODEL_INVALID`，列出字段路径，不渲染误导性成品。
- 编辑目标不存在或操作非法：`EDIT_INVALID`，保留原始快照。
- 渲染依赖不可用：`EXPORT_FAILED`，保留可编辑 SVG 和模型，状态为 `partial` 或 `failed`，不得伪造 PNG/PDF。
- 几何或可读性检查失败：保留文件和具体对象 ID，状态为 `partial`；只有实际复核通过才标记 `success`。
- 材料本身冲突或信息不足：在 `limitations` 和 `uncertainties` 中记录，不以脚本推断替代来源。

## 输出与复核

默认输出结构：

```text
/app/output/
  original/model.input.json, model.json, layout.json, entities.csv, relations.csv,
          schematic.svg, schematic.png, schematic.pdf
  final/model.json, layout.json, entities.csv, relations.csv,
        schematic.svg, schematic.png, schematic.pdf
  sources.json
  changes.json
  validation.json
  result.json
```

`result.json` 保留 `case_id` 和 `output_contract` 全字段，并记录状态、主结果、实际文件、来源定位、版本、修改、不确定性、局限和人工确认事项。`changes.json` 包含操作、前后对象、边集合差异、未改对象及回退方法。`validation.json` 包含 SVG 图层、PNG 尺寸与像素、PDF 页数、方向、交叉、脱框、重叠、文字与小尺寸检查。

复核不能只检查文件存在：重新解析 SVG，确认文本和对象 ID 可编辑；读取 PNG 验证非空及尺寸；读取 PDF 验证页面；比较原始与最终布局，确认单处修改未扰动其他对象。无真实对照时，不报告得分、提速百分比或相对增益。


