"use client";

import { useEffect, useState } from "react";
import { api, TerrainLayers } from "@/lib/api";
import { Card, Spinner } from "./ui";

/**
 * Terrain raster rendered as a canvas heatmap. Colour ramps are chosen per layer so the
 * reading is intuitive (blue = low/accumulating, warm = high/steep) and the nodata mask is
 * drawn distinctly rather than being mistaken for a real value.
 */
const RAMPS: Record<string, { label: string; unit: string; stops: [number, string][] }> = {
  elevation: { label: "Elevation", unit: "m", stops: [[0, "#0d3b3a"], [0.25, "#1a6b5e"], [0.5, "#4a9d78"], [0.75, "#c9b982"], [1, "#f5f3ea"]] },
  slope: { label: "Slope", unit: "°", stops: [[0, "#f5f3ea"], [0.4, "#e6b84a"], [0.75, "#e08a3c"], [1, "#b03a25"]] },
  hand: { label: "Height above nearest drainage", unit: "m", stops: [[0, "#1f6fb2"], [0.3, "#20b89a"], [0.65, "#e6b84a"], [1, "#8c6d3f"]] },
  twi: { label: "Topographic wetness index", unit: "", stops: [[0, "#efe9d5"], [0.45, "#7fbde0"], [0.8, "#2b7bb9"], [1, "#123c6b"]] },
  rel_elev_1000m: { label: "Relative elevation (1 km)", unit: "m", stops: [[0, "#1f6fb2"], [0.5, "#f5f3ea"], [1, "#8c6d3f"]] },
  drainage: { label: "Drainage network", unit: "", stops: [[0, "#f5f3ea"], [1, "#1f6fb2"]] },
};

function ramp(stops: [number, string][], t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  for (let i = 1; i < stops.length; i++) {
    if (clamped <= stops[i][0]) {
      const [t0, c0] = stops[i - 1];
      const [t1, c1] = stops[i];
      const f = (clamped - t0) / (t1 - t0 || 1);
      const p = (hex: string) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
      const [r0, g0, b0] = p(c0);
      const [r1, g1, b1] = p(c1);
      return `rgb(${Math.round(r0 + (r1 - r0) * f)},${Math.round(g0 + (g1 - g0) * f)},${Math.round(
        b0 + (b1 - b0) * f,
      )})`;
    }
  }
  return stops[stops.length - 1][1];
}

export function TopographyPanel({
  latitude,
  longitude,
  token,
}: {
  latitude: number;
  longitude: number;
  token?: string | null;
}) {
  const [data, setData] = useState<TerrainLayers | null>(null);
  const [layer, setLayer] = useState("hand");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .get<TerrainLayers>(`/terrain/layers?lat=${latitude}&lon=${longitude}`, token || undefined)
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && setError(e.message || "Terrain is unavailable for this point."))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [latitude, longitude, token]);

  const spec = RAMPS[layer];
  const values = data?.layers?.[layer]?.values;
  const summary = data?.summary?.[layer];
  const flat = values ? values.flat().filter((v) => Number.isFinite(v)) : [];
  const min = flat.length ? Math.min(...flat) : 0;
  const max = flat.length ? Math.max(...flat) : 1;

  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-display text-base font-semibold text-forest">Terrain & hydrology</h3>
          <p className="mt-0.5 text-xs text-forest/50">Copernicus GLO-30 derived, ~30 m grid</p>
        </div>
      </div>

      {loading && <div className="mt-4"><Spinner label="Reading terrain" /></div>}
      {error && !loading && (
        <p className="mt-4 rounded-lg bg-coral/8 px-3 py-2 text-xs text-coral-600">{error}</p>
      )}

      {data && !loading && (
        <>
          <div className="mt-3 flex flex-wrap gap-1">
            {Object.keys(RAMPS)
              .filter((k) => data.layers[k])
              .map((k) => (
                <button
                  key={k}
                  onClick={() => setLayer(k)}
                  className={`rounded-md px-2 py-1 text-[10px] font-semibold transition-colors ${
                    layer === k ? "bg-forest text-offwhite" : "bg-forest/6 text-forest/60 hover:bg-forest/10"
                  }`}
                >
                  {RAMPS[k].label.split(" ")[0]}
                </button>
              ))}
          </div>

          <div className="relative mt-3 overflow-hidden rounded-xl ring-1 ring-forest/8">
            <TerrainCanvas values={values} stops={spec.stops} />
            <div className="absolute bottom-2 left-2 rounded-md bg-forest/80 px-2 py-1 text-[10px] font-medium text-offwhite backdrop-blur">
              {spec.label}
              {summary && (
                <span className="ml-1.5 text-offwhite/60">
                  {summary["p50"]?.toFixed(1)}
                  {spec.unit}
                </span>
              )}
            </div>
          </div>

          <div className="mt-3 flex items-center gap-2">
            <span className="text-[10px] tabular-nums text-forest/45">{min.toFixed(1)}</span>
            <div
              className="h-2 flex-1 rounded-full"
              style={{
                background: `linear-gradient(90deg, ${spec.stops.map((s) => s[1]).join(",")})`,
              }}
            />
            <span className="text-[10px] tabular-nums text-forest/45">{max.toFixed(1)}</span>
          </div>

          {summary && (
            <dl className="mt-3 grid grid-cols-3 gap-2">
              {[
                ["p10", summary["p10"]],
                ["median", summary["p50"]],
                ["p90", summary["p90"]],
              ].map(([k, v]) => (
                <div key={String(k)} className="rounded-lg bg-forest/3 px-2 py-1.5 text-center">
                  <dt className="text-[9px] uppercase tracking-wider text-forest/40">{String(k)}</dt>
                  <dd className="text-xs font-semibold tabular-nums text-forest/80">
                    {typeof v === "number" ? v.toFixed(2) : "—"}
                  </dd>
                </div>
              ))}
            </dl>
          )}

          <p className="mt-3 border-t border-forest/8 pt-2 text-[10px] leading-snug text-forest/40">
            {data.provenance.attribution}
          </p>
        </>
      )}
    </Card>
  );
}

function TerrainCanvas({ values, stops }: { values?: number[][]; stops: [number, string][] }) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!values?.length) return;
    const rows = values.length;
    const cols = values[0].length;
    const canvas = document.createElement("canvas");
    canvas.width = cols;
    canvas.height = rows;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const img = ctx.createImageData(cols, rows);
    const flat = values.flat().filter((v) => Number.isFinite(v));
    const min = flat.length ? Math.min(...flat) : 0;
    const max = flat.length ? Math.max(...flat) : 1;
    const span = max - min || 1;
    let i = 0;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const v = values[r][c];
        if (!Number.isFinite(v)) {
          // nodata: distinct grey hatch rather than a plausible colour
          img.data[i] = 214; img.data[i + 1] = 216; img.data[i + 2] = 212; img.data[i + 3] = 255;
        } else {
          const col = ramp(stops, (v - min) / span)
            .match(/\d+/g)!
            .map(Number);
          img.data[i] = col[0]; img.data[i + 1] = col[1]; img.data[i + 2] = col[2]; img.data[i + 3] = 255;
        }
        i += 4;
      }
    }
    ctx.putImageData(img, 0, 0);
    setUrl(canvas.toDataURL());
  }, [values, stops]);

  if (!values?.length) return <div className="aspect-[4/3] bg-forest/5" />;
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={url} alt="Terrain layer heatmap for this location" className="w-full" style={{ imageRendering: "pixelated" }} />
  ) : (
    <div className="aspect-[4/3] animate-pulse bg-forest/5" />
  );
}
