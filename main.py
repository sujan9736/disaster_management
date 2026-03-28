from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import httpx
import math
import sqlite3
import json
from datetime import datetime
import os

# ─── APP SETUP ───────────────────────────────────────────────────────────────

app = FastAPI(title="DisasterIQ API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend files
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

@app.get("/")
def serve_frontend():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

# ─── DATABASE SETUP ───────────────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(__file__), "disaster_logs.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at  TEXT    NOT NULL,
            disaster    TEXT    NOT NULL,
            location    TEXT,
            lat         REAL,
            lng         REAL,
            area_km2    REAL,
            population  INTEGER,
            density     REAL,
            severity    TEXT,
            score       INTEGER,
            bounds      TEXT,
            risk_factors TEXT,
            actions     TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

def save_analysis(data: dict) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("""
        INSERT INTO analyses
        (created_at, disaster, location, lat, lng, area_km2, population,
         density, severity, score, bounds, risk_factors, actions)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        datetime.utcnow().isoformat(),
        data["disaster"], data["location"],
        data["lat"], data["lng"], data["area_km2"],
        data["population"], data["density"],
        data["severity"], data["score"],
        json.dumps(data["bounds"]),
        json.dumps(data["risk_factors"]),
        json.dumps(data["actions"]),
    ))
    conn.commit()
    row_id = cur.lastrowid
    conn.close()
    return row_id

# ─── REQUEST / RESPONSE MODELS ────────────────────────────────────────────────

class Bounds(BaseModel):
    north: float
    south: float
    east:  float
    west:  float

class AnalyzeRequest(BaseModel):
    disaster: str           # flood | earthquake | wildfire | cyclone | landslide | drought
    bounds:   Bounds

class AnalyzeResponse(BaseModel):
    id:           int
    location:     str
    lat:          float
    lng:          float
    area_km2:     float
    population:   int
    density:      float
    region_name:  str
    severity:     str       # VERY HIGH | HIGH | MEDIUM | LOW
    severity_cls: str       # very-high | high | medium | low
    score:        int       # 0-100
    risk_factors: dict
    actions:      list[str]
    created_at:   str

# ─── POPULATION DENSITY TABLE ────────────────────────────────────────────────

DENSITY_TABLE = [
    # Asia — dense
    {"name":"Bangladesh",           "latMin":20,"latMax":26,"lngMin":88,"lngMax":92,   "density":1265},
    {"name":"Java, Indonesia",      "latMin":-8,"latMax":-5,"lngMin":106,"lngMax":111, "density":1100},
    {"name":"Egypt (Nile Valley)",  "latMin":23,"latMax":31,"lngMin":30,"lngMax":33,   "density":940},
    {"name":"South Korea",          "latMin":34,"latMax":38,"lngMin":126,"lngMax":130, "density":516},
    {"name":"Netherlands",          "latMin":51,"latMax":53,"lngMin":3,"lngMax":7,     "density":508},
    {"name":"India (Gangetic Plain)","latMin":24,"latMax":28,"lngMin":75,"lngMax":88,  "density":550},
    {"name":"Philippines",          "latMin":5,"latMax":21,"lngMin":116,"lngMax":127,  "density":368},
    {"name":"Japan",                "latMin":30,"latMax":45,"lngMin":130,"lngMax":145, "density":347},
    {"name":"Vietnam",              "latMin":8,"latMax":24,"lngMin":102,"lngMax":110,  "density":314},
    {"name":"India (Peninsular)",   "latMin":8,"latMax":24,"lngMin":72,"lngMax":85,    "density":320},
    {"name":"Pakistan",             "latMin":23,"latMax":37,"lngMin":60,"lngMax":77,   "density":287},
    {"name":"UK",                   "latMin":49,"latMax":61,"lngMin":-8,"lngMax":2,    "density":281},
    {"name":"China (East Coast)",   "latMin":20,"latMax":40,"lngMin":105,"lngMax":122, "density":310},
    {"name":"Nigeria",              "latMin":4,"latMax":14,"lngMin":2,"lngMax":15,     "density":226},
    {"name":"Italy",                "latMin":36,"latMax":47,"lngMin":6,"lngMax":18,    "density":206},
    {"name":"Germany",              "latMin":47,"latMax":55,"lngMin":6,"lngMax":15,    "density":240},
    {"name":"NE United States",     "latMin":38,"latMax":45,"lngMin":-80,"lngMax":-66, "density":210},
    # Europe — moderate
    {"name":"Belgium",              "latMin":49,"latMax":52,"lngMin":2,"lngMax":6,     "density":376},
    {"name":"France",               "latMin":42,"latMax":51,"lngMin":-5,"lngMax":9,    "density":119},
    {"name":"Poland",               "latMin":49,"latMax":55,"lngMin":14,"lngMax":24,   "density":123},
    {"name":"Spain",                "latMin":36,"latMax":44,"lngMin":-9,"lngMax":4,    "density":94},
    {"name":"Iraq",                 "latMin":29,"latMax":38,"lngMin":38,"lngMax":48,   "density":94},
    # Americas
    {"name":"SE United States",     "latMin":25,"latMax":38,"lngMin":-90,"lngMax":-75, "density":87},
    {"name":"Brazil (Southeast)",   "latMin":-24,"latMax":-14,"lngMin":-50,"lngMax":-38,"density":87},
    {"name":"Mexico",               "latMin":15,"latMax":33,"lngMin":-117,"lngMax":-86,"density":66},
    {"name":"Colombia",             "latMin":-4,"latMax":12,"lngMin":-79,"lngMax":-66, "density":46},
    {"name":"South Africa",         "latMin":-35,"latMax":-22,"lngMin":16,"lngMax":33, "density":49},
    {"name":"Iran",                 "latMin":25,"latMax":40,"lngMin":44,"lngMax":64,   "density":50},
    {"name":"Ethiopia",             "latMin":3,"latMax":15,"lngMin":33,"lngMax":48,    "density":115},
    {"name":"Midwest United States","latMin":37,"latMax":50,"lngMin":-104,"lngMax":-80,"density":41},
    {"name":"Indonesia",            "latMin":-11,"latMax":6,"lngMin":95,"lngMax":141,  "density":148},
    {"name":"Scandinavia",          "latMin":55,"latMax":72,"lngMin":4,"lngMax":30,    "density":22},
    {"name":"West United States",   "latMin":32,"latMax":49,"lngMin":-124,"lngMax":-104,"density":18},
    {"name":"China (West)",         "latMin":30,"latMax":45,"lngMin":75,"lngMax":105,  "density":18},
    {"name":"Saudi Arabia",         "latMin":16,"latMax":32,"lngMin":35,"lngMax":56,   "density":16},
    {"name":"Australia (East)",     "latMin":-38,"latMax":-25,"lngMin":148,"lngMax":154,"density":21},
    {"name":"Canada",               "latMin":45,"latMax":70,"lngMin":-140,"lngMax":-50,"density":4},
    {"name":"Brazil (Amazon)",      "latMin":-10,"latMax":5,"lngMin":-74,"lngMax":-44, "density":4},
    {"name":"Australia (Interior)", "latMin":-35,"latMax":-20,"lngMin":120,"lngMax":148,"density":0.3},
    {"name":"Sahara Desert",        "latMin":15,"latMax":30,"lngMin":-17,"lngMax":30,  "density":0.4},
    {"name":"Egypt (Desert)",       "latMin":22,"latMax":31,"lngMin":25,"lngMax":30,   "density":2},
]

def get_population_density(lat: float, lng: float) -> dict:
    for r in DENSITY_TABLE:
        if r["latMin"] <= lat <= r["latMax"] and r["lngMin"] <= lng <= r["lngMax"]:
            return {"density": r["density"], "region_name": r["name"]}
    return {"density": 57, "region_name": "General region"}

# ─── AREA CALCULATION ────────────────────────────────────────────────────────

def calculate_area_km2(bounds: Bounds) -> float:
    R = 6371.0
    lat1 = math.radians(bounds.south)
    lat2 = math.radians(bounds.north)
    dlng = math.radians(bounds.east - bounds.west)
    dlat = lat2 - lat1
    width_km  = abs(dlng * R * math.cos((lat1 + lat2) / 2))
    height_km = abs(dlat * R)
    return round(width_km * height_km, 2)

# ─── SEVERITY ENGINE ─────────────────────────────────────────────────────────

DISASTER_PROFILES = {
    "flood":      {"base":70, "spread":0.80, "infra":0.70, "rescue":0.60},
    "earthquake": {"base":85, "spread":0.50, "infra":0.95, "rescue":0.50},
    "wildfire":   {"base":65, "spread":0.90, "infra":0.50, "rescue":0.40},
    "cyclone":    {"base":80, "spread":0.85, "infra":0.80, "rescue":0.55},
    "landslide":  {"base":60, "spread":0.30, "infra":0.60, "rescue":0.35},
    "drought":    {"base":40, "spread":0.50, "infra":0.20, "rescue":0.30},
}

def compute_severity(population: int, area_km2: float, disaster: str) -> dict:
    d = DISASTER_PROFILES.get(disaster, DISASTER_PROFILES["flood"])
    density = population / max(area_km2, 1)

    density_score = min(100, (density / 1000) * 100)
    area_score    = min(100, (area_km2 / 10000) * 100)
    pop_score     = min(100, (population / 5_000_000) * 100)

    overall = (
        d["base"]  * 0.30 +
        density_score * 0.30 +
        pop_score     * 0.25 +
        area_score    * 0.15
    )

    spread   = int(min(100, area_score * d["spread"]  + d["base"] * 0.3))
    infra    = int(min(100, density_score * d["infra"] + d["base"] * 0.2))
    rescue   = int(min(100, (100 - d["rescue"] * 50) * 0.6 + area_score * 0.4))
    casualty = int(min(100, pop_score * 0.6 + d["base"] * 0.4))
    score    = int(overall)

    if overall >= 70:   level, cls = "VERY HIGH", "very-high"
    elif overall >= 50: level, cls = "HIGH",      "high"
    elif overall >= 30: level, cls = "MEDIUM",    "medium"
    else:               level, cls = "LOW",        "low"

    return {
        "severity":     level,
        "severity_cls": cls,
        "score":        score,
        "risk_factors": {
            "spread_risk":       spread,
            "infrastructure":    infra,
            "rescue_difficulty": rescue,
            "casualty_risk":     casualty,
        }
    }

# ─── RECOMMENDED ACTIONS ─────────────────────────────────────────────────────

ACTIONS = {
    "flood":      ["Deploy flood barriers and pumping units","Evacuate low-lying zones immediately","Pre-position boats and rescue swimmers","Alert water treatment facilities","Open emergency shelters in elevated areas"],
    "earthquake": ["Activate urban search & rescue (USAR) teams","Inspect and cordon off damaged structures","Deploy medical field hospitals","Restore emergency communication networks","Check gas and electrical infrastructure for leaks"],
    "wildfire":   ["Deploy aerial firefighting assets","Establish firebreaks at zone boundaries","Mandatory evacuation of red zones","Position water tankers on all access roads","Monitor wind direction continuously"],
    "cyclone":    ["Issue mandatory coastal evacuation orders","Reinforce emergency shelter capacity","Pre-deploy rescue teams on standby","Secure or remove debris from urban areas","Monitor storm surge levels hourly"],
    "landslide":  ["Block roads in slide-prone corridors","Deploy geological survey teams","Evacuate hillside settlements","Position heavy earth-moving equipment","Install early-warning tilt sensors"],
    "drought":    ["Activate emergency water rationing","Drill emergency boreholes","Deploy water tanker distribution network","Assess crop failure and livestock losses","Open food relief distribution centers"],
}

# ─── REVERSE GEOCODING ───────────────────────────────────────────────────────

async def reverse_geocode(lat: float, lng: float) -> str:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lng, "format": "json"},
                headers={"User-Agent": "DisasterIQ/1.0", "Accept-Language": "en"}
            )
            data = r.json()
            addr = data.get("address", {})
            parts = [
                addr.get("city") or addr.get("town") or addr.get("village") or addr.get("county"),
                addr.get("state"),
                addr.get("country"),
            ]
            return ", ".join(p for p in parts if p) or data.get("display_name", "Unknown")[:60]
    except Exception:
        return "Unknown region"

# ─── ROUTES ──────────────────────────────────────────────────────────────────

@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest):
    if req.disaster not in DISASTER_PROFILES:
        raise HTTPException(400, f"Unknown disaster type: {req.disaster}")

    b = req.bounds

    # Basic validation
    if b.north <= b.south or b.east <= b.west:
        raise HTTPException(400, "Invalid bounds: north must be > south, east must be > west")

    center_lat = (b.north + b.south) / 2
    center_lng = (b.east  + b.west)  / 2

    # Parallel-ish calls
    location    = await reverse_geocode(center_lat, center_lng)
    area_km2    = calculate_area_km2(b)
    pop_data    = get_population_density(center_lat, center_lng)
    density     = pop_data["density"]
    population  = int(density * area_km2)
    sev         = compute_severity(population, area_km2, req.disaster)
    actions     = ACTIONS.get(req.disaster, [])
    now         = datetime.utcnow().isoformat()

    record = {
        "disaster": req.disaster, "location": location,
        "lat": center_lat, "lng": center_lng, "area_km2": area_km2,
        "population": population, "density": density,
        "severity": sev["severity"], "score": sev["score"],
        "bounds": b.model_dump(), "risk_factors": sev["risk_factors"],
        "actions": actions,
    }
    record_id = save_analysis(record)

    return AnalyzeResponse(
        id=record_id, location=location,
        lat=round(center_lat, 5), lng=round(center_lng, 5),
        area_km2=area_km2, population=population,
        density=density, region_name=pop_data["region_name"],
        severity=sev["severity"], severity_cls=sev["severity_cls"],
        score=sev["score"], risk_factors=sev["risk_factors"],
        actions=actions, created_at=now,
    )


@app.get("/api/history")
def get_history(limit: int = 20):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM analyses ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["risk_factors"] = json.loads(d["risk_factors"])
        d["actions"]      = json.loads(d["actions"])
        d["bounds"]       = json.loads(d["bounds"])
        result.append(d)
    return {"analyses": result, "total": len(result)}


@app.get("/api/history/{analysis_id}")
def get_one(analysis_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Analysis not found")
    d = dict(row)
    d["risk_factors"] = json.loads(d["risk_factors"])
    d["actions"]      = json.loads(d["actions"])
    d["bounds"]       = json.loads(d["bounds"])
    return d


@app.delete("/api/history/{analysis_id}")
def delete_one(analysis_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM analyses WHERE id=?", (analysis_id,))
    conn.commit()
    conn.close()
    return {"deleted": analysis_id}


@app.get("/api/stats")
def get_stats():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    total      = conn.execute("SELECT COUNT(*) as c FROM analyses").fetchone()["c"]
    by_type    = conn.execute("SELECT disaster, COUNT(*) as c FROM analyses GROUP BY disaster").fetchall()
    by_sev     = conn.execute("SELECT severity, COUNT(*) as c FROM analyses GROUP BY severity").fetchall()
    top_pop    = conn.execute("SELECT location, population, severity, disaster FROM analyses ORDER BY population DESC LIMIT 5").fetchall()
    conn.close()
    return {
        "total_analyses": total,
        "by_disaster_type": {r["disaster"]: r["c"] for r in by_type},
        "by_severity": {r["severity"]: r["c"] for r in by_sev},
        "highest_population_risk": [dict(r) for r in top_pop],
    }


@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)