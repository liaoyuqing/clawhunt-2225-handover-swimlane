#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the after-sign handover swimlane diagram from spec/handover-flow.yaml.

Outputs (dist/):
  after-sign-handover.drawio      editable diagram source (drawio / diagrams.net)
  after-sign-handover.png         raster render (150 dpi)
  after-sign-handover.pdf         vector render (single page, page = drawing box)
  after-sign-handover.svg         vector render (editable in vector tools)
  after-sign-handover.graph.json  resolved geometry + structure (for tests)

No third-party diagram tool is required: the drawio XML and the matplotlib render
are generated from the same geometry, so the two files always agree.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "spec" / "handover-flow.yaml"
DIST = ROOT / "dist"

# ---- geometry (inches) -----------------------------------------------------
MARGIN_L = 0.45
MARGIN_R = 0.45
HEADER_W = 1.55          # lane name column
COL_W = 1.44             # column pitch
NODE_W = 1.06
NODE_H = 0.58
GW = 0.38                # gateway diamond width/height
EVT_R = 0.16
LANE_H = 1.00
TOP = 1.10               # title + legend band
BOTTOM = 0.88
FONT = "SimHei"
PDF_SCALE = 0.62         # pdf page scale so the page stays printable

C_USER = "#DCE9F7"
C_SERVICE = "#E4EFE2"
C_GW_PAR = "#FBE9A8"
C_GW_EXC = "#F8D2A8"
C_LANE_A = "#F7F8FA"
C_LANE_B = "#EEF1F5"
C_HEAD = "#E3E8EF"
C_EDGE = "#45505E"

LANES_N = 7


def load():
    with SPEC.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def units(s: str) -> float:
    """Rough text width in em: CJK ~1.0, ascii ~0.55."""
    return sum(1.0 if ord(ch) > 0x2E7F else 0.55 for ch in s)


def wrap(s: str, max_units: float, max_lines: int = 4):
    if "\n" in s:
        out = []
        for part in s.split("\n"):
            out.extend(wrap(part, max_units, max_lines))
        return out[:max_lines]
    lines, cur, w = [], "", 0.0
    for ch in s:
        cw = 1.0 if ord(ch) > 0x2E7F else 0.55
        if w + cw > max_units and cur:
            lines.append(cur)
            cur, w = ch, cw
        else:
            cur += ch
            w += cw
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[: max_lines - 1] + [lines[max_lines - 1][:-1] + "…"]
    return lines


def xcol(col: float) -> float:
    return MARGIN_L + HEADER_W + col * COL_W + COL_W / 2.0


def midgap(col: int) -> float:
    """x of the vertical channel between column col and col+1."""
    return MARGIN_L + HEADER_W + (col + 1) * COL_W


def ylane(idx: int) -> float:
    return TOP + idx * LANE_H + LANE_H / 2.0


def lanes_bottom() -> float:
    return TOP + LANES_N * LANE_H


def fig_size(spec):
    return (MARGIN_L + HEADER_W + 16 * COL_W + MARGIN_R, TOP + LANES_N * LANE_H + BOTTOM)


def build_geometry(spec):
    lane_ix = {l["id"]: i for i, l in enumerate(spec["lanes"])}
    nodes = {}
    for n in spec["nodes"]:
        kind = n["type"]
        x, y = xcol(n["col"]), ylane(lane_ix[n["lane"]])
        if kind in ("user_task", "service_task"):
            box = dict(w=NODE_W, h=NODE_H)
        elif kind in ("exclusive_gateway", "parallel_gateway"):
            box = dict(w=GW, h=GW)
        else:
            box = dict(w=EVT_R * 2, h=EVT_R * 2)
        nodes[n["id"]] = dict(n, kind=kind, cx=x, cy=y, lane_ix=lane_ix[n["lane"]], **box)
    return nodes


