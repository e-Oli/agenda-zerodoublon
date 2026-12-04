import shutil
#!/usr/bin/env python3
__authors__ = "e-Oli & Gemini (Google)"
import os, re, io, gzip, json, html, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date
from collections import defaultdict
from difflib import SequenceMatcher
from icalendar import Calendar
from flask import Flask, request, jsonify, redirect, send_file, Response

app = Flask(__name__)
CONF = os.path.expanduser("~/.config/agenda-zerodoublon")
URLS, SETTINGS, CACHE, HTML = [os.path.join(CONF, x) for x in ("urls.txt", "settings.json", "cache", "index.html")]
os.makedirs(CACHE, exist_ok=True)
MEM_CACHE = None; MEM_GZ = None; PARSED_F = os.path.join(CONF, "parsed_cache.json"); HIST_F = os.path.join(CONF, "history.json")

def log_hist(mode, dups, alarms, details):
    hist = json.load(open(HIST_F, encoding="utf-8")) if os.path.exists(HIST_F) else []
    hist.insert(0, {"ts": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "mode": mode, "dups": dups, "alarms": alarms, "details": details[:100]})
    json.dump(hist[:50], open(HIST_F, "w", encoding="utf-8"), ensure_ascii=False)

def cfg():
    try: d = json.load(open(SETTINGS, encoding="utf-8"))
    except Exception: d = {}
    d.setdefault("disable_alarms", True); d.setdefault("map_provider", "gmaps"); d.setdefault("disabled_urls", []); return d

def save_cfg(d): json.dump(d, open(SETTINGS, "w", encoding="utf-8"), indent=2)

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
    global MEM_CACHE
    c = cfg()
    if request.method == "POST":
        b = request.get_json(silent=True) or {}
        if "disable_alarms" in b: c["disable_alarms"] = bool(b["disable_alarms"])
        if "map_provider" in b and b["map_provider"] in ("osm", "gmaps"): c["map_provider"] = b["map_provider"]
        MEM_CACHE = None; MEM_GZ = None; os.path.exists(PARSED_F) and os.remove(PARSED_F)
        if "disabled_urls" in b: c["disabled_urls"] = list(b["disabled_urls"])
        MEM_CACHE = None; MEM_GZ = None; os.path.exists(PARSED_F) and os.remove(PARSED_F)
        save_cfg(c)
    return jsonify(c)
