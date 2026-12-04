"use client";

import { ReactNode } from "react";

export function Card({
  children,
  className = "",
  as: As = "div",
}: {
  children: ReactNode;
  className?: string;
  as?: "div" | "section" | "article";
}) {
  return (
    <As className={`rounded-2xl bg-white shadow-panel ring-1 ring-forest/5 ${className}`}>{children}</As>
  );
}

const RISK_STYLES: Record<string, { bg: string; text: string; ring: string; dot: string }> = {
  "Very Low": { bg: "bg-jade/10", text: "text-jade-600", ring: "ring-jade/25", dot: "bg-jade" },
  Low: { bg: "bg-[#7FB86A]/12", text: "text-[#4d7a3e]", ring: "ring-[#7FB86A]/30", dot: "bg-[#7FB86A]" },
  Moderate: { bg: "bg-amber/15", text: "text-amber-600", ring: "ring-amber/30", dot: "bg-amber" },
  High: { bg: "bg-[#E08A3C]/14", text: "text-[#a35c17]", ring: "ring-[#E08A3C]/30", dot: "bg-[#E08A3C]" },
  "Very High": { bg: "bg-coral/12", text: "text-coral-600", ring: "ring-coral/30", dot: "bg-coral" },
  Unavailable: { bg: "bg-forest/5", text: "text-forest/60", ring: "ring-forest/15", dot: "bg-forest/40" },
};

export function RiskBadge({
  category,
  size = "md",
}: {
  category: string | null | undefined;
  size?: "sm" | "md" | "lg";
}) {
  const key = category && RISK_STYLES[category] ? category : "Unavailable";
  const s = RISK_STYLES[key];
  const sizes = {
    sm: "text-[11px] px-2.5 py-1 gap-1.5",
    md: "text-sm px-3 py-1.5 gap-2",
    lg: "text-base px-4 py-2 gap-2.5",
  }[size];
  return (
    <span
      className={`inline-flex items-center rounded-full font-semibold ring-1 ${s.bg} ${s.text} ${s.ring} ${sizes}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} aria-hidden />
      {key}
    </span>
  );
}

/** Kind chip: makes observed vs forecast vs predicted unmistakable in the UI. */
const KIND_STYLES: Record<string, string> = {
  observed: "bg-forest/8 text-forest/75",
  reanalysis: "bg-[#5B7C99]/12 text-[#3d5a73]",
  forecast: "bg-amber/18 text-amber-600",
  predicted: "bg-jade/12 text-jade-600",
  simulated: "bg-coral/12 text-coral-600",
  reported: "bg-forest/8 text-forest/70",
};

const KIND_LABELS: Record<string, string> = {
  observed: "Observed",
  reanalysis: "Reanalysis",
  forecast: "Forecast",
  predicted: "Model prediction",
  simulated: "Hypothetical",
  reported: "Community report",
};

export function KindChip({ kind, className = "" }: { kind: string; className?: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
        KIND_STYLES[kind] || "bg-forest/8 text-forest/70"
      } ${className}`}
      title={KIND_LABELS[kind]}
    >
      {KIND_LABELS[kind] || kind}
    </span>
  );
}

export function DemoBanner({ mode }: { mode?: string }) {
  if (mode !== "demo") return null;
  return (
    <div className="flex items-start gap-2 rounded-xl border border-amber/40 bg-amber/12 px-3 py-2">
      <span className="mt-0.5 text-amber-600" aria-hidden>
        ⚠
      </span>
      <p className="text-xs leading-relaxed text-charcoal/80">
        <strong className="text-amber-600">DEMONSTRATION DATA.</strong> These values come from a
        bundled sample dataset, not live providers. They are never mixed into production
        observations.
      </p>
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-forest/60">
      <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-jade border-t-transparent" aria-hidden />
      {label}…
    </span>
  );
}

export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-forest/15 bg-white/50 px-6 py-10 text-center">
      <p className="font-display text-base font-semibold text-forest">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-forest/60">{body}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-2xl border border-coral/30 bg-coral/8 px-5 py-4">
      <p className="text-sm font-semibold text-coral-600">Could not load this data</p>
      <p className="mt-1 text-sm leading-relaxed text-charcoal/75">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-3 rounded-lg bg-forest px-3 py-1.5 text-xs font-semibold text-offwhite hover:bg-forest-700"
        >
          Try again
        </button>
      )}
    </div>
  );
}

export function SectionHeading({
  eyebrow,
  title,
  description,
  right,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  right?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && (
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-jade-600">{eyebrow}</p>
        )}
        <h2 className="mt-1 font-display text-xl font-semibold tracking-tight text-forest sm:text-2xl">
          {title}
        </h2>
        {description && <p className="mt-1 max-w-2xl text-sm leading-relaxed text-forest/60">{description}</p>}
      </div>
      {right}
    </div>
  );
}

export function Stat({
  label,
  value,
  unit,
  kind,
  hint,
  status = "ok",
}: {
  label: string;
  value: ReactNode;
  unit?: string | null;
  kind?: string;
  hint?: string;
  status?: "ok" | "unavailable" | "degraded";
}) {
  return (
    <div className="rounded-xl bg-white px-3.5 py-3 ring-1 ring-forest/6">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-medium leading-tight text-forest/55">{label}</p>
        {kind && <KindChip kind={kind} />}
      </div>
      <p className="mt-1.5 font-display text-lg font-semibold tabular-nums text-forest">
        {status === "unavailable" ? (
          <span className="text-sm font-medium text-forest/45">Unavailable</span>
        ) : (
          <>
            {value}
            {unit && <span className="ml-0.5 text-xs font-medium text-forest/50">{unit}</span>}
          </>
        )}
      </p>
      {status === "unavailable" && hint && (
        <p className="mt-1 text-[10px] leading-snug text-coral-600/80">{hint}</p>
      )}
      {status !== "unavailable" && hint && (
        <p className="mt-1 text-[10px] leading-snug text-forest/45">{hint}</p>
      )}
    </div>
  );
}

export function ProgressBar({ value, label }: { value: number; label?: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  const colour = pct >= 75 ? "bg-coral" : pct >= 50 ? "bg-[#E08A3C]" : pct >= 25 ? "bg-amber" : "bg-jade";
  return (
    <div>
      {label && <p className="mb-1 text-[11px] text-forest/55">{label}</p>}
      <div className="h-2 w-full overflow-hidden rounded-full bg-forest/8">
        <div className={`h-full rounded-full ${colour} transition-[width] duration-700`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
