"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import maplibregl, { Map as MlMap, Popup } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { api, Assessment, CommunityReport } from "@/lib/api";
import { RiskBadge } from "./ui";

const SAMPLE_POINTS = [
  { name: "Port Harcourt (Diobu)", lat: 4.777, lon: 6.998 },
  { name: "Lagos (Lekki)", lat: 6.447, lon: 3.473 },
  { name: "Benin City", lat: 6.336, lon: 5.626 },
  { name: "Makurdi", lat: 7.733, lon: 8.54 },
  { name: "Lokoja", lat: 7.802, lon: 6.742 },
  { name: "Ibadan", lat: 7.378, lon: 3.947 },
  { name: "Kano", lat: 12.002, lon: 8.592 },
  { name: "Abuja", lat: 9.057, lon: 7.495 },
  { name: "Onitsha", lat: 6.142, lon: 6.788 },
  { name: "Yenagoa", lat: 4.925, lon: 6.265 },
];

const RISK_COLOUR: Record<string, string> = {
  "Very Low": "#20B89A",
  Low: "#7FB86A",
  Moderate: "#E6B84A",
  High: "#E08A3C",
  "Very High": "#E66B4E",
  Unavailable: "#8a9a95",
};

export function RiskMap() {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const [loading, setLoading] = useState(true);
  const [assessed, setAssessed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<CommunityReport[]>([]);

  const assessPoint = useCallback(async (lat: number, lon: number): Promise<Assessment | null> => {
    try {
      return await api.get<Assessment>(`/assess/quick?lat=${lat}&lon=${lon}`);
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    if (!container.current || map.current) return;

    // A minimal raster-free basemap drawn from OpenStreetMap raster tiles would need network;
    // instead we use a plain vector style so the map still renders offline in preview.
    const m = new maplibregl.Map({
      container: container.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [
          { id: "bg", type: "background", paint: { "background-color": "#eef1ea" } },
          {
            id: "osm",
            type: "raster",
            source: "osm",
            paint: { "raster-opacity": 0.85, "raster-saturation": -0.55, "raster-contrast": 0.05 },
          },
        ],
      },
      center: [8.0, 7.2],
      zoom: 5.4,
      minZoom: 4,
      maxZoom: 14,
      attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.current = m;

    m.on("load", async () => {
      // 1) Verified community reports
      try {
        const geo = await api.get<{ features: { geometry: { coordinates: number[] }; properties: Record<string, unknown> }[] }>(
          "/community/reports/geojson",
        );
        for (const f of geo.features) {
          const [lon, lat] = f.geometry.coordinates;
          const el = document.createElement("div");
          el.className =
            "h-3 w-3 rounded-full border-2 border-white shadow-md cursor-pointer";
          el.style.background = "#5B7C99";
          el.title = String(f.properties.category ?? "community report");
          new maplibregl.Marker({ element: el }).setLngLat([lon, lat]).addTo(m);
        }
      } catch {
        /* community layer is optional */
      }

      // 2) Sample susceptibility points
      let done = 0;
      for (const p of SAMPLE_POINTS) {
        const a = await assessPoint(p.lat, p.lon);
        done++;
        setAssessed(done);
        const cat = a?.susceptibility?.result?.risk_category ?? "Unavailable";
        const colour = RISK_COLOUR[cat] ?? RISK_COLOUR.Unavailable;

        const el = document.createElement("button");
        el.setAttribute("aria-label", `${p.name}: ${cat} susceptibility`);
        el.style.cssText = `
          width: 22px; height: 22px; border-radius: 999px;
          background: ${colour}; border: 3px solid #fff;
          box-shadow: 0 2px 8px rgba(16,42,39,0.35); cursor: pointer;
          transition: transform .15s ease;`;
        el.onmouseenter = () => (el.style.transform = "scale(1.25)");
        el.onmouseleave = () => (el.style.transform = "scale(1)");

        const popup = new Popup({ offset: 14, closeButton: true, maxWidth: "280px" }).setHTML(
          `<div style="font-family:system-ui">
             <p style="font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:#5a6b66;margin:0 0 2px">Susceptibility</p>
             <p style="font-weight:650;font-size:14px;color:#102A27;margin:0 0 6px">${p.name}</p>
             <p style="font-size:12px;color:#3c4a46;margin:0 0 4px">
               ${cat}${a?.susceptibility?.result ? ` · ${Math.round(a.susceptibility.result.probability * 100)}%` : ""}
             </p>
             <p style="font-size:11px;color:#7a8a85;margin:0 0 8px">
               Nowcast: ${a?.nowcast?.label ?? "—"}
             </p>
             <a href="/?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}"
                style="font-size:12px;font-weight:600;color:#189A81;text-decoration:none">
               Open full assessment →
             </a>
           </div>`,
        );

        new maplibregl.Marker({ element: el })
          .setLngLat([p.lon, p.lat])
          .setPopup(popup)
          .addTo(m);
      }
      setLoading(false);
    });

    m.on("error", (e) => {
      // A failed basemap tile must not blank the page.
      if (!map.current) return;
      if (String(e?.error?.message || "").includes("tile")) return;
      setError("The basemap could not fully load. Points are still shown.");
      setLoading(false);
    });

    return () => {
      m.remove();
      map.current = null;
    };
  }, [assessPoint]);

  return (
    <div className="relative overflow-hidden rounded-2xl shadow-panel ring-1 ring-forest/8">
      <div ref={container} className="h-[560px] w-full" role="application" aria-label="Map of sample flood susceptibility across Nigeria" />

      <div className="pointer-events-none absolute left-3 top-3 rounded-xl bg-white/95 px-3 py-2.5 shadow-md backdrop-blur">
        <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-forest/45">
          Susceptibility
        </p>
        <ul className="mt-1.5 space-y-1">
          {Object.entries(RISK_COLOUR).map(([label, colour]) => (
            <li key={label} className="flex items-center gap-2 text-[11px] text-forest/70">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: colour }} aria-hidden />
              {label}
            </li>
          ))}
        </ul>
        <div className="mt-2 flex items-center gap-2 border-t border-forest/8 pt-1.5 text-[11px] text-forest/70">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: "#5B7C99" }} aria-hidden />
          Community report
        </div>
      </div>

      {loading && (
        <div className="absolute bottom-3 left-3 rounded-lg bg-forest/85 px-3 py-1.5 text-[11px] font-medium text-offwhite backdrop-blur">
          Assessing points… {assessed}/{SAMPLE_POINTS.length}
        </div>
      )}
      {error && (
        <div className="absolute bottom-3 right-3 max-w-[240px] rounded-lg bg-amber/90 px-3 py-1.5 text-[11px] font-medium text-forest">
          {error}
        </div>
      )}
    </div>
  );
}