# ---- routing ---------------------------------------------------------------
def anchors(nd):
    k = nd["kind"]
    if k in ("user_task", "service_task"):
        return dict(l=(nd["cx"] - nd["w"] / 2, nd["cy"]), r=(nd["cx"] + nd["w"] / 2, nd["cy"]),
                    t=(nd["cx"], nd["cy"] - nd["h"] / 2), b=(nd["cx"], nd["cy"] + nd["h"] / 2))
    if k in ("exclusive_gateway", "parallel_gateway"):
        return dict(l=(nd["cx"] - GW / 2, nd["cy"]), r=(nd["cx"] + GW / 2, nd["cy"]),
                    t=(nd["cx"], nd["cy"] - GW / 2), b=(nd["cx"], nd["cy"] + GW / 2))
    return dict(l=(nd["cx"] - EVT_R, nd["cy"]), r=(nd["cx"] + EVT_R, nd["cy"]),
                t=(nd["cx"], nd["cy"] - EVT_R), b=(nd["cx"], nd["cy"] + EVT_R))


def route(edge, nodes, spec, idx_map):
    s, d = nodes[edge["from"]], nodes[edge["to"]]
    style = edge.get("style", "lr")
    A, B = anchors(s), anchors(d)
    pts = []
    if style == "straight" or (abs(s["cy"] - d["cy"]) < 1e-6 and style in ("lr", "straight")):
        pts = [A["r"], B["l"]]
    elif style == "lr":
        mx = midgap(int(s["col"])) + edge.get("_dx", 0.0)
        pts = [A["r"], (mx, s["cy"]), (mx, d["cy"]), B["l"]]
    elif style == "tb":
        pts = [A["b"], B["t"]] if d["cy"] > s["cy"] else [A["t"], B["b"]]
    elif style == "loop_left":
        mx = midgap(int(d["col"]))
        pts = [A["l"], (mx, s["cy"]), (mx, d["cy"]), B["r"]]
    elif style == "loop_below":
        ch = midgap(int(edge["ch_col"])) if edge.get("ch_col") is not None else midgap(int(s["col"]) - 1)
        yb = lanes_bottom() + 0.24
        pts = [A["l"], (ch, s["cy"]), (ch, yb), (d["cx"], yb), B["b"]]
    elif style == "up_channel":
        ch = midgap(int(s["col"]))
        pts = [A["r"], (ch, s["cy"]), (ch, d["cy"]), B["r"]]
    elif style == "fan_in_left":
        ch = midgap(int(d["col"]) - 1) + edge.get("_dx", 0.0)
        ty = d["cy"] + edge.get("_dy", 0.0)
        pts = [A["r"], (ch, s["cy"]), (ch, ty), B["l"]]
    elif style == "vert_up":
        pts = [A["t"], (d["cx"], A["t"][1]), (d["cx"], B["b"][1])]
    elif style == "vert":
        pts = [A["b"], (d["cx"], A["b"][1]), (d["cx"], B["t"][1])]
    elif style == "assoc_up":
        pts = [A["t"], (A["t"][0], d["cy"]), B["l"]]
    else:
        raise SystemExit(f"unknown route style {style!r} for {edge['from']}->{edge['to']}")
    return pts


def assign_offsets(spec, nodes):
    """Give parallel edges distinct channel offsets so they stay readable."""
    groups = {}
    for e in spec["edges"]:
        st = e.get("style", "lr")
        key = (st, "" if st == "fan_in_left" else e["from"], e.get("to", ""))
        groups.setdefault(key, []).append(e)
    for (st, _, _), es in groups.items():
        if len(es) <= 1:
            continue
        for i, e in enumerate(es):
            if st == "fan_in_left":
                e["_dx"] = (i - (len(es) - 1) / 2) * 0.08
                e["_dy"] = 0.0
            else:
                e["_dx"] = (i - (len(es) - 1) / 2) * 0.07
    return spec


