#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Evidence generator: assert every acceptance criterion against real artefacts.

Writes docs/checks/ac-states.log with fixed fields:
    AC | 检查项 | 期望 | 实测 | 结论 | 证据
Exit code 0 = all pass, 1 = at least one FAIL.
"""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "handover-flow.yaml"
DIST = ROOT / "dist"
CHECKS = ROOT / "docs" / "checks"
NL = chr(10)

ROWS = []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(ac, item, expected, actual, ok, evidence):
    ROWS.append((ac, item, str(expected), str(actual), "PASS" if ok else "FAIL", evidence))


def main():
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    gpath = DIST / "after-sign-handover.graph.json"
    g = json.loads(gpath.read_text(encoding="utf-8")) if gpath.exists() else {"nodes": {}, "edges": []}
    nodes = {n["id"]: n for n in spec["nodes"]}
    edges = spec["edges"]

    def out_edges(nid):
        return [e for e in edges if e["from"] == nid]

    def in_edges(nid):
        return [e for e in edges if e.get("to") == nid]

    # ---------------- AC1 泳道 + 网关 ----------------
    lanes = spec["lanes"]
    want_lanes = ["sales", "sales_lead", "member_manager", "front_desk", "operations", "finance", "platform"]
    chk("AC1", "岗位泳道数", ">=7", len(lanes), len(lanes) >= 7, "spec/handover-flow.yaml:lanes")
    chk("AC1", "泳道覆盖七岗位", "set==7 岗位", len(set(l["id"] for l in lanes)), set(want_lanes) == set(l["id"] for l in lanes),
        "spec:lanes ids=" + ",".join(l["id"] for l in lanes))
    par = [n for n in spec["nodes"] if n["type"] == "parallel_gateway"]
    exc = [n for n in spec["nodes"] if n["type"] == "exclusive_gateway"]
    chk("AC1", "并行网关数", ">=2", len(par), len(par) >= 2, "spec:nodes type=parallel_gateway")
    chk("AC1", "排他网关数", ">=2", len(exc), len(exc) >= 2, "spec:nodes type=exclusive_gateway")
    fork = [n["id"] for n in par if len(out_edges(n["id"])) == 4]
    join = [n["id"] for n in par if len(in_edges(n["id"])) == 4]
    chk("AC1", "并行 fork 四路分发", "1 个网关 4 条出边", len(fork), len(fork) == 1, "edges from " + ",".join(fork))
    chk("AC1", "并行 join 四路齐到", "1 个网关 4 条入边", len(join), len(join) == 1, "edges to " + ",".join(join))
    merge = [n["id"] for n in exc if len(in_edges(n["id"])) == 4]
    chk("AC1", "排他汇合接四路缺项", "1 个网关 4 条入边", len(merge), len(merge) == 1, "edges to " + ",".join(merge))
    backs = [e for e in edges if e.get("to") == "s_draft" and e["from"] != "t_initiate"]
    chk("AC1", "缺项退回回到草稿", ">=2 条回退边(补字段/退回补充)", len(backs), len(backs) >= 2,
        "edges to s_draft from " + ",".join(e["from"] for e in backs))
    neg = [e for e in edges if e.get("label") and e["label"].startswith("否")]
    chk("AC1", "缺项分支标注否", ">=4 条 否·缺项", len(neg), len(neg) >= 4, "spec:edges label^否")
    # 图上真实呈现
    chk("AC1", "图中节点/边数(渲染后)", "nodes==%d edges==%d" % (len(spec["nodes"]), len(edges)),
        "nodes=%d edges=%d" % (len(g["nodes"]), len(g["edges"])),
        len(g["nodes"]) == len(spec["nodes"]) and len(g["edges"]) == len(edges), "dist/after-sign-handover.graph.json")

    # ---------------- AC2 字段清单 ----------------
    fields = spec["fields"]
    chk("AC2", "字段数", ">=10", len(fields), len(fields) >= 10, "spec:fields")
    ids = [f["id"] for f in fields]
    chk("AC2", "字段ID唯一", "无重复", len(set(ids)) == len(ids), len(set(ids)) == len(ids), "spec:fields ids")
    sp = [f for f in fields if f["id"] == "special_commitment"]
    chk("AC2", "特殊承诺字段存在", "special_commitment required=true", bool(sp) and bool(sp[0].get("required")),
        bool(sp) and bool(sp[0].get("required")), "spec:fields special_commitment")
    full = [f for f in fields if f.get("rule") and f.get("source") and f.get("dtype")]
    chk("AC2", "每个字段有类型/校验/来源", "==%d" % len(fields), len(full), len(full) == len(fields), "spec:fields rule,source,dtype")
    chk("AC2", "必填字段数", ">=8", sum(1 for f in fields if f.get("required")), sum(1 for f in fields if f.get("required")) >= 8,
        "spec:fields required=true")

    # ---------------- AC3 四方检查清单 ----------------
    cl = spec["checklists"]
    chk("AC3", "检查清单方数", "==4", len(cl), len(cl) == 4, "spec:checklists")
    counts = [len(c["items"]) for c in cl]
    chk("AC3", "每方检查项数", "每方>=5", ",".join(str(x) for x in counts), all(x >= 5 for x in counts), "spec:checklists items")
    chk("AC3", "检查项总数", ">=20", sum(counts), sum(counts) >= 20, "spec:checklists items total")
    named = [c for c in cl if c.get("name")]
    chk("AC3", "四方均有岗位名", "==4", len(named), len(named) == 4, "spec:checklists name")
    rule_ok = all(it.get("rule") and it.get("on_fail") for c in cl for it in c["items"])
    chk("AC3", "每项有判定规则与不通过处理", "全部齐备", "齐备" if rule_ok else "缺失", rule_ok, "spec:checklists items rule/on_fail")
    lane_ids = {l["id"] for l in lanes}
    chk("AC3", "四方检查均落在真实泳道", "checklist.id 均在 lanes.id 内", sorted(lane_ids & set(c["id"] for c in cl)),
        set(c["id"] for c in cl) <= lane_ids, "spec:lanes vs checklists")

    # ---------------- AC4 状态枚举 + 超时定时事件 ----------------
    st = spec["statuses"]
    codes = [s["code"] for s in st]
    want = ["draft", "pending", "partially_confirmed", "returned", "completed"]
    chk("AC4", "状态枚举数", "==5", len(st), len(st) == 5, "spec:statuses")
    chk("AC4", "状态取值", "==" + ",".join(want), ",".join(sorted(codes)), sorted(codes) == sorted(want), "spec:statuses code")
    nfull = len([s for s in st if s.get("name") and s.get("enter") and s.get("leave") and s.get("actions")])
    chk("AC4", "状态项字段完整", "每项有 name/enter/leave/actions 共 5", nfull, nfull == 5, "spec:statuses")
    trs = spec["transitions"]
    legal = all(t["from"] in codes and t["to"] in codes for t in trs)
    chk("AC4", "迁移两端均在枚举内", "全部合法", "合法" if legal else "越界", legal, "spec:transitions")
    timers = [n for n in spec["nodes"] if n["type"] == "boundary_timer"]
    chk("AC4", "边界定时事件数", ">=1", len(timers), len(timers) >= 1, "spec:nodes type=boundary_timer")
    t = timers[0] if timers else {}
    chk("AC4", "定时事件挂在确认任务上", "attached_to==4 个确认任务", len(t.get("attached_to", [])), len(t.get("attached_to", [])) == 4,
        "spec:nodes " + t.get("id", "?"))
    attached_ok = all(a in nodes and nodes[a]["type"] == "user_task" for a in t.get("attached_to", []))
    chk("AC4", "被挂节点均为用户任务", "4/4", "4/4" if attached_ok else "否", attached_ok, "spec:nodes attached_to")
    tmo = [e for e in edges if e.get("from") == t.get("id")]
    tgt = nodes.get(tmo[0]["to"], {}) if tmo else {}
    chk("AC4", "超时指向招商主管", "target.lane==sales_lead", tgt.get("lane"), bool(tmo) and tgt.get("lane") == "sales_lead",
        "edges " + (t.get("id", "?") + "->" + tmo[0]["to"] if tmo else "none"))
    nonint = "非中断" in (t.get("note") or "") or "非中断" in (t.get("branch") or "")
    chk("AC4", "超时是非中断分支(不改状态)", "note 含 非中断", "含" if nonint else "未标注", nonint, "spec:nodes note")
    pa = [e for e in edges if e.get("kind") == "association"]
    chk("AC4", "定时器与任务用关联线相连", ">=1 条 dashed", len(pa), len(pa) >= 1, "spec:edges kind=association")

    # ---------------- 产物存在性与可解析 ----------------
    png = DIST / "after-sign-handover.png"
    pdf = DIST / "after-sign-handover.pdf"
    drawio = DIST / "after-sign-handover.drawio"
    for f in (png, pdf, drawio):
        chk("ART", "产物存在 " + f.name, ">0 字节", f.stat().st_size if f.exists() else 0,
            f.exists() and f.stat().st_size > 0, "dist/" + f.name)
    if png.exists():
        from PIL import Image
        im = Image.open(png)
        chk("ART", "PNG 像素尺寸", "宽>=2400 高>=1000", "%dx%d" % im.size, im.size[0] >= 2400 and im.size[1] >= 1000, "dist/after-sign-handover.png")
    if drawio.exists():
        tree = ET.parse(str(drawio))
        cells = list(tree.getroot().iter("mxCell"))
        vs = [c for c in cells if c.get("vertex") == "1"]
        es = [c for c in cells if c.get("edge") == "1"]
        chk("ART", "drawio 可解析且含全部节点", "vertex>=%d" % (len(spec["nodes"]) + len(lanes)), len(vs),
            len(vs) >= len(spec["nodes"]) + len(lanes), "dist/after-sign-handover.drawio")
        chk("ART", "drawio 含全部连线", "edge>=%d" % len(edges), len(es), len(es) >= len(edges), "dist/after-sign-handover.drawio")
    docs = {"步骤说明表.md": len(spec["nodes"]) + 2, "交接单字段清单.md": len(spec["fields"]), "四方接收检查清单.md": 30,
            "交接单状态枚举表.md": 12, "修订记录.md": 7}
    for name, min_rows in docs.items():
        p = ROOT / "docs" / name
        n = len([l for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("|")]) if p.exists() else 0
        chk("DOC", "文档表格行数 " + name, ">=%d" % min_rows, n, n >= min_rows, "docs/" + name)

    # ---------------- 输出 ----------------
    CHECKS.mkdir(parents=True, exist_ok=True)
    width = [4, 26, 34, 34]
    lines = ["# AC 证据日志（python tools/verify.py 生成，勿手改）",
             "# 生成时间由 git 提交号与文件大小固定；本文件为机器可复核证据", ""]
    head = ["AC", "检查项", "期望", "实测", "结论", "证据"]
    lines.append(" | ".join(head))
    lines.append(" | ".join(["---"] * len(head)))
    for r in ROWS:
        lines.append(" | ".join(r))
    fails = [r for r in ROWS if r[4] == "FAIL"]
    lines += ["", "TOTAL=%d PASS=%d FAIL=%d" % (len(ROWS), len(ROWS) - len(fails), len(fails))]
    CHECKS.mkdir(parents=True, exist_ok=True)
    (CHECKS / "ac-states.log").write_text(NL.join(lines) + NL, encoding="utf-8", newline=NL)
    print(NL.join(lines))
    print("verify: %d checks, %d failed -> docs/checks/ac-states.log" % (len(ROWS), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
