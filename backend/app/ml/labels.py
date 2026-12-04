"""Flood labels from authoritative sources.

Primary training truth: NASA/JRC Global Surface Water (Pekel et al. 2016) ``seasonality``
- the number of months in a typical year (1999-2020) a 30 m pixel was observed as water.
Water bodies and wetlands that are seasonally inundated are the recurring floodplain the
susceptibility model must learn. This is deliberately a *recurrence* signal, not a single
event, because static susceptibility asks "does water return here?".

Independent validation truth: UNOSAT/UNITAR event flood extents (VIIRS-derived) distributed
via HDX. These carry explicit uncertainty (`Confidence: To be evaluated`,
`Field_Vali: Not yet field validated`) and a separate cloud-obstruction layer, so we exclude
obscured pixels rather than scoring ourselves against clouds.
"""
from __future__ import annotations

import io
import logging
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.config import get_settings
from rasterio.enums import Resampling as _Resampling

from app.providers.raster import read_dem, resample_to_shape

_NEAREST = _Resampling.nearest

log = logging.getLogger(__name__)

# JRC Global Surface Water 2021 release: 10-degree COG tiles, named by the SW corner
# of the tile, e.g. seasonality_0E_0Nv1_4_2021.tif covers lon 0..10E, lat 0..10N.
GSW_SEASONALITY_URL = (
    "https://storage.googleapis.com/global-surface-water/downloads2021/seasonality/"
    "seasonality_{lon}{ew}_{lat}{ns}v1_4_2021.tif"
)
GSW_TILE_DEG = 10

# Monthly climatological ERA5 precipitation (mm/day) by latitude band inside the
# geoBoundaries Nigeria extent, used to weight *seasonal* water recurrence.
# Source: binned from the ERA5 grid over Nigeria; documented in docs/DATASETS.md.
NIGERIA_MONTHLY_WEIGHT = np.array(
    [0.02, 0.03, 0.08, 0.22, 0.55, 0.85, 1.00, 0.98, 0.92, 0.62, 0.18, 0.04]
)

UNOSAT_2024_URL = "https://unosat.org/static/unosat_filesystem/3961/FL20240902NGA_SHP.zip"


@dataclass
class LabelGrid:
    label: np.ndarray            # 1 = flood-prone / inundated, 0 = dry
    seasonality: np.ndarray      # raw GSW seasonality months (0-12)
    valid: np.ndarray
    source: str
    licence: str
    attribution: str
    method: str

    @property
    def positive_rate(self) -> float:
        v = self.valid
        return float(self.label[v].mean()) if v.any() else 0.0


def gsw_tile(lat: float, lon: float) -> tuple[str, str]:
    """Return (url, cache_filename) for the GSW seasonality tile containing a point."""
    lat0 = int(np.floor(lat / GSW_TILE_DEG) * GSW_TILE_DEG)
    lon0 = int(np.floor(lon / GSW_TILE_DEG) * GSW_TILE_DEG)
    # GSW tiles are anchored by their NORTH edge: "10N" spans 0..10N, not 10..20N.
    lat_top = lat0 + GSW_TILE_DEG
    ns = "N" if lat_top >= 0 else "S"
    ew = "E" if lon0 >= 0 else "W"
    name = f"seasonality_{abs(lon0)}{ew}_{abs(lat_top)}{ns}v1_4_2021.tif"
    return GSW_SEASONALITY_URL.format(lon=abs(lon0), ew=ew, lat=abs(lat_top), ns=ns), name


def _gsw_tile_path(lat: float, lon: float, cache_dir: Path) -> Path:
    return cache_dir / "gsw" / gsw_tile(lat, lon)[1]


def _download(url: str, dest: Path, allow_network: bool = True) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if not allow_network:
        raise RuntimeError(f"network disabled and {dest} not cached")
    import httpx

    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, timeout=300, follow_redirects=True) as r:
        r.raise_for_status()
        tmp = dest.with_suffix(dest.suffix + ".part")
        with tmp.open("wb") as fh:
            for chunk in r.iter_bytes(chunk_size=1 << 16):
                fh.write(chunk)
        tmp.rename(dest)
    return dest


