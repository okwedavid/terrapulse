"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { api, Assessment, SavedLocation } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CoordinateEntry, LocationSearch, PickedPlace } from "@/components/LocationSearch";
import { AssessmentView } from "@/components/AssessmentView";
import { HeroBackdrop } from "@/components/HeroBackdrop";
import { HeroPanels } from "@/components/HeroPanels";
import { Card, ErrorState, Spinner } from "@/components/ui";

const NIGERIAN_CITIES = [
  { name: "Port Harcourt", lat: 4.777, lon: 6.998 },
  { name: "Lagos (Lekki)", lat: 6.447, lon: 3.473 },
  { name: "Benin City", lat: 6.336, lon: 5.626 },
  { name: "Makurdi", lat: 7.733, lon: 8.54 },
  { name: "Lokoja", lat: 7.802, lon: 6.742 },
  { name: "Ibadan", lat: 7.378, lon: 3.947 },
];

function HomeInner() {
  const router = useRouter();
  const search = useSearchParams();
  const { token, user } = useAuth();
  const [place, setPlace] = useState<PickedPlace | null>(null);
  const [data, setData] = useState<Assessment | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveName, setSaveName] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [showCoords, setShowCoords] = useState(false);
  const deepLinked = useRef(false);

  const assess = useCallback(async (p: PickedPlace) => {
    setPlace(p);
    setLoading(true);
    setError(null);
    setData(null);
    setSaveMsg(null);
    setSaveName(p.label);
    try {
      const r = await api.get<Assessment>(`/assess?lat=${p.latitude}&lon=${p.longitude}`, token || undefined);
      setData(r);
      window.setTimeout(
        () => document.getElementById("result")?.scrollIntoView({ behavior: "smooth", block: "start" }),
        120,
      );
    } catch (e) {
      setError((e as { message?: string }).message || "Could not assess this location.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  async function save() {
    if (!token) {
      router.push("/login?next=/");
      return;
    }
    if (!place) return;
    setSaving(true);
    setSaveMsg(null);
    try {
      await api.post<SavedLocation>(
        "/locations",
        { name: saveName.trim() || place.label, latitude: place.latitude, longitude: place.longitude },
        token,
      );
      setSaveMsg("Saved to My places.");
    } catch (e) {
      setSaveMsg((e as { message?: string }).message || "Could not save this place.");
    } finally {
      setSaving(false);
    }
  }

  // Deep link support: /?lat=..&lon=..&name=.. assesses immediately on arrival.
  useEffect(() => {
    if (deepLinked.current) return;
    const lat = Number(search.get("lat"));
    const lon = Number(search.get("lon"));
    if (Number.isFinite(lat) && Number.isFinite(lon) && search.get("lat") && search.get("lon")) {
      deepLinked.current = true;
      assess({ latitude: lat, longitude: lon, label: search.get("name") || `${lat.toFixed(4)}, ${lon.toFixed(4)}` });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  return (
    <>
      {/* Hero. The backdrop is a looping planet-limb render (see scripts/brand/make_planet_hero.py);
          the copy column sits on its dark left side, the lit horizon stays clear on the right. */}
      <section className="relative isolate overflow-hidden border-b border-forest/20 bg-[#061416]">
        <HeroBackdrop />
        <HeroPanels />
        <div className="relative mx-auto max-w-7xl px-4 pb-14 pt-12 sm:px-6 sm:pb-20 sm:pt-20">
          <div className="max-w-3xl xl:max-w-[42rem]">
            <p className="inline-flex items-center gap-2 rounded-full bg-white/[0.08] px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-jade-400 ring-1 ring-white/15 backdrop-blur-sm">
              <span className="relative flex h-1.5 w-1.5" aria-hidden>
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-jade opacity-70" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-jade" />
              </span>
              Earth observation · Nigeria
            </p>
            <h1 className="mt-6 font-display text-[2.6rem] font-semibold leading-[1.02] tracking-[-0.035em] text-offwhite text-balance sm:text-[3.5rem] lg:text-[3.9rem]">
              Know the ground
              <br />
              <span className="bg-gradient-to-r from-jade-200 via-jade-300 to-amber-400 bg-clip-text text-transparent">
                before
              </span>{" "}
              the water arrives.
            </h1>
            <p className="mt-5 max-w-lg text-base leading-relaxed text-offwhite/70 sm:text-lg xl:max-w-xl">
              TerraPulse reads open satellite data to show how flood-prone your land is, what
              current conditions look like, and how an extreme storm would behave there — then tells
              you what it cannot know.
            </p>

            {/* Stat strip, echoing the gradient accent row in the brand boards. */}
            <dl className="mt-7 grid max-w-md grid-cols-3 gap-x-4 gap-y-3 text-offwhite/80 sm:flex sm:max-w-none sm:flex-wrap sm:gap-x-8">
              {[
                ["63,997", "places searchable"],
                ["6", "open data sources, attributed"],
                ["4", "claim types, never blended"],
              ].map(([v, k]) => (
                <div key={k} className="min-w-0 sm:min-w-[7rem]">
                  <dt className="font-display text-xl font-semibold tracking-tight text-jade-300 sm:text-2xl">{v}</dt>
                  <dd className="mt-0.5 text-[10px] uppercase leading-snug tracking-[0.10em] text-offwhite/45 sm:text-[11px] sm:tracking-[0.12em]">{k}</dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Search card: frosted glass so the horizon reads through it. */}
          <div className="relative mt-9 max-w-2xl xl:max-w-xl">
            <div className="rounded-2xl border border-white/12 bg-[#08181a]/70 p-4 shadow-[0_24px_60px_-24px_rgba(0,0,0,0.9)] backdrop-blur-xl sm:p-5">
              <label htmlFor="hero-search" className="text-[11px] font-semibold uppercase tracking-[0.12em] text-jade-300/80">
                Assess a place
              </label>
              <div className="mt-2">
                <LocationSearch onPick={assess} autoFocus variant="dark" />
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] text-offwhite/40">Try:</span>
                {NIGERIAN_CITIES.map((c) => (
                  <button
                    key={c.name}
                    onClick={() => assess({ latitude: c.lat, longitude: c.lon, label: c.name })}
                    className="rounded-md bg-white/[0.06] px-2 py-1 text-[11px] font-medium text-offwhite/70 ring-1 ring-inset ring-white/10 transition-colors hover:bg-jade/20 hover:text-jade-200"
                  >
                    {c.name}
                  </button>
                ))}
              </div>

              <button
                onClick={() => setShowCoords((v) => !v)}
                className="mt-2.5 text-[11px] font-medium text-offwhite/45 underline-offset-2 hover:text-offwhite hover:underline"
              >
                {showCoords ? "Hide coordinates" : "Enter coordinates instead"}
              </button>
              {showCoords && (
                <div className="mt-2">
                  <CoordinateEntry onPick={assess} />
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Results */}
      <section id="result" className="mx-auto max-w-7xl scroll-mt-20 px-4 py-10 sm:px-6">
        {!place && !loading && (
          <div className="grid gap-5 md:grid-cols-3">
            {[
              {
                t: "One place, many signals",
                b: "Terrain, drainage, soil, land cover, rainfall history and river levels, fused into a single honest picture with every source attributed.",
              },
              {
                t: "Four claims, kept apart",
                b: "Susceptibility is not a forecast. A nowcast is not a warning. Radar water is not a prediction. We label each one and never blend them.",
              },
              {
                t: "Gaps shown, not filled",
                b: "When a provider has no coverage, you see an empty value and the reason. Nothing is silently imputed to look complete.",
              },
            ].map((c, i) => (
              <Card key={c.t} className="p-5 animate-fade-up" >
                <span className="font-display text-xs font-semibold text-jade-600">{String(i + 1).padStart(2, "0")}</span>
                <h2 className="mt-1.5 font-display text-lg font-semibold text-forest">{c.t}</h2>
                <p className="mt-1.5 text-sm leading-relaxed text-forest/60">{c.b}</p>
              </Card>
            ))}
            <div className="md:col-span-3">
              <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
                <div>
                  <h2 className="font-display text-lg font-semibold text-forest">
                    Want to keep an eye on several places?
                  </h2>
                  <p className="mt-1 text-sm text-forest/60">
                    Create a free account to save locations, get alerts on thresholds, and submit
                    what you see on the ground.
                  </p>
                </div>
                <Link
                  href={user ? "/locations" : "/register"}
                  className="rounded-xl bg-forest px-4 py-2.5 text-sm font-semibold text-offwhite hover:bg-forest-700"
                >
                  {user ? "Go to My places" : "Create free account"}
                </Link>
              </Card>
            </div>
          </div>
        )}

        {loading && (
          <div className="flex flex-col items-center gap-3 py-16">
            <Spinner label="Reading satellite and weather data" />
            <p className="text-xs text-forest/40">This usually takes a few seconds.</p>
          </div>
        )}

        {error && !loading && <ErrorState message={error} onRetry={() => place && assess(place)} />}

        {data && !loading && (
          <div className="animate-fade-up space-y-5">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-jade-600">
                  Assessment
                </p>
                <h2 className="font-display text-2xl font-semibold tracking-tight text-forest">
                  {place?.label}
                </h2>
                <p className="mt-0.5 text-xs tabular-nums text-forest/45">
                  {data.location.latitude.toFixed(4)}, {data.location.longitude.toFixed(4)}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  value={saveName}
                  onChange={(e) => setSaveName(e.target.value)}
                  aria-label="Name for this saved place"
                  className="w-40 rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm focus:border-jade focus:outline-none"
                />
                <button
                  onClick={save}
                  disabled={saving}
                  className="rounded-lg bg-forest px-3.5 py-2 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 disabled:opacity-60"
                >
                  {saving ? "Saving…" : token ? "Save place" : "Sign in to save"}
                </button>
                <Link
                  href={`/scenarios?lat=${data.location.latitude}&lon=${data.location.longitude}&name=${encodeURIComponent(place?.label || "")}`}
                  className="rounded-lg border border-forest/20 px-3.5 py-2 text-sm font-semibold text-forest hover:bg-forest/5"
                >
                  Run a storm scenario
                </Link>
              </div>
            </div>
            {saveMsg && <p className="text-xs font-medium text-jade-600">{saveMsg}</p>}

            <AssessmentView data={data} />
          </div>
        )}
      </section>
    </>
  );
}

export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <HomeInner />
    </Suspense>
  );
}