@app.route("/api/events")
def events():
    global MEM_CACHE
    global MEM_GZ
    def send_gz(obj):
        global MEM_GZ
        if MEM_GZ is None:
            MEM_GZ = gzip.compress(json.dumps(obj, separators=(",", ":")).encode("utf-8"), compresslevel=4)
        return Response(MEM_GZ, mimetype="application/json", headers={"Content-Encoding": "gzip"})
    if request.args.get("force") != "1":
        if MEM_CACHE is not None: return send_gz(MEM_CACHE)
        if os.path.exists(PARSED_F):
            MEM_CACHE = json.load(open(PARSED_F, encoding="utf-8"))
            return send_gz(MEM_CACHE)
    c = cfg(); dis_al, dis_u = c["disable_alarms"], set(c["disabled_urls"])
    urls = list(dict.fromkeys([u.strip() for u in open(URLS, errors="ignore") if u.strip().startswith("http")])) if os.path.exists(URLS) else []
    if request.args.get("force") == "1" and urls:
        with ThreadPoolExecutor(max_workers=8) as ex: blocks = list(ex.map(dl, enumerate(urls)))
    else:
        blocks = [open(os.path.join(CACHE, f"cal_{i}.ics"), "rb").read() if os.path.exists(os.path.join(CACHE, f"cal_{i}.ics")) else dl((i, u)) for i, u in enumerate(urls)]
    evs, seen_n, tot_al = [], {}, 0
    for i, u in enumerate(urls):
        if u in dis_u or i >= len(blocks) or not blocks[i]: continue
        cal = Calendar.from_ical(blocks[i])
        bn = str(cal.get("X-WR-CALNAME", f"Agenda #{i+1}")).strip(); seen_n[bn] = seen_n.get(bn, 0) + 1
        cn = bn if seen_n[bn] == 1 else f"{bn} (#{seen_n[bn]})"
        for ev in cal.walk("VEVENT"):
            s = str(ev.get("SUMMARY", "(Sans titre)")).strip()
            loc_s, desc_s = clean(str(ev.get("LOCATION", ""))), clean(str(ev.get("DESCRIPTION", ""))); det = desc_s[:160]
            dts = ev.get("DTSTART")
            if not dts: continue
            dt = dts.dt
            if isinstance(dt, datetime): sk, ds, ts = dt.strftime("%Y-%m-%d %H:%M"), dt.strftime("%d/%m/%Y"), dt.strftime("%H:%M")
            elif isinstance(dt, date): sk, ds, ts = dt.strftime("%Y-%m-%d 00:00"), dt.strftime("%d/%m/%Y"), "Journée"
            else: continue
            al = sum(1 for sub in ev.subcomponents if getattr(sub, "name", "") == "VALARM"); tot_al += al
            evs.append({"sort": sk, "date": ds, "time": ts, "cal": cn, "title": s, "loc": loc_s, "desc": desc_s, "details": det, "norm": norm(s), "dup": False, "is_extra_dup": False, "rep": False, "diag": "", "alarms": al})
    by_day = defaultdict(list)
    for idx, e in enumerate(evs): by_day[e["date"]].append(idx)
    for idx, e in enumerate(evs):
        same_t, diff_t, first_idx = [], [], idx
        for j in by_day[e["date"]]:
            if j != idx and (e["norm"] == evs[j]["norm"] or (abs(len(e["norm"])-len(evs[j]["norm"])) <= 5 and e["norm"][:4] == evs[j]["norm"][:4] and SequenceMatcher(None, e["norm"], evs[j]["norm"]).ratio() >= 0.88)):
                if e["time"] == evs[j]["time"]:
                    same_t.append(evs[j]["cal"])
                    if j < first_idx: first_idx = j
                else: diff_t.append(evs[j]["cal"])
        if same_t:
            e["dup"] = True
            if idx != first_idx: e["is_extra_dup"], e["diag"] = True, "🗑️ Doublon supprimé (gardé 1x)"
            else: e["diag"] = f"✨ Fusionné ({len(same_t)+1}x)"
        elif diff_t: e["rep"], e["diag"] = True, f"🟠 Même jour / heure diff. ({len(diff_t)+1}x)"
        if e["alarms"] > 0:
            at = f"🔕 {e['alarms']} alarme(s) coupée(s)" if dis_al else f"🔔 {e['alarms']} alarme(s)"
            e["diag"] = (e["diag"] + " • " + at).strip(" •")
    evs.sort(key=lambda x: x["sort"])
    if request.args.get("force") == "1":
        dups_l = [f"✨ {e['cal']} : {e['title']} [{e['date']} {e['time']}]" for e in evs if e["is_extra_dup"]]
        log_hist("🔄 Synchronisation flux .ics unifié", len(dups_l), tot_al if dis_al else 0, dups_l)
    for e in evs: e.pop("norm", None)
    MEM_CACHE = {"events": evs, "disable_alarms": dis_al, "total_alarms": tot_al}
    MEM_GZ = None
    json.dump(MEM_CACHE, open(PARSED_F, "w", encoding="utf-8"))
    return send_gz(MEM_CACHE)
