# 规范化模型约定

模型是 UTF-8 JSON。脚本保留未知注释字段，但科学对象必须遵守以下结构。完整可运行输入见 `examples/minimal_case.json`。

## 根字段

- `title`：非空图题。
- `canvas`：可选，`width`、`height` 为 640–4000 px；这是最小画布，内容需要更多空间时自动扩展。
- `groups`、`entities`、`relations`：数组；实体至少一个。
- `uncertainties`：可选数组，原样进入 `result.json`。

所有对象 ID 匹配 `[A-Za-z][A-Za-z0-9_.-]{0,63}`，跨分组、实体和关系全局唯一。ID 一旦建立，标签编辑和关系编辑均不改变 ID。

## 来源

每个分组、实体和关系均含非空 `sources`：

```json
{
  "locator": "materials/methods.md#L8-L12",
  "quote": "仅保留支撑该对象的必要原文"
}
```

`locator` 应能定位到实际材料，可使用 PDF 页码、图号、表号、CSV 行列、Markdown 行号或草图区域。`quote` 可选，最长保留 500 字符。草图可写 `materials/draft.png#region=upper-left`；这表示定位方式，不代表脚本自动识别图像。

## 分组与子图

```json
{
  "id": "G_ASSAY",
  "label": "测定阶段",
  "panel": "a",
  "parent": null,
  "columns": 2,
  "sources": [{"locator": "materials/draft.png#region=a"}]
}
```

`parent` 指向另一分组或为空，不允许成环。非空 `panel` 在同一图中应唯一。`columns` 可选，为 1–6 的布局提示。`panel` 是可选子图编号，在 SVG 中使用 `panel-G_ASSAY`，与分组 `group-G_ASSAY` 共用同一稳定对象 ID 后缀。

实体的 `group` 指向直接分组。每个 `contains` 关系的 `source` 是分组，`target` 是实体或子分组，并且必须与 `group` / `parent` 一致。包含关系由边界表达，不另画箭头。

## 实体

```json
{
  "id": "E_SAMPLE",
  "label": "待测样品",
  "kind": "input",
  "group": "G_ASSAY",
  "scale": 1.0,
  "unit": "20 μL",
  "sources": [{"locator": "materials/table.csv#row=3"}]
}
```

`kind` 建议使用 `input`、`process`、`state`、`output`、`actor`、`evidence` 或 `other`；自定义 kind 也会进入稳定图例。`scale` 为 0.6–2.5，仅表达材料明确要求的相对视觉比例，默认 1.0。`unit` 原样显示并写入实体表，不参与未经要求的换算。

## 关系

```json
{
  "id": "R_CONVERT",
  "source": "E_SAMPLE",
  "target": "E_SIGNAL",
  "type": "sequence",
  "label": "显色",
  "weight": 15,
  "unit": "min",
  "sources": [{"locator": "materials/table.csv#row=4,col=duration"}]
}
```

| type | 语义 | 绘制 |
|---|---|---|
| `contains` | 分组包含实体或子分组 | 分组边界 |
| `parallel` | 同级并列，无方向 | 灰色虚线，无箭头 |
| `sequence` | 先到后的时序 | 蓝色箭头 |
| `upstream` | 上游指向下游的材料指定关系 | 绿色箭头 |
| `downstream` | 材料明确采用下游表述的关系 | 青色箭头 |
| inhibition | 抑制者到受抑制对象 | 红色 T 端 |
| activation | 激活者到被激活对象 | 绿色箭头 |
| `causal` | 明确支持的原因到结果 | 橙色箭头 |

`source`、`target` 是方向依据；脚本派生 `direction=source_to_target`，`parallel` 为 `none`，`contains` 为 `hierarchy`。若输入显式 `direction` 与类型不一致，校验失败。`weight` 为正数，默认 1.0；`unit` 原样保留。关系权重不改变实体大小。

## 局部编辑

`update_entity` 只允许 `label`、`unit`；`update_group` 只允许 `label`；`update_relation` 允许 `source`、`target`、`type`、`label`、`unit`、`weight`。`add_relation` 需要完整且带来源的新关系，`remove_relation` 按 ID 删除。所有修改后重新执行整模型校验。

编辑后复用原始实体和分组坐标，未改关系的 SVG 子树也保持不变。交换有向关系端点会在边差异中标记 `reversed`，不会自动改回。
