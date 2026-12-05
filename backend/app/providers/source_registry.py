"""Canonical data-source registry.

Every number TerraPulse displays traces back to one of these entries. Fields are
populated from each provider's published terms (checked 2026-12); the ``licence``
and ``commercial_use`` fields are deliberately blunt because they determine what
this platform is legally allowed to become.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DataSourceSpec:
    id: str
    name: str
    provider: str
    category: str
    licence: str
    attribution: str
    commercial_use: str
    spatial_resolution: str | None = None
    temporal_resolution: str | None = None
    update_frequency: str | None = None
    latency: str | None = None
    requires_credentials: bool = False
    docs_url: str | None = None
    access_mechanism: str | None = None
    data_format: str | None = None
    limitations: str | None = None


SOURCES: dict[str, DataSourceSpec] = {}


def _add(spec: DataSourceSpec) -> None:
    SOURCES[spec.id] = spec


_add(DataSourceSpec(
    id="copernicus_dem_30",
    name="Copernicus DEM GLO-30",
    provider="ESA / Airbus / DLR (Copernicus)",
    category="elevation",
    licence="Copernicus DEM GLO-30 Free & Open licence",
    attribution=("© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 "
                 "provided under COPERNICUS by the European Union and ESA; all rights reserved."),
    commercial_use="Permitted (free & open licence, worldwide, no time limit)",
    spatial_resolution="30 m",
    temporal_resolution="Static (acquisition 2011-2015)",
    update_frequency="Static product",
    latency="N/A",
    docs_url="https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM",
    access_mechanism="Anonymous HTTPS range reads of Cloud-Optimised GeoTIFFs on AWS Open Data (no login)",
    data_format="COG GeoTIFF, EPSG:4326",
    limitations=("Digital SURFACE model: includes vegetation and buildings, so it is not a bare-earth DTM. "
                 "Elevation bias in dense urban and mangrove areas can exceed several metres."),
))

_add(DataSourceSpec(
    id="esa_worldcover_10",
    name="ESA WorldCover 10 m 2021 v200",
    provider="ESA WorldCover consortium",
    category="landcover",
    licence="CC BY 4.0",
    attribution="© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)",
    commercial_use="Permitted with attribution (CC BY 4.0)",
    spatial_resolution="10 m",
    temporal_resolution="2020, 2021 epochs",
    update_frequency="Per epoch",
    latency="Static product",
    docs_url="https://esa-worldcover.org/en/data-access",
    access_mechanism="Anonymous HTTPS range reads of COGs on AWS Open Data",
    data_format="COG GeoTIFF, EPSG:4326, 11 classes",
    limitations="Single epoch; no inter-annual land-cover change signal.",
))

_add(DataSourceSpec(
    id="soilgrids_v2",
    name="SoilGrids 2.0 (ISRIC)",
    provider="ISRIC World Soil Information",
    category="soil",
    licence="CC BY 4.0",
    attribution="SoilGrids 2.0, ISRIC World Soil Information (2020), doi:10.5194/soil-7-217-2021",
    commercial_use="Permitted with attribution (CC BY 4.0)",
    spatial_resolution="250 m",
    temporal_resolution="Static (predictions to 2017)",
    update_frequency="Occasional versioned releases",
    latency="Near-real-time query",
    docs_url="https://www.isric.org/explore/soilgrids",
    access_mechanism="REST point query",
    data_format="JSON",
    limitations="Modelled at 250 m - far coarser than the DEM; unsuitable for parcel-level drainage design.",
))

_add(DataSourceSpec(
    id="open_meteo_archive",
    name="Open-Meteo Historical Weather (ERA5 / ERA5-Land)",
    provider="Open-Meteo (backed by ECMWF ERA5 reanalysis)",
    category="rainfall",
    licence="CC BY 4.0 (data) / AGPLv3 (server code)",
    attribution="Historical weather data by Open-Meteo.com (CC BY 4.0), based on ECMWF ERA5 reanalysis",
    commercial_use="DATA: CC BY 4.0 permits commercial use WITH attribution. SERVICE: the free api.open-meteo.com tier is NON-COMMERCIAL ONLY; commercial use requires a paid Open-Meteo subscription or self-hosting.",
    spatial_resolution="~9 km (ERA5-Land ~11 km)",
    temporal_resolution="Hourly / daily aggregates",
    update_frequency="ERA5 ~5 day lag",
    latency="~5 days for ERA5 archive",
    docs_url="https://open-meteo.com/en/docs/historical-weather-api",
    access_mechanism="Keyless REST",
    data_format="JSON",
    limitations=("Reanalysis, NOT observed station rainfall, and NOT a forecast. Grid-cell values smooth local "
                 "convective storms. Commercial deployments must buy an Open-Meteo plan or self-host."),
))

_add(DataSourceSpec(
    id="open_meteo_forecast",
    name="Open-Meteo Weather Forecast",
    provider="Open-Meteo (national weather service models)",
    category="forecast",
    licence="CC BY 4.0 (data) / AGPLv3 (server code)",
    attribution="Weather forecast data by Open-Meteo.com (CC BY 4.0)",
    commercial_use="Free tier is NON-COMMERCIAL ONLY; commercial use requires a paid subscription.",
    spatial_resolution="1-11 km depending on model",
    temporal_resolution="Hourly, to 16 days",
    update_frequency="Every 1-6 hours",
    latency="Minutes",
    docs_url="https://open-meteo.com/en/docs",
    access_mechanism="Keyless REST",
    data_format="JSON",
    limitations="Model forecast, not an official national meteorological warning.",
))

_add(DataSourceSpec(
    id="open_meteo_flood",
    name="Open-Meteo Flood API (GloFAS river discharge)",
    provider="Open-Meteo / Copernicus EMS GloFAS",
    category="hydrology",
    licence="CC BY 4.0 (data)",
    attribution="River discharge from the Copernicus Emergency Management Service GloFAS, via Open-Meteo",
    commercial_use="Free tier NON-COMMERCIAL ONLY; paid plan required for commercial use.",
    spatial_resolution="~5 km river network",
    temporal_resolution="Daily",
    update_frequency="Daily",
    latency="~1 day",
    docs_url="https://open-meteo.com/en/docs/flood-api",
    access_mechanism="Keyless REST",
    data_format="JSON",
    limitations="Large-river discharge only; does NOT represent street-level or pluvial flooding in the Niger Delta.",
))

_add(DataSourceSpec(
    id="geoboundaries",
    name="geoBoundaries ADM1/ADM2 (Nigeria)",
    provider="William & Mary geoLab",
    category="boundaries",
    licence="CC BY 4.0",
    attribution="geoBoundaries (www.geoboundaries.org), CC BY 4.0",
    commercial_use="Permitted with attribution",
    spatial_resolution="Vector",
    temporal_resolution="Per release",
    docs_url="https://www.geoboundaries.org/",
    access_mechanism="Keyless REST + GeoJSON",
    data_format="GeoJSON",
    limitations="Administrative boundaries are a simplification; not a legal survey.",
))

_add(DataSourceSpec(
    id="nominatim_osm",
    name="OpenStreetMap Nominatim geocoder",
    provider="OpenStreetMap Foundation",
    category="geocoding",
    licence="ODbL 1.0 (data) / Nominatim usage policy",
    attribution="© OpenStreetMap contributors, ODbL",
    commercial_use="Data ODbL-compatible with attribution; public Nominatim endpoint is rate-limited to 1 req/s and is NOT for heavy production use (self-host or use a commercial geocoder).",
    spatial_resolution="Address / settlement",
    temporal_resolution="Continuously edited",
    docs_url="https://nominatim.org/release-docs/latest/api/Overview/",
    access_mechanism="Keyless REST with mandatory User-Agent",
    data_format="JSON",
    limitations="1 request/second absolute maximum; must cache results; no bulk geocoding.",
))

_add(DataSourceSpec(
    id="geonames_ng",
    name="GeoNames Nigeria gazetteer (local search index)",
    provider="GeoNames (University of Heidelberg / unicode.org community)",
    category="geocoding",
    licence="CC BY 4.0",
    attribution="Place data © GeoNames contributors, licensed CC BY 4.0 (https://www.geonames.org/)",
    commercial_use="Permitted with attribution under CC BY 4.0.",
    spatial_resolution="Settlement / ward / LGA centroid",
    temporal_resolution="Per GeoNames dump",
    docs_url="https://www.geonames.org/export/",
    access_mechanism="Bundled offline extract (backend/data/gazetteer/nigeria-gazetteer.json.gz), no runtime calls",
    data_format="JSON (gzip)",
    limitations=(
        "63,997 Nigerian places built from the NG dump: names are authoritative but coordinates are "
        "centroids and some hamlets lack population. Street addresses are not covered - those fall "
        "through to Nominatim."
    ),
))

_add(DataSourceSpec(
    id="sentinel1_grd",
    name="Sentinel-1 GRD (C-band SAR)",
    provider="ESA Copernicus / AWS Open Data (Element 84 earth-search)",
    category="imagery",
    licence="Copernicus Sentinel Data Terms - free and open",
    attribution="Contains modified Copernicus Sentinel data 2024, processed by ESA",
    commercial_use="Permitted (free and open, attribution required)",
    spatial_resolution="10 m (IW GRD)",
    temporal_resolution="6-12 day revisit",
    update_frequency="Near-continuous acquisition",
    latency="Hours to days",
    docs_url="https://documentation.dataspace.copernicus.eu/",
    access_mechanism="STAC search (earth-search v1) + anonymous HTTPS/S3 range reads",
    data_format="Cloud-Optimised GeoTIFF (VV/VH), UTM",
    limitations=("Radar backscatter is not a water map: wind roughening, emergent vegetation and smooth dry sand "
                 "all mimic or mask water. Requires thresholding/ML and validation. Speckle needs filtering."),
))

_add(DataSourceSpec(
    id="sentinel2_l2a",
    name="Sentinel-2 L2A (optical)",
    provider="ESA Copernicus / AWS Open Data (Element 84 earth-search)",
    category="imagery",
    licence="Copernicus Sentinel Data Terms - free and open",
    attribution="Contains modified Copernicus Sentinel data 2024, processed by ESA",
    commercial_use="Permitted (free and open, attribution required)",
    spatial_resolution="10-60 m",
    temporal_resolution="5 day revisit",
    update_frequency="Near-continuous acquisition",
    latency="Hours to days",
    docs_url="https://documentation.dataspace.copernicus.eu/",
    access_mechanism="STAC search + anonymous HTTPS range reads of COGs",
    data_format="COG GeoTIFF (B02-B12)",
    limitations="Cloud cover makes it unreliable during the Niger Delta wet season - which is precisely when flooding occurs.",
))

_add(DataSourceSpec(
    id="unosat_flood_extents",
    name="UNOSAT Nigeria flood extents (VIIRS-derived, Sep 2024)",
    provider="UNOSAT / UNITAR, distributed via HDX",
    category="labels",
    licence="CC BY 3.0 IGO (HDX listing)",
    attribution="UNOSAT / UNITAR flood extents, via the Humanitarian Data Exchange (HDX)",
    commercial_use="CC BY 3.0 IGO permits commercial use with attribution; verify per dataset on HDX before operational reliance.",
    spatial_resolution="~375 m (VIIRS source)",
    temporal_resolution="Event-based composites",
    update_frequency="Per activation",
    latency="Days",
    docs_url="https://data.humdata.org/",
    access_mechanism="Manual/automated download of shapefiles from HDX",
    data_format="ESRI Shapefile (EPSG:4326)",
    limitations=("Coarse ~375 m analysis extent and heavily cloud-obscured in 2024 activations. Used here as an "
                 "INDEPENDENT VALIDATION layer, not as pixel-accurate training truth."),
))

_add(DataSourceSpec(
    id="demo_bundle",
    name="TerraPulse demonstration bundle",
    provider="TerraPulse (derived from the sources above)",
    category="demo",
    licence="CC BY 4.0 (derived), underlying sources as attributed",
    attribution="Derived demonstration data built from Copernicus DEM, ESA WorldCover and ERA5",
    commercial_use="Same as underlying sources",
    spatial_resolution="90 m grid, Port Harcourt / Niger Delta sample window",
    temporal_resolution="Sample period",
    docs_url="/docs/DATASETS.md",
    access_mechanism="Bundled with the repository",
    data_format="Parquet / GeoJSON / COG",
    limitations="SYNTHETIC OR SUBSAMPLED. Every row is flagged data_mode='demo' and labelled DEMONSTRATION in the UI.",
))

_add(DataSourceSpec(
    id="incoming_unknown",
    name="Unattributed incoming data",
    provider="unknown",
    category="other",
    licence="unknown",
    attribution="unknown",
    commercial_use="unknown",
    limitations="Data received without declared provenance.",
))


def all_sources() -> list[dict]:
    return [asdict(s) for s in SOURCES.values()]


def commercial_blockers() -> list[dict]:
    """Sources whose current configuration blocks commercial use - surfaced in Settings."""
    out = []
    for s in SOURCES.values():
        cu = (s.commercial_use or "").lower()
        if "non-commercial only" in cu or cu.startswith("unknown"):
            out.append({"id": s.id, "name": s.name, "commercial_use": s.commercial_use})
    return out
