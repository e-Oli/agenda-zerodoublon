#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, re, html, urllib.request
from datetime import datetime, date
from collections import defaultdict
from difflib import SequenceMatcher
from icalendar import Calendar
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)
CONF_DIR = os.path.expanduser("~/.config/radar-agenda")
URL_FILE = os.path.join(CONF_DIR, "urls.txt")
CACHE_DIR = os.path.join(CONF_DIR, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

def clean_html(t):
    if not t: return ""
    t = re.sub(r"<style[^>]*>.*?</style>", " ", t, flags=re.S|re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()

def norm_title(t):
    t = re.sub(r"[^\w\s]", " ", t.lower())
    t = re.sub(r"\b(payant|gratuit|reservation|réservation)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def load_events():
    urls = [u.strip() for u in open(URL_FILE, encoding="utf-8", errors="ignore") if u.strip().startswith("http")] if os.path.exists(URL_FILE) else []
    blocks, errs = [], []
    def _dl(a):
        i,u=a; cf=os.path.join(CACHE_DIR,f"cal_{i}.ics")
        try: d=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=12).read(); open(cf,"wb").write(d); return d
        except Exception: return open(cf,"rb").read() if os.path.exists(cf) else b""
    with ThreadPoolExecutor(max_workers=8) as ex: blocks=[b for b in ex.map(_dl,enumerate(urls)) if b]
    for i, u in enumerate([]):
        cf = os.path.join(CACHE_DIR, f"cal_{i}.ics")
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=15).read()
            open(cf, "wb").write(data); blocks.append(data)
        except Exception as ex:
            errs.append(str(ex))
            if os.path.exists(cf): blocks.append(open(cf, "rb").read())
    parsed = []
    for i, raw in enumerate(blocks):
        cal = Calendar.from_ical(raw)
        cname = str(cal.get("X-WR-CALNAME", f"Agenda #{i+1}")).strip()
        for c in cal.walk("VEVENT"):
            s = str(c.get("SUMMARY", "(Sans titre)")).strip()
            loc = clean_html(str(c.get("LOCATION", "")))
            dsc = clean_html(str(c.get("DESCRIPTION", "")))
            det = (loc + " — " + dsc).strip(" —")[:180]
            dts = c.get("DTSTART")
            if not dts: continue
            dt = dts.dt
            if isinstance(dt, datetime): sk, ds, ts = dt.strftime("%Y-%m-%d %H:%M"), dt.strftime("%d/%m/%Y"), dt.strftime("%H:%M")
            elif isinstance(dt, date): sk, ds, ts = dt.strftime("%Y-%m-%d 00:00"), dt.strftime("%d/%m/%Y"), "Journée"
            else: continue
            parsed.append({"sort": sk, "date": ds, "time": ts, "cal": cname, "title": s, "details": det, "norm": norm_title(s), "dup": False, "rep": False, "diag": ""})
    by_day = defaultdict(list)
    for idx, ev in enumerate(parsed):
        by_day[ev["date"]].append(idx)
    dups = 0
    for idx, ev in enumerate(parsed):
        exact_dt, same_day_diff_h = 0, 0
        for j in by_day[ev["date"]]:
            if j == idx: continue
            sim = SequenceMatcher(None, ev["norm"], parsed[j]["norm"]).ratio()
            if ev["norm"] == parsed[j]["norm"] or sim >= 0.88:
                if ev["time"] == parsed[j]["time"]:
                    exact_dt += 1
                else:
                    same_day_diff_h += 1
        if exact_dt > 0:
            ev["dup"], ev["diag"] = True, f"🚨 DOUBLON DATE + HEURE ({exact_dt+1}x)"; dups += 1
        elif same_day_diff_h > 0:
            ev["rep"], ev["diag"] = True, f"🟠 Même jour / heure diff. ({same_day_diff_h+1}x)"
    parsed.sort(key=lambda x: x["sort"], reverse=True)
    return parsed, dups, len(urls), errs

HTML = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Radar Agenda — Loupe & Doublons</title>
<style>body{background:#12141a;color:#e6e9ef;font-family:"Noto Sans",sans-serif;margin:0;padding:18px}.top{display:flex;gap:12px;align-items:center;margin-bottom:12px;position:sticky;top:0;background:#12141a;padding:8px 0;z-index:10}input{flex:1;background:#1c2029;color:#fff;border:2px solid #38bdf8;border-radius:10px;padding:12px 16px;font-size:16px;outline:none}button{background:#252a36;color:#e6e9ef;border:1px solid #384152;border-radius:10px;padding:12px 18px;font-size:14px;font-weight:bold;cursor:pointer}button:hover{border-color:#38bdf8;background:#2f3646}button.active{background:#b91c1c;color:#fff;border-color:#ef4444}button.primary{background:#0284c7;color:#fff;border:none}.bar{display:flex;justify-content:space-between;margin-bottom:12px;font-weight:bold;color:#94a3b8}.alert{color:#f87171;font-size:15px}table{width:100%;border-collapse:collapse;background:#181b22;border-radius:10px;overflow:hidden}th{background:#20242e;color:#38bdf8;text-align:left;padding:12px;position:sticky;top:64px;cursor:pointer;user-select:none}th:hover{background:#29303d}td{padding:10px 12px;border-bottom:1px solid #262b36;font-size:14px}tr:hover{background:#232834}tr.dup{background:#4c1d1d !important}tr.rep{background:#3b2c14}.badge{background:#0369a1;padding:3px 8px;border-radius:6px;font-size:12px}dialog{background:#1c2029;color:#fff;border:1px solid #38bdf8;border-radius:12px;width:760px;max-width:92vw;padding:22px;box-shadow:0 20px 50px rgba(0,0,0,0.7)}textarea{width:100%;height:140px;background:#12141a;color:#fff;border:1px solid #384152;border-radius:8px;padding:10px;margin:10px 0}</style></head><body>
<div class="top"><input id="q" placeholder="🔍 Rechercher une ville, une activité, une date (ex: Tournai, brocante, 09/2024)..." oninput="render()" autofocus><button id="bdup" onclick="toggleDup()">🚨 Doublons même jour</button><button class="primary" onclick="syncNow()">🔄 Actualiser Google</button><button onclick="openCfg()">⚙️ Sous-agendas (.ics)</button></div>
<div class="bar"><span id="stats">Chargement...</span><span id="al" class="alert"></span></div>
<table><thead><tr><th onclick="sortBy('sort')">Date ↕</th><th onclick="sortBy('time')">Heure ↕</th><th onclick="sortBy('cal')">Agenda ↕</th><th onclick="sortBy('title')">Activité / Événement ↕</th><th>Lieu / Détails</th><th onclick="sortBy('diag')">Diagnostic ↕</th></tr></thead><tbody id="tb"></tbody></table>
<dialog id="dlg"><h3>Sous-agendas Google (.ics) — 1 lien par ligne</h3><div style="display:flex;gap:8px;margin:12px 0"><input id="newUrl" type="password" placeholder="Coller un lien secret Google iCal..."><button class="primary" onclick="addU()">➕ Ajouter</button></div><div id="ulist" style="display:flex;flex-direction:column;gap:10px;max-height:320px;overflow-y:auto"></div><div style="text-align:right;margin-top:14px"><button onclick="document.getElementById(\x27dlg\x27).close()">Fermer</button></div></dialog>
<script>
let DATA=[], ONLY_DUP=false, ONLY_FUT=true, SORT_COL="sort", SORT_ASC=true;
const TODAY=new Date().toISOString().slice(0,10);
async function syncNow(){
  document.getElementById("stats").textContent="⏳ Synchronisation Google en cours...";
  const r=await fetch("/api/events");
  const j=await r.json();
  DATA=j.events||[];
  document.getElementById("bfut").classList.toggle("primary",ONLY_FUT);
  DATA.sort((a,b)=>(a.sort||"").localeCompare(b.sort||""));
  render();
}
function toggleFut(){ ONLY_FUT=!ONLY_FUT; document.getElementById("bfut").classList.toggle("primary",ONLY_FUT); render(); }
function toggleDup(){ ONLY_DUP=!ONLY_DUP; document.getElementById("bdup").classList.toggle("active",ONLY_DUP); render(); }
function sortBy(col){ if(SORT_COL===col) SORT_ASC=!SORT_ASC; else { SORT_COL=col; SORT_ASC=true; } DATA.sort((a,b)=>(a[col]||"").localeCompare(b[col]||"")*(SORT_ASC?1:-1)); render(); }
function render(){
  const q=document.getElementById("q").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const tb=document.getElementById("tb");
  let html="", n=0, dupShown=0;
  for(const e of DATA){
    if(ONLY_FUT && (e.sort||"").slice(0,10) < TODAY) continue;
    if(ONLY_DUP && !e.dup) continue;
    const hay=(e.date+" "+e.time+" "+e.cal+" "+e.title+" "+e.details+" "+e.diag).toLowerCase();
    if(q.length && !q.every(w=>hay.includes(w))) continue;
    n++; if(e.dup) dupShown++;
    html+=`<tr onclick="navigator.clipboard.writeText(this.innerText)" title="Cliquer pour copier" class="${e.dup?"dup":(e.rep?"rep":"")}"><td><b>${e.date}</b></td><td>${e.time}</td><td><span class="badge">${e.cal}</span></td><td><b>${e.title}</b></td><td>${e.details}</td><td>${e.diag}</td></tr>`;
  }
  tb.innerHTML=html;
  document.getElementById("stats").textContent=`📊 ${n} événement(s) affiché(s) sur ${DATA.length} au total`;
  document.getElementById("al").textContent=dupShown?`🚨 ${dupShown} doublon(s) exact(s) dans cette vue !`:"✅ Aucun doublon exact dans cette vue";
}
async function openCfg(){
  const r=await fetch("/api/urls");
  const lines=(await r.text()).split("\n").filter(Boolean);
  const box=document.getElementById("ulist");
  box.innerHTML="";
  lines.forEach((u,i)=>{
    const row=document.createElement("div");
    row.style.cssText="background:#252a36;padding:12px;border-radius:8px;display:flex;justify-content:space-between;align-items:center;gap:10px";
    const sp=document.createElement("span");
    sp.style.cssText="font-family:monospace;color:#94a3b8;word-break:break-all";
    sp.textContent="🔒 Sous-agenda #"+(i+1)+" : ••••••••••••••••••••";
    const btns=document.createElement("div");
    btns.style.cssText="display:flex;gap:6px;flex-shrink:0";
    const b1=document.createElement("button");
    b1.textContent="👁️";
    b1.onclick=()=>{ sp.textContent=sp.textContent.includes("••")?u:"🔒 Sous-agenda #"+(i+1)+" : ••••••••••••••••••••"; };
    const b2=document.createElement("button");
    b2.textContent="🗑️";
    b2.style.background="#7f1d1d";
    b2.onclick=()=>delU(i);
    btns.append(b1,b2);
    row.append(sp,btns);
    box.append(row);
  });
  document.getElementById("dlg").showModal();
}
async function addU(){
  const u=document.getElementById("newUrl").value.trim();
  if(!u) return;
  const r=await fetch("/api/urls");
  const lines=(await r.text()).split("\n").filter(Boolean);
  lines.push(u);
  await fetch("/api/urls",{method:"POST",body:lines.join("\n")});
  document.getElementById("newUrl").value="";
  openCfg(); syncNow();
}
async function delU(i){
  const r=await fetch("/api/urls");
  const lines=(await r.text()).split("\n").filter(Boolean);
  lines.splice(i,1);
  await fetch("/api/urls",{method:"POST",body:lines.join("\n")});
  openCfg(); syncNow();
}
syncNow();
</script></body></html>"""

@app.route("/")
def index(): return render_template_string(HTML)

@app.route("/api/events")
def api_events():
    evs, dups, ucount, errs = load_events()
    return jsonify({"events": evs, "dups": dups, "urls_count": ucount, "errors": errs})

@app.route("/api/urls", methods=["GET", "POST"])
def api_urls():
    if request.method == "POST":
        open(URL_FILE, "w", encoding="utf-8").write(request.get_data(as_text=True).strip() + chr(10))
        return "OK"
    return open(URL_FILE, encoding="utf-8", errors="ignore").read() if os.path.exists(URL_FILE) else ""

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765)
