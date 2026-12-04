"""Cloud-Optimised GeoTIFF access with windowed reads and a local cache.

Never loads a full scene: GDAL range-reads only the window we ask for, and the
resulting small window is cached on disk so repeated assessments are fast and we
stay a polite consumer of public cloud storage.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.env import Env
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

from app.config import get_settings

log = logging.getLogger(__name__)

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MULTIPLEX": "YES",
    "GDAL_HTTP_VERSION": "2",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff",
    "GDAL_CACHEMAX": 128,
    "VSI_CACHE": "TRUE",
}

# Copernicus DEM GLO-30 tiles are named by their SOUTH-WEST corner degree.
DEM_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM/"
    "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM.tif"
)
WORLDCOVER_URL = (
    "https://esa-worldcover.s3.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_{ns}{lat:02d}{ew}{lon:03d}_Map.tif"
)

WORLDCOVER_CLASSES = {
    10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland",
    50: "Built-up", 60: "Bare / sparse vegetation", 70: "Snow and ice",
    80: "Permanent water bodies", 90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen",
}


@dataclass
class RasterWindow:
    data: np.ndarray
    transform: object
    crs: str
    bounds: tuple[float, float, float, float]
    nodata: float | None
    source_url: str
    resolution: tuple[float, float]
    from_cache: bool = False

    @property
    def valid(self) -> np.ndarray:
        if self.nodata is None:
            return np.isfinite(self.data)
        return np.isfinite(self.data) & (self.data != self.nodata)

    def valid_fraction(self) -> float:
        return float(self.valid.mean()) if self.data.size else 0.0


def _dem_tile(lat: float, lon: float) -> str:
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return DEM_URL.format(ns=ns, lat=int(abs(np.floor(lat))), ew=ew, lon=int(abs(np.floor(lon))))


def _worldcover_tile(lat: float, lon: float) -> str:
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    # WorldCover tiles are 3x3 degrees, anchored at multiples of 3.
    lat0 = int(np.floor(lat / 3.0) * 3)
    lon0 = int(np.floor(lon / 3.0) * 3)
    return WORLDCOVER_URL.format(ns="N" if lat0 >= 0 else "S", lat=abs(lat0), ew="E" if lon0 >= 0 else "W", lon=abs(lon0))


def _cache_path(url: str, bounds: tuple, max_size: int) -> Path:
    settings = get_settings()
    key = hashlib.sha256(f"{url}|{bounds}|{max_size}".encode()).hexdigest()[:24]
    d = Path(settings.cache_dir) / "raster"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.npz"


def read_window(url: str, bounds: tuple[float, float, float, float], *, max_size: int = 512,
                resampling: Resampling = Resampling.average, use_cache: bool = True,
                band: int = 1) -> RasterWindow:
    """Read a bbox window (lon/lat, EPSG:4326) from a remote COG.

    ``max_size`` caps the returned array's longest side so callers get a
    consistent, bounded grid instead of thousands of 30 m pixels.
    """
    settings = get_settings()
    path = _cache_path(url, bounds, max_size)
    if use_cache and path.exists():
        try:
            blob = np.load(path, allow_pickle=False)
            return RasterWindow(
                data=blob["data"], transform=str(blob["transform"]), crs=str(blob["crs"]),
                bounds=tuple(blob["bounds"].tolist()), nodata=float(blob["nodata"]) if blob["nodata"] != -9999 else None,
                source_url=url, resolution=tuple(blob["resolution"].tolist()), from_cache=True,
            )
        except Exception:  # corrupt cache -> reread
            log.debug("cache miss (corrupt) for %s", path)

    if not settings.allow_network:
        raise RuntimeError("network disabled; cannot read remote raster")

    with Env(**GDAL_ENV), rasterio.open(url) as ds:
        b = bounds
        if ds.crs and str(ds.crs).upper() != "EPSG:4326":
            b = transform_bounds("EPSG:4326", ds.crs, *bounds)
        # Clip the request to the raster's own extent. Without this a bbox that only
        # partly overlaps the scene (or a scene in a projected CRS whose bounds do not
        # align with the degree box) throws WindowError or reads out of range.
        import rasterio.transform as _rt

        left, bottom, right, top = ds.bounds
        cl, cb = max(b[0], left), max(b[1], bottom)
        cr, ct = min(b[2], right), min(b[3], top)
        if cr <= cl or ct <= cb:
            raise ValueError(f"requested bounds {bounds} do not intersect raster extent {ds.bounds}")
        window = from_bounds(cl, cb, cr, ct, transform=ds.transform)
        window = window.intersection(rasterio.windows.Window(0, 0, ds.width, ds.height))
        if window.width < 1 or window.height < 1:
            raise ValueError(f"window collapsed after clipping for bounds {bounds}")
        # choose an output shape that bounds memory but keeps aspect ratio
        win_w, win_h = int(window.width), int(window.height)
        if win_w <= 0 or win_h <= 0:
            raise ValueError(f"empty window for bounds {bounds}")
        scale = min(1.0, max_size / max(win_w, win_h))
        out_shape = (max(1, int(win_h * scale)), max(1, int(win_w * scale)))
        data = ds.read(band, window=window, out_shape=out_shape, resampling=resampling)
        win_transform = rasterio.windows.transform(
            rasterio.windows.Window(window.col_off, window.row_off, window.width, window.height),
            ds.transform,
        )
        crs = str(ds.crs)
        nodata = ds.nodata
        resolution = (abs(ds.transform.a) * (win_w / out_shape[1]), abs(ds.transform.e) * (win_h / out_shape[0]))

    if use_cache:
        try:
            np.savez_compressed(
                path, data=data, transform=str(win_transform), crs=crs, bounds=np.array(bounds, dtype="f8"),
                nodata=np.array(nodata if nodata is not None else -9999, dtype="f8"),
                resolution=np.array(resolution, dtype="f8"),
            )
        except OSError:  # pragma: no cover
            pass
    return RasterWindow(data=data, transform=win_transform, crs=crs, bounds=bounds, nodata=nodata,
                        source_url=url, resolution=resolution)


def read_dem(bounds: tuple[float, float, float, float], **kw) -> RasterWindow:
    lat_c = (bounds[1] + bounds[3]) / 2
    lon_c = (bounds[0] + bounds[2]) / 2
    return read_window(_dem_tile(lat_c, lon_c), bounds, **kw)


def read_worldcover(bounds: tuple[float, float, float, float], **kw) -> RasterWindow:
    lat_c = (bounds[1] + bounds[3]) / 2
    lon_c = (bounds[0] + bounds[2]) / 2
    return read_window(_worldcover_tile(lat_c, lon_c), bounds, resampling=Resampling.nearest, **kw)


def elevation_at(lat: float, lon: float, half_deg: float = 0.01) -> dict:
    """Point elevation with local relief statistics."""
    b = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
    win = read_dem(b, max_size=128)
    v = win.data[win.valid]
    if v.size == 0:
        raise ValueError("no valid DEM pixels in window")
    return {
        "elevation_m": round(float(np.median(v)), 2),
        "min_m": round(float(v.min()), 2),
        "max_m": round(float(v.max()), 2),
        "mean_m": round(float(v.mean()), 2),
        "relief_m": round(float(v.max() - v.min()), 2),
        "valid_fraction": round(win.valid_fraction(), 3),
        "source_url": win.source_url,
        "from_cache": win.from_cache,
    }


def landcover_at(lat: float, lon: float, half_deg: float = 0.004) -> dict:
    b = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
    win = read_worldcover(b, max_size=96)
    vals = win.data.astype("int32").ravel()
    vals = vals[vals > 0]
    if vals.size == 0:
        raise ValueError("no valid land-cover pixels")
    uniq, counts = np.unique(vals, return_counts=True)
    order = np.argsort(-counts)
    dominant = int(uniq[order[0]])
    return {
        "dominant_class": dominant,
        "dominant_label": WORLDCOVER_CLASSES.get(dominant, f"Class {dominant}"),
        "dominant_fraction": round(float(counts[order[0]] / counts.sum()), 3),
        "composition": [
            {"class": int(uniq[i]), "label": WORLDCOVER_CLASSES.get(int(uniq[i]), str(int(uniq[i]))),
             "fraction": round(float(counts[i] / counts.sum()), 4)}
            for i in order[:5]
        ],
        "built_up_fraction": round(float(counts[uniq == 50].sum() / counts.sum()) if 50 in uniq else 0.0, 3),
        "water_fraction": round(float(counts[uniq == 80].sum() / counts.sum()) if 80 in uniq else 0.0, 3),
        "wetland_fraction": round(
            float((counts[uniq == 90].sum() + counts[uniq == 95].sum()) / counts.sum())
            if (90 in uniq or 95 in uniq) else 0.0, 3),
        "source_url": win.source_url,
        "from_cache": win.from_cache,
    }


def resample_to_shape(arr: np.ndarray, shape: tuple[int, int], *, nearest: bool = True) -> np.ndarray:
    """Nearest-neighbour resample of a small window onto an exact target grid shape."""
    shape = (int(shape[0]), int(shape[1]))
    arr = np.asarray(arr)
    if arr.ndim != 2:  # e.g. (1, H, W) from a masked band read
        arr = np.squeeze(arr)
    if arr.shape == shape:
        return arr
    ri = (np.arange(shape[0]) * (arr.shape[0] / shape[0])).astype(int).clip(0, arr.shape[0] - 1)
    ci = (np.arange(shape[1]) * (arr.shape[1] / shape[1])).astype(int).clip(0, arr.shape[1] - 1)
    return arr[np.ix_(ri, ci)]


def landcover_grid(bounds: tuple[float, float, float, float], shape: tuple[int, int]) -> np.ndarray:
    """Land-cover class grid aligned exactly to a terrain grid of the given shape."""
    win = read_worldcover(bounds, max_size=max(shape))
    return resample_to_shape(win.data.astype("int16"), (int(shape[0]), int(shape[1])))
