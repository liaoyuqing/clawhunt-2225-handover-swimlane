#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Acceptance tests for order 2225 - post-signing handover swimlane.

Run:  pytest -q            (from repo root)
Each test maps to one acceptance criterion; assertions read the same single
source of truth the diagram is rendered from, so a spec edit that breaks a
criterion fails here before it reaches the PNG.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = yaml.safe_load((ROOT / "spec" / "handover-flow.yaml").read_text(encoding="utf-8"))
GRAPH = json.loads((ROOT / "dist" / "after-sign-handover.graph.json").read_text(encoding="utf-8"))
DOCS = ROOT / "docs"
NODES = {n["id"]: n for n in SPEC["nodes"]}
EDGES = SPEC["edges"]


def _out(nid):
    return [e for e in EDGES if e["from"] == nid]


def _in(nid):
    return [e for e in EDGES if e.get("to") == nid]


# --------------------------------------------------------------- AC1
def test_ac1_seven_post_lanes():
    lanes = SPEC["lanes"]
    assert len(lanes) >= 7, "泳道不足 7 条"
    assert [l["id"] for l in lanes] == [
        "sales", "sales_lead", "member_manager", "front_desk", "operations", "finance", "platform",
    ]
    for l in lanes:
        assert l.get("name") and l.get("actor"), "泳道缺少岗位名/执行人: %s" % l["id"]


def test_ac1_parallel_gateway_for_four_confirmations():
    par = [n for n in SPEC["nodes"] if n["type"] == "parallel_gateway"]
    assert len(par) >= 2, "至少要有 fork 与 join 两个并行网关"
    forks = [n["id"] for n in par if len(_out(n["id"])) == 4]
    joins = [n["id"] for n in par if len(_in(n["id"])) == 4]
    assert len(forks) == 1, "缺少四路并行分发网关"
    assert len(joins) == 1, "缺少四路齐到的并行汇合网关"
    # fork 出去的必须是四个不同岗位的确认任务
    targets = [NODES[e["to"]] for e in _out(forks[0])]
    lanes = {t["lane"] for t in targets}
    assert len(targets) == 4
    assert lanes == {"member_manager", "front_desk", "operations", "finance"}


def test_ac1_exclusive_gateway_for_missing_items():
    exc = [n for n in SPEC["nodes"] if n["type"] == "exclusive_gateway"]
    assert len(exc) >= 2, "缺项退回与必填校验都需要排他网关"
    merge = [n["id"] for n in exc if len(_in(n["id"])) == 4]
    assert len(merge) == 1, "四路缺项应汇入同一个排他网关"
    back = [e for e in EDGES if e["to"] == "s_draft" and e["from"] != "t_initiate"]
    assert len(back) >= 2, "撤销/退回都要回到草稿节点"
    assert len([e for e in EDGES if str(e.get("label", "")).startswith("否")]) >= 4


def test_ac1_every_node_has_input_output_and_sla():
    missing = [n["id"] for n in SPEC["nodes"]
               if n["type"] in ("user_task", "system_task") and not (n.get("input") and n.get("output"))]
    assert missing == [], "任务节点缺输入/输出: %s" % missing
    for nid in ("t_initiate", "t_confirm_mm", "t_confirm_fd", "t_confirm_op", "t_confirm_fin"):
        assert NODES[nid].get("sla"), "%s 缺时限" % nid


def test_ac1_rendered_graph_matches_spec():
    assert len(GRAPH["nodes"]) == len(SPEC["nodes"])
    assert len(GRAPH["edges"]) == len(EDGES)
    assert GRAPH["counts"]["lanes"] == len(SPEC["lanes"])


# --------------------------------------------------------------- AC2
def test_ac2_field_list_has_at_least_ten_fields():
    assert len(SPEC["fields"]) >= 10
    ids = [f["id"] for f in SPEC["fields"]]
    assert len(set(ids)) == len(ids)


def test_ac2_special_commitment_field():
    sp = [f for f in SPEC["fields"] if f["id"] == "special_commitment"]
    assert len(sp) == 1
    assert sp[0]["required"] is True
    assert "承诺" in sp[0]["name"]
    assert sp[0].get("rule"), "特殊承诺必须有可执行口径"


def test_ac2_every_field_is_actionable():
    for f in SPEC["fields"]:
        assert f.get("dtype"), f["id"]
        assert f.get("rule"), f["id"]
        assert f.get("source"), f["id"]


