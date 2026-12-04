#!/usr/bin/env python3
__authors__ = "e-Oli & Gemini (Google)"
__license__ = "MIT"
__story__ = "Co-créé en 1h16 (42 versions) le 04/12/2026 par e-Oli & Gemini"
import os, re, html, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date
from collections import defaultdict
from difflib import SequenceMatcher
from icalendar import Calendar
from flask import Flask, request, jsonify, send_file

app = Flask(__name__)
CONF = os.path.expanduser("~/.config/radar-agenda")
URLS = os.path.join(CONF, "urls.txt")
CACHE = os.path.join(CONF, "cache")
HTML = os.path.join(CONF, "index.html")
os.makedirs(CACHE, exist_ok=True)

def clean(t):
    if not t: return ""
    t = re.sub(r"<style[^>]*>.*?</style>", " ", t, flags=re.S|re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()

def norm(t):
    t = re.sub(r"[^\w\s]", " ", t.lower())
    return re.sub(r"\s+", " ", re.sub(r"\b(payant|gratuit|reservation|réservation)\b", " ", t)).strip()

def dl(a):
    i, u = a
    cf = os.path.join(CACHE, f"cal_{i}.ics")
    try:
        d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=12).read()
        open(cf, "wb").write(d)
        return d
    except Exception:
        return open(cf, "rb").read() if os.path.exists(cf) else b""

@app.route("/icon.png")
def icon(): return send_file("/home/e-oli/.local/share/icons/hicolor/256x256/apps/agenda-zerodoublon.png")

@app.route("/")
def index(): return send_file(HTML)

@app.route("/api/events")
def events():
    urls = list(dict.fromkeys([u.strip() for u in open(URLS, errors="ignore") if u.strip().startswith("http")])) if os.path.exists(URLS) else []
    force = request.args.get("force") == "1"
    if force and urls:
        with ThreadPoolExecutor(max_workers=8) as ex: blocks = [b for b in ex.map(dl, enumerate(urls)) if b]
    else:
        blocks = [open(os.path.join(CACHE, f"cal_{i}.ics"), "rb").read() if os.path.exists(os.path.join(CACHE, f"cal_{i}.ics")) else dl((i, u)) for i, u in enumerate(urls)]
    evs, seen_names = [], {}
    for i, raw in enumerate(blocks):
        if not raw: continue
        cal = Calendar.from_ical(raw)
        base_n = str(cal.get("X-WR-CALNAME", f"Agenda #{i+1}")).strip(); seen_names[base_n] = seen_names.get(base_n, 0) + 1; cname = base_n if seen_names[base_n] == 1 else f"{base_n} (#{seen_names[base_n]})"
        for c in cal.walk("VEVENT"):
            s = str(c.get("SUMMARY", "(Sans titre)")).strip()
            det = (clean(str(c.get("LOCATION", ""))) + " — " + clean(str(c.get("DESCRIPTION", "")))).strip(" —")[:160]
            dts = c.get("DTSTART")
            if not dts: continue
            dt = dts.dt
            if isinstance(dt, datetime): sk, ds, ts = dt.strftime("%Y-%m-%d %H:%M"), dt.strftime("%d/%m/%Y"), dt.strftime("%H:%M")
            elif isinstance(dt, date): sk, ds, ts = dt.strftime("%Y-%m-%d 00:00"), dt.strftime("%d/%m/%Y"), "Journée"
            else: continue
            evs.append({"sort": sk, "date": ds, "time": ts, "cal": cname, "title": s, "details": det, "norm": norm(s), "dup": False, "rep": False, "diag": ""})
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
    evs.sort(key=lambda x: x["sort"])
    return jsonify({"events": evs})

@app.route("/api/urls", methods=["GET", "POST"])
def api_urls():
    if request.method == "POST":
        open(URLS, "w", encoding="utf-8").write(request.get_data(as_text=True).strip() + "\n")
        for f in os.listdir(CACHE): os.remove(os.path.join(CACHE, f))
        return "OK"
    urls = [u.strip() for u in open(URLS, encoding="utf-8", errors="ignore") if u.strip().startswith("http")] if os.path.exists(URLS) else []
    res = []
    for i, u in enumerate(urls):
        cf = os.path.join(CACHE, f"cal_{i}.ics")
        name, cnt = f"Sous-agenda #{i+1}", 0
        if os.path.exists(cf):
            try:
                cal = Calendar.from_ical(open(cf, "rb").read())
                name = str(cal.get("X-WR-CALNAME", name)).strip()
                cnt = sum(1 for _ in cal.walk("VEVENT"))
            except Exception: pass
        res.append({"url": u, "name": name, "count": cnt})
    return jsonify(res)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765)
