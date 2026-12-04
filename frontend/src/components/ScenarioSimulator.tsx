"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ScenarioResult } from "@/lib/api";
import { Card, KindChip } from "./ui";

const BAND_COLOUR: Record<string, { bg: string; text: string; ring: string }> = {
  Negligible: { bg: "bg-jade/12", text: "text-jade-600", ring: "ring-jade/25" },
  Localised: { bg: "bg-amber/15", text: "text-amber-600", ring: "ring-amber/30" },
  Significant: { bg: "bg-[#E08A3C]/15", text: "text-[#a35c17]", ring: "ring-[#E08A3C]/30" },
  Severe: { bg: "bg-coral/12", text: "text-coral-600", ring: "ring-coral/30" },
  Extreme: { bg: "bg-[#8E2F1B]/12", text: "text-[#8E2F1B]", ring: "ring-[#8E2F1B]/25" },
};

export function ScenarioSimulator({
  latitude,
  longitude,
  token,
}: {
  latitude: number;
  longitude: number;
  token?: string | null;
}) {
  const [intensity, setIntensity] = useState(60);
  const [duration, setDuration] = useState(4);
  const [saturation, setSaturation] = useState(0.6);
  const [drainage, setDrainage] = useState(15);
  const [result, setResult] = useState<ScenarioResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const total = useMemo(() => intensity * duration, [intensity, duration]);

  const run = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<ScenarioResult>(
        "/scenarios/simulate",
        {
          latitude,
          longitude,
          rainfall_intensity_mm_h: intensity,
          duration_h: duration,
          antecedent_saturation: saturation,
          drainage_capacity_mm_h: drainage,
        },
        token || undefined,
      );
      setResult(r);
    } catch (e) {
      setError((e as { message?: string }).message || "Simulation failed.");
    } finally {
      setBusy(false);
    }
  }, [latitude, longitude, intensity, duration, saturation, drainage, token]);

  // Run once on mount so the panel is never empty.
  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [latitude, longitude]);

  const band = result?.result.band ? BAND_COLOUR[result.result.band] : null;

  return (
    <div className="grid gap-5 lg:grid-cols-[380px_1fr]">
      <Card className="h-fit p-5">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-base font-semibold text-forest">Storm parameters</h2>
          <KindChip kind="simulated" />
        </div>

        <Slider
          label="Rainfall intensity"
          value={intensity}
          min={5}
          max={150}
          step={5}
          unit="mm/h"
          onChange={setIntensity}
          hint="Nigerian cloudbursts commonly reach 50–100 mm/h."
        />
        <Slider
          label="Duration"
          value={duration}
          min={1}
          max={12}
          step={1}
          unit="h"
          onChange={setDuration}
          hint="How long the storm lasts."
        />
        <Slider
          label="Antecedent wetness"
          value={Math.round(saturation * 100)}
          min={0}
          max={100}
          step={5}
          unit="%"
          onChange={(v) => setSaturation(v / 100)}
          hint="How saturated the ground already is. Wet ground absorbs far less."
        />
        <Slider
          label="Drainage capacity"
          value={drainage}
          min={2}
          max={120}
          step={2}
          unit="mm/h"
          onChange={setDrainage}
          hint="How fast the local system carries water away."
        />

        <div className="mt-4 rounded-xl bg-forest/4 px-3.5 py-3">
          <p className="text-[11px] uppercase tracking-wider text-forest/45">Total rainfall</p>
          <p className="mt-0.5 font-display text-2xl font-semibold tabular-nums text-forest">
            {total.toFixed(0)}
            <span className="ml-1 text-sm font-medium text-forest/45">mm</span>
          </p>
        </div>

        <button
          onClick={run}
          disabled={busy}
          className="mt-4 w-full rounded-xl bg-forest py-2.5 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 disabled:opacity-60"
        >
          {busy ? "Simulating…" : "Simulate"}
        </button>
        {error && <p className="mt-2 rounded-lg bg-coral/8 px-3 py-2 text-xs text-coral-600">{error}</p>}
      </Card>

      <div className="space-y-4">
        {result && (
          <>
            <Card className="overflow-hidden">
              <div className={`px-6 py-5 ${band?.bg ?? "bg-forest/5"}`}>
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest/45">
                  Modelled outcome
                </p>
                <div className="mt-1 flex flex-wrap items-end gap-3">
                  <span className="font-display text-4xl font-semibold leading-none tabular-nums text-forest">
                    {result.result.ponding_depth_cm.toFixed(1)}
                  </span>
                  <span className="mb-1 text-base font-medium text-forest/50">cm of standing water</span>
                  <span
                    className={`mb-1 rounded-full px-3 py-1 text-sm font-semibold ring-1 ${band?.bg} ${band?.text} ${band?.ring}`}
                  >
                    {result.result.band}
                  </span>
                </div>
                <p className="mt-2 max-w-lg text-sm leading-relaxed text-forest/65">{result.result.meaning}</p>
              </div>

              <div className="grid gap-px bg-forest/8 sm:grid-cols-4">
                {[
                  ["Curve number", result.intermediate.curve_number.toFixed(1), "SCS-CN"],
                  ["Runoff", `${result.intermediate.runoff_mm.toFixed(1)} mm`, `${(result.intermediate.runoff_coefficient * 100).toFixed(0)}% of rain`],
                  ["Infiltrated", `${Math.max(0, Number(result.inputs.total_rainfall_mm) - result.intermediate.runoff_mm).toFixed(1)} mm`, "absorbed"],
                  ["Drained", `${result.intermediate.drainage_loss_mm.toFixed(1)} mm`, "carried away"],
                ].map(([label, value, sub]) => (
                  <div key={label} className="bg-white px-4 py-3">
                    <p className="text-[10px] uppercase tracking-wider text-forest/40">{label}</p>
                    <p className="mt-0.5 font-display text-sm font-semibold tabular-nums text-forest">{value}</p>
                    <p className="text-[10px] text-forest/40">{sub}</p>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="p-5">
              <h3 className="font-display text-sm font-semibold text-forest">Where these numbers come from</h3>
              <dl className="mt-2 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
                {[
                  ["Land cover", result.context.landcover_label],
                  ["Soil hydrologic group", result.context.soil_group || "defaulted (see note)"],
                  ["Slope", `${result.context.slope_deg.toFixed(2)}°`],
                  ["Height above drainage", `${result.context.hand_m.toFixed(1)} m`],
                  ["Relative elevation", `${result.context.rel_elev_m.toFixed(1)} m`],
                  ["Engine", result.engine ?? "SCS-CN (TR-55)"],
                ].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3 border-b border-forest/5 py-1">
                    <dt className="text-[11px] text-forest/45">{k}</dt>
                    <dd className="text-right text-[11px] font-medium text-forest/75">{v}</dd>
                  </div>
                ))}
              </dl>
              {result.context.soil_note && (
                <p className="mt-2 rounded-lg bg-amber/10 px-3 py-2 text-[11px] leading-snug text-amber-600">
                  {result.context.soil_note}
                </p>
              )}
            </Card>

            <Card className="p-5">
              <h3 className="font-display text-sm font-semibold text-forest">What this does not tell you</h3>
              <ul className="mt-2 space-y-1.5">
                {(result.caveats ?? []).map((c, i) => (
                  <li key={i} className="flex gap-2 text-xs leading-relaxed text-forest/60">
                    <span className="text-forest/25" aria-hidden>—</span>
                    {c}
                  </li>
                ))}
              </ul>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
  hint,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
  hint?: string;
}) {
  return (
    <div className="mt-4">
      <div className="flex items-baseline justify-between">
        <label className="text-xs font-medium text-forest/65">{label}</label>
        <span className="font-display text-sm font-semibold tabular-nums text-forest">
          {value}
          <span className="ml-0.5 text-[11px] font-medium text-forest/40">{unit}</span>
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        aria-label={label}
        className="mt-1.5 h-1.5 w-full cursor-pointer appearance-none rounded-full bg-forest/12 accent-jade"
      />
      {hint && <p className="mt-1 text-[10px] leading-snug text-forest/40">{hint}</p>}
    </div>
  );
}
