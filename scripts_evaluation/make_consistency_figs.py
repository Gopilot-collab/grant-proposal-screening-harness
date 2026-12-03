#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_consistency_figs.py — 三票一致性主题图 3 张 (fig5/6/7)。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
OUT = Path(__file__).parent
C_BASE, C_SEQ, C_AGG = "#8A94A2", "#2E7D5B", "#C0392B"
C_E1, C_E2, C_GREY = "#B7791F", "#1B6CA8", "#5B7083"

# ========== 图 5: 五方三票一致性主对比 (test4, 196 规则, v4) ==========
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4))
cfgs = ["base\n裸跑", "agg 库\n(qwen)", "seq 库\n(qwen)", "exp1\nglm 库 (s2a)", "exp2\nopus 库 (s2a)"]
cons = [89.8, 92.4, 95.4, 83.2, 85.7]
recall_all = [59.7, 88.1, 83.6, 52.2, 58.2]  # 真缺陷三票全报出
colors = [C_BASE, C_AGG, C_SEQ, C_E1, C_E2]
x = np.arange(5)
bars = ax1.bar(x, cons, 0.62, color=colors)
for b, v in zip(bars, cons):
    ax1.text(b.get_x()+b.get_width()/2, v+0.6, f"{v}%", ha="center", fontsize=10,
             fontweight="bold" if v == 95.4 else "normal",
             color=C_SEQ if v == 95.4 else "#1F2A37")
ax1.axhline(95.4, color=C_SEQ, ls=":", lw=1.2, alpha=0.6)
ax1.text(4.45, 95.9, "seq 95.4%（全文最高）", ha="right", fontsize=9.5, color=C_SEQ)
ax1.set_xticks(x); ax1.set_xticklabels(cfgs, fontsize=9.5)
ax1.set_ylim(75, 100); ax1.set_ylabel("三票一致性（%）", fontsize=11)
ax1.set_title("三票一致性：同一配置独立推理 3 次\n三次判定完全一致的比例", fontsize=11.5)
ax1.grid(axis="y", color="#E8ECF0", lw=0.7); ax1.set_axisbelow(True)
bars2 = ax2.bar(x, recall_all, 0.62, color=colors)
for b, v in zip(bars2, recall_all):
    ax2.text(b.get_x()+b.get_width()/2, v+1.2, f"{v}%", ha="center", fontsize=10)
ax2.set_xticks(x); ax2.set_xticklabels(cfgs, fontsize=9.5)
ax2.set_ylim(0, 105); ax2.set_ylabel("真缺陷三票全报出（%）", fontsize=11)
ax2.set_title("重复性质量：金标不符条目中\n三次推理全部报出“不符合”的比例", fontsize=11.5)
ax2.grid(axis="y", color="#E8ECF0", lw=0.7); ax2.set_axisbelow(True)
fig.suptitle("三票一致性主对比（test4 四份新标书，196 个规则判定点，金标 v4 多数票口径）", fontsize=12.5, y=1.02)
fig.tight_layout(); fig.savefig(OUT/"fig5_consistency_five.png", dpi=300, bbox_inches="tight"); plt.close()

# ========== 图 6: 逐任务三票一致性 (test4, v4) ==========
fig, ax = plt.subplots(figsize=(9.5, 4.3))
tasks = ["task9", "task13", "task16", "task20"]
seq_t = [95.9, 91.8, 95.9, 98.0]
agg_t = [89.8, 95.9, 87.8, 95.9]
base_t = [89.8, 87.8, 91.8, 89.8]
x = np.arange(4); w = 0.26
b1 = ax.bar(x-w, base_t, w, label="base 裸跑（均值 89.8%）", color=C_BASE)
b2 = ax.bar(x,   agg_t,  w, label="agg 库（均值 92.3%）", color=C_AGG)
b3 = ax.bar(x+w, seq_t,  w, label="seq 库（均值 95.4%）", color=C_SEQ)
for bs in (b1, b2, b3):
    for b in bs:
        ax.text(b.get_x()+b.get_width()/2, b.get_height()+0.5, f"{b.get_height():.1f}", ha="center", fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels(tasks, fontsize=11)
ax.set_ylim(80, 102); ax.set_ylabel("三票一致性（%）", fontsize=11)
ax.set_xlabel("test4 任务（未参与训练的新标书）", fontsize=11)
ax.set_title("逐任务三票一致性：seq 在 4 份标书全部不低于 base，无任务例外", fontsize=12.5)
ax.legend(fontsize=10, loc="lower right", ncol=3)
ax.grid(axis="y", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)
fig.tight_layout(); fig.savefig(OUT/"fig6_consistency_pertask.png", dpi=300, bbox_inches="tight"); plt.close()

# ========== 图 7: 三票一致性 vs 3/3 票型成立率 (稳定性≠正确性) ==========
fig, ax = plt.subplots(figsize=(7.6, 4.8))
pts = [
    ("seq 库", 95.4, 87, C_SEQ, 210),
    ("agg 库", 92.4, 51, C_AGG, 210),
    ("s2a exp1", 83.2, 67, C_E1, 110),
    ("s2a exp2", 85.7, 69, C_E2, 110),
]
for name, cx, cy, c, s in pts:
    ax.scatter(cx, cy, s=s, color=c, zorder=5, edgecolors="white", linewidths=1.5)
    off = (0, 12) if name != "s2a exp1" else (0, -20)
    ax.annotate(f"{name}\n(一致 {cx}%，成立 {cy}%)", (cx, cy), xytext=off,
                textcoords="offset points", ha="center", fontsize=10, color=c)
ax.axhline(50, color="#DDE3E8", lw=1, ls="--")
ax.text(82.6, 51.5, "50%：抛硬币线", fontsize=8.5, color="#8A94A2")
ax.set_xlabel("三票一致性（%）— 过程的稳定性", fontsize=11)
ax.set_ylabel("3/3 票型多报的人工裁决成立率（%）— 判定的正确性", fontsize=10.5)
ax.set_xlim(80, 98); ax.set_ylim(35, 100)
ax.set_title("稳定性 ≠ 正确性：一致地推理，也可以一致地错\n（agg：三票一致性 92.4% 不低，但一致的多报仅 51% 为真缺陷）", fontsize=11.5)
ax.grid(color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)
fig.tight_layout(); fig.savefig(OUT/"fig7_stability_vs_validity.png", dpi=300, bbox_inches="tight"); plt.close()

print("3 张图已输出:", [p.name for p in sorted(OUT.glob("fig[567]*.png"))])
