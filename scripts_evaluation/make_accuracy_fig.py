#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_accuracy_fig.py — 图 8: 审查准确性画像 (四层证据, 2x2)。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
OUT = Path(__file__).parent
C_BASE, C_SEQ, C_AGG = "#8A94A2", "#2E7D5B", "#C0392B"

fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.6))

# ---- A: 判定准确性 (金标对齐 + 召回, test4 v4) ----
ax = axes[0][0]
x = np.arange(2); w = 0.36
b1 = ax.bar(x-w/2, [82.3, 72.8], w, label="裸跑 base", color=C_BASE)
b2 = ax.bar(x+w/2, [89.6, 87.4], w, label="seq harness", color=C_SEQ)
for b in list(b1)+list(b2):
    ax.text(b.get_x()+b.get_width()/2, b.get_height()+0.8, f"{b.get_height():.1f}", ha="center", fontsize=9.5)
ax.set_xticks(x); ax.set_xticklabels(["金标对齐精度 (%)", "真缺陷召回 (%)"], fontsize=10.5)
ax.set_ylim(60, 95); ax.set_ylabel("%", fontsize=11)
ax.set_title("① 判定准确性（test4，588 判定，金标 v6 争议全裁决后实测）", fontsize=10.5)
ax.legend(fontsize=10); ax.grid(axis="y", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)

# ---- B: 证据真实性 (pilot 12 份核验) ----
ax = axes[0][1]
names = ["base1","base2","base3","inv1","inv2","inv3","dom1","dom2","dom3","c1","c2★","c3"]
rates = [30.2, 20.9, 81.4, 88.4, 95.3, 100, 100, 90.7, 27.9, 2.3, 100, 97.7]
cols = [C_BASE]*3 + ["#5B9E8A"]*3 + ["#4A8F7A"]*3 + ["#3B876C"]*3
cols[10] = "#1F6E56"
bars = ax.bar(np.arange(12), rates, 0.66, color=cols)
for b, v in zip(bars, rates):
    ax.text(b.get_x()+b.get_width()/2, v+1.6, f"{v:.0f}", ha="center", fontsize=8,
            fontweight="bold" if v == 100 else "normal", color="#1F6E56" if v == 100 else "#5B7083")
ax.set_xticks(np.arange(12)); ax.set_xticklabels(names, fontsize=8.5, rotation=45)
ax.set_ylim(0, 112); ax.set_ylabel("证据真实率（%）", fontsize=10.5)
ax.set_title("② 证据真实性：引用原文与 PDF 逐字匹配率\n（pilot 12 份核验；★=盲选选中项 c2，43/43=100%）", fontsize=10.5)
ax.grid(axis="y", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)

# ---- C: T1 哨兵 + 票型成立率 ----
ax = axes[1][0]
cats = ["T1 确定性规则\n（六条哨兵）", "3/3 票型多报\n（人工裁决）", "2/3 票型多报", "1/3 票型多报\n（预筛除）"]
vals = [100, 87, 50, 0]
cols2 = ["#1B6CA8", C_SEQ, "#B7791F", C_AGG]
bars = ax.bar(np.arange(4), vals, 0.6, color=cols2)
for b, v in zip(bars, vals):
    ax.text(b.get_x()+b.get_width()/2, v+2, f"{v}%", ha="center", fontsize=10.5, fontweight="bold")
ax.set_xticks(np.arange(4)); ax.set_xticklabels(cats, fontsize=9.5)
ax.set_ylim(0, 118); ax.set_ylabel("正确率 / 成立率（%）", fontsize=10.5)
ax.set_title("③ 可复核性分层：确定性规则零错误，\n票型分级给出复核优先级（seq 多报，test4+aggmax）", fontsize=10.5)
ax.grid(axis="y", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)

# ---- D: 误报构成与控制 (水平堆叠) ----
ax = axes[1][1]
seg = [("金标 v4 口径 FP", 83, "#C0392B"), ("经裁决回填为真缺陷（3/3 票型为主）", 45, "#D98880"), ("残余真实误报（低票型为主）", 38, "#8A94A2")]
x0 = 0
for name, v, c in seg:
    ax.barh(1.6, v, left=x0, height=0.42, color=c)
    ax.text(x0+v/2, 1.6, str(v), ha="center", va="center", fontsize=10.5, fontweight="bold", color="white")
    x0 += v
ax.set_yticks([])
ax.set_ylim(0.8, 2.6)
ax.set_xlim(0, 170)
ax.set_xlabel("条数（588 判定中，seq harness）", fontsize=10.5)
ax.set_title("④ 误报构成：表面误报近半数经裁决回填为真发现", fontsize=11)
handles = [plt.Rectangle((0,0),1,1,color=c) for _,_,c in seg]
ax.legend(handles, [n for n,_,_ in seg], fontsize=9, loc="upper left", bbox_to_anchor=(0.02, 0.18), framealpha=0.95)
ax.spines["right"].set_visible(False); ax.spines["top"].set_visible(False)
ax.grid(axis="x", color="#E8ECF0", lw=0.7); ax.set_axisbelow(True)

fig.suptitle("harness 判得准：审查准确性的四层证据", fontsize=14, y=0.995)
fig.tight_layout(rect=[0, 0, 1, 0.97])
fig.savefig(OUT/"fig8_accuracy_profile.png", dpi=300, bbox_inches="tight")
print("fig8 done")
