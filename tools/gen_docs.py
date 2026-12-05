#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Generate the written deliverables from spec/handover-flow.yaml.

Usage:  python tools/gen_docs.py
Output: docs/*.md   (deterministic: same spec -> byte-identical docs)
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "handover-flow.yaml"
DOCS = ROOT / "docs"
NL = chr(10)

TYPE_CN = {
    "start_event": "开始事件",
    "end_event": "结束事件",
    "user_task": "用户任务",
    "system_task": "系统任务",
    "service_task": "系统任务",
    "exclusive_gateway": "排他网关",
    "parallel_gateway": "并行网关",
    "timer_event": "定时事件",
    "boundary_timer": "边界定时事件",
}


def esc(s):
    if s is None:
        return ""
    return str(s).replace("|", chr(92) + "|").replace(NL, " ")


def load():
    return yaml.safe_load(SPEC.read_text(encoding="utf-8"))


def write(name, body):
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / name).write_text(body, encoding="utf-8", newline=NL)
    print("  docs/%s  %d chars" % (name, len(body)))


def header(spec, title, extra=""):
    m = spec["meta"]
    line = "> 工单 %s · %s · %s 　数据源 spec/handover-flow.yaml（单一事实源）　再生成 python tools/gen_docs.py"
    out = ["# " + title, "", line % (m["order_id"], m["code"], m["version"]), ""]
    if extra:
        out += [extra, ""]
    return NL.join(out)


def main():
    spec = load()
    lanes = spec["lanes"]
    lane_ix = {l["id"]: i for i, l in enumerate(lanes)}
    nodes = spec["nodes"]
    nchk = sum(len(c["items"]) for c in spec["checklists"])
    print("gen_docs: %d lanes, %d nodes, %d edges, %d fields, %d checks, %d statuses" % (
        len(lanes), len(nodes), len(spec["edges"]), len(spec["fields"]), nchk, len(spec["statuses"])))

    srt = sorted(nodes, key=lambda n: (n["col"], lane_ix[n["lane"]]))
    rows = ["| 步骤 | 节点ID | 类型 | 泳道（岗位） | 动作/判定 | 输入 | 输出 | 时限 | 状态变化 | 异常与超时分支 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, n in enumerate(srt, 1):
        ln = lanes[lane_ix[n["lane"]]]
        rows.append("| S%02d | %s | %s | %s（%s） | %s | %s | %s | %s | %s | %s |" % (
            i, n["id"], TYPE_CN.get(n["type"], n["type"]), esc(ln["name"]), esc(ln["actor"]),
            esc(n.get("label")), esc(n.get("input", "-")), esc(n.get("output", "-")),
            esc(n.get("sla", "-")), esc(n.get("state", "-")), esc(n.get("branch", "-"))))
    tips = ["## 读表说明", "",
            "- 步骤按 列 再 泳道 排序，与 dist/after-sign-handover.png 中从左到右的流向一致，S 编号即图上节点顺序。",
            "- 时限里的 1 个工作日按 8 小时工作日计、节假日顺延（见 meta.working_day）。",
            "- 输入/输出是交接单在该节点必须齐备的数据面；任一为空即触发退回分支，不是文案描述。",
            "- 网关只判定不产数据：排他（缺项退回）、并行（四路并发、四路齐到）。",
            "", "## 步骤表", ""]
    body = header(spec, "签约后交接流程 · 步骤说明表",
                  "起点 %s 　终点 %s" % (spec["meta"]["start_event"], spec["meta"]["end_state"]))
    body += NL + NL.join(tips) + NL + NL.join(rows) + NL
    body += NL + "## 关键路径" + NL * 2
    body += "招商发起（24 小时内）→ 平台生成并校验 → 四岗位并行确认（各 1 个工作日内）→ 四路齐到 → "
    body += "记录完成时间 → 主责人切换 → 入驻前 3 天提醒 → 结束。" + NL * 2
    body += "任一岗位判定缺项即走退回分支（排他），四路不必等齐、先到先退；超时走边界定时事件，"
    body += "只提醒招商主管并落记录，不改变交接单状态、不阻塞流程。" + NL
    write("步骤说明表.md", body)

    rows = ["| # | 字段ID | 字段名 | 必填 | 数据类型 | 校验/口径 | 数据来源 |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, f in enumerate(spec["fields"], 1):
        rows.append("| F%02d | %s | %s | %s | %s | %s | %s |" % (
            i, f["id"], esc(f["name"]), "是" if f.get("required") else "否",
            esc(f.get("dtype", "")), esc(f.get("rule", "")), esc(f.get("source", ""))))
    nreq = sum(1 for f in spec["fields"] if f.get("required"))
    note = ["## 说明", "",
            "- 共 %d 个字段，必填 %d 个；special_commitment 为特殊承诺字段，" % (len(spec["fields"]), nreq),
            "  招商发起时必须把口头承诺落成可执行记录（承诺人、承诺内容、兑现日期、凭证），",
            "  会员经理按同一份记录逐条对账，不允许只写 已沟通。",
            "- 必填项缺任意一个，平台校验不通过，交接单停留在草稿态并退回招商补齐（图上 gw_fields 分支）。",
            "- 字段口径与合同、CRM 一致；改口径必须同版本改本表与 spec，不能只改前端标签。", ""]
    body = header(spec, "签约后交接单 · 字段清单") + NL + NL.join(note) + NL + NL.join(rows) + NL
    write("交接单字段清单.md", body)

    parts = ["## 使用规则", "",
             "- 四个接收方各自独立判定，任一方判定缺项即触发退回，不要求四方同时判定。",
             "- 每项只有 通过 / 缺项 两种结论，没有中间态；判定必须留证据（截图、字段快照或系统记录）。",
             "- 全部通过后由系统记录完成时间并切换主责人，招商转为只读。", ""]
    for c in spec["checklists"]:
        parts += ["### %s（%d 项）" % (c["name"], len(c["items"])), "",
                  "| # | 检查项 | 判定规则 | 不通过时的处理 |", "| --- | --- | --- | --- |"]
        for i, it in enumerate(c["items"], 1):
            parts.append("| %s-%02d | %s | %s | %s |" % (c["id"][:2].upper(), i, esc(it["item"]),
                                                        esc(it["rule"]), esc(it["on_fail"])))
        parts.append("")
    body = header(spec, "签约后交接 · 四方接收检查清单") + NL + NL.join(parts) + NL
    write("四方接收检查清单.md", body)

    rows = ["| # | 枚举值 | 状态名 | 含义 | 进入条件 | 离开条件 | 可用操作 | 通知规则 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, s in enumerate(spec["statuses"], 1):
        rows.append("| ST%02d | %s | %s | %s | %s | %s | %s | %s |" % (
            i, s["code"], esc(s["name"]), esc(s.get("meaning", "")), esc(s.get("enter", "")),
            esc(s.get("leave", "")), esc("、".join(s.get("actions", []))), esc(s.get("notify", "-"))))
    trs = ["| # | 从 | 到 | 触发 | 执行方 |", "| --- | --- | --- | --- | --- |"]
    for i, t in enumerate(spec["transitions"], 1):
        trs.append("| T%02d | %s | %s | %s | %s |" % (i, t["from"], t["to"], esc(t["trigger"]), esc(t["actor"])))
    note = ["## 说明", "",
            "- 状态机只有这 %d 个合法取值，不存在 超时中、催办中 这样的中间态。" % len(spec["statuses"]),
            "- 确认超时是非中断边界事件：只发提醒给招商主管并写记录，状态不变、计时继续，",
            "  所以超时不出现在状态枚举里（否则会出现永远回不去的悬挂态）。",
            "- 非法迁移一律拒绝：例如 completed 不可回 pending，只能另起一张新交接单。", ""]
    body = header(spec, "交接单 · 状态枚举表") + NL + NL.join(note) + NL + NL.join(rows)
    body += NL * 2 + "## 合法迁移（%d 条）" % len(spec["transitions"]) + NL * 2 + NL.join(trs) + NL
    write("交接单状态枚举表.md", body)

    srcs = ["| # | 来源 | 类型 | 是否已并入 | 说明 |", "| --- | --- | --- | --- | --- |"]
    for i, s in enumerate(spec["meta"]["revision_sources"], 1):
        srcs.append("| R%02d | %s | %s | %s | %s |" % (i, esc(s["ref"]), esc(s["kind"]),
                                                      "是" if s.get("applied") else "否", esc(s.get("note", ""))))
    mech = ["## 修订机制", "",
            "1. 只改 spec/handover-flow.yaml，不改 dist/ 下的任何产物（图与文档都是生成物）。",
            "2. python tools/build_diagram.py 重出图，python tools/gen_docs.py 重出四张表。",
            "3. python tools/verify.py 重出 docs/checks/ac-states.log，pytest -q 必须全绿。",
            "4. 版本号在 meta.version 同步递增并在下表追加一行；未并入的来源保持 applied: false，",
            "   不允许口头改稿而不改图——图、表、断言由同一次生成保证一致。", "",
            "## 版本记录", "",
            "| 版本 | 日期 | 变更 | 变更人 |", "| --- | --- | --- | --- |",
            "| v1.0 | 2026-12-05 | 首版：%d 泳道 %d 节点，字段 %d 项、检查清单 %d 项、状态 %d 个 | AsterCode |" % (
                len(lanes), len(nodes), len(spec["fields"]), nchk, len(spec["statuses"])), ""]
    body = header(spec, "交接流程泳道图 · 修订记录与来源") + NL
    body += NL.join(["## 需求来源", ""]) + NL
    body += NL.join(srcs) + NL * 2 + NL.join(mech)
    write("修订记录.md", body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
