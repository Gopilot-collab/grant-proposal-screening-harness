#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_blind_iaa.py — 生成盲判 IAA 工作单 (200 条: 74 争议去重 + 126 对照) + 答案键 + kappa 脚本。

关键修正 (2026-11-30): batch6 与 aggmax 工作单有 27 条 (task,rule) 跨单重复, 其中 12 条 B 两次裁决冲突
(batch6 会话=model / aggmax 会话=gold) —— 真实唯一争议条目 = 74, 不是 101。
这 12 条冲突条目是盲判的黄金素材: 第三人盲判可仲裁 B 的自相矛盾。
"""
import csv, random, re
from pathlib import Path

random.seed(20261130)
GOLD = Path("audit2_rubric/gold_audit/gold_labels_v5_20261129.csv")
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
OUTD = Path("audit2_rubric/gold_audit/iaa")
OUTD.mkdir(parents=True, exist_ok=True)

gold = {}
for r in csv.DictReader(GOLD.open(encoding="gbk"), delimiter="\t"):
    gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()

def load(fn):
    return {(r["task"], int(r["rule_id"])): r["verdict"] for r in
            csv.DictReader((Path("audit2_rubric/gold_audit")/fn).open(encoding="utf-8-sig"))
            if r.get("verdict") in ("model","gold")}
t4, b6, am = load("test4_seq_vs_base_裁决工作单.csv"), load("batch6_裁决工作单.csv"), load("aggmax_精简裁决单.csv")

# 去重合并 + 标注冲突
disputes = {}
for src, d in [("test4", t4), ("batch6", b6), ("aggmax", am)]:
    for k, v in d.items():
        if k not in disputes:
            disputes[k] = {"verdicts": {}, "srcs": []}
        disputes[k]["verdicts"][src] = v
        disputes[k]["srcs"].append(src)
n_conflict = sum(1 for d in disputes.values() if len(set(d["verdicts"].values())) > 1)
assert len(disputes) == 74 and n_conflict == 12, (len(disputes), n_conflict)

# 映射
sid_by_task, pdf_by_task = {}, {}
for tdir in sorted(PKG.iterdir()):
    if not (tdir/"task_folder").is_dir(): continue
    t = tdir.name
    pdfs = sorted((tdir/"task_folder").glob("*.pdf"))
    if not pdfs: continue
    pdf_by_task[t] = pdfs[0].name
    stem = pdfs[0].stem.replace("（","_").replace("）","_")
    m = [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)]
    if m: sid_by_task[t] = m[0]
assert len(sid_by_task) == 20

rtxt = {}
for line in (PKG/"task2/task_folder/RULES.txt").read_text(encoding="utf-8").split("\n"):
    m = re.match(r"^(\d+)\.\s+(.+)$", line.strip())
    if m: rtxt[int(m.group(1))] = m.group(2).strip()
assert len(rtxt) == 49

def b_label(d):
    vs = d["verdicts"]
    if len(set(vs.values())) > 1:
        return "冲突:" + "/".join(f"{s}={v}" for s, v in sorted(vs.items()))
    return list(vs.values())[0]

items = [{"task": k[0], "rule_id": k[1], "group": "争议条目", "b": b_label(d)} for k, d in disputes.items()]
# 对照: 126 条分层 (63 v5不符 + 63 v5符合), 排除争议
rest_neg = [(t,rid) for (sid,rid),gl in gold.items()
            for t in [next(t for t,s in sid_by_task.items() if s==sid)]
            if gl=="不符合" and (t,rid) not in disputes]
rest_pos = [(t,rid) for (sid,rid),gl in gold.items()
            for t in [next(t for t,s in sid_by_task.items() if s==sid)]
            if gl=="符合" and (t,rid) not in disputes]
random.shuffle(rest_neg); random.shuffle(rest_pos)
for t, rid in rest_neg[:63]: items.append({"task": t, "rule_id": rid, "group": "对照条目", "b": ""})
for t, rid in rest_pos[:63]: items.append({"task": t, "rule_id": rid, "group": "对照条目", "b": ""})
random.shuffle(items)

blind = OUTD/"盲判工作单_200条.csv"
with blind.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["序号","task","PDF文件名","rule_id","规则文本","盲判(符合/不符合)","备注"])
    for i, it in enumerate(items, 1):
        w.writerow([i, it["task"], pdf_by_task[it["task"]], it["rule_id"], rtxt[it["rule_id"]], "", ""])
print("写出", blind, "共", len(items), "条")

key = OUTD/"答案键_勿给标注者.csv"
with key.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["序号","task","rule_id","gold_v5","分组","B裁决","盲判一致?"])
    for i, it in enumerate(items, 1):
        w.writerow([i, it["task"], it["rule_id"], gold[(sid_by_task[it["task"]], it["rule_id"])], it["group"], it["b"] or "—", ""])
print("写出", key)

kappa = OUTD/"calc_kappa.py"
kappa.write_text('''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""calc_kappa.py — 盲判回收后计算 IAA。盲判工作单填好'盲判(符合/不符合)'列后运行。"""
import csv
from pathlib import Path
D = Path(__file__).parent
blind = {int(r["序号"]): r for r in csv.DictReader((D/"盲判工作单_200条.csv").open(encoding="utf-8-sig"))}
key   = {int(r["序号"]): r for r in csv.DictReader((D/"答案键_勿给标注者.csv").open(encoding="utf-8-sig"))}
def kappa(a, b):
    cats = sorted(set(a)|set(b)); n = len(a)
    po = sum(1 for x,y in zip(a,b) if x==y)/n
    pe = sum(a.count(c)*b.count(c) for c in cats)/(n*n)
    return (po-pe)/(1-pe) if pe < 1 else 1.0
