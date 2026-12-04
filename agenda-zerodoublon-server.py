#!/usr/bin/env python3
__authors__ = "e-Oli & Gemini (Google)"
import os, re, io, json, html, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date
from collections import defaultdict
from difflib import SequenceMatcher
from icalendar import Calendar
from flask import Flask, request, jsonify, send_file, Response

app = Flask(__name__)
CONF = os.path.expanduser("~/.config/agenda-zerodoublon")
URLS, SETTINGS, CACHE, HTML = [os.path.join(CONF, x) for x in ("urls.txt", "settings.json", "cache", "index.html")]
os.makedirs(CACHE, exist_ok=True)

def cfg():
    try: return json.load(open(SETTINGS, encoding="utf-8"))
    except Exception: return {"disable_alarms": True}

def clean(t):
    if not t: return ""
    t = re.sub(r"<style[^>]*>.*?</style>", " ", t, flags=re.S|re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()

def norm(t):
    t = re.sub(r"[^\w\s]", " ", t.lower())
    return re.sub(r"\s+", " ", re.sub(r"(payant|gratuit|reservation|réservation)", " ", t)).strip()

def dl(a):
    i, u = a; cf = os.path.join(CACHE, f"cal_{i}.ics")
    try:
        d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=12).read()
        open(cf, "wb").write(d); return d
    except Exception: return open(cf, "rb").read() if os.path.exists(cf) else b""

def strip_alarms(ev):
    ev.subcomponents = [s for s in ev.subcomponents if getattr(s, "name", "") != "VALARM"]
    for k in list(ev.keys()):
        if "ALARM" in str(k).upper(): del ev[k]

@app.route("/icon.png")
def icon(): return send_file("/home/e-oli/.local/share/icons/hicolor/256x256/apps/agenda-zerodoublon.png")

@app.route("/")
def index(): return send_file(HTML)

@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    c = cfg()
    if request.method == "POST":
        b = request.get_json(silent=True) or {}
        if "disable_alarms" in b: c["disable_alarms"] = bool(b["disable_alarms"])
        json.dump(c, open(SETTINGS, "w", encoding="utf-8"))
    return jsonify(c)

@app.route("/api/events")
def events():
    dis = cfg().get("disable_alarms", True)
    urls = list(dict.fromkeys([u.strip() for u in open(URLS, errors="ignore") if u.strip().startswith("http")])) if os.path.exists(URLS) else []
    if request.args.get("force") == "1" and urls:
        with ThreadPoolExecutor(max_workers=8) as ex: blocks = [b for b in ex.map(dl, enumerate(urls)) if b]
    else:
        blocks = [open(os.path.join(CACHE, f"cal_{i}.ics"), "rb").read() if os.path.exists(os.path.join(CACHE, f"cal_{i}.ics")) else dl((i, u)) for i, u in enumerate(urls)]
    evs, seen_n, tot_al = [], {}, 0
    for i, raw in enumerate(blocks):
        if not raw: continue
        cal = Calendar.from_ical(raw)
        bn = str(cal.get("X-WR-CALNAME", f"Agenda #{i+1}")).strip(); seen_n[bn] = seen_n.get(bn, 0) + 1
        cn = bn if seen_n[bn] == 1 else f"{bn} (#{seen_n[bn]})"
        for c in cal.walk("VEVENT"):
            s = str(c.get("SUMMARY", "(Sans titre)")).strip()
            det = (clean(str(c.get("LOCATION", ""))) + " — " + clean(str(c.get("DESCRIPTION", "")))).strip(" —")[:160]
            dts = c.get("DTSTART")
            if not dts: continue
            dt = dts.dt
            if isinstance(dt, datetime): sk, ds, ts = dt.strftime("%Y-%m-%d %H:%M"), dt.strftime("%d/%m/%Y"), dt.strftime("%H:%M")
            elif isinstance(dt, date): sk, ds, ts = dt.strftime("%Y-%m-%d 00:00"), dt.strftime("%d/%m/%Y"), "Journée"
            else: continue
            al = sum(1 for sub in c.subcomponents if getattr(sub, "name", "") == "VALARM"); tot_al += al
            evs.append({"sort": sk, "date": ds, "time": ts, "cal": cn, "title": s, "details": det, "norm": norm(s), "dup": False, "rep": False, "diag": "", "alarms": al})
    by_day = defaultdict(list)
    for idx, e in enumerate(evs): by_day[e["date"]].append(idx)
    for idx, e in enumerate(evs):
        ed, dh = 0, 0
        for j in by_day[e["date"]]:
            if j != idx and (e["norm"] == evs[j]["norm"] or SequenceMatcher(None, e["norm"], evs[j]["norm"]).ratio() >= 0.88):
                if e["time"] == evs[j]["time"]: ed += 1
                else: dh += 1
        if ed: e["dup"], e["diag"] = True, f"🚨 DOUBLON DATE + HEURE ({ed+1}x)"
        elif dh: e["rep"], e["diag"] = True, f"🟠 Même jour / heure diff. ({dh+1}x)"
        if e["alarms"] > 0:
            at = f"🔕 {e['alarms']} alarme(s) coupée(s)" if dis else f"🔔 {e['alarms']} alarme(s)"
            e["diag"] = (e["diag"] + " • " + at).strip(" •")
    evs.sort(key=lambda x: x["sort"])
    return jsonify({"events": evs, "disable_alarms": dis, "total_alarms": tot_al})

