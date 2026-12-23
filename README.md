# FireWatch AI (SIH26162 v2.0) — Industrial Fire & Persistent Thermal Source Classification

A geospatial **FastAPI + Scikit-learn + SciPy KD-Tree + Multi-Layer GIS** platform that ingests NASA FIRMS satellite thermal detections, matches them against OpenStreetMap (OSM) industrial facilities in $O(\log M)$ time, and classifies each hotspot into **Critical Industrial Fire**, **Persistent Thermal Source** (false-alarm suppression for steel plants/power plants/refineries), **Agricultural/Forest Fire**, or **Low-Confidence Noise**.

## Map Reliability & Multi-Layer GIS Architecture
- **OSM Tile Policy Compliance:** Uses `Referrer-Policy: strict-origin-when-cross-origin` so OpenStreetMap and Esri Satellite tile servers never return `403 Blocked`.
- **Dual-CDN Leaflet + Built-In Offline Geo-Canvas:** Loads Leaflet via Cloudflare CDN with jsDelivr fallback, includes a live layer switcher (**OSM Street / Esri Satellite / CARTO Dark / Offline Geo-Canvas**), and automatically switches to the interactive built-in **Offline India Geo-Canvas** if college Wi-Fi or offline mode blocks map tiles.

## Data & NASA FIRMS Transparency (Viva Defense Guide)
- **Swappable OSM Industrial Registry (`data/osm_facilities.csv`):** Ships with 14 major Indian industrial sites (power plants, refineries, steel works, chemical parks). Add any local OSM coordinates to the CSV and restart to rebuild the `scipy.cKDTree` index automatically.
- **Swappable ML Training Dataset (`data/fire_training.csv`):** 1,600 labeled thermal detections (FRP, brightness temperature, satellite confidence, multi-day persistence, industrial proximity). Startup computes and displays live **80/20 Hold-Out Accuracy and Macro-F1**.
- **Live NASA FIRMS API + Offline CSV Mode:** Copy `.env.example` to `.env` and add a free `NASA_FIRMS_MAP_KEY` (or paste it in the navbar **🛰️ FIRMS** modal) to pull live 24-hour VIIRS hotspots over India (`68,6,98,37`). Without a key, upload `sample_data/sample_nasa_firms.csv` for 100% offline batch testing.

## Quick Start (Windows 11)
1. Extract the ZIP (or clone the repo) and double-click **`run_windows.bat`**.
2. Open **`http://127.0.0.1:8000`** in Chrome or Edge.

## Running Automated Red-Hat Tests
```powershell
python test_firewatch_edge_cases.py
```
