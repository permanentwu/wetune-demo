#!/usr/bin/env python3
"""
Backend for WeTune with SSE metrics and client_app/voice_command support.

"""
from flask import Flask, request, jsonify, send_from_directory, abort, Response, send_file
from flask_cors import CORS
import os, time, json, random, math, pathlib, sqlite3, threading, logging

app = Flask(__name__, static_folder=".", static_url_path="")
CORS(app)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wetune")

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "results")
DB_PATH = os.path.join(BASE_DIR, "results.db")
os.makedirs(RESULTS_DIR, exist_ok=True)

DEVICE_STATE = {
    "thermostat_01": {"setpoint": 23.0, "current": 23.0, "mode": "auto"},
    "light_01": {"dimming": 0.60, "current": 0.60},
    "vent_01": {"fan_speed": 0.60, "current": 0.60},
    "env_01": {"humidity": 45.0}
}
_state_lock = threading.Lock()

LAST_USERS = []
LAST_MAPPED = []
LAST_METRICS = {"avg_satisfaction": None, "last_energy": 1.2, "recommended": None}
NOTIFICATIONS = []

USER_SENSORS = {}

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT,
        data TEXT,
        created INTEGER
    )
    """)
    conn.commit()
    conn.close()
init_db()

def device_loop():
    # 设备 current 逐步逼近 setpoint/dimming/fan_speed，湿度与能耗估值随之变化
    while True:
        with _state_lock:
            for k, s in list(DEVICE_STATE.items()):
                try:
                    if "setpoint" in s:
                        s["current"] += (s["setpoint"] - s["current"]) * 0.12
                    if "dimming" in s:
                        s["current"] += (s["dimming"] - s["current"]) * 0.22
                    if "fan_speed" in s:
                        s["current"] += (s["fan_speed"] - s["current"]) * 0.22
                except Exception:
                    pass
            try:
                base_h = 45.0 + (0.6 - (DEVICE_STATE.get("vent_01",{}).get("current",0.6)))*8.0 \
                                   + (DEVICE_STATE.get("light_01",{}).get("current",0.6)-0.6)*4.0
                cur_h = float(DEVICE_STATE["env_01"].get("humidity", 45.0))
                DEVICE_STATE["env_01"]["humidity"] = round(cur_h + (base_h - cur_h)*0.05 + (random.random()-0.5)*0.3, 1)
            except Exception:
                pass

            t = DEVICE_STATE.get("thermostat_01", {}).get("current", 23.0)
            l = DEVICE_STATE.get("light_01", {}).get("current", 0.6)
            v = DEVICE_STATE.get("vent_01", {}).get("current", 0.6)
            LAST_METRICS["last_energy"] = round(1.0 + 0.02 * max(0, t - 20) + 0.15 * l + 0.05 * v + (random.random()-0.5)*0.02, 4)
            if LAST_USERS:
                try:
                    svals = [float(u.get("satisfaction", 0.7)) for u in LAST_USERS]
                    LAST_METRICS["avg_satisfaction"] = round(sum(svals)/len(svals), 3)
                except Exception:
                    LAST_METRICS["avg_satisfaction"] = None
            else:
                LAST_METRICS["avg_satisfaction"] = None
        time.sleep(1.0)
threading.Thread(target=device_loop, daemon=True).start()

@app.route("/")
def index():
    f = os.path.join(BASE_DIR, "demo_frontend.html")
    if os.path.exists(f):
        return send_from_directory(BASE_DIR, "demo_frontend.html")
    abort(404)

@app.route("/client_app")
def client_app():
    p = os.path.join(BASE_DIR, "client", "customer_app.html")
    if os.path.exists(p):
        return send_from_directory(os.path.join(BASE_DIR, "client"), "customer_app.html")
    fallback = os.path.join(BASE_DIR, "customer_app.html")
    if os.path.exists(fallback):
        logger.info("client/customer_app.html not found, serving customer_app.html at project root")
        return send_from_directory(BASE_DIR, "customer_app.html")
    return "client/customer_app.html not found - place file under client/ or project root", 404

@app.route("/status")
def status():
    with _state_lock:
        devices = {k: v.copy() for k,v in DEVICE_STATE.items()}
        if USER_SENSORS:
            try:
                temps = [float(u.get("temperature")) for u in USER_SENSORS.values() if "temperature" in u]
                hums  = [float(u.get("humidity")) for u in USER_SENSORS.values() if "humidity" in u]
                sample = {}
                if temps: sample["temperature"] = round(sum(temps)/len(temps), 2)
                if hums:  sample["humidity"]    = round(sum(hums)/len(hums), 1)
                if sample: devices["user_sensors"] = sample
            except Exception:
                pass
    return jsonify({"ok": True, "devices": devices, "timestamp": int(time.time())})

@app.route("/events")
def events():
    def generate():
        yield "retry: 2000\n\n"
        while True:
            with _state_lock:
                payload = {
                    "type":"status",
                    "devices": {k: v.copy() for k,v in DEVICE_STATE.items()},
                    "metrics": {
                        "avg_satisfaction": LAST_METRICS.get("avg_satisfaction"),
                        "last_energy": LAST_METRICS.get("last_energy"),
                        "recommended": LAST_METRICS.get("recommended"),
                        "mapped_summary": LAST_MAPPED
                    },
                    "notifications": list(NOTIFICATIONS[-20:])
                }
                if USER_SENSORS:
                    try:
                        temps = [float(u.get("temperature")) for u in USER_SENSORS.values() if "temperature" in u]
                        hums  = [float(u.get("humidity")) for u in USER_SENSORS.values() if "humidity" in u]
                        sample = {}
                        if temps: sample["temperature"] = round(sum(temps)/len(temps), 2)
                        if hums:  sample["humidity"]    = round(sum(hums)/len(hums), 1)
                        if sample: payload["devices"]["user_sensors"] = sample
                    except Exception:
                        pass
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            time.sleep(1.0)

    def wrap():
        try:
            for chunk in generate():
                yield chunk
        except GeneratorExit:
            logger.info("SSE client disconnected")
        except Exception:
            logger.exception("SSE generator error")

    headers = {"Content-Type":"text/event-stream","Cache-Control":"no-cache","Connection":"keep-alive","X-Accel-Buffering":"no"}
    return Response(wrap(), headers=headers)

@app.route("/metrics")
def metrics():
    with _state_lock:
        return jsonify({
            "avg_satisfaction": LAST_METRICS.get("avg_satisfaction"),
            "last_energy": LAST_METRICS.get("last_energy"),
            "recommended": LAST_METRICS.get("recommended"),
            "mapped_summary": LAST_MAPPED
        })

@app.route("/results_list")
def results_list():
    files = []
    try:
        for p in sorted(pathlib.Path(RESULTS_DIR).iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.is_file():
                st = p.stat()
                files.append({"name": p.name, "size_kb": round(st.st_size/1024,1), "mtime": int(st.st_mtime)})
    except Exception:
        logger.exception("listing results")
    return jsonify({"files": files})

@app.route("/history_list")
def history_list():
    files = []
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT id, filename, created, length(data) FROM results ORDER BY created DESC")
        rows = cur.fetchall()
        for r in rows:
            files.append({"id": r[0], "name": r[1], "created": int(r[2]), "size_kb": round((r[3] or 0)/1024,1)})
        conn.close()
    except Exception:
        logger.exception("history_list")
    return jsonify({"files": files})

@app.route("/history/<int:rid>")
def history_get(rid):
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT data FROM results WHERE id=?", (rid,))
        row = cur.fetchone()
        conn.close()
        if not row:
            return jsonify({"status":"not_found"}), 404
        return app.response_class(row[0], mimetype='application/json')
    except Exception:
        logger.exception("history_get")
        return jsonify({"status":"error"}), 500

@app.route("/submit_preferences", methods=["POST"])
def submit_preferences():
    global LAST_USERS, LAST_MAPPED
    data = request.get_json(force=True, silent=True) or {}
    users = data.get("users") or []
    with _state_lock:
        LAST_USERS = users[:]
        mapped = []
        for u in users:
            uid = u.get("id")
            txt = (u.get("text") or "")[:500]
            try:
                sat_in = float(u.get("satisfaction", 0.7))
            except Exception:
                sat_in = 0.7
            sem = u.get("semantic_weights") or {}
            if isinstance(sem, dict) and ("t" in sem or "l" in sem or "v" in sem):
                try:
                    w_t = round(max(0.0, min(1.0, float(sem.get("t",0.33)))), 3)
                    w_l = round(max(0.0, min(1.0, float(sem.get("l",0.33)))), 3)
                    w_v = round(max(0.0, min(1.0, float(sem.get("v",0.34)))), 3)
                except Exception:
                    w_t, w_l, w_v = 0.33, 0.33, 0.34
                explain = "Mapped from semantic_weights"
                confidence = round(0.55 + 0.4 * sat_in, 3)
            else:
                base = max(0.01, min(0.99, 0.3 + (len(txt) % 7) * 0.05 + (random.random()-0.5) * 0.1))
                w_t = round(base * (0.6 + 0.4*sat_in), 3)
                w_l = round((1-base) * (0.55 + 0.35*sat_in), 3)
                w_v = round(max(0.0, 1.0 - w_t - w_l), 3)
                explain = f"Mapped from '{txt[:40]}'"
                confidence = round(0.45 + 0.45 * sat_in, 3)
            mapped.append({"id": uid, "weights": {"t": w_t, "l": w_l, "v": w_v}, "explain": explain, "confidence": confidence})
        LAST_MAPPED = mapped[:]
        try:
            svals = [float(u.get("satisfaction", 0.7)) for u in LAST_USERS] if LAST_USERS else []
            LAST_METRICS["avg_satisfaction"] = round(sum(svals)/len(svals), 3) if svals else None
        except Exception:
            LAST_METRICS["avg_satisfaction"] = None
        NOTIFICATIONS.append(f"提交偏好: {len(users)} 条")
    time.sleep(0.05)
    return jsonify({"mapped": mapped})

def deterministic_candidates(users, baseline, count=8):
    weights_list = []
    for u in users:
        sem = u.get("semantic_weights")
        if sem and isinstance(sem, dict):
            try:
                weights_list.append((float(sem.get("t",0.33)), float(sem.get("l",0.33)), float(sem.get("v",0.34))))
            except Exception:
                pass
    avg_weights = None
    if weights_list:
        n = len(weights_list)
        avg_weights = {"t": round(sum(w[0] for w in weights_list)/n,3), "l": round(sum(w[1] for w in weights_list)/n,3), "v": round(sum(w[2] for w in weights_list)/n,3)}
    avg_user_sat = None
    if users:
        sats = []
        for u in users:
            try:
                sats.append(float(u.get("satisfaction", 0.7)))
            except:
                pass
        if sats:
            avg_user_sat = sum(sats)/len(sats)

    seed_val = 0
    for u in users:
        try:
            seed_val += int(float(u.get("satisfaction", 0.7)) * 1000)
        except Exception:
            seed_val += 700
        seed_val += len((u.get("text") or "")) * 13
    rnd = random.Random(seed_val)
    candidates = []
    for i in range(count):
        if avg_weights:
            target_t = 19 + avg_weights["t"] * 6
            target_l = round(max(0.2, min(1.0, avg_weights["l"])),3)
            target_v = round(max(0.0, min(1.0, avg_weights["v"])),3)
            t = round(target_t + rnd.uniform(-0.6, 0.6) + i * 0.08, 1)
            l = round(max(0, min(1.0, target_l + rnd.uniform(-0.04, 0.04) + i*0.005)),3)
            v = round(max(0, min(1.0, target_v + rnd.uniform(-0.04, 0.04) - i*0.004)),3)
            energy_kwh = round(baseline * (1.0 + (0.02 * i) + (rnd.random()-0.5)*0.03), 3)
            if avg_user_sat is not None:
                sat = max(0.0, min(1.0, avg_user_sat * 0.92 + (1-avg_user_sat)*0.04 + (rnd.random()-0.5)*0.04 - i*0.01))
            else:
                sat = max(0.0, min(1.0, 0.4 + 0.5*(1 - abs((t-22)/4)) + (rnd.random()-0.5)*0.05))
            satisfaction = round(sat, 3)
            candidates.append({"id": f"cand_{i+1}", "t": t, "l": l, "v": v, "energy_kwh": energy_kwh, "satisfaction": satisfaction})
        else:
            energy_kwh = round(baseline * (1.0 + 0.02 * i + (rnd.random() - 0.5) * 0.04), 3)
            avg_user_sat_fallback = 0.6
            sat = max(0.0, min(1.0, avg_user_sat_fallback * 0.9 + (rnd.random()-0.5)*0.08 - i*0.01))
            satisfaction = round(sat, 3)
            t = round(18 + rnd.uniform(-1.5, 3.0) + i * 0.12, 1)
            l = round(max(0.0, rnd.uniform(0.25, 0.7) + i * 0.008), 3)
            v = round(max(0.0, 1.0 - l - 0.05), 3)
            candidates.append({"id": f"cand_{i+1}", "t": t, "l": l, "v": v, "energy_kwh": energy_kwh, "satisfaction": satisfaction})
    return candidates

@app.route("/optimize", methods=["POST"])
def optimize():
    req = request.get_json(force=True, silent=True) or {}
    users = req.get("users") or []
    baseline = float(req.get("baseline_energy", 1.2) or 1.2)
    mode = (req.get("mode") or "deterministic")
    logger.info("optimize called with %d users baseline=%.3f mode=%s", len(users), baseline, mode)
    candidates = deterministic_candidates(users, baseline, count=8)
    # 评分/排序
    max_e = max((c['energy_kwh'] for c in candidates), default=1.0)
    min_e = min((c['energy_kwh'] for c in candidates), default=0.0)
    max_s = max((c['satisfaction'] for c in candidates), default=1.0)
    min_s = min((c['satisfaction'] for c in candidates), default=0.0)
    scored = []
    for c in candidates:
        orig_s = float(c.get('satisfaction', 0.5))
        alpha = 0.7
        avg_sat_baseline = 0.6
        new_s = max(0.0, min(1.0, (1-alpha) * orig_s + alpha * avg_sat_baseline))
        c['satisfaction'] = round(new_s, 3)
        energy_adjust_factor = (0.5 - avg_sat_baseline) * 0.12
        c['energy_kwh'] = round(max(0.01, c['energy_kwh'] * (1.0 + energy_adjust_factor)), 3)
        ne = 0.0 if max_e==min_e else (c['energy_kwh'] - min_e) / (max_e - min_e)
        ns = 0.0 if max_s==min_s else (c['satisfaction'] - min_s) / (max_s - min_s)
        score = 0.85 * ns - 0.15 * ne
        scored.append((score, c))
    scored.sort(key=lambda x: (-x[0], x[1]['energy_kwh']))
    candidates_sorted = [c for _, c in scored]
    chosen = candidates_sorted[0] if candidates_sorted else None
    with _state_lock:
        LAST_METRICS["recommended"] = {"chosen": chosen, "algorithm": mode}
        if chosen:
            # 推荐=设备实际：同步写入设备设定
            LAST_METRICS["recommended"]["temperature_c"] = chosen.get("t")
            LAST_METRICS["recommended"]["lighting"] = chosen.get("l")
            LAST_METRICS["recommended"]["fan_speed"] = chosen.get("v")
            try:
                DEVICE_STATE.setdefault("thermostat_01", {})["setpoint"] = float(chosen.get("t"))
                DEVICE_STATE.setdefault("light_01", {})["dimming"] = float(chosen.get("l"))
                DEVICE_STATE.setdefault("vent_01", {})["fan_speed"] = float(chosen.get("v"))
                NOTIFICATIONS.append("运行已完成: 推荐已下发并同步到设备设定")
            except Exception:
                logger.exception("apply chosen to device failed")
        else:
            NOTIFICATIONS.append("运行已完成: 优化完成")
    time.sleep(0.06)
    return jsonify({"candidates": candidates_sorted, "chosen": chosen, "algorithm": mode})

@app.route("/simulate_full", methods=["POST"])
def simulate_full():
    # 名称保持兼容，文案全部为“运行已完成”
    req = request.get_json(force=True, silent=True) or {}
    duration = int(req.get("duration", 60) or 60)
    baseline = float(req.get("baseline_energy", 1.2) or 1.2)
    energy_series = []
    timestamps = []
    now = int(time.time())
    for i in range(duration):
        tstamp = now - (duration - i) * 60
        val = baseline * (1.0 + 0.06 * math.sin(i / 3.1) + random.uniform(-0.035, 0.035))
        energy_series.append(round(val, 4))
        timestamps.append(tstamp)
    agg_sat = round(max(0, min(1, 0.7 + random.uniform(-0.15, 0.15))), 3)
    with _state_lock:
        LAST_METRICS["last_energy"] = energy_series[-1] if energy_series else LAST_METRICS.get("last_energy")
        NOTIFICATIONS.append("运行已完成: 能耗序列生成")
    time.sleep(0.08)
    return jsonify({"status":"ok","energy_series":energy_series,"timestamps":timestamps,"aggregate_satisfaction":agg_sat,"note":"run_completed"})

@app.route("/simulate_compare", methods=["POST"])
def simulate_compare():
    # 名称保持兼容，文案为“运行已完成”
    req = request.get_json(force=True, silent=True) or {}
    items = req.get("items") or []
    duration = int(req.get("duration", 30))
    baseline = float(req.get("baseline_energy", 1.2))
    timestamps = [ int(time.time()) - (duration - i) * 60 for i in range(duration) ]
    def gen(label, factor):
        return {"label": label, "data": [ round(baseline * (1.0 + factor + random.uniform(-0.01,0.01)),4) for _ in range(duration) ]}
    series = [ gen("baseline", 0.0) ]
    for it in items[:8]:
        t = it.get("t") or 22.0
        l = it.get("l") or 0.6
        v = it.get("v") or 0.6
        factor = max(-0.08, min(0.12, (t-22.0)*0.01 + (l-0.6)*0.05 + (v-0.6)*0.04))
        series.append(gen(it.get("label","cand"), factor))
    with _state_lock:
        NOTIFICATIONS.append("运行已完成: 候选对比已生成")
    return jsonify({"status":"ok","timestamps":timestamps,"series":series})

@app.route("/voice_command", methods=["POST"])
def voice_command():
    data = request.get_json(force=True, silent=True) or {}
    session_id = data.get('session_id', 'guest')
    user_id = data.get('user_id', 'guest')
    text = data.get('text', '') or ''
    logger.info("voice_command: %s | %s", user_id, text)
    lower = (text or '').lower()
    intents = []
    if any(w in lower for w in ['推荐','建议','怎么','怎样','现在能耗','情况','应该']):
        intents.append('ask_recommend')
    if any(w in lower for w in ['应用','下发','执行','调整','设置','现在调']):
        intents.append('apply_recommend')
    if any(w in lower for w in ['提交','我的偏好','我想','我感觉','我觉得','我有点冷','我有点热','有点冷','有点热','降温','升温','冷一点','热一点','暖一点','更热','更冷']):
        intents.append('submit_preference')

    if 'submit_preference' in intents:
        temp_delta = 0.0
        # 冷/升温/暖 -> 升温(+)，热/降温/闷 -> 降温(-)
        if any(w in lower for w in ['有点冷','很冷','太冷','冷一点','更冷','冷','凉','凉快','升温','暖','暖和','暖一点','更暖']):
            temp_delta = +1.2
        elif any(w in lower for w in ['有点热','很热','太热','热一点','更热','热','闷','降温']):
            temp_delta = -1.2

        sem = {'t': 0.33, 'l':0.33, 'v':0.34}
        if temp_delta > 0: sem = {'t': 0.2, 'l':0.4, 'v':0.4}
        if temp_delta < 0: sem = {'t': 0.8, 'l':0.1, 'v':0.1}
        sat = max(0.0, min(1.0, 0.75))
        users = [{'id': user_id, 'text': text, 'satisfaction': sat, 'semantic_weights': sem, 'intensities': {'temperature': temp_delta, 'lighting':0.0, 'ventilation':0.0}}]
        with _state_lock:
            LAST_USERS[:] = users[:]
            LAST_MAPPED[:] = [{'id': user_id, 'weights': sem, 'explain':'voice_nlu', 'confidence':0.8}]
            try:
                svals = [float(u.get("satisfaction", 0.7)) for u in LAST_USERS] if LAST_USERS else []
                LAST_METRICS["avg_satisfaction"] = round(sum(svals)/len(svals), 3) if svals else None
            except Exception:
                LAST_METRICS["avg_satisfaction"] = None
            # 直接调整设备设定，并同步推荐
            try:
                if temp_delta != 0.0:
                    dev = DEVICE_STATE.get("thermostat_01", {})
                    new_setpoint = round(dev.get("setpoint", 22.0) + temp_delta, 1)
                    new_setpoint = max(16.0, min(26.0, new_setpoint))
                    dev["setpoint"] = new_setpoint
                    DEVICE_STATE["thermostat_01"] = dev
                    LAST_METRICS["recommended"] = LAST_METRICS.get("recommended") or {}
                    LAST_METRICS["recommended"]["temperature_c"] = new_setpoint
                    NOTIFICATIONS.append(f"运行已完成: 语义调温 -> 设定温度 {new_setpoint}°C")
            except Exception:
                logger.exception("apply temp delta failed")
            try:
                USER_SENSORS[user_id] = USER_SENSORS.get(user_id, {})
                if temp_delta != 0.0:
                    cur_room = DEVICE_STATE.get('thermostat_01',{}).get('current', 22.0)
                    USER_SENSORS[user_id]['temperature'] = round(cur_room + temp_delta*0.6, 2)
                if 'humidity' not in USER_SENSORS[user_id]:
                    USER_SENSORS[user_id]['humidity'] = round(40 + (random.random()-0.5)*10, 1)
            except Exception:
                logger.exception("set USER_SENSORS failed")
            NOTIFICATIONS.append("客户通过语音/文本提交偏好（已处理）")
        return jsonify({"reply_text":"已收到您的偏好，已根据语义调节并用于推荐。", "mapped": LAST_MAPPED})
    if 'ask_recommend' in intents:
        with _state_lock:
            rec_resp = {
                "recommended": LAST_METRICS.get("recommended") or {
                    "temperature_c": DEVICE_STATE.get("thermostat_01",{}).get("setpoint",22.0),
                    "lighting": DEVICE_STATE.get("light_01",{}).get("dimming",0.6),
                    "fan_speed": DEVICE_STATE.get("vent_01",{}).get("fan_speed",0.6)
                }
            }
        return jsonify({"reply_text": f"建议温度 {rec_resp['recommended']['temperature_c']} °C，照度 {round(rec_resp['recommended']['lighting']*100)}%，风速 {round(rec_resp['recommended']['fan_speed']*100)}。", "recommended": rec_resp['recommended']})
    if 'apply_recommend' in intents:
        with _state_lock:
            rec = LAST_METRICS.get("recommended") or {
                "temperature_c": DEVICE_STATE.get("thermostat_01",{}).get("setpoint",22.0),
                "lighting": DEVICE_STATE.get("light_01",{}).get("dimming",0.6),
                "fan_speed": DEVICE_STATE.get("vent_01",{}).get("fan_speed",0.6)
            }
            controls = [
                {"device_id":"thermostat_01","setpoint": rec.get("temperature_c",DEVICE_STATE.get("thermostat_01",{}).get("setpoint",22.0))},
                {"device_id":"light_01","dimming": rec.get("lighting",DEVICE_STATE.get("light_01",{}).get("dimming",0.6))},
                {"device_id":"vent_01","fan_speed": rec.get("fan_speed",DEVICE_STATE.get("vent_01",{}).get("fan_speed",0.6))}
            ]
            for c in controls:
                dev = c.get("device_id")
                if dev not in DEVICE_STATE: DEVICE_STATE[dev] = {}
                if "setpoint" in c: DEVICE_STATE[dev]["setpoint"] = float(c["setpoint"])
                if "dimming" in c: DEVICE_STATE[dev]["dimming"] = float(c["dimming"])
                if "fan_speed" in c: DEVICE_STATE[dev]["fan_speed"] = float(c["fan_speed"])
            LAST_METRICS["recommended"] = {"temperature_c": DEVICE_STATE["thermostat_01"]["setpoint"], "lighting": DEVICE_STATE["light_01"].get("dimming"), "fan_speed": DEVICE_STATE["vent_01"].get("fan_speed")}
            NOTIFICATIONS.append("运行已完成: 推荐已下发并同步到设备")
        return jsonify({"reply_text":"已为您下发推荐控制并同步至设备。", "controls": controls})
    return jsonify({"reply_text":"抱歉，我没有理解，请说得再清楚一些。", "intent": intents})

@app.route("/recommend", methods=["POST"])
def recommend():
    req = request.get_json(force=True, silent=True) or {}
    users = req.get("users") or LAST_USERS or []
    mapped = req.get("mapped") or LAST_MAPPED or []
    weights = []
    if mapped:
        for m in mapped:
            w = m.get("weights") or {}
            if "t" in w or "l" in w or "v" in w:
                try:
                    weights.append((float(w.get("t",0.33)), float(w.get("l",0.33)), float(w.get("v",0.34))))
                except:
                    pass
    if weights:
        n = len(weights)
        avg_t = sum(w[0] for w in weights)/n
        avg_l = sum(w[1] for w in weights)/n
        avg_v = sum(w[2] for w in weights)/n
    else:
        avg_t, avg_l, avg_v = 0.33, 0.33, 0.34
    sats = []
    for u in users:
        try: sats.append(float(u.get("satisfaction")))
        except: pass
    avg_sat = sum(sats)/len(sats) if sats else 0.7
    temp_c = 18.0 + avg_t*8.0 + (avg_sat-0.5)*1.2
    light = 0.2 + avg_l*0.8
    fan = 0.3 + avg_v*0.7
    temp_c = round(max(18.0, min(26.0, temp_c)),1)
    light = round(max(0.2, min(1.0, light)),3)
    fan = round(max(0.3, min(1.0, fan)),3)
    controls = [
        {"device_id":"thermostat_01","setpoint": temp_c},
        {"device_id":"light_01","dimming": light},
        {"device_id":"vent_01","fan_speed": fan}
    ]
    explain = f"avg_weights(t={avg_t:.2f}, l={avg_l:.2f}, v={avg_v:.2f}), avg_sat={avg_sat:.2f}"
    with _state_lock:
        # 推荐=设备实际
        LAST_METRICS["recommended"] = {"temperature_c":temp_c, "lighting":light, "fan_speed":fan}
        DEVICE_STATE.setdefault("thermostat_01", {})["setpoint"] = float(temp_c)
        DEVICE_STATE.setdefault("light_01", {})["dimming"] = float(light)
        DEVICE_STATE.setdefault("vent_01", {})["fan_speed"] = float(fan)
        NOTIFICATIONS.append("运行已完成: 生成推荐并同步设备")
    return jsonify({"recommended":{"temperature_c":temp_c,"lighting":light,"fan_speed":fan}, "controls":controls, "explain":explain})

@app.route("/apply_control", methods=["POST"])
def apply_control():
    payload = request.get_json(force=True, silent=True) or {}
    applied = payload.get("applied") or payload.get("controls") or payload.get("control") or payload
    controls = []
    if isinstance(applied, dict) and 'controls' in applied:
        controls = applied.get('controls') or []
    elif isinstance(applied, list):
        controls = applied
    elif isinstance(applied, dict):
        for k,v in applied.items():
            if isinstance(v, dict) and ('device_id' in v or 'setpoint' in v or 'dimming' in v or 'fan_speed' in v):
                controls.append(v)
    applied_list = []
    with _state_lock:
        for c in controls:
            dev = c.get("device_id") or c.get("device") or c.get("id")
            if not dev: continue
            if dev not in DEVICE_STATE: DEVICE_STATE[dev] = {}
            if "setpoint" in c:
                try: DEVICE_STATE[dev]["setpoint"] = float(c["setpoint"])
                except: DEVICE_STATE[dev]["setpoint"] = DEVICE_STATE[dev].get("setpoint", 22.0)
            if "dimming" in c:
                try: DEVICE_STATE[dev]["dimming"] = float(c["dimming"])
                except: DEVICE_STATE[dev]["dimming"] = DEVICE_STATE[dev].get("dimming", 1.0)
            if "fan_speed" in c:
                try: DEVICE_STATE[dev]["fan_speed"] = float(c["fan_speed"])
                except: DEVICE_STATE[dev]["fan_speed"] = DEVICE_STATE[dev].get("fan_speed", 0.6)
            applied_list.append({"device_id": dev, "applied": c})
        try:
            fname = f"manual_apply_{int(time.time())}.json"
            path = os.path.join(RESULTS_DIR, fname)
            with open(path, "w", encoding="utf8") as f:
                json.dump({"request": payload, "applied": applied_list, "timestamp": int(time.time())}, f, ensure_ascii=False, indent=2)
            try:
                conn = sqlite3.connect(DB_PATH)
                cur = conn.cursor()
                cur.execute("INSERT INTO results (filename, data, created) VALUES (?, ?, ?)", (fname, json.dumps({"request": payload, "applied": applied_list}, ensure_ascii=False), int(time.time())))
                conn.commit()
                conn.close()
            except Exception:
                logger.exception("write db failed")
        except Exception:
            logger.exception("audit save failed")
        NOTIFICATIONS.append("运行已完成: 已下发控制并保存记录")
    time.sleep(0.06)
    return jsonify({"status":"applied","applied":applied_list,"timestamp":int(time.time())})

@app.route("/save_result", methods=["POST"])
def save_result():
    payload = request.get_json(force=True, silent=True) or {}
    fname = f"result_{int(time.time())}.json"
    path = os.path.join(RESULTS_DIR, fname)
    try:
        with open(path, "w", encoding="utf8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        try:
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("INSERT INTO results (filename, data, created) VALUES (?, ?, ?)", (fname, json.dumps(payload, ensure_ascii=False), int(time.time())))
            conn.commit()
            conn.close()
        except Exception:
            logger.exception("db write failed")
        return jsonify({"status":"ok","file":fname})
    except Exception:
        logger.exception("save_result failed")
        return jsonify({"status":"error"}), 500

@app.route("/results/<path:filename>")
def get_result_file(filename):
    safe = pathlib.Path(RESULTS_DIR) / filename
    if safe.exists() and safe.is_file():
        return send_file(str(safe), as_attachment=True)
    return jsonify({"status":"not_found"}), 404

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    logger.info("Starting backend on 0.0.0.0:%d (debug=%s)", port, debug)
    app.run(host="0.0.0.0", port=port, debug=debug)