@app.route("/agenda-unifie.ics")
def unified_ics():
    c = cfg(); dis_al, dis_u = c["disable_alarms"], set(c["disabled_urls"])
    urls = list(dict.fromkeys([u.strip() for u in open(URLS, errors="ignore") if u.strip().startswith("http")])) if os.path.exists(URLS) else []
    out = Calendar(); out.add("prodid", "-//Agenda ZeroDoublon//FR"); out.add("version", "2.0"); out.add("x-wr-calname", "Agenda ZéroDoublon")
    seen = set()
    for i, u in enumerate(urls):
        if u in dis_u: continue
        cf = os.path.join(CACHE, f"cal_{i}.ics")
        raw = open(cf, "rb").read() if os.path.exists(cf) else dl((i, u))
        if not raw: continue
        for ev in Calendar.from_ical(raw).walk("VEVENT"):
            dts = ev.get("DTSTART")
            if not dts: continue
            dt = dts.dt; k = (norm(str(ev.get("SUMMARY", ""))), dt.strftime("%Y-%m-%d %H:%M") if isinstance(dt, datetime) else dt.strftime("%Y-%m-%d"))
            if k in seen: continue
            seen.add(k)
            if dis_al: strip_alarms(ev)
            out.add_component(ev)
    return Response(out.to_ical(), mimetype="text/calendar", headers={"Content-Disposition": "inline; filename=agenda-zerodoublon.ics"})

@app.route("/api/clean-ics", methods=["POST"])
def clean_ics():
    f = request.files.get("file")
    if not f: return "Aucun fichier", 400
    cal = Calendar.from_ical(f.read()); seen, kept = set(), []
    for ev in cal.walk("VEVENT"):
        dts = ev.get("DTSTART")
        if dts:
            dt = dts.dt; k = (norm(str(ev.get("SUMMARY", ""))), dt.strftime("%Y-%m-%d %H:%M") if isinstance(dt, datetime) else dt.strftime("%Y-%m-%d"))
            if k in seen: continue
            seen.add(k)
        strip_alarms(ev); kept.append(ev)
    cal.subcomponents = [s for s in cal.subcomponents if getattr(s, "name", "") != "VEVENT"] + kept
    return send_file(io.BytesIO(cal.to_ical()), mimetype="text/calendar", as_attachment=True, download_name=os.path.splitext(f.filename or "agenda")[0]+"_zerodoublon.ics")

@app.route("/api/urls", methods=["GET", "POST"])
def api_urls():
    global MEM_CACHE
    c = cfg()
    if request.method == "POST":
        open(URLS, "w", encoding="utf-8").write(request.get_data(as_text=True).strip() + chr(10))
        MEM_CACHE = None
        for f in os.listdir(CACHE): os.remove(os.path.join(CACHE, f))
        return "OK"
    urls = [u.strip() for u in open(URLS, encoding="utf-8", errors="ignore") if u.strip().startswith("http")] if os.path.exists(URLS) else []
    res = []
    for i, u in enumerate(urls):
        cf = os.path.join(CACHE, f"cal_{i}.ics"); name, cnt = f"Sous-agenda #{i+1}", 0
        if os.path.exists(cf):
            raw = open(cf, "rb").read()
            m = re.search(br"X-WR-CALNAME[^:]*:(.+)", raw)
            if m: name = m.group(1).decode("utf-8", "ignore").strip()
            cnt = raw.count(b"BEGIN:VEVENT")
        res.append({"url": u, "name": name, "count": cnt, "enabled": u not in c["disabled_urls"]})
    return jsonify(res)


@app.route("/api/google-status")
def google_status():
    return jsonify({"has_creds": os.path.exists(os.path.join(CONF, "credentials.json")), "connected": os.path.exists(os.path.join(CONF, "token.json"))})

@app.route("/api/google-auth", methods=["POST"])
def google_auth():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        cf, tf = os.path.join(CONF, "credentials.json"), os.path.join(CONF, "token.json")
        if not os.path.exists(cf): return jsonify({"ok": False, "err": "credentials.json manquant"})
        flow = InstalledAppFlow.from_client_secrets_file(cf, ["https://www.googleapis.com/auth/calendar"])
        msg = "<html><body style=font-family:sans-serif;text-align:center;padding:60px;background:#12141a;color:#34d399><h2>✅ Connexion Google réussie !</h2><p style=color:#94a3b8>Fermeture automatique...</p><script>setTimeout(()=>window.close(),1000)</script></body></html>"
        creds = flow.run_local_server(port=0, success_message=msg)
        open(tf, "w").write(creds.to_json())
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "err": str(e)})

