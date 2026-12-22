#!/usr/bin/env python3
"""Download ECMWF AIFS ENS members and extract a nearest-grid-point time series."""
import argparse
import datetime as dt
import json
import math
import os

import numpy as np
from ecmwf.opendata import Client
from eccodes import codes_get, codes_get_array, codes_grib_new_from_file, codes_release

SURFACE_PARAMS = {"2t": "temperature_2m", "msl": "mean_sea_level_pressure",
                  "10u": "wind_u_10m", "10v": "wind_v_10m"}
PRESSURE_PARAMS = {("t", 850): "temperature_850hpa", ("u", 10): "zonal_wind_10hpa"}
# Daily intervals keep the global GRIB download within practical CI limits.
STEPS = list(range(24, 361, 24))
MEMBERS = list(range(1, 51))


def nearest_index(lats, lons, lat, lon):
    latitudes = np.asarray(lats, dtype=np.float64)
    longitudes = np.asarray(lons, dtype=np.float64)
    dlon = (longitudes - lon + 180.0) % 360.0 - 180.0
    distances = (latitudes - lat) ** 2 + (dlon * math.cos(math.radians(lat))) ** 2
    return int(np.argmin(distances))


def decode_file(path, requested_lat, requested_lon, series, nearest):
    count = 0
    with open(path, "rb") as f:
        while True:
            gid = codes_grib_new_from_file(f)
            if gid is None:
                break
            try:
                short = str(codes_get(gid, "shortName"))
                level_type = str(codes_get(gid, "typeOfLevel"))
                level = int(codes_get(gid, "level")) if level_type == "isobaricInhPa" else None
                if level_type == "isobaricInhPa":
                    field = PRESSURE_PARAMS.get((short, level))
                else:
                    field = SURFACE_PARAMS.get(short)
                if not field:
                    continue
                member = int(codes_get(gid, "number"))
                step = int(codes_get(gid, "endStep"))
                lats = codes_get_array(gid, "latitudes")
                lons = codes_get_array(gid, "longitudes")
                vals = codes_get_array(gid, "values")
                idx = nearest_index(lats, lons, requested_lat, requested_lon)
                if nearest[0] is None:
                    nearest[0] = {"latitude": float(lats[idx]), "longitude": float(lons[idx])}
                value = float(vals[idx])
                if not math.isfinite(value):
                    continue
                if field in ("temperature_2m", "temperature_850hpa"):
                    value -= 273.15
                elif field == "mean_sea_level_pressure":
                    value /= 100.0
                series.setdefault(str(step), {}).setdefault(str(member), {})[field] = round(value, 3)
                count += 1
            finally:
                codes_release(gid)
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    args = parser.parse_args()
    if not -90 <= args.lat <= 90 or not -180 <= args.lon <= 180:
        raise SystemExit("Latitude must be -90..90 and longitude -180..180.")

    surface_path, pressure_path = "aifs-ens-surface.grib2", "aifs-ens-pressure.grib2"
    last_error = None
    downloaded = False
    for source in ("google", "azure", "aws"):
        try:
            for path in (surface_path, pressure_path):
                if os.path.exists(path):
                    os.remove(path)
            print(f"Requesting 50 AIFS ENS members from {source.upper()} (15 daily steps)...", flush=True)
            client = Client(source=source, model="aifs-ens", maximum_retries=2,
                            retry_after=(10, 30, 2), use_server_retry_after=True)
            client.retrieve(stream="enfo", type="pf", number=MEMBERS,
                            param=list(SURFACE_PARAMS), step=STEPS, target=surface_path)
            print("Surface fields downloaded; requesting 850 hPa temperature and 10 hPa zonal wind...", flush=True)
            client.retrieve(stream="enfo", type="pf", number=MEMBERS,
                            levtype="pl", levelist=[850, 10], param=["t", "u"],
                            step=STEPS, target=pressure_path)
            for path in (surface_path, pressure_path):
                if not os.path.exists(path) or os.path.getsize(path) == 0:
                    raise RuntimeError(f"{source} mirror returned an empty file: {path}")
            downloaded = True
            print(f"Both AIFS ENS downloads completed using {source.upper()}.", flush=True)
            break
        except Exception as exc:
            last_error = exc
            print(f"{source.upper()} mirror failed: {exc}", flush=True)

    if not downloaded:
        raise RuntimeError("All ECMWF mirrors failed for the 50-member AIFS ENS download.") from last_error

    series, nearest = {}, [None]
    count = decode_file(surface_path, args.lat, args.lon, series, nearest)
    count += decode_file(pressure_path, args.lat, args.lon, series, nearest)
    if not series:
        raise RuntimeError("No forecast values were decoded from the GRIB files.")

    for step_data in series.values():
        for member_data in step_data.values():
            u, v = member_data.get("wind_u_10m"), member_data.get("wind_v_10m")
            if u is not None and v is not None:
                member_data["wind_speed_10m"] = round(math.hypot(u, v), 2)
                member_data["wind_direction_10m"] = round((math.degrees(math.atan2(-u, -v)) + 360) % 360, 1)

    result = {
        "model": "ECMWF AIFS ENS", "model_id": "aifs-ens",
        "run_time_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "location_requested": {"latitude": args.lat, "longitude": args.lon},
        "nearest_grid_point": nearest[0], "member_count": len(MEMBERS),
        "forecast_steps_hours": sorted(int(x) for x in series),
        "units": {"temperature_2m": "°C", "temperature_850hpa": "°C",
                  "mean_sea_level_pressure": "hPa", "wind_u_10m": "m/s",
                  "wind_v_10m": "m/s", "wind_speed_10m": "m/s",
                  "wind_direction_10m": "degrees", "zonal_wind_10hpa": "m/s"},
        "data": {k: series[k] for k in sorted(series, key=int)},
        "source": "ECMWF Open Data — AIFS ENS",
        "licence": "CC BY 4.0; ECMWF Terms of Use",
        "attribution": "Contains modified Copernicus Climate Change Service information (2026).",
        "note": "50 perturbed ensemble members; daily forecast steps (24-hour intervals) to 360 hours; nearest-grid-point samples. 850 hPa temperature and 10 hPa zonal wind are pressure-level fields."
    }
    os.makedirs("data", exist_ok=True)
    with open("data/aifs-ens-latest.json", "w", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"))
    print(f"Saved data/aifs-ens-latest.json ({count} fields decoded).", flush=True)
    print(f"Nearest grid point: {nearest[0]}; members: {len(MEMBERS)}; steps: {len(series)}", flush=True)


if __name__ == "__main__":
    main()