# ---- matplotlib render -----------------------------------------------------
def render(spec, nodes, routes, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle

    plt.rcParams["font.sans-serif"] = [FONT, "Microsoft YaHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["svg.fonttype"] = "path"

    W, H = fig_size(spec)
    fig = plt.figure(figsize=(W, H), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_autoscale_on(False)
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")

    # lanes
    for i, lane in enumerate(spec["lanes"]):
        y0 = TOP + i * LANE_H
        ax.add_patch(Rectangle((MARGIN_L, y0), HEADER_W + 16 * COL_W, LANE_H,
                               facecolor=C_LANE_A if i % 2 == 0 else C_LANE_B,
                               edgecolor="#B9C2CE", lw=0.6, zorder=1))
        ax.add_patch(Rectangle((MARGIN_L, y0), HEADER_W, LANE_H,
                               facecolor=C_HEAD, edgecolor="#B9C2CE", lw=0.6, zorder=2))
        ax.text(MARGIN_L + HEADER_W / 2, y0 + LANE_H / 2 - 0.09, lane["name"],
                ha="center", va="center", fontsize=9.4, fontweight="bold", zorder=3)
        ax.text(MARGIN_L + HEADER_W / 2, y0 + LANE_H / 2 + 0.16, lane["actor"],
                ha="center", va="center", fontsize=5.8, color="#5A6572", zorder=3)

    # edges first (below nodes)
    for e, pts in routes:
        dashed = e.get("kind") == "association"
        ax.plot([p[0] for p in pts], [p[1] for p in pts],
                color=C_EDGE if not dashed else "#8A94A2",
                lw=0.95 if not dashed else 0.7,
                linestyle=(0, (3, 2.2)) if dashed else "-",
                solid_capstyle="round", zorder=4,
                dash_capstyle="round")
        if not dashed:
            draw_head(ax, pts[-2], pts[-1])
        if e.get("label"):
            mid = place_label(e, pts, nodes[e["from"]])
            if mid:
                ax.text(mid[0], mid[1], e["label"], fontsize=5.4, ha="center", va="center",
                        color="#3A424D", zorder=9,
                        bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.82))

    # nodes
    for n in spec["nodes"]:
        nd = nodes[n["id"]]
        k = nd["kind"]
        if k in ("user_task", "service_task"):
            ax.add_patch(FancyBboxPatch((nd["cx"] - NODE_W / 2, nd["cy"] - NODE_H / 2), NODE_W, NODE_H,
                                        boxstyle="round,pad=0.0,rounding_size=0.08",
                                        facecolor=C_USER if k == "user_task" else C_SERVICE,
                                        edgecolor="#5B6675", lw=0.9, zorder=6))
            lines = wrap(nd["label"], 9.6, 3)
            dy = 0.115 if len(lines) == 2 else (0.155 if len(lines) == 3 else 0.0)
            for j, ln in enumerate(lines):
                ax.text(nd["cx"], nd["cy"] - dy + j * 0.155, ln, ha="center", va="center",
                        fontsize=7.0, zorder=7)
            ax.text(nd["cx"] - NODE_W / 2 + 0.05, nd["cy"] - NODE_H / 2 + 0.055, n["id"].upper(),
                    ha="left", va="center", fontsize=4.2, color="#8A94A2", zorder=8)
            if nd.get("sla"):
                ax.text(nd["cx"], nd["cy"] + NODE_H / 2 + 0.075, "SLA " + nd["sla"],
                        ha="center", va="center", fontsize=5.0, color="#7A4B00", zorder=7)
        elif k in ("exclusive_gateway", "parallel_gateway"):
            par = k == "parallel_gateway"
            ax.add_patch(Polygon([[nd["cx"], nd["cy"] - GW / 2], [nd["cx"] + GW / 2, nd["cy"]],
                                  [nd["cx"], nd["cy"] + GW / 2], [nd["cx"] - GW / 2, nd["cy"]]],
                                 closed=True, facecolor=C_GW_PAR if par else C_GW_EXC,
                                 edgecolor="#5B6675", lw=1.0, zorder=6))
            ax.text(nd["cx"], nd["cy"], "+" if par else "×", ha="center", va="center",
                    fontsize=12 if par else 10, fontweight="bold", color="#3A424D", zorder=7)
            lines = wrap(nd["label"], 9.2, 2)
            bottom_lane = nd["lane_ix"] == len(spec["lanes"]) - 1
            for j, ln in enumerate(lines):
                if bottom_lane:
                    ty = nd["cy"] + GW / 2 + 0.10 + j * 0.115
                else:
                    ty = nd["cy"] - GW / 2 - 0.10 - (len(lines) - 1 - j) * 0.115
                ax.text(nd["cx"], ty, ln, ha="center", va="center", fontsize=5.4,
                        color="#3A424D", zorder=7)
        elif k == "start_event":
            ax.add_patch(Circle((nd["cx"], nd["cy"]), EVT_R, facecolor="#E8F5E9",
                                edgecolor="#2E7D32", lw=1.4, zorder=6))
            below(ax, nd, "合同签署完成")
        elif k == "end_event":
            ax.add_patch(Circle((nd["cx"], nd["cy"]), EVT_R, facecolor="#FDECEA",
                                edgecolor="#B3261E", lw=2.2, zorder=6))
            below(ax, nd, "交接完成·会员经理主责")
        elif k in ("timer_event", "boundary_timer"):
            ax.add_patch(Circle((nd["cx"], nd["cy"]), EVT_R, facecolor="#FFF8E1",
                                edgecolor="#8D6E00", lw=1.3, zorder=6))
            if k == "boundary_timer":
                ax.add_patch(Circle((nd["cx"], nd["cy"]), EVT_R - 0.035, facecolor="none",
                                    edgecolor="#8D6E00", lw=0.9, zorder=6))
            ax.plot([nd["cx"], nd["cx"]], [nd["cy"], nd["cy"] - 0.085], color="#8D6E00", lw=1.0, zorder=7)
            ax.plot([nd["cx"], nd["cx"] + 0.065], [nd["cy"], nd["cy"] + 0.02], color="#8D6E00", lw=1.0, zorder=7)
            below(ax, nd, nd["label"], 6.0)

    # title + legend
    ax.text(MARGIN_L, 0.30, spec["meta"]["title"], fontsize=15, fontweight="bold",
            ha="left", va="center")
    ax.text(MARGIN_L, 0.66, f"工单 {spec['meta']['order_id']} · {spec['meta']['code']} · "
                            f"版本 {spec['meta']['version']} · 源码 spec/handover-flow.yaml",
            fontsize=7.6, color="#5A6572", ha="left", va="center")
    legend(ax, W)
    ax.text(MARGIN_L, H - 0.16,
            "图例说明：虚线=边界定时事件关联（四方确认任务共用 1 个工作日计时）；"
            "「+」=并行网关（fork 四路并发 / join 四路齐到方放行）；「×」=排他网关（缺项退回，四路先到先退）；"
            "超时分支为非中断分支，记录后结束、不改变交接单状态。",
            fontsize=5.9, color="#5A6572", ha="left", va="center")

    fig.savefig(out / "after-sign-handover.png", dpi=150, facecolor="white")
    fig.savefig(out / "after-sign-handover.pdf", facecolor="white", metadata={"Title": spec["meta"]["title"]})
    fig.savefig(out / "after-sign-handover.svg", facecolor="white")
    plt.close(fig)


def below(ax, nd, text, size=6.0):
    ax.text(nd["cx"], nd["cy"] + EVT_R + 0.11, text, ha="center", va="center",
            fontsize=size, zorder=7)


def place_label(edge, pts, src):
    """Gateway exits get a label right after the diamond; other flows only get one
    on a long enough horizontal run (keeps 26-node diagram readable)."""
    if edge.get("label_at"):
        return tuple(edge["label_at"])
    if edge.get("kind") == "association":
        return ((pts[1][0] + pts[2][0]) / 2.0, pts[1][1] - 0.10)
    if src["kind"].endswith("gateway"):
        return (pts[0][0] + 0.15, pts[0][1] - 0.115)
    best = None
    for a, b in zip(pts, pts[1:]):
        if abs(a[1] - b[1]) < 1e-9:
            L = abs(a[0] - b[0])
            if L >= 0.55 and (best is None or L > best[0]):
                best = (L, ((a[0] + b[0]) / 2.0, a[1]))
    return best[1] if best else None


def longest_seg(pts):
    """Label anchor: midpoint of the longest horizontal run, else longest vertical run."""
    horiz, vert = None, None
    for a, b in zip(pts, pts[1:]):
        if abs(a[1] - b[1]) < 1e-9 and (horiz is None or abs(a[0] - b[0]) > horiz[0]):
            horiz = (abs(a[0] - b[0]), ((a[0] + b[0]) / 2, a[1]))
        if abs(a[0] - b[0]) < 1e-9 and (vert is None or abs(a[1] - b[1]) > vert[0]):
            vert = (abs(a[1] - b[1]), ((a[0]), (a[1] + b[1]) / 2))
    return (horiz or vert)[1]


def draw_head(ax, p0, p1, size=0.062):
    import math
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    w = 0.048
    p = [(p1[0], p1[1]),
         (p1[0] - size * math.cos(ang) + w * math.sin(ang), p1[1] - size * math.sin(ang) - w * math.cos(ang)),
         (p1[0] - size * math.cos(ang) - w * math.sin(ang), p1[1] - size * math.sin(ang) + w * math.cos(ang))]
    from matplotlib.patches import Polygon
    ax.add_patch(Polygon(p, closed=True, facecolor=C_EDGE, edgecolor="none", zorder=5))


def legend(ax, W):
    from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle
    x, y = W - 9.55, 0.42
    ax.text(x - 0.12, y, "图例", fontsize=6.4, ha="right", va="center", color="#3A424D")
    ax.add_patch(FancyBboxPatch((x, y - 0.13), 0.30, 0.24, boxstyle="round,pad=0,rounding_size=0.04",
                                facecolor=C_USER, edgecolor="#5B6675", lw=0.7))
    ax.text(x + 0.38, y, "用户任务", fontsize=6.0, va="center")
    ax.add_patch(FancyBboxPatch((x + 0.95, y - 0.13), 0.30, 0.24, boxstyle="round,pad=0,rounding_size=0.04",
                                facecolor=C_SERVICE, edgecolor="#5B6675", lw=0.7))
    ax.text(x + 1.33, y, "系统任务", fontsize=6.0, va="center")
    ax.add_patch(Polygon([[x + 2.02, y - 0.15], [x + 2.17, y], [x + 2.02, y + 0.15], [x + 1.87, y]],
                         closed=True, facecolor=C_GW_PAR, edgecolor="#5B6675", lw=0.7))
    ax.text(x + 2.04, y, "+", fontsize=7.5, fontweight="bold", ha="center", va="center")
    ax.text(x + 2.24, y, "并行网关", fontsize=6.0, va="center")
    ax.add_patch(Polygon([[x + 2.98, y - 0.15], [x + 3.13, y], [x + 2.98, y + 0.15], [x + 2.83, y]],
                         closed=True, facecolor=C_GW_EXC, edgecolor="#5B6675", lw=0.7))
    ax.text(x + 3.00, y, "×", fontsize=6.6, fontweight="bold", ha="center", va="center")
    ax.text(x + 3.20, y, "排他网关", fontsize=6.0, va="center")
    ax.add_patch(Circle((x + 3.90, y), 0.09, facecolor="#FFF8E1", edgecolor="#8D6E00", lw=0.8))
    ax.add_patch(Circle((x + 3.90, y), 0.07, facecolor="none", edgecolor="#8D6E00", lw=0.6))
    ax.text(x + 4.10, y, "定时事件", fontsize=6.0, va="center")
    ax.add_patch(Polygon([[x + 4.62, y], [x + 4.72, y - 0.06], [x + 4.72, y + 0.06]], closed=True,
                         facecolor=C_EDGE, edgecolor="none"))
    ax.plot([x + 4.44, x + 4.62], [y, y], color=C_EDGE, lw=0.9)
    ax.text(x + 4.78, y, "顺序流", fontsize=6.0, va="center")
    ax.plot([x + 5.52, x + 5.86], [y, y], color="#8A94A2", lw=0.8, linestyle=(0, (3, 2.2)))
    ax.text(x + 5.92, y, "关联（SLA 计时）", fontsize=6.0, va="center")


# ---- drawio ---------------------------------------------------------------
def drawio(spec, nodes, routes, path):
    SC = 100.0
    cells = []
    cells.append('  <mxCell id="0" />')
    cells.append('  <mxCell id="1" parent="0" />')
    cells.append(
        f'  <mxCell id="title" value={quoteattr(spec["meta"]["title"] + "（" + spec["meta"]["code"] + "）")} '
        f'style="text;html=1;fontSize=22;fontStyle=1;align=left;verticalAlign=middle;" vertex="1" parent="1">'
        f'<mxGeometry x="{MARGIN_L*SC:.0f}" y="6" width="900" height="30" as="geometry" /></mxCell>')
    for i, lane in enumerate(spec["lanes"]):
        y = (TOP + i * LANE_H) * SC
        cells.append(
            f'  <mxCell id="lane_{lane["id"]}" value={quoteattr(lane["name"])} '
            f'style="swimlane;horizontal=0;startSize={HEADER_W*SC:.0f};collapsible=0;html=1;'
            f'fillColor={C_LANE_A if i % 2 == 0 else C_LANE_B};swimlaneFillColor={C_LANE_A if i % 2 == 0 else C_LANE_B};'
            f'strokeColor=#B9C2CE;fontStyle=1;fontSize=14;" vertex="1" parent="1">'
            f'<mxGeometry x="{MARGIN_L*SC:.0f}" y="{y:.0f}" width="{(HEADER_W + 16*COL_W)*SC:.0f}" '
            f'height="{LANE_H*SC:.0f}" as="geometry" /></mxCell>')
    for n in spec["nodes"]:
        nd = nodes[n["id"]]
        w, h = nd["w"] * SC, nd["h"] * SC
        x, y = nd["cx"] * SC - w / 2, nd["cy"] * SC - h / 2
        k = nd["kind"]
        if k == "user_task":
            style = f"rounded=1;whiteSpace=wrap;html=1;arcSize=14;fillColor={C_USER};strokeColor=#5B6675;fontSize=10;"
        elif k == "service_task":
            style = f"rounded=1;whiteSpace=wrap;html=1;arcSize=14;fillColor={C_SERVICE};strokeColor=#5B6675;fontSize=10;"
        elif k == "parallel_gateway":
            style = f"rhombus;whiteSpace=wrap;html=1;fillColor={C_GW_PAR};strokeColor=#5B6675;fontSize=14;flowType=parallel;"
        elif k == "exclusive_gateway":
            style = f"rhombus;whiteSpace=wrap;html=1;fillColor={C_GW_EXC};strokeColor=#5B6675;fontSize=14;flowType=exclusive;"
        elif k == "start_event":
            style = "ellipse;whiteSpace=wrap;html=1;fillColor=#E8F5E9;strokeColor=#2E7D32;strokeWidth=3;fontSize=9;"
        elif k == "end_event":
            style = "ellipse;whiteSpace=wrap;html=1;fillColor=#FDECEA;strokeColor=#B3261E;strokeWidth=6;fontSize=9;"
        elif k == "boundary_timer":
            style = "ellipse;double=1;whiteSpace=wrap;html=1;fillColor=#FFF8E1;strokeColor=#8D6E00;fontSize=9;"
        else:
            style = "ellipse;whiteSpace=wrap;html=1;fillColor=#FFF8E1;strokeColor=#8D6E00;fontSize=9;"
        label = n.get("label", "")
        if k.endswith("gateway"):
            label = ("+" if k == "parallel_gateway" else "×")
        cells.append(
            f'  <mxCell id="n_{n["id"]}" value={quoteattr(label)} style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" as="geometry" /></mxCell>')
        if k.endswith("gateway"):
            cells.append(
                f'  <mxCell id="nl_{n["id"]}" value={quoteattr(n["label"])} '
                f'style="text;html=1;align=center;verticalAlign=middle;fontSize=9;fontColor=#3A424D;" vertex="1" parent="1">'
                f'<mxGeometry x="{nd["cx"]*SC-90:.0f}" y="{nd["cy"]*SC+GW*SC/2+2:.0f}" width="180" height="26" as="geometry" /></mxCell>')
        elif k in ("timer_event", "boundary_timer", "start_event", "end_event"):
            cells.append(
                f'  <mxCell id="nl_{n["id"]}" value={quoteattr(n["label"])} '
                f'style="text;html=1;align=center;verticalAlign=middle;fontSize=9;fontColor=#3A424D;" vertex="1" parent="1">'
                f'<mxGeometry x="{nd["cx"]*SC-110:.0f}" y="{nd["cy"]*SC+EVT_R*SC+2:.0f}" width="220" height="26" as="geometry" /></mxCell>')
    for i, (e, pts) in enumerate(routes):
        dashed = e.get("kind") == "association"
        style = ("edgeStyle=none;rounded=0;html=1;endArrow=" + ("none" if dashed else "block") +
                 ";endSize=5;strokeColor=" + ("#8A94A2" if dashed else C_EDGE).replace("#", "#") +
                 (";dashed=1;" if dashed else ";") + "fontSize=9;")
        p0, p1 = pts[0], pts[-1]
        style += f"exitX={(p0[0]-nodes[e['from']]['cx'])/ (nodes[e['from']]['w']/2):.3f};exitY={(p0[1]-nodes[e['from']]['cy'])/(nodes[e['from']]['h']/2):.3f};"
        style += f"entryX={(p1[0]-nodes[e['to']]['cx'])/ (nodes[e['to']]['w']/2):.3f};entryY={(p1[1]-nodes[e['to']]['cy'])/(nodes[e['to']]['h']/2):.3f};"
        ptsxml = "".join(f'<mxPoint x="{p[0]*SC:.0f}" y="{p[1]*SC:.0f}" />' for p in pts[1:-1])
        arr = '<Array as="points">' + ptsxml + "</Array>" if ptsxml else ""
        cells.append(
            f'  <mxCell id="e_{i}" value={quoteattr(e.get("label", ""))} style="{style}" edge="1" parent="1" '
            f'source="n_{e["from"]}" target="n_{e["to"]}">'
            f'<mxGeometry relative="1" as="geometry">{arr}</mxGeometry></mxCell>')
    xml = ('<mxfile host="ClawHunt" type="device">\n  <diagram id="after-sign-handover" name="签约后交接流程">\n'
           '    <mxGraphModel dx="1600" dy="900" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" '
           'arrows="1" fold="1" page="0" pageScale="1" math="0" shadow="0">\n      <root>\n'
           + "\n".join(cells) + "\n      </root>\n    </mxGraphModel>\n  </diagram>\n</mxfile>\n")
    path.write_text(xml, encoding="utf-8")


# ---- machine-readable graph ------------------------------------------------
def emit_graph(spec, nodes, routes, path):
    data = {
        "meta": spec["meta"],
        "lanes": [dict(l, index=i) for i, l in enumerate(spec["lanes"])],
        "nodes": [{k: v for k, v in nd.items() if not k.startswith("_")} for nd in nodes.values()],
        "edges": [{"from": e["from"], "to": e["to"], "label": e.get("label", ""),
                   "kind": e.get("kind", "sequence"), "style": e.get("style", "lr"),
                   "points": [list(p) for p in pts]} for e, pts in routes],
        "counts": {
            "lanes": len(spec["lanes"]),
            "nodes": len(spec["nodes"]),
            "edges": len(spec["edges"]),
            "parallel_gateways": sum(1 for n in spec["nodes"] if n["type"] == "parallel_gateway"),
            "exclusive_gateways": sum(1 for n in spec["nodes"] if n["type"] == "exclusive_gateway"),
            "timer_events": sum(1 for n in spec["nodes"] if n["type"] in ("timer_event", "boundary_timer")),
        },
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    spec = load()
    nodes = build_geometry(spec)
    assign_offsets(spec, nodes)
    routes = []
    for e in spec["edges"]:
        if e.get("kind") == "association":
            e["style"] = "assoc_up" if e["from"] == "t_confirm_mm" else "lr"
            if e["from"] != "t_confirm_mm":
                continue  # one representative association line is drawn; attached_to lists all four
        routes.append((e, route(e, nodes, spec, None)))
    DIST.mkdir(exist_ok=True)
    render(spec, nodes, routes, DIST)
    drawio(spec, nodes, routes, DIST / "after-sign-handover.drawio")
    emit_graph(spec, nodes, routes, DIST / "after-sign-handover.graph.json")
    print("nodes:", len(spec["nodes"]), "edges:", len(spec["edges"]), "lanes:", len(spec["lanes"]))
    for f in sorted(DIST.iterdir()):
        print(f"  {f.name:34s} {f.stat().st_size:>9,d} bytes")


if __name__ == "__main__":
    sys.exit(main())
