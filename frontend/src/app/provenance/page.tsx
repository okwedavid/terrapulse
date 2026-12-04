"use client";

import { useEffect, useState } from "react";
import { api, SourceSpec } from "@/lib/api";
import { Card, ErrorState, SectionHeading, Spinner } from "@/components/ui";

type Payload = { sources: SourceSpec[]; commercial_blockers: { id: string; name: string; reason?: string }[] };

export default function ProvenancePage() {
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<Payload>("/provenance/sources")
      .then(setData)
      .catch((e) => setError(e.message || "Could not load the source registry."));
  }, []);

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Transparency"
        title="Every source, and its terms"
        description="TerraPulse is built on open data. Each source is listed with the licence it is used under, the attribution it requires, and whether commercial use is permitted."
      />

      {error && <div className="mt-6"><ErrorState message={error} /></div>}
      {!data && !error && <div className="mt-6"><Spinner label="Loading sources" /></div>}

      {data && (
        <>
          {data.commercial_blockers.length > 0 && (
            <div className="mt-6 rounded-2xl border border-amber/40 bg-amber/10 p-4">
              <p className="text-sm font-semibold text-amber-600">
                {data.commercial_blockers.length} source
                {data.commercial_blockers.length > 1 ? "s are" : " is"} restricted to non-commercial use
              </p>
              <p className="mt-1 text-xs leading-relaxed text-charcoal/75">
                These providers are free but their terms forbid commercial use. Running TerraPulse as
                a paid product requires a paid plan or a substitute source for:{" "}
                <strong>{data.commercial_blockers.map((b) => b.name).join(", ")}</strong>.
              </p>
            </div>
          )}

          <div className="mt-6 overflow-hidden rounded-2xl bg-white shadow-panel ring-1 ring-forest/6">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-forest/4 text-[11px] uppercase tracking-wider text-forest/50">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Source</th>
                    <th className="px-3 py-3 font-semibold">Category</th>
                    <th className="px-3 py-3 font-semibold">Licence</th>
                    <th className="px-3 py-3 font-semibold">Commercial</th>
                    <th className="px-3 py-3 font-semibold">Resolution</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-forest/6">
                  {data.sources.map((s) => (
                    <tr key={s.id} className="align-top hover:bg-forest/2">
                      <td className="px-4 py-3">
                        <p className="font-medium text-forest">{s.name}</p>
                        <p className="mt-0.5 max-w-sm text-[11px] leading-snug text-forest/45">
                          {s.attribution}
                        </p>
                        {s.limitations && (
                          <p className="mt-1 max-w-sm text-[10px] leading-snug text-coral-600/80">
                            Limitation: {s.limitations}
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-3 text-[11px] text-forest/60">{s.category}</td>
                      <td className="px-3 py-3 text-[11px] text-forest/60">{s.licence}</td>
                      <td className="px-3 py-3">
                        <span
                          className={`rounded-md px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                            /^(yes|allowed|permitted)/i.test(s.commercial_use)
                              ? "bg-jade/12 text-jade-600"
                              : "bg-amber/20 text-amber-600"
                          }`}
                        >
                          {s.commercial_use}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-[11px] text-forest/55">
                        {s.spatial_resolution || "—"}
                        {s.temporal_resolution && (
                          <span className="mt-0.5 block text-forest/35">{s.temporal_resolution}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <p className="mt-4 text-[11px] leading-relaxed text-forest/45">
            Attribution text is reproduced as required by each licence. OpenStreetMap data ©
            OpenStreetMap contributors (ODbL). Copernicus data and Sentinel imagery © European Union.
            GloFAS via the Copernicus Emergency Management Service. UNOSAT flood extents reproduced
            with attribution to UNITAR.
          </p>
        </>
      )}
    </div>
  );
}