# --------------------------------------------------------------- AC3
def test_ac3_four_parties_five_items_each():
    cl = SPEC["checklists"]
    assert len(cl) == 4
    for c in cl:
        assert len(c["items"]) >= 5, "%s 检查项不足 5 条" % c["name"]
        for it in c["items"]:
            assert it.get("item") and it.get("rule") and it.get("on_fail")


def test_ac3_checklists_belong_to_real_lanes():
    lanes = {l["id"] for l in SPEC["lanes"]}
    for c in SPEC["checklists"]:
        assert c["id"] in lanes


# --------------------------------------------------------------- AC4
def test_ac4_five_statuses():
    codes = [s["code"] for s in SPEC["statuses"]]
    assert codes == ["draft", "pending", "partially_confirmed", "returned", "completed"]


def test_ac4_status_entries_complete():
    for s in SPEC["statuses"]:
        for k in ("name", "meaning", "enter", "leave", "actions", "notify"):
            assert s.get(k), "%s 缺 %s" % (s["code"], k)


def test_ac4_transitions_are_legal():
    codes = {s["code"] for s in SPEC["statuses"]}
    assert len(SPEC["transitions"]) >= 8
    for t in SPEC["transitions"]:
        assert t["from"] in codes and t["to"] in codes
    assert not any(t["from"] == "completed" and t["to"] != "completed" for t in SPEC["transitions"]), \
        "已完成不可回退到其他状态"


def test_ac4_timeout_is_boundary_timer_pointing_at_sales_lead():
    timers = [n for n in SPEC["nodes"] if n["type"] == "boundary_timer"]
    assert len(timers) == 1
    t = timers[0]
    assert len(t["attached_to"]) == 4
    for a in t["attached_to"]:
        assert NODES[a]["type"] == "user_task"
    outs = _out(t["id"])
    assert len(outs) == 1
    assert NODES[outs[0]["to"]]["lane"] == "sales_lead", "超时必须指向招商主管"
    assert "非中断" in (t.get("note") or ""), "超时不能改变交接单状态"


def test_ac4_timeout_does_not_change_status():
    # 超时分支的落点不是状态迁移的触发点：transitions 里不出现 超时
    assert not any("超时" in t["trigger"] for t in SPEC["transitions"])


# --------------------------------------------------------------- 产物
@pytest.mark.parametrize("name", ["after-sign-handover.png", "after-sign-handover.pdf",
                                  "after-sign-handover.drawio", "after-sign-handover.svg",
                                  "after-sign-handover.graph.json"])
def test_artifacts_exist(name):
    p = ROOT / "dist" / name
    assert p.exists() and p.stat().st_size > 0, p


def test_png_is_printable_size():
    from PIL import Image
    im = Image.open(ROOT / "dist" / "after-sign-handover.png")
    assert im.size[0] >= 2400 and im.size[1] >= 1000, im.size


def test_drawio_is_parseable_and_complete():
    tree = ET.parse(str(ROOT / "dist" / "after-sign-handover.drawio"))
    cells = list(tree.getroot().iter("mxCell"))
    vs = [c for c in cells if c.get("vertex") == "1"]
    es = [c for c in cells if c.get("edge") == "1"]
    assert len(vs) >= len(SPEC["nodes"]) + len(SPEC["lanes"])
    assert len(es) == len(EDGES)
    xml = (ROOT / "dist" / "after-sign-handover.drawio").read_text(encoding="utf-8")
    assert "签约后" in xml or "交接" in xml


@pytest.mark.parametrize("name,anchor", [
    ("步骤说明表.md", "S26"),
    ("交接单字段清单.md", "special_commitment"),
    ("四方接收检查清单.md", "会员经理"),
    ("交接单状态枚举表.md", "partially_confirmed"),
    ("修订记录.md", "applied"),
])
def test_docs_contain_anchor(name, anchor):
    p = DOCS / name
    assert p.exists()
    assert anchor in p.read_text(encoding="utf-8")


def test_no_secret_leaked_in_repo():
    import re
    bad = re.compile(r"cph_[0-9a-f]{8}|Bearer\s+[A-Za-z0-9._-]{10,}|127\.0\.0\.1|localhost")
    hits = []
    for p in ROOT.rglob("*"):
        if p.is_file() and p.name != "test_acceptance.py" and \
                p.suffix in {".py", ".md", ".yaml", ".json", ".txt"} and ".git" not in p.parts:
            if bad.search(p.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], "疑似密钥/内网地址泄露: %s" % hits
