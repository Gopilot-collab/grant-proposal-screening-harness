#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_xdom_fig.py — 图 9: 跨任务族域内改进效果 (两域四族)。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=False)
C_BASE, C_INV, C_DOM, C_C = "#8A94A2", "#5B9E8A", "#4A8F7A", "#2E7D5B"
for ax, (dom, vals, imp, ylim) in zip(axes, [
    ("licensing（行政裁决型）", [63.0, 63.0, 58.3, 63.0], "−1.5pp（打平）", (50, 70)),
    ("court_clerks（审计核对型）", [21.1, 23.7, 30.7, 41.2], "+10.8pp（剔除 base3 后 +0.3pp，亦打平）", (0, 50)),
]):
    x = np.arange(4); w = 0.6
    bars = ax.bar(x, vals, w, color=[C_BASE, C_INV, C_DOM, C_C])
    for b, v in zip(bars, vals):
        ax.text(b.get_x()+b.get_width()/2, v+ylim[1]*0.02, f"{v:.1f}", ha="center", fontsize=10)
    ax.set_xticks(x); ax.set_xticklabels(["base", "inv", "dom", "c"], fontsize=11)
    ax.set_ylim(*ylim); ax.set_ylabel("RUBRICS 判分 (%)", fontsize=10.5)
    ax.set_title(dom, fontsize=11.5)
    ax.grid(axis="y", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)
    ax.text(0.02, 0.95, f"改进−base: {imp}", transform=ax.transAxes, fontsize=10,
            color="#1F2A37", va="top", bbox=dict(boxstyle="round", fc="#F1F5F9", ec="#DDE3E8"))
fig.suptitle("跨任务族验证：域内改进增益缩水（对比基金申请书任务的 +7.31pp）", fontsize=12.5, y=1.00)
fig.text(0.5, -0.02, "每域 1 任务 × 12 rollout（base1-3 + inv/dom/c 各 1-3）；RUBRICS judge = claude-sonnet-5；court 的 base3 因漏产 CSV/DB 且判分器读不到 PDF 而为 0 分（双口径报告）", ha="center", fontsize=8.5, color="#8A94A2")
fig.tight_layout()
fig.savefig("论文写作/figures/fig9_xdom.png", dpi=300, bbox_inches="tight")
print("fig9 done")
