# 最小调用示例

以下对象均为合成示例，不对应正式赛题或真实研究结论。

在本说明所在包的根目录执行：

```bash
python -m pip install -r requirements.txt
python scripts/run.py \
  --input-dir examples/minimal_input \
  --work-dir /tmp/schematic-work \
  --output-dir /tmp/schematic-output
```

若平台 Windows 环境没有 `/tmp`，换成可写的本地临时目录。最小输入内嵌模型；正式运行时通常由执行 agent 读取实际材料并显式传入：

```bash
python scripts/run.py \
  --model /app/work/model.json \
  --edit examples/minimal_edit.json
```

预期 `final/` 包含 `model.json`、`layout.json`、`entities.csv`、`relations.csv`、`schematic.svg`、`schematic.png`、`schematic.pdf`；`original/` 保留修改前对应模型与图；根目录另有 `sources.json`、`changes.json`、`validation.json` 和 `result.json`。若使用编辑示例，`changes.json` 只列 `R_REACT` 的字段变化，其他实体、分组和关系的坐标及 SVG 子树保持不变。实际状态以重新打开文件后的 `validation.json` 为准。
