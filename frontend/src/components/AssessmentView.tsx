"use client";

import { useState } from "react";
import Link from "next/link";
import { Assessment, Indicator } from "@/lib/api";
import { Card, DemoBanner, KindChip, ProgressBar, RiskBadge, Stat } from "./ui";
import { TopographyPanel } from "./TopographyPanel";
import { useAuth } from "@/lib/auth";

const num = (v: unknown, digits = 1) =>
  typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";

/** Four distinct claims, never conflated — the core of the product's honesty. */
const CLAIM_LEGEND = [
  {
    kind: "predicted",
    title: "Susceptibility",
    body: "How predisposed this land is to flooding, learned from terrain, soil, drainage and past flood labels. Static — it does not change with today's weather.",
  },
  {
    kind: "observed",
    title: "Nowcast",
    body: "Current conditions combined from several drivers, using published weights. A composite index, not a calibrated probability.",
  },
  {
    kind: "simulated",
    title: "Scenario",
    body: "What a hypothetical storm would do here, from a water-balance model. Depends entirely on the rainfall you choose.",
  },
];

export function AssessmentView({ data }: { data: Assessment }) {
  const { token } = useAuth();
  const [tab, setTab] = useState<"overview" | "drivers" | "method">("overview");
  const sus = data.susceptibility.result;
  const risk = data.susceptibility.status === "ok" ? sus?.risk_category : null;
  const now = data.nowcast;
  const ok = data.indicators.filter((i) => i.status === "ok");
  const bad = data.indicators.filter((i) => i.status !== "ok");

  return (
    <div className="space-y-5">
      <DemoBanner mode={data.data_mode} />

      {/* Headline: three claims side by side, each labelled with what kind of claim it is */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest/45">
                Flood susceptibility
              </p>
              <p className="mt-0.5 text-[11px] text-forest/40">Long-term land predisposition</p>
            </div>
            <KindChip kind="predicted" />
          </div>
          <div className="mt-3 flex items-end gap-2.5">
            <span className="font-display text-4xl font-semibold leading-none tracking-tight text-forest">
              {sus ? `${Math.round(sus.probability * 100)}` : "—"}
            </span>
            <span className="mb-1 text-sm font-medium text-forest/40">%</span>
            <div className="mb-0.5">
              <RiskBadge category={risk} />
            </div>
          </div>
          <div className="mt-3">
            <ProgressBar value={sus?.probability ?? 0} />
          </div>
          {sus?.category_meaning && (
            <p className="mt-3 text-xs leading-relaxed text-forest/60">{sus.category_meaning}</p>
          )}
          {sus?.regional_percentile != null && (
            <p className="mt-2 text-[11px] text-forest/45">
              Higher than <strong className="text-forest/70">{Math.round(sus.regional_percentile * 100)}%</strong> of
              sampled locations in this region.
            </p>
          )}
        </Card>

        <Card className="p-5">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest/45">
                Current conditions
              </p>
              <p className="mt-0.5 text-[11px] text-forest/40">Composite nowcast index</p>
            </div>
            <KindChip kind="observed" />
          </div>
          <p className="mt-3 font-display text-2xl font-semibold tracking-tight text-forest">
            {now.label ?? "Not available"}
          </p>
          <div className="mt-2">
            <ProgressBar value={now.value ?? 0} />
          </div>
          {now.guidance && <p className="mt-3 text-xs leading-relaxed text-forest/60">{now.guidance}</p>}
          <p className="mt-2 text-[10px] leading-snug text-forest/40">
            Index 0–1 with published weights (see Method). Not a probability of flooding.
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest/45">
                Data quality
              </p>
              <p className="mt-0.5 text-[11px] text-forest/40">What we could actually measure</p>
            </div>
          </div>
          <p className="mt-3 font-display text-2xl font-semibold tracking-tight text-forest">
            {ok.length}
            <span className="text-base font-medium text-forest/40"> / {data.indicators.length} available</span>
          </p>
          <div className="mt-3 space-y-1.5">
            {bad.length === 0 ? (
              <p className="text-xs text-jade-600">All drivers reported.</p>
            ) : (
              bad.map((i) => (
                <div key={i.key} className="flex items-start gap-1.5">
                  <span
                    className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${
                      i.status === "degraded" ? "bg-amber" : "bg-coral"
                    }`}
                  />
                  <p className="text-[11px] leading-snug text-forest/55">
                    <strong className="text-forest/75">{i.label}</strong>{" "}
                    {i.status === "degraded" ? "degraded" : "unavailable"}
                  </p>
                </div>
              ))
            )}
          </div>
          {data.duration_ms != null && (
            <p className="mt-3 text-[10px] text-forest/35">
              Assessed in {Math.round(data.duration_ms)} ms · {data.cached ? "cached" : "fresh"}
            </p>
          )}
        </Card>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 rounded-xl bg-forest/5 p-1">
        {(
          [
            ["overview", "Overview"],
            ["drivers", `Drivers (${data.indicators.length})`],
            ["method", "How to read this"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`flex-1 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              tab === k ? "bg-white text-forest shadow-sm" : "text-forest/55 hover:text-forest"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="grid gap-4 lg:grid-cols-[1.25fr_1fr]">
          <Card className="p-5">
            <h3 className="font-display text-base font-semibold text-forest">Environmental drivers</h3>
            <p className="mt-0.5 text-xs text-forest/50">
              Each figure is tagged with how it was obtained. Nothing here is interpolated silently.
            </p>
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {data.indicators.map((i) => (
                <IndicatorCard key={i.key} ind={i} />
              ))}
            </div>
          </Card>
          <TopographyPanel latitude={data.location.latitude} longitude={data.location.longitude} token={token} />
        </div>
      )}

      {tab === "drivers" && (
        <Card className="overflow-hidden">
          <div className="border-b border-forest/8 px-5 py-4">
            <h3 className="font-display text-base font-semibold text-forest">Full driver table</h3>
            <p className="mt-0.5 text-xs text-forest/50">
              Every value with its source, licence and status. Unavailable drivers are shown as
              unavailable — never filled in.
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-forest/4 text-[11px] uppercase tracking-wider text-forest/50">
                <tr>
                  <th className="px-5 py-2.5 font-semibold">Driver</th>
                  <th className="px-3 py-2.5 font-semibold">Value</th>
                  <th className="px-3 py-2.5 font-semibold">Kind</th>
                  <th className="px-3 py-2.5 font-semibold">Status</th>
                  <th className="px-5 py-2.5 font-semibold">Source & licence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-forest/6">
                {data.indicators.map((i) => (
                  <tr key={i.key} className="align-top">
                    <td className="px-5 py-3 font-medium text-forest">{i.label}</td>
                    <td className="px-3 py-3 tabular-nums text-forest/80">
                      {i.status === "unavailable" ? (
                        <span className="text-forest/35">—</span>
                      ) : (
                        <>
                          {typeof i.value === "number" ? i.value.toFixed(2) : String(i.value ?? "—")}
                          {i.unit && <span className="ml-0.5 text-[11px] text-forest/45">{i.unit}</span>}
                        </>
                      )}
                    </td>
                    <td className="px-3 py-3">
                      <KindChip kind={i.kind} />
                    </td>
                    <td className="px-3 py-3">
                      <span
                        className={`text-[11px] font-semibold ${
                          i.status === "ok"
                            ? "text-jade-600"
                            : i.status === "degraded"
                              ? "text-amber-600"
                              : "text-coral-600"
                        }`}
                      >
                        {i.status}
                      </span>
                    </td>
                    <td className="max-w-[260px] px-5 py-3 text-[11px] leading-snug text-forest/55">
                      {i.provenance.source_name}
                      <span className="mt-0.5 block text-forest/35">{i.provenance.licence}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {tab === "method" && <MethodPanel data={data} />}

      <p className="rounded-xl bg-forest/4 px-4 py-3 text-[11px] leading-relaxed text-forest/55">
        {data.disclaimer}
      </p>
    </div>
  );
}

function IndicatorCard({ ind }: { ind: Indicator }) {
  const [open, setOpen] = useState(false);
  const unavailable = ind.status === "unavailable";
  const detail = (ind.detail || {}) as Record<string, unknown>;

  return (
    <div
      className={`rounded-xl px-3.5 py-3 ring-1 transition-colors ${
        unavailable ? "bg-forest/3 ring-forest/8" : "bg-white ring-forest/6 hover:ring-jade/30"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-medium leading-tight text-forest/60">{ind.label}</p>
        <KindChip kind={ind.kind} />
      </div>
      <p className="mt-1.5 font-display text-lg font-semibold tabular-nums text-forest">
        {unavailable ? (
          <span className="text-sm font-medium text-forest/40">Unavailable</span>
        ) : (
          <>
            {typeof ind.value === "number" ? ind.value.toFixed(ind.value < 10 ? 2 : 1) : String(ind.value ?? "—")}
            {ind.unit && <span className="ml-0.5 text-xs font-medium text-forest/45">{ind.unit}</span>}
          </>
        )}
      </p>
      {unavailable && ind.error && (
        <p className="mt-1 text-[10px] leading-snug text-coral-600/85">{ind.error}</p>
      )}
      {Object.keys(detail).length > 0 && !unavailable && (
        <>
          <button
            onClick={() => setOpen((v) => !v)}
            className="mt-1.5 text-[10px] font-semibold text-jade-600 hover:underline"
            aria-expanded={open}
          >
            {open ? "Hide detail" : "Detail"}
          </button>
          {open && (
            <dl className="mt-2 space-y-0.5 border-t border-forest/8 pt-2">
              {Object.entries(detail)
                .filter(([, v]) => typeof v === "number" || typeof v === "string" || typeof v === "boolean")
                .slice(0, 8)
                .map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-2 text-[10px]">
                    <dt className="text-forest/45">{k.replace(/_/g, " ")}</dt>
                    <dd className="tabular-nums text-forest/70">{String(v)}</dd>
                  </div>
                ))}
            </dl>
          )}
        </>
      )}
      <p className="mt-1.5 truncate text-[10px] text-forest/35" title={ind.provenance.source_name}>
        {ind.provenance.source_name}
      </p>
    </div>
  );
}

function MethodPanel({ data }: { data: Assessment }) {
  const sus = data.susceptibility.result;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-5">
        <h3 className="font-display text-base font-semibold text-forest">Four claims, kept apart</h3>
        <div className="mt-3 space-y-3">
          {CLAIM_LEGEND.map((c) => (
            <div key={c.title} className="rounded-xl bg-forest/3 px-3.5 py-3">
              <div className="flex items-center gap-2">
                <KindChip kind={c.kind} />
                <p className="text-sm font-semibold text-forest">{c.title}</p>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-forest/60">{c.body}</p>
            </div>
          ))}
          <div className="rounded-xl bg-forest/3 px-3.5 py-3">
            <div className="flex items-center gap-2">
              <KindChip kind="observed" />
              <p className="text-sm font-semibold text-forest">Observed water (radar)</p>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-forest/60">
              Where Sentinel-1 radar saw water on a specific date. A proxy for surface water, not a
              prediction, and blind under dense vegetation.
            </p>
          </div>
        </div>
      </Card>

      <Card className="p-5">
        <h3 className="font-display text-base font-semibold text-forest">What drives the score here</h3>
        <p className="mt-0.5 text-xs text-forest/50">
          Deviation-weighted importance — an approximation, not SHAP. Direction shows whether the
          feature pushed this place above or below the regional reference.
        </p>
        <div className="mt-3 space-y-2">
          {(sus?.feature_contributions ?? []).slice(0, 7).map((c) => {
            const pos = c.contribution >= 0;
            return (
              <div key={c.feature} className="flex items-center gap-2.5">
                <span className="w-32 shrink-0 truncate text-[11px] text-forest/60" title={c.feature}>
                  {c.feature.replace(/_/g, " ")}
                </span>
                <div className="relative h-2 flex-1 rounded-full bg-forest/6">
                  <div
                    className={`absolute top-0 h-full rounded-full ${pos ? "bg-coral/70" : "bg-jade/70"}`}
                    style={{
                      width: `${Math.min(50, Math.abs(c.contribution) * 120)}%`,
                      left: pos ? "50%" : undefined,
                      right: pos ? undefined : "50%",
                    }}
                  />
                  <div className="absolute left-1/2 top-0 h-full w-px bg-forest/20" />
                </div>
                <span className="w-14 shrink-0 text-right text-[10px] tabular-nums text-forest/45">
                  {pos ? "+" : ""}
                  {c.contribution.toFixed(3)}
                </span>
              </div>
            );
          })}
        </div>
        {sus?.notes && sus.notes.length > 0 && (
          <ul className="mt-4 space-y-1 border-t border-forest/8 pt-3">
            {sus.notes.map((n, i) => (
              <li key={i} className="text-[11px] leading-relaxed text-forest/50">
                · {n}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="p-5 lg:col-span-2">
        <h3 className="font-display text-base font-semibold text-forest">Nowcast composition</h3>
        <p className="mt-0.5 text-xs text-forest/50">
          The weights are fixed and published so you can see exactly how the number was formed.
        </p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {data.nowcast.components.map((c) => (
            <div key={c.component} className="flex items-center gap-3 rounded-lg bg-forest/3 px-3 py-2">
              <span className="flex-1 truncate text-[11px] text-forest/60">
                {c.component.replace(/_/g, " ")}
              </span>
              <span className="text-[11px] tabular-nums text-forest/45">{c.raw.toFixed(2)}</span>
              <span className="text-[11px] tabular-nums text-forest/70">×{c.weight}</span>
              <span className="w-10 text-right text-[11px] font-semibold tabular-nums text-forest">
                {(c.normalised * c.weight).toFixed(3)}
              </span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
