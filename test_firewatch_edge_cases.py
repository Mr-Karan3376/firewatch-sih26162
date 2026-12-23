"""Automated Red-Hat Security, CSV-ML, Map-Header & Edge-Case Test Suite for FireWatch AI (SIH26162 v2.0)."""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def req(path, method="GET", body=None):
    hdrs = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            lower_hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, lower_hdrs, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, {}, json.loads(raw)
        except Exception:
            return e.code, {}, raw[:140]


# 1. Health + Security & Map-Safe Referrer Header + CSV Metrics
st, hdrs, res = req("/api/health")
assert st == 200 and res["sih_id"] == "SIH26162"
assert hdrs.get("x-frame-options") == "DENY"
assert hdrs.get("referrer-policy") == "strict-origin-when-cross-origin", f"Map tiles need strict-origin-when-cross-origin, got {hdrs.get('referrer-policy')}"
assert res["model_metrics"]["dataset_source"] == "csv:fire_training.csv"
assert res["model_metrics"]["holdout_accuracy_pct"] >= 90.0
print(f"[PASS] 1. Health, Map-Safe Referrer & CSV ML -> Acc={res['model_metrics']['holdout_accuracy_pct']}%, F1={res['model_metrics']['holdout_macro_f1']}, OSM={res['osm_facilities']} sites")

# 2. OSM Facilities loaded from CSV
st_f, _, fac = req("/api/facilities")
assert st_f == 200 and fac["source"] == "csv:osm_facilities.csv" and fac["count"] >= 12
print(f"[PASS] 2. OSM Facilities CSV loaded -> source={fac['source']}, count={fac['count']}")

# 3. Critical Industrial Fire vs Persistent Thermal Source Distinction
st1, _, fire = req("/api/hotspots/classify", "POST", {
    "lat": 17.5315, "lng": 78.1880, "frp_mw": 165, "brightness_k": 392, "confidence_pct": 95, "persistence_days": 0.5, "is_night": True
})
st2, _, steel = req("/api/hotspots/classify", "POST", {
    "lat": 22.2260, "lng": 84.8650, "frp_mw": 46, "brightness_k": 340, "confidence_pct": 90, "persistence_days": 25.0, "is_night": False
})
assert st1 == 200 and fire["hotspot"]["classification"] == "CRITICAL_INDUSTRIAL_FIRE"
assert st2 == 200 and steel["hotspot"]["classification"] == "PERSISTENT_THERMAL_SOURCE"
print(f"[PASS] 3. ML Separation -> Chemical Spike={fire['hotspot']['classification']} | Steel Plant={steel['hotspot']['classification']}")

# 4. Adversarial NaN / Out-of-Bounds Coordinates / Negative FRP (expect 400, NEVER 500)
for label, payload in [
    ("Lat > 90", {"lat": 145.0, "lng": 78.1, "frp_mw": 80}),
    ("NaN FRP", {"lat": 17.5, "lng": 78.1, "frp_mw": "NaN"}),
    ("Negative FRP", {"lat": 17.5, "lng": 78.1, "frp_mw": -25}),
    ("Confidence > 100", {"lat": 17.5, "lng": 78.1, "frp_mw": 80, "confidence_pct": 150}),
]:
    s, _, _ = req("/api/hotspots/classify", "POST", payload)
    assert s == 400, f"Expected 400 for {label}, got {s}"
print("[PASS] 4. All 4 Adversarial/NaN/Bounds Payloads cleanly rejected with HTTP 400")

# 5. Live NASA FIRMS Unconfigured Guardrail (expect 400 with helpful message, NEVER 500)
st_live, _, live_res = req("/api/hotspots/fetch-live-firms", "POST", {"days": 1, "max_rows": 10})
assert st_live in (200, 400)
print(f"[PASS] 5. NASA FIRMS Live Fetch Guardrail -> HTTP {st_live} (clean response)")

# 6. SQLi in Classification Filter
st, _, res = req("/api/hotspots?classification=%27%20OR%201=1%20--")
assert st == 200 and res["count"] == 0
print("[PASS] 6. SQLi in classification filter neutralized cleanly")

# 7. Clean Demo Reset
st_r, _, _ = req("/api/demo/reset", "POST")
assert st_r == 200
print("[PASS] 7. Demo Reset clean — all 7 Red-Hat suites PASSED!")
