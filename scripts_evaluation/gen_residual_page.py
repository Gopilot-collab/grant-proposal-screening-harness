#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_residual_page.py — test4 seq 残余争议 (31 对) 裁决台: 坐实 ~92% 上界。"""
import csv, json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
OUT_HTML = BASE / "gold_audit" / "test4_residual_裁决台.html"
PKG = BASE / "grant_pkg/grant_audit"
ROOT = Path("results/grant_test4/with_harness/jb/dataset/grant_audit")
TASKS = ["task9","task13","task16","task20"]

gold = {}
for r in csv.DictReader((BASE/"gold_audit/gold_labels_v4_20261124.csv").open(encoding="gbk"), delimiter="\t"):
    gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
def rd(p):
    for enc in ("utf-8-sig","utf-8","gbk"):
        try:
            with open(p, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r for r in csv.DictReader(f) if r.get("rule_id")}
        except UnicodeDecodeError: continue
    return {}
sids, taskname = {}, {}
for t in TASKS:
    pdf = sorted((PKG/t/"task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（","_").replace("）","_")
    sids[t] = [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]
    taskname[t] = pdf.stem[:24]

items = []
for t in TASKS:
    for rid in range(1,50):
        gg = gold.get((sids[t],rid))
        if gg is None or gg=="不符合": continue
        recs, n = [], 0
        for lb in ["lib1","lib2","lib3"]:
            row = rd(ROOT/t/"model_output"/f"jb-oc-libtest__grant_audit__{t}__{lb}"/"audit_report.csv").get(rid)
            if row and row["judgment"].strip()=="不符合":
                n += 1
                recs.append({"lb": lb, "loc": row.get("evidence_locator","").strip(),
                             "ev": row.get("evidence_text","").strip(), "df": row.get("defect_detail","").strip()})
        if n==0: continue
        samp = recs[0]
        items.append({"task": t, "rule": rid, "nf": n,
                      "rule_text": rd(ROOT/t/"model_output"/f"jb-oc-libtest__grant_audit__{t}__lib1"/"audit_report.csv").get(rid,{}).get("rule_text",""),
                      "loc": samp["loc"], "ev": samp["ev"], "df": samp["df"]})
items.sort(key=lambda x: -x["nf"])
print("残余争议:", len(items), "对 | 3/3:", sum(1 for i in items if i["nf"]==3))

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8" />
<title>残余争议裁决台 · 坐实 92%</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:"Microsoft YaHei",Arial,sans-serif;background:#F5F7F9;color:#1F2A37}
header{background:#0F3D5C;color:#fff;padding:12px 22px;position:sticky;top:0;z-index:10;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header h1{font-size:15px;margin:0}
.live{display:flex;gap:12px;font-size:12px;align-items:center;flex-wrap:wrap}
.live b{font-size:17px}
.pill{padding:3px 10px;border-radius:10px;background:rgba(255,255,255,.14)}
.pill.good{background:#2E7D5B}
.wrap{max-width:1180px;margin:0 auto;padding:14px}
.tip{font-size:13px;color:#4B5A6A;background:#fff;border:1px solid #DDE3E8;border-radius:8px;padding:10px 14px;margin:0 auto 12px;max-width:1180px}
.card{background:#fff;border:1px solid #DDE3E8;border-radius:8px;margin-bottom:10px;overflow:hidden}
.card.done{border-left:4px solid #2E7D5B}
.ch{display:flex;align-items:center;gap:11px;padding:9px 15px;background:#EAF1F6;flex-wrap:wrap;cursor:pointer}
.no{background:#0F3D5C;color:#fff;border-radius:4px;padding:2px 8px;font-size:12px;font-weight:bold}
.tag{border-radius:4px;padding:2px 8px;font-size:11px;font-weight:bold;color:#fff}
.t3{background:#C0392B}.t2{background:#B7791F}.t1{background:#8A94A2}
.rid{font-weight:bold;font-size:14px;color:#0F3D5C}
.rt{flex:1;min-width:200px;font-size:13px;color:#4B5A6A}
.cnt{font-size:12px;color:#8A94A2}
.body{padding:10px 15px;display:none}
.card.open .body{display:block}
.ev{padding:4px 0;font-size:13px;color:#4B5A6A;border-bottom:1px dashed #E8ECF0}
.ev b{color:#0F3D5C}
.df{color:#C0392B;font-size:13px;padding:6px 0;line-height:1.5}
.acts{padding:9px 15px;background:#F5F7F9;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
button{font-family:inherit;font-size:13px;padding:6px 15px;border-radius:6px;cursor:pointer;border:1px solid #DDE3E8;background:#fff}
button.p{background:#C0392B;color:#fff;border-color:#C0392B}
button.g{background:#2E7D5B;color:#fff;border-color:#2E7D5B}
.state{font-size:13px;color:#4B5A6A}
.tools{max-width:1180px;margin:0 auto 12px;padding:0 16px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
</style></head><body>
<header>
  <h1>残余争议裁决台 · 坐实 seq 的 92% 上界</h1>
  <div class="live">
    <span class="pill">已裁决 <b id="done">0</b> / __TOTAL__</span>
    <span class="pill good" id="pacc">对齐精度 <b>81.1%</b> (下界)</span>
    <span class="pill" id="pfn">FN <b>28</b></span>
    <span class="pill" id="pfp">FP <b>83</b></span>
  </div>
</header>
<div class="wrap"><div class="tip">
  这 31 条是 test4 上 seq 判"不符合"而当前金标判"符合"、<b>从未被裁决</b>的残余争议。
  裁决为"模型对（金标漏报）"会把该条回填为真缺陷——每成立一条 3/3 票型条目，对齐精度 +0.51pp。
  裁完 3/3 的 25 条，81.1% 的下界即收敛为实测值（估计 ~92%）。
</div></div>
<div class="tools">
  <button onclick="expandAll()">展开全部</button>
  <button onclick="collapseAll()">收起全部</button>
  <button onclick="resetAll()">清空</button>
  <button class="g" onclick="exportCSV()">导出 CSV</button>
  <span style="font-size:12px;color:#8A94A2">自动保存在本机浏览器</span>
</div>
<div class="wrap" id="list"></div>
<script>
const ITEMS=__ITEMS__;const KEY='gold_adj_test4_residual';const N=588,BASE_M=477,BASE_FN=28,BASE_FP=83;
let V=JSON.parse(localStorage.getItem(KEY)||'{}');
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function recalc(){
  var m=BASE_M,fn=BASE_FN,fp=BASE_FP,nf3=0,nf2=0;
  ITEMS.forEach(function(it){
    if(V[it.task+':'+it.rule]!=='model')return;
    if(it.nf==3){m+=3;fn+=0;fp-=3;}else if(it.nf==2){m+=1;fp-=2;fn+=1;}else{m-=1;fp-=1;fn+=2;}
  });
  document.getElementById('pacc').innerHTML='对齐精度 <b>'+(m/N*100).toFixed(1)+'%</b>';
  document.getElementById('pfn').innerHTML='FN <b>'+fn+'</b>';
  document.getElementById('pfp').innerHTML='FP <b>'+fp+'</b>';
  document.getElementById('done').textContent=Object.keys(V).length;
}
function card(it){
  var v=V[it.task+':'+it.rule];
  var tn=it.nf==3?'3/3 票型':(it.nf==2?'2/3 票型':'1/3 票型');
  var tc=it.nf==3?'t3':(it.nf==2?'t2':'t1');
  var ev='<div class="ev"><b>证据定位</b> '+esc(it.loc||'—')+'</div>'
       +'<div class="ev"><b>引用原文</b> '+esc(it.ev||'—')+'</div>'
       +((it.df)?'<div class="df"><b>缺陷说明</b> '+esc(it.df.slice(0,900))+(it.df.length>900?' …':'')+'</div>':'');
  var k=it.task+"',"+it.rule+",'";
  var btn='<button onclick="setv(\''+k+'gold\')">金标对（seq 误报）'+(v==='gold'?' ✓':'')+'</button>'
        +'<button onclick="setv(\''+k+'model\')">模型对（金标漏报）'+(v==='model'?' ✓':'')+'</button>';
  var st=v==='gold'?'已判：金标正确':v==='model'?'已判：金标漏报（回填为真缺陷）':'待裁决';
  return '<div class="card'+(v?' done':'')+(v?' open':'')+'" id="c'+it.task+it.rule+'">'
    +'<div class="ch" onclick="tog(\''+it.task+it.rule+'\')"><span class="no">'+it.task+'·R'+it.rule+'</span>'
    +'<span class="tag '+tc+'">'+tn+'</span>'
    +'<span class="rt">'+esc(it.rule_text)+'</span>'
    +'<span class="cnt">seq '+it.nf+'/3</span></div>'
    +'<div class="body">'+ev+'</div>'
    +'<div class="acts">'+btn+'<span class="state">'+st+'</span></div></div>';
}
function render(){document.getElementById('list').innerHTML=ITEMS.map(card).join('');recalc();}
function tog(id){document.getElementById('c'+id).classList.toggle('open');}
function expandAll(){ITEMS.forEach(function(it){document.getElementById('c'+it.task+it.rule).classList.add('open');});}
function collapseAll(){ITEMS.forEach(function(it){document.getElementById('c'+it.task+it.rule).classList.remove('open');});}
function setv(k,v){if(V[k]===v)delete V[k];else V[k]=v;localStorage.setItem(KEY,JSON.stringify(V));render();}
function resetAll(){V={};localStorage.setItem(KEY,'{}');render();}
function exportCSV(){
  var out=[['task','rule_id','nf','verdict']];
  ITEMS.forEach(function(it){out.push([it.task,it.rule,it.nf,V[it.task+':'+it.rule]||'']);});
  var b=new Blob(['\uFEFF'+out.map(function(r){return r.join(',');}).join('\n')],{type:'text/csv;charset=utf-8'});
  var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='test4_residual_裁决结果.csv';a.click();
}
render();
</script></body></html>
"""
html = HTML.replace("__ITEMS__", json.dumps(items, ensure_ascii=False)).replace("__TOTAL__", str(len(items)))
OUT_HTML.write_text(html, encoding="utf-8")
print("写出", OUT_HTML)
# 同步生成 CSV 工作单
p = BASE/"gold_audit/test4_residual_裁决工作单.csv"
with p.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["task","rule_id","seq_nf","rule_text","evidence_locator","evidence_text","defect_detail","verdict"])
    for it in items:
        w.writerow([it["task"], it["rule"], it["nf"], it["rule_text"], it["loc"], it["ev"], it["df"], ""])
print("写出", p)
