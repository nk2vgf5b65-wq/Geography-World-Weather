# Geography World — Ensemble data pipeline

This repository contains a first-stage, on-demand ECMWF AIFS ensemble download.

## What it does

- Downloads the 50 perturbed members of ECMWF AIFS ENS.
- Extracts 2 m temperature, mean sea-level pressure, and 10 m wind components.
- Samples the nearest forecast grid point to the latitude/longitude entered when starting the workflow.
- Publishes chart-ready JSON to `data/aifs-ens-latest.json`.

## Run it

1. Open the repository's **Actions** tab.
2. Select **Download ECMWF AIFS Ensemble**.
3. Press **Run workflow**.
4. Enter decimal latitude and longitude. Example for a High Wycombe-area test: latitude `51.63`, longitude `-0.75`.
5. Press **Run workflow** again and wait for the job to finish.

## Important limitation

This first version produces data for the one location entered on each run. It does not yet make ensemble data available automatically for every visitor's device location, and it is not yet connected to the Geography World Weather Lab. The next step is to connect this output to the site and then design safe support for arbitrary visitor locations.

## Data and attribution

Source: ECMWF Open Data, AIFS ENS. AIFS open data is supplied under CC BY 4.0 and ECMWF Terms of Use. Keep attribution with any charts or redistributed data.

- https://confluence.ecmwf.int/spaces/DAC/pages/738041086/ECMWF+open+data+AIFS+machine-learning+data
- https://www.ecmwf.int/en/forecasts/datasets/open-data

## Permissions

The workflow declares `contents: write` for itself so it can commit the generated JSON. Repository-wide workflow permissions can remain read-only. GitHub Actions must be enabled.

## Notes

- This is a prototype pipeline, not yet connected to the public website.
- ECMWF data availability and download speed can vary. If a run fails, open it in Actions and inspect the failed step.
- The script uses nearest-grid-point sampling; it does not interpolate values.
- No API key is required.