@app.route("/agenda-unifie.ics")
def unified_ics():
    dis = cfg().get("disable_alarms", True)
    urls = list(dict.fromkeys([u.strip() for u in open(URLS, errors="ignore") if u.strip().startswith("http")])) if os.path.exists(URLS) else []
    out = Calendar(); out.add("prodid", "-//Agenda ZeroDoublon//FR"); out.add("version", "2.0"); out.add("x-wr-calname", "Agenda ZéroDoublon")
    seen = set()
    for i, u in enumerate(urls):
        cf = os.path.join(CACHE, f"cal_{i}.ics")
        raw = open(cf, "rb").read() if os.path.exists(cf) else dl((i, u))
        if not raw: continue
        for c in Calendar.from_ical(raw).walk("VEVENT"):
            dts = c.get("DTSTART")
            if not dts: continue
            dt = dts.dt; k = (norm(str(c.get("SUMMARY", ""))), dt.strftime("%Y-%m-%d %H:%M") if isinstance(dt, datetime) else dt.strftime("%Y-%m-%d"))
            if k in seen: continue
            seen.add(k)
            if dis: strip_alarms(c)
            out.add_component(c)
    return Response(out.to_ical(), mimetype="text/calendar", headers={"Content-Disposition": "inline; filename=agenda-zerodoublon.ics"})

@app.route("/api/clean-ics", methods=["POST"])
def clean_ics():
    f = request.files.get("file")
    if not f: return "Aucun fichier", 400
    cal = Calendar.from_ical(f.read())
    for c in cal.walk("VEVENT"): strip_alarms(c)
    return send_file(io.BytesIO(cal.to_ical()), mimetype="text/calendar", as_attachment=True, download_name=os.path.splitext(f.filename or "agenda")[0]+"_sans-alarmes.ics")

@app.route("/api/urls", methods=["GET", "POST"])
def api_urls():
    if request.method == "POST":
        open(URLS, "w", encoding="utf-8").write(request.get_data(as_text=True).strip() + chr(10))
        for f in os.listdir(CACHE): os.remove(os.path.join(CACHE, f))
        return "OK"
    urls = [u.strip() for u in open(URLS, encoding="utf-8", errors="ignore") if u.strip().startswith("http")] if os.path.exists(URLS) else []
    res = []
    for i, u in enumerate(urls):
        cf = os.path.join(CACHE, f"cal_{i}.ics"); name, cnt = f"Sous-agenda #{i+1}", 0
        if os.path.exists(cf):
            try: cal = Calendar.from_ical(open(cf, "rb").read()); name = str(cal.get("X-WR-CALNAME", name)).strip(); cnt = sum(1 for _ in cal.walk("VEVENT"))
            except Exception: pass
        res.append({"url": u, "name": name, "count": cnt})
    return jsonify(res)

if __name__ == "__main__": app.run(host="127.0.0.1", port=8765)
