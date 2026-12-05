"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, GeocodeResult } from "@/lib/api";

export type PickedPlace = { latitude: number; longitude: number; label: string };

// Small in-memory cache so backspacing through a word re-uses results instead of refetching.
const CACHE_LIMIT = 80;
const resultCache = new Map<string, GeocodeResult[]>();

function remember(key: string, rows: GeocodeResult[]) {
  if (resultCache.size >= CACHE_LIMIT) resultCache.delete(resultCache.keys().next().value as string);
  resultCache.set(key, rows);
}

/** Bigger places get a stronger glyph, so a state capital reads differently from a hamlet. */
function placeGlyph(type: string | null): string {
  switch (type) {
    case "Capital":
    case "State capital":
      return "★";
    case "State":
    case "LGA":
    case "District":
      return "▣";
    case "Area":
      return "◉";
    default:
      return "•";
  }
}

function contextLine(r: GeocodeResult): string {
  const bits: string[] = [];
  if (r.state) bits.push(r.state);
  else if (r.display_name) {
    const parts = r.display_name.split(",");
    if (parts.length > 1) bits.push(parts[1].trim());
  }
  if (r.type) bits.push(r.type);
  if (r.population && r.population > 200_000) {
    bits.push(`${(r.population / 1_000_000).toFixed(r.population >= 1_000_000 ? 1 : 2)}M people`);
  }
  return bits.join(" · ");
}

export function LocationSearch({
  onPick,
  placeholder = "Search a town, street or landmark…",
  autoFocus = false,
  variant = "light",
}: {
  onPick: (place: PickedPlace) => void;
  placeholder?: string;
  autoFocus?: boolean;
  /** "dark" is for the hero, which sits on the planet backdrop. The dropdown stays light in
   *  both cases: results are easier to scan on a light surface. */
  variant?: "light" | "dark";
}) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(-1);
  const boxRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Local gazetteer answers in a few milliseconds, so the debounce can be short. The remote
  // geocoder fallback stays behind the same call and is simply waited on when needed.
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) {
      setResults([]);
      setOpen(false);
      setBusy(false);
      return;
    }
    const key = term.toLowerCase();
    const cached = resultCache.get(key);
    if (cached) {
      setResults(cached);
      setOpen(cached.length > 0);
      setActive(-1);
      setBusy(false);
      return;
    }
    setBusy(true);
    setError(null);
    const timer = setTimeout(async () => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const r = await api.get<GeocodeResult[]>(
          `/geocode/search?q=${encodeURIComponent(term)}&limit=8`,
        );
        remember(key, r);
        setResults(r);
        setOpen(true);
        setActive(-1);
      } catch (e) {
        if ((e as { name?: string })?.name === "AbortError") return;
        setError("Search is unavailable right now. You can enter coordinates instead.");
        setResults([]);
      } finally {
        setBusy(false);
      }
    }, 120);
    return () => clearTimeout(timer);
  }, [q]);

  // Close on outside click
  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const choose = useCallback(
    (r: GeocodeResult) => {
      onPick({
        latitude: r.latitude,
        longitude: r.longitude,
        label: r.name || r.display_name?.split(",")[0] || "Selected place",
      });
      setQ(r.name || "");
      setOpen(false);
    },
    [onPick],
  );

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") return setOpen(false);
    if (e.key === "Enter" && active < 0 && results.length > 0) {
      e.preventDefault();
      return choose(results[0]);
    }
    if (!open || results.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (i + 1) % results.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i - 1 + results.length) % results.length);
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(results[active]);
    } else if (e.key === "Home") {
      e.preventDefault();
      setActive(0);
    } else if (e.key === "End") {
      e.preventDefault();
      setActive(results.length - 1);
    }
  }

  const showEmpty = open && !busy && results.length === 0 && q.trim().length >= 2 && !error;
  const hint = useMemo(
    () => (results.length > 0 ? `${results.length} place${results.length === 1 ? "" : "s"}` : ""),
    [results.length],
  );

  return (
    <div ref={boxRef} className="relative">
      <div className="relative">
        <svg
          className={`pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 ${
            variant === "dark" ? "text-offwhite/40" : "text-forest/35"
          }`}
          width="17"
          height="17"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          aria-hidden
        >
          <circle cx="8.5" cy="8.5" r="5.5" />
          <path d="M13 13l4 4" strokeLinecap="round" />
        </svg>
        <input
          type="text"
          value={q}
          autoFocus={autoFocus}
          onChange={(e) => setQ(e.target.value)}
          onFocus={() => results.length && setOpen(true)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          aria-label="Search for a place"
          role="combobox"
          aria-expanded={open}
          aria-controls="geocode-results"
          aria-autocomplete="list"
          autoComplete="off"
          spellCheck={false}
          className={
            variant === "dark"
              ? "w-full rounded-xl border border-white/15 bg-white/[0.07] py-3 pl-10 pr-10 text-sm text-offwhite shadow-inner placeholder:text-offwhite/40 focus:border-jade-400 focus:bg-white/[0.10] focus:outline-none focus:ring-2 focus:ring-jade/30"
              : "w-full rounded-xl border border-forest/15 bg-white py-3 pl-10 pr-10 text-sm text-charcoal shadow-sm placeholder:text-forest/35 focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/25"
          }
        />
        {busy && (
          <span
            className="absolute right-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 animate-spin rounded-full border-2 border-jade border-t-transparent"
            aria-label="Searching"
          />
        )}
      </div>

      {open && results.length > 0 && (
        <ul
          id="geocode-results"
          role="listbox"
          aria-label="Matching places"
          className="absolute z-30 mt-2 w-full overflow-hidden rounded-xl border border-forest/10 bg-white shadow-lift"
        >
          {results.map((r, i) => (
            <li key={`${r.latitude},${r.longitude}-${i}`} role="option" aria-selected={i === active}>
              <button
                type="button"
                onClick={() => choose(r)}
                onMouseEnter={() => setActive(i)}
                className={`flex w-full items-start gap-2.5 px-3.5 py-2.5 text-left transition-colors ${
                  i === active ? "bg-jade/8" : "hover:bg-forest/4"
                }`}
              >
                <span
                  className={`mt-0.5 w-3.5 shrink-0 text-center text-xs ${
                    i === active ? "text-jade-700" : "text-forest/35"
                  }`}
                  aria-hidden
                >
                  {placeGlyph(r.type)}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-forest">
                    {r.name || r.display_name?.split(",")[0]}
                  </span>
                  <span className="block truncate text-[11px] text-forest/50">{contextLine(r)}</span>
                </span>
                {r.source === "geonames" && (
                  <span className="mt-1 shrink-0 text-[10px] font-medium uppercase tracking-wide text-forest/25">
                    NG
                  </span>
                )}
              </button>
            </li>
          ))}
          {hint && (
            <li
              aria-hidden
              className="border-t border-forest/8 bg-forest/[0.02] px-3.5 py-1.5 text-[10px] text-forest/40"
            >
              {hint} · offline Nigerian gazetteer{results.some((r) => r.source !== "geonames") ? " + OpenStreetMap" : ""}
            </li>
          )}
        </ul>
      )}

      {showEmpty && (
        <div className="absolute z-30 mt-2 w-full rounded-xl border border-forest/10 bg-white px-3.5 py-3 text-xs text-forest/55 shadow-lift">
          No match for “{q.trim()}”. Try a nearby town, a state name, or enter coordinates below.
        </div>
      )}
      {error && <p className="mt-1.5 text-xs text-coral-600">{error}</p>}
    </div>
  );
}