@app.route("/api/google-clean", methods=["POST"])
def google_clean():
    b = request.get_json(silent=True) or {}; do_dup, do_al = b.get("dups", True), b.get("alarms", True)
    global MEM_CACHE, MEM_GZ
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        tf = os.path.join(CONF, "token.json")
        if not os.path.exists(tf): return jsonify({"ok": False, "err": "Non connecté"})
        creds = Credentials.from_authorized_user_file(tf, ["https://www.googleapis.com/auth/calendar"])
        if creds.expired and creds.refresh_token:
            creds.refresh(Request()); open(tf, "w").write(creds.to_json())
        svc = build("calendar", "v3", credentials=creds)
        seen_by_dt, d_dup, d_al, actions = defaultdict(list), 0, 0, []
        for cal in svc.calendarList().list().execute().get("items", []):
            if cal.get("accessRole") not in ("owner", "writer"): continue
            cid = cal["id"]
            if do_al and cal.get("defaultReminders"):
                svc.calendarList().patch(calendarId=cid, body={"defaultReminders": []}).execute(); d_al += 1
            pt = None
            while True:
                tmin = datetime.utcnow().strftime("%Y-%m-%dT00:00:00Z")
                res = svc.events().list(calendarId=cid, singleEvents=False, timeMin=tmin, maxResults=2500, fields="nextPageToken,items(id,status,summary,start,reminders)", pageToken=pt).execute()
                batch = svc.new_batch_http_request()
                ops = 0
                for ev in res.get("items", []):
                    if ev.get("status") == "cancelled": continue
                    st = ev.get("start", {}).get("dateTime") or ev.get("start", {}).get("date") or ""
                    dt_k, nm = st[:16], norm(ev.get("summary", ""))
                    if do_dup and any(nm == s or (abs(len(nm)-len(s)) <= 5 and nm[:4] == s[:4] and SequenceMatcher(None, nm, s).ratio() >= 0.88) for s in seen_by_dt[dt_k]):
                        batch.add(svc.events().delete(calendarId=cid, eventId=ev["id"])); actions.append(f"🗑️ Doublon supprimé ({cal.get('summary','Agenda')}) : {ev.get('summary','Sans titre')} [{st[:16]}]"); d_dup += 1; ops += 1; continue
                    seen_by_dt[dt_k].append(nm)
                    if do_al and ev.get("reminders", {}).get("overrides"):
                        batch.add(svc.events().patch(calendarId=cid, eventId=ev["id"], body={"reminders": {"useDefault": True, "overrides": []}})); d_al += 1; ops += 1
                if ops:
                    batch.execute()
                    time.sleep(0.2)
                pt = res.get("nextPageToken")
                if not pt: break
        MEM_CACHE = None; MEM_GZ = None
        if os.path.exists(PARSED_F): os.remove(PARSED_F)
        log_hist("☁️ Purge directe Google Agenda", d_dup, d_al, actions)
        return jsonify({"ok": True, "deleted_dups": d_dup, "cleared_alarms": d_al})
    except Exception as e:
        return jsonify({"ok": False, "err": str(e)})

@app.route("/api/history")
def api_history():
    return jsonify(json.load(open(HIST_F, encoding="utf-8")) if os.path.exists(HIST_F) else [])

@app.route("/api/calendars-writable")
def api_cals_writable():
    tf = os.path.join(CONF, "token.json")
    if not os.path.exists(tf): return jsonify([])
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_file(tf, ["https://www.googleapis.com/auth/calendar"])
        if creds.expired and creds.refresh_token:
            creds.refresh(Request()); open(tf, "w").write(creds.to_json())
        svc = build("calendar", "v3", credentials=creds)
        return jsonify([{"id": c["id"], "name": c.get("summary","Agenda")} for c in svc.calendarList().list().execute().get("items", []) if c.get("accessRole") in ("owner", "writer")])
    except Exception:
        return jsonify([])

