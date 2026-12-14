# SUBMISSION

## 好任务

科研示意图的难点不仅是把框和箭头画出来，还在于忠实保留材料中的关系类型、方向、分组层级、相对比例与单位，并让后续局部修改不破坏已经审定的内容。本任务把文字、草图和表格转化为带出处的实体表与关系表，明确区分包含、并列、时序、上下游和因果，避免把左右相邻误作时序、把相关误作因果或把包含关系重复画成箭头。

任务同时覆盖新建与局部编辑。稳定对象 ID 连接来源、模型、CSV、SVG、子图编号和图例；修改前后边集合及未改图层均可复核。该设计面向机制图、实验流程、技术路线等需要反复修订的科研图，而非一次性位图生成。

## 好作品

提交包是自包含的独立 Skill，不读取开发指南、其他题目录或本机私有路径。默认运行接口为 `/skills/weekly-skill/scripts/run.py`，输入、工作和输出分别遵循 `/input`、`/app/work`、`/app/output`。

实现分为五层：

1. `scripts/model.py`：唯一 ID、来源、分组无环、端点、包含一致性、方向和比例校验；白名单局部补丁；前后边集合及反向关系比较。
2. `scripts/layout.py`：递归嵌套分组、固定节点框、字符宽度测量、标签换行、正交路径和碰撞评分；编辑时保留原始坐标及未改关系路径。
3. `scripts/render.py`：背景、分组、关系、实体、图例分层 SVG；中文优先字体栈；由同一 SVG 生成 2 倍像素 PNG 和单页 PDF。
4. `scripts/verify.py`：重开 SVG/PNG/PDF，检查唯一 ID、可编辑文本、箭头端点、交叉、脱框、分组包含、标签碰撞与脱离、文字截断、小尺寸字号、非空白像素和 PDF 页面。
5. `scripts/run.py`：发现实际材料，记录来源哈希和输入检查表，保存原稿与最终稿、实体表、关系表、变更、验证和完整 `result.json`。失败时仍保留 `case_id`、原始 `output_contract`、错误码与局限。
6. scripts/patch_svg.py 按原值及 ID 修改静态 SVG，保留原件并验证逆操作，输出两版 PNG/PDF 及像素差异。依赖 Python 3.10+、系统 Cairo 和 requirements.txt，中文需要 CJK 字体。源自作者授权的 zzu-p2-01-schematic-2 版本 cabef950ff19a31364c9acf9a7a2db1d83b67d6b，本版本地址见 GITHUB_URL.txt。

## 好效果

按 examples/README.md 运行合成示例，再加 --edit examples/minimal_edit.json，对照 changes.json 中 R_REACT 的改名。两次本地执行均为 success。原稿补丁另用单行 Alpha 改 Beta，复查圆形未动，原稿字节一致，重复应用旧值补丁被拒绝。

可复核的接口对照：复制 minimal_input，将 R_REACT 的 type 改为 inhibition，label 改为抑制，weight 设为 1，unit 置空，端点标签改为 A 和 B，并在材料和来源中明确 A 抑制 B。将同一输入交给上述基线和本版 run.py。基线拒绝未知类型 MODEL_INVALID，本版生成可重开的 SVG、PNG、PDF。检查 SVG 的 relation-R_REACT-edge 与图例均引用 arrow-inhibition，标记为横向连线末端的竖杠。此测试只验证接口和符号表达，不证明科学抽取正确性或正式评测增益。图面留白、文字位置、条件限定和数据仍需人工核对。
