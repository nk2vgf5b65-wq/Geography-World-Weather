#!/usr/bin/env python3
"""Download a small-area ECMWF AIFS ENS sample and extract member time series."""
import argparse
import datetime as dt
import json
import math
import os
import sys

from ecmwf.opendata import Client
from eccodes import (
    codes_get, codes_get_array, codes_grib_new_from_file, codes_release,
)

PARAMS = {"2t": "temperature_2m", "msl": "mean_sea_level_pressure",
          "10u": "wind_u_10m", "10v": "wind_v_10m"}
STEPS = list(range(6, 361, 6))


def nearest_index(lats, lons, lat, lon):
    # Longitude distance is wrapped so locations near the date line work too.
    best_i, best_d = 0, float("inf")
    for i, (la, lo) in enumerate(zip(lats, lons)):
        dlon = (float(lo) - lon + 180.0) % 360.0 - 180.0
        d = (float(la) - lat) ** 2 + (dlon * math.cos(math.radians(lat))) ** 2
        if d < best_d:
            best_i, best_d = i, d
    return best_i


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    args = parser.parse_args()
    if not -90 <= args.lat <= 90 or not -180 <= args.lon <= 180:
        raise SystemExit("Latitude must be -90..90 and longitude -180..180.")

    # A small box around the requested point keeps the GRIB download manageable.
    north, south = min(90, args.lat + 1), max(-90, args.lat - 1)
    west, east = args.lon - 1, args.lon + 1
    area = [north, west, south, east]
    grib_path = "aifs-ens-point.grib2"
    # Use ECMWF's endpoint because it supports server-side area selection.
    # The AWS mirror does not support the MARS "area" post-processing option;
    # omitting it would trigger a huge global download for every member/step.
    # Keep retries bounded in case the endpoint is temporarily rate-limited.
    client = Client(
        source="ecmwf",
        model="aifs-ens",
        maximum_retries=5,
        retry_after=(20, 90, 2),
        use_server_retry_after=True,
    )
    print("Requesting AIFS ENS from ECMWF with a small area around the selected location (50 members; 6-hourly; 15 days)...", flush=True)
    client.retrieve(
        stream="enfo", type="pf", number=list(range(1, 51)),
        param=list(PARAMS.keys()), step=STEPS, area=area,
        target=grib_path,
    )
    print("GRIB download finished; extracting the requested grid point...", flush=True)

    series = {}
    nearest = None
    message_count = 0
    with open(grib_path, "rb") as f:
        while True:
            gid = codes_grib_new_from_file(f)
            if gid is None:
                break
            try:
                short = str(codes_get(gid, "shortName"))
                if short not in PARAMS:
                    continue
                member = int(codes_get(gid, "number"))
                step = int(codes_get(gid, "endStep"))
                lats = codes_get_array(gid, "latitudes")
                lons = codes_get_array(gid, "longitudes")
                vals = codes_get_array(gid, "values")
                idx = nearest_index(lats, lons, args.lat, args.lon)
                actual_lat, actual_lon = float(lats[idx]), float(lons[idx])
                if nearest is None:
                    nearest = {"latitude": actual_lat, "longitude": actual_lon}
                value = float(vals[idx])
                if not math.isfinite(value):
                    continue
                if short == "2t":
                    value -= 273.15
                elif short == "msl":
                    value /= 100.0
                key = f"{step}"
                series.setdefault(key, {}).setdefault(str(member), {})[PARAMS[short]] = round(value, 3)
                message_count += 1
            finally:
                codes_release(gid)

    if not series:
        raise RuntimeError("No forecast values were decoded. Check the download and GRIB support.")

    # Derive wind speed and direction from the two 10 m components.
    for step_data in series.values():
        for member_data in step_data.values():
            u, v = member_data.get("wind_u_10m"), member_data.get("wind_v_10m")
            if u is not None and v is not None:
                member_data["wind_speed_10m"] = round(math.hypot(u, v), 2)
                member_data["wind_direction_10m"] = round((math.degrees(math.atan2(-u, -v)) + 360) % 360, 1)

    result = {
        "model": "ECMWF AIFS ENS",
        "model_id": "aifs-ens",
        "run_time_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "location_requested": {"latitude": args.lat, "longitude": args.lon},
        "nearest_grid_point": nearest,
        "member_count": len({m for values in series.values() for m in values}),
        "forecast_steps_hours": sorted(int(x) for x in series),
        "units": {"temperature_2m": "°C", "mean_sea_level_pressure": "hPa",
                  "wind_u_10m": "m/s", "wind_v_10m": "m/s",
                  "wind_speed_10m": "m/s", "wind_direction_10m": "degrees"},
        "data": {k: series[k] for k in sorted(series, key=int)},
        "source": "ECMWF Open Data — AIFS ENS",
        "licence": "CC BY 4.0; ECMWF Terms of Use",
        "attribution": "Contains modified Copernicus Climate Change Service information (2026).",
        "note": "50 perturbed ensemble members; values are nearest-grid-point samples. Not an official ECMWF forecast product."
    }
    os.makedirs("data", exist_ok=True)
    with open("data/aifs-ens-latest.json", "w", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"))
    print(f"Saved data/aifs-ens-latest.json ({message_count} GRIB fields decoded).", flush=True)
    print(f"Nearest grid point: {nearest}; members: {result['member_count']}")


if __name__ == "__main__":
    main()