@app.route("/api/event-create", methods=["POST"])
def api_event_create():
    global MEM_CACHE, MEM_GZ
    b = request.get_json(silent=True) or {}
    cid, t, d, h, he, loc, desc = b.get("cal_id","primary"), b.get("title","").strip(), b.get("date",""), b.get("time",""), b.get("end_time",""), b.get("loc",""), b.get("desc","")
    if not t or len(d) != 10: return jsonify({"ok": False, "err": "Titre et date obligatoires"})
    tf = os.path.join(CONF, "token.json")
    if not os.path.exists(tf): return jsonify({"ok": False, "err": "Connecte Google Agenda pour créer un événement"})
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_file(tf, ["https://www.googleapis.com/auth/calendar"])
        if creds.expired and creds.refresh_token:
            creds.refresh(Request()); open(tf, "w").write(creds.to_json())
        svc = build("calendar", "v3", credentials=creds)
        body = {"summary": t, "location": loc, "description": desc, "reminders": {"useDefault": False, "overrides": []}}
        if ":" in h:
            body["start"] = {"dateTime": f"{d}T{h}:00", "timeZone": "Europe/Brussels"}
            body["end"] = {"dateTime": f"{d}T{(he if ":" in he else h)}:00", "timeZone": "Europe/Brussels"}
        else:
            body["start"] = {"date": d}; body["end"] = {"date": d}
        svc.events().insert(calendarId=cid, body=body).execute()
        log_hist("➕ Nouveau rendez-vous créé", 0, 0, [f"{t} [{d} {h}]"])
        MEM_CACHE = None; MEM_GZ = None
        if os.path.exists(PARSED_F): os.remove(PARSED_F)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "err": str(e)})

@app.route("/api/event-update", methods=["POST"])
def api_event_update():
    global MEM_CACHE, MEM_GZ
    b = request.get_json(silent=True) or {}
    act, old_t, old_s = b.get("action"), b.get("old_title", ""), b.get("old_sort", "")
    tf = os.path.join(CONF, "token.json")
    if not os.path.exists(tf): return jsonify({"ok": False, "err": "Connecte Google Agenda dans Options"})
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_file(tf, ["https://www.googleapis.com/auth/calendar"])
        if creds.expired and creds.refresh_token:
            creds.refresh(Request()); open(tf, "w").write(creds.to_json())
        svc = build("calendar", "v3", credentials=creds)
        d_target = old_s[:10]
        for cal in svc.calendarList().list().execute().get("items", []):
            if cal.get("accessRole") not in ("owner", "writer"): continue
            cid = cal["id"]
            res = svc.events().list(calendarId=cid, singleEvents=True, timeMin=f"{d_target}T00:00:00Z", timeMax=f"{d_target}T23:59:59Z", maxResults=250).execute()
            for ev in res.get("items", []):
                if ev.get("summary", "").strip() == old_t.strip():
                    if act == "delete":
                        svc.events().delete(calendarId=cid, eventId=ev["id"]).execute()
                        log_hist("🗑️ Événement supprimé", 1, 0, [f"{old_t} [{old_s}]"])
                    else:
                        ev["summary"], ev["location"], ev["description"] = b.get("title", old_t).strip(), b.get("loc", ""), b.get("desc", "")
                        nd, nh, nhe = b.get("date", d_target), b.get("time", ""), b.get("end_time", "")
                        if ":" in nh:
                            ev["start"] = {"dateTime": f"{nd}T{nh}:00", "timeZone": "Europe/Brussels"}
                            ev["end"] = {"dateTime": f"{nd}T{(nhe if ":" in nhe else nh)}:00", "timeZone": "Europe/Brussels"}
                        else:
                            ev["start"] = {"date": nd}; ev["end"] = {"date": nd}
                        svc.events().update(calendarId=cid, eventId=ev["id"], body=ev).execute()
                        log_hist("✏️ Événement modifié", 0, 0, [f"{ev['summary']} [{nd} {nh}]"])
                    MEM_CACHE = None; MEM_GZ = None
                    if os.path.exists(PARSED_F): os.remove(PARSED_F)
                    return jsonify({"ok": True})
        return jsonify({"ok": False, "err": "Événement introuvable dans les agendas modifiables"})
    except Exception as e:
        return jsonify({"ok": False, "err": str(e)})

