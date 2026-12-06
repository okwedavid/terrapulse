"use client";

/**
 * Decorative floating UI that sits over the hero backdrop, echoing the layered dashboard depth of
 * the brand boards: a tilted glass panel with a risk-layer map, a legend, a few pins, and a small
 * satellite card behind it.
 *
 * Deliberately *illustrative*: it carries no numbers and no place claims, and it is labelled as a
 * sample interface. Inventing a plausible-looking "High risk 0.72" here would contradict the rest
 * of the product, which refuses to show a value it has not measured.
 */
export function HeroPanels() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-y-0 right-0 hidden w-[46%] max-w-[640px] select-none xl:block"
    >
      {/* Satellite card, drifting slowly behind the main panel */}
      <div className="absolute right-10 top-[8%] w-[190px] rotate-[3deg] rounded-xl border border-jade-300/25 bg-[#071a1c]/70 p-3 shadow-[0_20px_50px_-20px_rgba(0,0,0,0.9)] backdrop-blur-md motion-safe:animate-[drift_14s_ease-in-out_infinite]">
        <div className="flex items-center gap-2">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" className="text-jade-300">
            <rect x="9" y="9" width="6" height="6" rx="1" stroke="currentColor" strokeWidth="1.4" />
            <path d="M9 12H4M20 12h-5M12 9V4M12 20v-5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            <rect x="1.5" y="9.5" width="4" height="5" rx="1" stroke="currentColor" strokeWidth="1.2" />
            <rect x="18.5" y="9.5" width="4" height="5" rx="1" stroke="currentColor" strokeWidth="1.2" />
          </svg>
          <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-jade-200/80">
            Sentinel pass
          </span>
        </div>
        <p className="mt-1.5 text-[10px] leading-snug text-offwhite/45">
          Optical and radar looks are pulled per request, not pre-baked.
        </p>
      </div>

      {/* Main glass panel */}
      {/* Small companion card, front-most layer, echoing the phone panel in the boards */}
      <div className="absolute right-[352px] top-[57%] w-[178px] -rotate-[6deg] rounded-xl border border-white/12 bg-[#071a1c]/85 p-2.5 shadow-[0_24px_60px_-22px_rgba(0,0,0,0.95)] backdrop-blur-lg motion-safe:animate-[drift_18s_ease-in-out_infinite_reverse]">
        <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-offwhite/45">Layer stack</p>
        <ul className="mt-1.5 space-y-1">
          {[
            ["Susceptibility", "bg-jade-300"],
            ["Rainfall nowcast", "bg-amber-400"],
            ["Scenario", "bg-coral-400"],
          ].map(([t, c]) => (
            <li key={t} className="flex items-center justify-between gap-2 rounded bg-white/[0.04] px-1.5 py-1">
              <span className="text-[9px] text-offwhite/60">{t}</span>
              <span className={`h-1 w-1 rounded-full ${c}`} />
            </li>
          ))}
        </ul>
      </div>

      <div className="absolute right-4 top-[16%] w-[430px] -rotate-[2.5deg] overflow-hidden rounded-2xl border border-white/15 bg-[#061517]/80 shadow-[0_40px_90px_-30px_rgba(0,0,0,0.95)] backdrop-blur-xl">
        {/* top chrome */}
        <div className="flex items-center gap-2 border-b border-white/10 px-3 py-2">
          <span className="h-1.5 w-1.5 rounded-full bg-jade-300" />
          <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-offwhite/60">
            Sample interface · risk layer
          </span>
          <span className="ml-auto flex gap-1">
            {["Risk", "Radar", "Terrain"].map((t, i) => (
              <span
                key={t}
                className={`rounded px-1.5 py-0.5 text-[9px] font-medium ${
                  i === 0 ? "bg-jade/25 text-jade-200" : "bg-white/5 text-offwhite/40"
                }`}
              >
                {t}
              </span>
            ))}
          </span>
        </div>

        <div className="flex">
          {/* stylised map */}
          <div className="contour-field relative h-[186px] flex-1 overflow-hidden bg-[#07191b]">
            {/* Stylised "risk layer": soft blobs in the palette the legend describes, over a
                contour texture. Purely decorative - no geography is claimed. */}
            <div
              className="absolute inset-0"
              style={{
                background:
                  "radial-gradient(38% 46% at 36% 52%, rgba(230,107,78,0.55), rgba(230,107,78,0) 70%)," +
                  "radial-gradient(30% 40% at 46% 44%, rgba(230,184,74,0.55), rgba(230,184,74,0) 72%)," +
                  "radial-gradient(46% 54% at 52% 60%, rgba(230,184,74,0.25), rgba(230,184,74,0) 75%)," +
                  "radial-gradient(40% 50% at 74% 46%, rgba(32,184,154,0.35), rgba(32,184,154,0) 72%)," +
                  "radial-gradient(60% 70% at 10% 90%, rgba(32,184,154,0.28), rgba(32,184,154,0) 70%)",
                filter: "blur(6px) saturate(1.05)",
              }}
            />
            {/* river / drainage line */}
            <svg className="absolute inset-0 h-full w-full" viewBox="0 0 300 186" fill="none" aria-hidden>
              <path d="M-10 150 C 60 130, 90 150, 140 120 S 220 92, 310 108"
                    stroke="rgba(120,220,235,0.35)" strokeWidth="1.6" />
              <path d="M40 186 C 70 150, 110 140, 150 118 S 210 96, 250 74"
                    stroke="rgba(120,220,235,0.22)" strokeWidth="1.1" />
            </svg>
            {/* pins */}
            {[
              { x: "34%", y: "46%", c: "bg-coral" },
              { x: "58%", y: "36%", c: "bg-amber" },
              { x: "70%", y: "62%", c: "bg-jade" },
            ].map((p) => (
              <span key={p.x} className="absolute" style={{ left: p.x, top: p.y }}>
                <span className={`block h-1.5 w-1.5 rounded-full ${p.c}`} />
                <span className={`absolute -inset-1.5 -z-10 block rounded-full ${p.c} opacity-25 blur-[3px]`} />
              </span>
            ))}
            <div className="absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-[#061517] to-transparent" />
          </div>

          {/* legend */}
          <div className="w-[104px] border-l border-white/10 px-2.5 py-2.5">
            <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-offwhite/40">
              Risk level
            </p>
            <ul className="mt-1.5 space-y-1">
              {[
                ["bg-coral-600", "Very high"],
                ["bg-coral", "High"],
                ["bg-amber", "Moderate"],
                ["bg-jade", "Low"],
              ].map(([c, t]) => (
                <li key={t} className="flex items-center gap-1.5">
                  <span className={`h-1.5 w-1.5 rounded-sm ${c}`} />
                  <span className="text-[9px] text-offwhite/55">{t}</span>
                </li>
              ))}
            </ul>
            <div className="mt-2.5 border-t border-white/10 pt-2">
              <p className="text-[9px] leading-snug text-offwhite/35">
                Each layer keeps its own claim type. Nothing is blended.
              </p>
            </div>
          </div>
        </div>

        {/* footer strip */}
        <div className="flex items-center gap-2 border-t border-white/10 px-3 py-2">
          <span className="rounded bg-white/5 px-1.5 py-0.5 text-[9px] text-offwhite/45">Susceptibility</span>
          <span className="rounded bg-white/5 px-1.5 py-0.5 text-[9px] text-offwhite/45">Nowcast</span>
          <span className="rounded bg-white/5 px-1.5 py-0.5 text-[9px] text-offwhite/45">Scenario</span>
          <span className="ml-auto text-[9px] text-offwhite/30">not a warning service</span>
        </div>
      </div>
    </div>
  );
}
