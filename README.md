# 签约后内部交接流程泳道图（ClawHunt 工单 2225 · S1-BP-011）

招商签约完成后，把会员企业从「招商」交接给「会员经理/前台/运营/财务」的完整泳道图与配套表格。
图、表、断言由同一份 YAML 生成，改口径只改一处。

## 产物

| 文件 | 说明 |
| --- | --- |
| dist/after-sign-handover.drawio | 可编辑源图（drawio / diagrams.net 直接打开） |
| dist/after-sign-handover.png | 位图，3823×1347，150 dpi |
| dist/after-sign-handover.pdf | 矢量印刷版 |
| dist/after-sign-handover.svg | 矢量网页版 |
| dist/after-sign-handover.graph.json | 渲染后的节点/连线坐标，供断言使用 |
| docs/步骤说明表.md | 26 个节点逐一列 输入/输出/时限/状态变化/异常分支 |
| docs/交接单字段清单.md | 17 个字段（含特殊承诺）与校验口径 |
| docs/四方接收检查清单.md | 四方各 6 项，共 24 项 |
| docs/交接单状态枚举表.md | 5 个状态 + 9 条合法迁移 |
| docs/修订记录.md | 需求来源、未并入来源、修订机制 |
| docs/checks/ac-states.log | 42 条断言的机器可复核证据 |

## 目录

    spec/handover-flow.yaml   单一事实源：7 泳道 26 节点 33 连线 17 字段 24 检查项 5 状态
    tools/build_diagram.py    渲染器：同一份几何同时输出 drawio 与 png/pdf/svg
    tools/gen_docs.py         由 spec 生成 docs/*.md
    tools/verify.py           逐条断言验收标准，写 docs/checks/ac-states.log
    tests/test_acceptance.py  28 条 pytest 断言，与 verify.py 互为交叉校验
    dist/                     生成物（勿手改）

## 复跑

    python tools/build_diagram.py   # 重出图（需 matplotlib + PyYAML）
    python tools/gen_docs.py        # 重出四张表
    python tools/verify.py          # 42 条检查，必须 FAIL=0
    python -m pytest -q             # 28 passed

依赖：Python 3.11、PyYAML、matplotlib、Pillow、pytest。中文字体用系统 SimHei。

## 为什么是自研渲染器

本机没有 drawio CLI / graphviz。为保证「drawio 源文件」与「PNG/PDF 成品」是同一张图，
`tools/build_diagram.py` 先算出唯一的几何（泳道、节点坐标、连线折点），
再分别用 ElementTree 写 drawio XML、用 matplotlib 画 png/pdf/svg。
两份产物共用 `build_geometry()` 与 `route()`，不存在「改了一边忘另一边」的情况。

## 图例约定

- 蓝色圆角 = 用户任务（有人操作）；绿色 = 系统任务（工作流引擎自动执行）
- `+` 菱形 = 并行网关（fork 四路并发 / join 四路齐到）
- `×` 菱形 = 排他网关（缺项退回，四路先到先退）
- 双圈 = 边界定时事件（非中断），虚线 = 定时事件与被计时任务的关联
- 「SLA」黄字 = 该节点的时限口径

## 验收对照

| 验收标准 | 断言位置 |
| --- | --- |
| ≥7 条岗位泳道；四方确认并行、缺项退回排他 | tests/test_acceptance.py::test_ac1_* |
| 字段清单 ≥10 且含特殊承诺 | ::test_ac2_* |
| 四方检查清单每方 ≥5 项 | ::test_ac3_* |
| 5 个状态枚举；超时用定时事件且指向招商主管 | ::test_ac4_* |
