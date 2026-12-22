# Geography World — ECMWF ensemble data pipeline

This repository processes ECMWF AIFS ENS open data into a compact JSON file for the Geography World weather forecast page.

## What it does

- Requests all 50 perturbed AIFS ENS members.
- Extracts 2 m temperature, mean sea-level pressure, 10 m wind components, 850 hPa temperature and 10 hPa zonal wind.
- Derives 10 m wind speed and direction from the U/V components.
- Samples the nearest forecast grid point to the latitude/longitude entered when starting the workflow.
- Publishes chart-ready JSON to `data/aifs-ens-latest.json`.

## Run it

1. Open the repository's **Actions** tab.
2. Select **Download ECMWF AIFS Ensemble**.
3. Press **Run workflow**.
4. Enter decimal latitude and longitude. Example for the High Wycombe-area reference point: latitude `51.63`, longitude `-0.75`.
5. Press **Run workflow** again and wait for the job to finish.

## Forecast resolution and limitations

- The current pipeline uses 24-hour forecast intervals out to 360 hours (15 days). ECMWF publishes AIFS output at six-hour intervals, but processing every interval and every member would make the download and output substantially larger. This workflow deliberately keeps the daily sample manageable.
- The JSON is for the one location entered when the workflow runs. The website only displays it when a visitor selects a location within approximately 35 km of that reference point. It is not yet a global, arbitrary-location ensemble service.
- The workflow uses GitHub Actions and ECMWF's public mirrors. Download time and availability can vary; free hosting and runner capacity are not unlimited.

## Data and attribution

Source: ECMWF Open Data, AIFS ENS. AIFS open data is supplied under CC BY 4.0 and ECMWF Terms of Use. Keep attribution with any charts or redistributed data.

- https://confluence.ecmwf.int/spaces/DAC/pages/738041086/ECMWF+open+data+AIFS+machine-learning+data
- https://www.ecmwf.int/en/forecasts/datasets/open-data

## Notes

- The script uses nearest-grid-point sampling; it does not interpolate values.
- No paid API key is required.
- The 850 hPa temperature and 10 hPa zonal wind are requested as pressure-level fields.