@app.route("/api/gmaps")
def api_gmaps():
    import shutil, subprocess
    env = {**os.environ, "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY", "wayland-0"), "DISPLAY": os.environ.get("DISPLAY", ":0")}
    for br in ("firefox", "librewolf", "floorp", "brave", "chromium", "google-chrome-stable", "vivaldi-stable"):
        if shutil.which(br):
            subprocess.Popen([br, "--new-window", "https://www.google.com/maps/"], env=env, start_new_session=True)
            return jsonify({"ok": True, "browser": br})
    subprocess.Popen(["xdg-open", "https://www.google.com/maps/"], env=env, start_new_session=True)
    return jsonify({"ok": True})

@app.route("/api/spellcheck", methods=["POST"])
def api_spellcheck():
    import urllib.parse, urllib.request, subprocess
    b = request.get_json(silent=True) or {}
    fields = b.get("fields", {})
    issues = []
    for fname, flabel in (("title", "Titre"), ("loc", "Lieu"), ("desc", "Description")):
        txt = (fields.get(fname) or "").strip()
        if not txt: continue
        import re as _re
        for m in _re.finditer(r"(je|me|te|se|le|la|de|ne|que)\s+([aeiouhâàäéèêëîïôöùûüœæ]\w*)", txt, flags=_re.I):
            bad = m.group(0)
            p1 = m.group(1)
            rep = ("qu'" if p1.lower() == "que" else p1[:-1] + "'") + m.group(2)
            if p1[0].isupper(): rep = rep[0].upper() + rep[1:]
            issues.append({"field": fname, "label": flabel, "bad": bad, "msg": "Élision obligatoire devant une voyelle", "reps": [rep]})
        try:
            data = urllib.parse.urlencode({"text": txt, "language": "fr"}).encode("utf-8")
            req = urllib.request.Request("http://127.0.0", data=data)
            res = json.loads(urllib.request.urlopen(req, timeout=12).read().decode("utf-8"))
            for m in res.get("matches", []):
                off, ln = m.get("offset", 0), m.get("length", 0)
                bad = txt[off:off+ln]
                reps = [r["value"] for r in m.get("replacements", [])[:5]]
                issues.append({"field": fname, "label": flabel, "bad": bad, "msg": m.get("message", "Faute détectée"), "reps": reps})
            continue
        except Exception:
            pass
        try:
            p = subprocess.run(["hunspell", "-d", "fr_FR", "-a"], input=txt, text=True, capture_output=True, timeout=3)
            for line in p.stdout.splitlines():
                if line.startswith("& "):
                    parts = line.split(":", 1)
                    bad = parts[0].split()[1]
                    reps = [x.strip() for x in parts[1].split(",")[:5]]
                    issues.append({"field": fname, "label": flabel, "bad": bad, "msg": "Orthographe (Hunspell FR)", "reps": reps})
                elif line.startswith("# "):
                    bad = line.split()[1]
                    issues.append({"field": fname, "label": flabel, "bad": bad, "msg": "Mot inconnu (Hunspell FR)", "reps": []})
        except Exception:
            pass
    return jsonify({"ok": True, "issues": issues})

if __name__ == "__main__": app.run(host="127.0.0.1", port=8765)
