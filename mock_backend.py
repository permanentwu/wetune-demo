#!/usr/bin/env python3
# mock_backend.py - 一个简单的 Flask mock server（可选）
# 依赖: pip install Flask

from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route('/submit_preferences', methods=['POST'])
def submit_preferences():
    data = request.get_json(force=True)
    users = data.get('users', [])
    mapped = []
    for u in users:
        mapped.append({
            "id": u.get('id'),
            "weights": {"t":0.3, "l":0.4, "v":0.3},
            "explain": f"Mapped for {u.get('text')}",
            "confidence": 0.92
        })
    return jsonify(mapped)

@app.route('/optimize', methods=['POST'])
def optimize():
    result = {
        "candidates": [
            {"t":0.5, "l":0.6, "v":0.4, "energy_kwh":1.2, "satisfaction":0.82},
            {"t":0.6, "l":0.5, "v":0.5, "energy_kwh":1.3, "satisfaction":0.85}
        ],
        "chosen": {"t":0.55, "l":0.55, "v":0.45, "energy_kwh":1.25, "satisfaction":0.835, "fairness_gap":0.06}
    }
    return jsonify(result)

@app.route('/simulate_full', methods=['POST'])
def simulate_full():
    return jsonify({"status":"ok","details":"Simulation done","energy_est_kwh":1.25})

if __name__ == '__main__':
    app.run(port=8000)