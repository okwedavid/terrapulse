import type { Metadata } from "next";
import Link from "next/link";
import { Card } from "@/components/ui";

export const metadata: Metadata = { title: "How it works" };

const STEPS = [
  {
    n: "01",
    title: "Terrain and drainage",
    body: "Copernicus GLO-30 elevation is sink-filled with a priority flood, then routed with D8 to compute flow accumulation, height above nearest drainage, topographic wetness and slope. These describe where water goes and where it stalls.",
    kind: "Derived from measured elevation",
  },
  {
    n: "02",
    title: "Land cover and soil",
    body: "ESA WorldCover 10 m gives the land-cover mix. SoilGrids supplies texture where it has coverage; where it does not — genuinely common in the Niger Delta — the gap is reported and a stated default is used rather than a guessed value.",
    kind: "Observed, with declared gaps",
  },
  {
    n: "03",
    title: "Rainfall and rivers",
    body: "ERA5 reanalysis gives antecedent rainfall over the past 30 days; the forecast API gives the next 72 hours; GloFAS gives river discharge history and forecast. These are blended into the nowcast with fixed, published weights.",
    kind: "Reanalysis and forecast",
  },
  {
    n: "04",
    title: "Susceptibility model",
    body: "A gradient-boosted classifier is trained on terrain, land cover and hydrology features against historical flood labels, then evaluated on entirely separate regions so the score reflects transfer, not memorisation.",
    kind: "Model prediction",
  },
  {
    n: "05",
    title: "Radar water observation",
    body: "Sentinel-1 C-band backscatter is converted to a surface-water proxy using a physically calibrated threshold, with a U-Net as a learned alternative. Radar sees water through cloud and at night but is blind under dense vegetation.",
    kind: "Observed proxy",
  },
  {
    n: "06",
    title: "Scenario stress test",
    body: "A SCS curve-number water balance takes the land cover class, soil group, slope and antecedent wetness you choose, and reports how much water would stand after a hypothetical storm. Every output is marked hypothetical.",
    kind: "Simulated",
  },
];

export default function MethodologyPage() {
  return (
    <div className="mx-auto max-w-4xl px-4 py-12 sm:px-6">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-jade-600">Method</p>
      <h1 className="mt-2 font-display text-3xl font-semibold tracking-tight text-forest sm:text-4xl">
        How TerraPulse reaches an answer
      </h1>
      <p className="mt-3 max-w-2xl text-base leading-relaxed text-forest/65">
        Every number on this site is traceable to a named source, a stated method, and a label
        saying what kind of claim it is. Nothing is averaged across those categories.
      </p>

      <div className="mt-8 space-y-3">
        {STEPS.map((s) => (
          <Card key={s.n} className="flex gap-4 p-5">
            <span className="font-display text-sm font-semibold text-jade-600">{s.n}</span>
            <div>
              <h2 className="font-display text-base font-semibold text-forest">{s.title}</h2>
              <p className="mt-1 text-sm leading-relaxed text-forest/65">{s.body}</p>
              <p className="mt-1.5 text-[10px] font-semibold uppercase tracking-wider text-forest/35">
                {s.kind}
              </p>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-6 p-6">
        <h2 className="font-display text-lg font-semibold text-forest">What the score does not mean</h2>
        <ul className="mt-3 space-y-2 text-sm leading-relaxed text-forest/65">
          <li>
            <strong className="text-forest">It is not a probability of flooding today.</strong> It is
            a long-term land predisposition: how likely this ground is to flood given its terrain,
            soil and drainage, all else equal.
          </li>
          <li>
            <strong className="text-forest">It is not a warning.</strong> Warnings come from NiMet,
            NIHSA and NEMA. TerraPulse does not issue them.
          </li>
          <li>
            <strong className="text-forest">It is not validated at your exact address.</strong> Model
            evaluation is regional. A single plot can differ sharply from its neighbourhood.
          </li>
        </ul>
        <Link
          href="/limits"
          className="mt-4 inline-block text-sm font-semibold text-jade-600 hover:underline"
        >
          Read the full limitations →
        </Link>
      </Card>
    </div>
  );
}