rows = [(i, blind[i]["盲判(符合/不符合)"].strip(), key[i]["gold_v5"], key[i]["分组"], key[i]["B裁决"])
        for i in sorted(blind) if blind[i]["盲判(符合/不符合)"].strip()]
if not rows:
    print("盲判列全空"); raise SystemExit(1)
print("有效条目: %d/200" % len(rows))
A = [r[1] for r in rows]; G = [r[2] for r in rows]
print("盲判 vs 金标v5:  一致率 %.1f%% | Cohen kappa %.3f" % (sum(1 for a,g in zip(A,G) if a==g)/len(rows)*100, kappa(A,G)))
for grp in ("争议条目","对照条目"):
    sub = [r for r in rows if r[3]==grp]
    if sub:
        a=[r[1] for r in sub]; g=[r[2] for r in sub]
        print("  %s(n=%d): 一致率 %.1f%% | kappa %.3f" % (grp, len(sub), sum(1 for x,y in zip(a,g) if x==y)/len(sub)*100, kappa(a,g)))
# B 的冲突条目: 盲判站在哪边
con = [r for r in rows if r[4].startswith("冲突:")]
if con:
    gold_side = sum(1 for r in con if r[1]==r[2])
    print("  B冲突条目(n=%d): 盲判与金标v5一致 %d 条 (%.0f%%)" % (len(con), gold_side, gold_side/len(con)*100))
# 盲判 vs B 非冲突裁决
sub = [r for r in rows if r[3]=="争议条目" and r[4] in ("model","gold")]
if sub:
    a=[r[1] for r in sub]; b=["不符合" if r[4]=="model" else "符合" for r in sub]
    print("  盲判 vs B裁决(n=%d): 一致率 %.1f%% | kappa %.3f" % (len(sub), sum(1 for x,y in zip(a,b) if x==y)/len(sub)*100, kappa(a,b)))
''', encoding="utf-8")
print("写出", kappa)

from collections import Counter
print()
print("抽样构成: 争议 74 (含 B 冲突 12) + 对照 126 (v5不符 63 / v5符合 63)")
print("task 覆盖:", len(set(i['task'] for i in items)), "| 规则覆盖:", len(set(i['rule_id'] for i in items)), "/49")
