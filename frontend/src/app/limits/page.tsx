import type { Metadata } from "next";
import Link from "next/link";
import { Card } from "@/components/ui";

export const metadata: Metadata = { title: "Limitations" };

const LIMITS = [
  {
    title: "Scale does not match the claim",
    body: "Our inputs range from 10 m land cover to 0.25° rainfall reanalysis — roughly 28 km. A neighbourhood can flood while the reanalysis cell reports nothing unusual. Treat every number as regional context, not a plot-level verdict.",
  },
  {
    title: "Soil data has real gaps",
    body: "SoilGrids returns null across parts of the Niger Delta, including Port Harcourt and Benin City. We report the gap and say which default we used. Any downstream scenario using that default inherits its uncertainty.",
  },
  {
    title: "Radar cannot see through trees",
    body: "Sentinel-1 C-band is excellent at open water and blind under dense canopy and in steep terrain shadow. Flooding under mangrove or forest will be under-detected. The radar layer is a proxy, not a census of water.",
  },
  {
    title: "The susceptibility model is regionally validated",
    body: "Held-out regions give an honest picture of transfer, but they are still few and Nigerian flood label coverage is uneven. Rare-event metrics (precision at low prevalence) are modest and reported as such rather than rounded up.",
  },
  {
    title: "Labels are imperfect",
    body: "Historical flood labels are compiled from disaster records, which are biased toward populated, reported places. Under-reported rural flooding is under-represented in the training signal.",
  },
  {
    title: "Scenarios are arithmetic, not physics",
    body: "The storm simulator is a curve-number water balance. It does not simulate flow routing, culverts, tides or backwater effects. It is a stress test for intuition, clearly marked hypothetical.",
  },
  {
    title: "Nowcast weights are a judgement call",
    body: "The composite index combines four drivers with fixed weights. We publish them so you can disagree with them. It is not a calibrated probability and should never be read as one.",
  },
  {
    title: "Community reports are unverified until reviewed",
    body: "Anyone can submit. Every submission is labelled unverified and kept out of the default public feed until a moderator confirms it.",
  },
];

export default function LimitsPage() {
  return (
    <div className="mx-auto max-w-4xl px-4 py-12 sm:px-6">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-coral-600">Limitations</p>
      <h1 className="mt-2 font-display text-3xl font-semibold tracking-tight text-forest sm:text-4xl">
        What this tool cannot do
      </h1>
      <p className="mt-3 max-w-2xl text-base leading-relaxed text-forest/65">
        Any environmental model that never admits a limit is not worth trusting. These are the
        boundaries we know about, written plainly.
      </p>

      <div className="mt-8 grid gap-3 sm:grid-cols-2">
        {LIMITS.map((l) => (
          <Card key={l.title} className="p-5">
            <h2 className="font-display text-sm font-semibold text-forest">{l.title}</h2>
            <p className="mt-1.5 text-[13px] leading-relaxed text-forest/65">{l.body}</p>
          </Card>
        ))}
      </div>

      <Card className="mt-6 border-l-4 border-coral/60 p-6">
        <h2 className="font-display text-lg font-semibold text-forest">
          For warnings, go to the authorities
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-forest/65">
          TerraPulse does not issue flood forecasts, warnings or evacuation guidance and must not be
          used as a substitute for them. Follow the Nigerian Meteorological Agency (NiMet), the
          Nigeria Hydrological Services Agency (NIHSA) and the National Emergency Management Agency
          (NEMA), and follow the instructions of local emergency officials.
        </p>
        <Link href="/methodology" className="mt-3 inline-block text-sm font-semibold text-jade-600 hover:underline">
          How the numbers are produced →
        </Link>
      </Card>
    </div>
  );
}