export function CoordinateEntry({ onPick }: { onPick: (p: PickedPlace) => void }) {
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [err, setErr] = useState<string | null>(null);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const a = Number(lat);
    const b = Number(lon);
    if (!Number.isFinite(a) || !Number.isFinite(b)) return setErr("Enter both values as numbers.");
    if (a < -90 || a > 90) return setErr("Latitude must be between −90 and 90.");
    if (b < -180 || b > 180) return setErr("Longitude must be between −180 and 180.");
    setErr(null);
    onPick({ latitude: a, longitude: b, label: `${a.toFixed(4)}, ${b.toFixed(4)}` });
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
      <label className="flex-1 min-w-[110px]">
        <span className="mb-1 block text-[11px] font-medium text-forest/55">Latitude</span>
        <input
          value={lat}
          onChange={(e) => setLat(e.target.value)}
          inputMode="decimal"
          placeholder="4.7770"
          className="w-full rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm focus:border-jade focus:outline-none"
        />
      </label>
      <label className="flex-1 min-w-[110px]">
        <span className="mb-1 block text-[11px] font-medium text-forest/55">Longitude</span>
        <input
          value={lon}
          onChange={(e) => setLon(e.target.value)}
          inputMode="decimal"
          placeholder="6.9980"
          className="w-full rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm focus:border-jade focus:outline-none"
        />
      </label>
      <button
        type="submit"
        className="rounded-lg bg-forest px-3.5 py-2 text-sm font-semibold text-offwhite hover:bg-forest-700"
      >
        Use point
      </button>
      {err && <p className="w-full text-xs text-coral-600">{err}</p>}
    </form>
  );
}