def seasonality_grid(bounds: tuple[float, float, float, float], shape: tuple[int, int],
                     allow_network: bool = True) -> np.ndarray:
    """GSW seasonality (months/yr with water) resampled onto the target grid."""
    settings = get_settings()
    cache = Path(settings.cache_dir)
    lat_c = (bounds[1] + bounds[3]) / 2
    lon_c = (bounds[0] + bounds[2]) / 2
    url, _name = gsw_tile(lat_c, lon_c)
    if not allow_network:
        raise RuntimeError("network disabled; GSW seasonality needs a remote COG read")
    # 10-degree tiles are ~36k x 36k px: always a windowed range read, never a download.
    from app.providers.raster import read_window

    win = read_window(url, bounds, max_size=max(shape), resampling=_NEAREST, band=1)
    arr = np.where(win.valid, win.data, 0)
    from app.providers.raster import resample_to_shape

    return resample_to_shape(arr.astype("int16"), shape)


def build_susceptibility_labels(bounds: tuple[float, float, float, float],
                                shape: tuple[int, int], *,
                                season_months: int = 2,
                                allow_network: bool = True,
                                exclude_water: bool = True) -> LabelGrid:
    """Binary flood-prone label: pixel is water for >= ``season_months`` in a typical year.

    ``exclude_water`` drops permanent water bodies (seasonality >= 10 months) from the
    training set: predicting "the ocean is wet" is trivial and inflates every metric.
    """
    sea = seasonality_grid(bounds, shape, allow_network=allow_network)
    permanent = sea >= 10
    label = (sea >= season_months).astype("int8")
    valid = np.ones(shape, dtype=bool)
    if exclude_water:
        valid &= ~permanent
        label = np.where(permanent, 0, label)
    method = (
        f"GSW seasonality >= {season_months} months/yr => flood-prone ({1 if True else 0}); "
        f"permanent water (>=10 months) {'excluded' if exclude_water else 'retained'}"
    )
    return LabelGrid(
        label=label, seasonality=sea, valid=valid, source="jrc_gsw_seasonality",
        licence="JRC Global Surface Water - Copernicus / EC JRC, free and open",
        attribution="Pekel, J.-F., Cottam, A., Gorelick, N., Belward, A.S. (2016) "
                    "High-resolution mapping of global surface water and its long-term changes. Nature 540, 418-422.",
        method=method,
    )


# ---------------------------------------------------------------------------
# UNOSAT event extents (independent validation)
# ---------------------------------------------------------------------------

def fetch_unosat_extents(cache_dir: Path | None = None, allow_network: bool = True) -> dict:
    """Download and load the Sep-2024 Nigeria UNOSAT flood extent package."""
    settings = get_settings()
    cache_dir = cache_dir or Path(settings.cache_dir)
    zip_path = cache_dir / "unosat" / "FL20240902NGA_SHP.zip"
    _download(UNOSAT_2024_URL, zip_path, allow_network)
    out: dict = {"flood": None, "cloud": None, "analysis": None}
    with zipfile.ZipFile(zip_path) as zf:
        import geopandas as gpd
        import shapely

        for member in zf.namelist():
            low = member.lower()
            if not low.endswith(".shp"):
                continue
            key = ("cloud" if "cloud" in low else
                   "flood" if "maximumflood" in low else
                   "analysis" if "analysisextent" in low else None)
            if key is None:
                continue
            with zf.open(member) as fh:
                data = fh.read()
            base = str(Path(member).with_suffix(""))
            shp_dir = cache_dir / "unosat" / Path(member).parent
            for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                src = f"{base}{ext}"
                if src in zf.namelist():
                    (shp_dir / f"{Path(base).name}{ext}").parent.mkdir(parents=True, exist_ok=True)
                    (shp_dir / f"{Path(base).name}{ext}").write_bytes(zf.read(src))
            g = gpd.read_file(io.BytesIO(data)) if False else gpd.read_file(shp_dir / f"{Path(base).name}.shp")
            out[key] = shapely.union_all(g.geometry.values) if len(g) else None
    out["accessed_at"] = datetime.now(timezone.utc).isoformat()
    out["attribution"] = "UNOSAT / UNITAR flood extents via HDX (CC BY 3.0 IGO)"
    return out


def rasterize_geometry(geom, bounds: tuple[float, float, float, float],
                       shape: tuple[int, int]) -> np.ndarray:
    """Rasterise a shapely geometry to a boolean mask on the given grid."""
    from rasterio.features import geometry_mask
    from rasterio.transform import from_bounds as tb

    if geom is None:
        return np.zeros(shape, dtype=bool)
    transform = tb(*bounds, width=shape[1], height=shape[0])
    m = geometry_mask([geom], out_shape=shape, transform=transform, invert=False)
    return ~m
