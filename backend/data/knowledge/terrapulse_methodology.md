# TerraPulse Methodology and Limitations

> This document is part of TerraPulse's own documentation and is ingested so that the
> assistant can explain the platform's methods accurately rather than inventing them.

## What flood susceptibility means here

TerraPulse's flood susceptibility model is a **static terrain model**. It describes which
ground is predisposed to hold water, based on elevation, slope, topographic wetness,
height above nearest drainage, multi-scale relative elevation, distance to permanent water
and land cover. It does not know what the weather is doing and does not predict an event.

A susceptibility score of "High" means the terrain resembles ground that is seasonally
inundated in the satellite record. It does not mean flooding is happening now, or will
happen this week.

## Why susceptibility and a flood forecast are different

| | Susceptibility (TerraPulse) | Flood forecast (e.g. NiMet, NIHSA, GloFAS) |
|---|---|---|
| Question | Does water tend to collect here? | Will water arrive in the next hours or days? |
| Inputs | Terrain, land cover, water history | Rainfall forecast, river levels, releases |
| Changes with weather | No | Yes |
| Update frequency | Static until retrained | Every few hours |
| Intended use | Planning, siting, awareness | Imminent decision-making |

TerraPulse shows both kinds of information, always labelled separately. A susceptibility
score is never presented as a forecast.

## Training data and validation

Labels come from the NASA/JRC Global Surface Water seasonality product, which records how
many months in a typical year each 30 m pixel was observed as water. A pixel is labelled
flood-prone when it carries water for two or more months. Permanent water bodies are
excluded from training, because "the sea is wet" teaches the model nothing useful.

Validation uses leave-one-region-out over three hydrologically distinct Nigerian regions:
the eastern Niger Delta, the western delta around Warri, and the Benue floodplain around
Makurdi. Flood drivers are strongly spatially autocorrelated, so random cross-validation
would leak neighbouring pixels into the test set and report flattering scores. The
published scores are the honest ones.

## Known limitations

- **Regional calibration drift.** Measured height above drainage in the deltas is around
  2 m, while the Benue floodplain sits around 14 m. Absolute probabilities transfer poorly
  between such different hydrologies even when ranking holds. TerraPulse therefore also
  reports a regional percentile.
- **Surface-model elevation.** Copernicus DEM is a surface model that includes buildings
  and vegetation, not a bare-earth terrain model.
- **Soil gaps.** SoilGrids has genuine coverage gaps in parts of the Niger Delta. Where it
  returns nothing, TerraPulse reports the gap and, in the scenario simulator, states that
  it defaulted to hydrologic soil group C.
- **No hydrodynamic routing.** The scenario simulator is a curve-number water balance. It
  does not model channel capacity, flow routing, pumping, or tidal backwater effects, all
  of which matter enormously in the Niger Delta.
- **Radar water detection.** The segmentation model was trained against a calibrated
  backscatter threshold on Sentinel-1 RTC data, not against a field survey. Wind-roughened
  water and water beneath vegetation can be missed.

## Data sources

Terrain: Copernicus DEM GLO-30. Land cover: ESA WorldCover 10 m. Soil: SoilGrids 2.0
(ISRIC). Rainfall reanalysis: ERA5 via Open-Meteo. Forecasts: Open-Meteo. River discharge:
GloFAS via Open-Meteo. Imagery: Copernicus Sentinel-1 and Sentinel-2. Flood extent
validation: UNOSAT/UNITAR via HDX. Water history: JRC Global Surface Water.

Each source's licence, attribution and commercial-use terms are listed in the Data
Provenance panel.
