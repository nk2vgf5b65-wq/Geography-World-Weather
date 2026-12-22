#!/usr/bin/env python3
"""Download a manageable ECMWF AIFS ENS sample and extract member time series."""
import argparse
import datetime as dt
import json
import math
import os
import sys

import numpy as np

from ecmwf.opendata import Client
from eccodes import (
    codes_get, codes_get_array, codes_grib_new_from_file, codes_release,
)

PARAMS = {"2t": "temperature_2m", "msl": "mean_sea_level_pressure",
          "10u": "wind_u_10m", "10v": "wind_v_10m"}
# Daily forecast steps keep the global subset manageable.
STEPS = list(range(24, 361, 24))
MEMBERS = list(range(1, 11))


def nearest_index(lats, lons, lat, lon):
    # Vectorised search keeps extraction fast across hundreds of global fields.
    latitudes = np.asarray(lats, dtype=np.float64)
    longitudes = np.asarray(lons, dtype=np.float64)
    dlon = (longitudes - lon + 180.0) % 360.0 - 180.0
    distances = (latitudes - lat) ** 2 + (dlon * math.cos(math.radians(lat))) ** 2
    return int(np.argmin(distances))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    args = parser.parse_args()
    if not -90 <= args.lat <= 90 or not -180 <= args.lon <= 180:
        raise SystemExit("Latitude must be -90..90 and longitude -180..180.")

    grib_path = "aifs-ens-sample.grib2"
    # The mirrors can fail independently. Try Google and Azure before AWS;
    # the ecmwf-opendata client handles Azure's short-lived SAS token.
    # No area cropping is requested: the nearest point is extracted locally.
    last_error = None
    downloaded = False
    for source in ("google", "azure", "aws"):
        try:
            if os.path.exists(grib_path):
                os.remove(grib_path)
            print(
                f"Requesting AIFS ENS from the {source.upper()} mirror "
                "(10 members; daily steps; 15 days)...",
                flush=True,
            )
            client = Client(
                source=source,
                model="aifs-ens",
                maximum_retries=2,
                retry_after=(10, 30, 2),
                use_server_retry_after=True,
            )
            client.retrieve(
                stream="enfo", type="pf", number=MEMBERS,
                param=list(PARAMS.keys()), step=STEPS,
                target=grib_path,
            )
            if not os.path.exists(grib_path) or os.path.getsize(grib_path) == 0:
                raise RuntimeError(f"{source} mirror returned an empty GRIB file.")
            downloaded = True
            print(f"Download completed using {source.upper()}.", flush=True)
            break
        except Exception as exc:
            last_error = exc
            print(f"{source.upper()} mirror failed: {exc}", flush=True)

    if not downloaded:
        raise RuntimeError(
            "All ECMWF cloud mirrors failed (Google, Azure and AWS). "
            "Please try again later."
        ) from last_error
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
        "note": "10 perturbed members sampled from the ECMWF AIFS ENS ensemble; daily forecast steps; values are nearest-grid-point samples. This is a reduced subset, not the full 50-member output."
    }
    os.makedirs("data", exist_ok=True)
    with open("data/aifs-ens-latest.json", "w", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"))
    print(f"Saved data/aifs-ens-latest.json ({message_count} GRIB fields decoded).", flush=True)
    print(f"Nearest grid point: {nearest}; members: {result['member_count']}")


if __name__ == "__main__":
    main()
