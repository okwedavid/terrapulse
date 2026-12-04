"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { LocationSearch, PickedPlace } from "@/components/LocationSearch";
import { ScenarioSimulator } from "@/components/ScenarioSimulator";
import { Card, SectionHeading } from "@/components/ui";
import { useAuth } from "@/lib/auth";

function ScenariosInner() {
  const params = useSearchParams();
  const { token } = useAuth();
  const initialLat = params.get("lat");
  const initialLon = params.get("lon");
  const [place, setPlace] = useState<PickedPlace | null>(
    initialLat && initialLon
      ? {
          latitude: Number(initialLat),
          longitude: Number(initialLon),
          label: params.get("name") || "Selected place",
        }
      : null,
  );

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Stress test"
        title="What would an extreme storm do here?"
        description="Choose a rainfall event and see how much water would stand. These are hypothetical outputs from a published water-balance model — not forecasts."
      />

      <Card className="mt-6 max-w-2xl p-4">
        <LocationSearch onPick={setPlace} placeholder="Pick the place to stress-test…" />
      </Card>

      <div className="mt-6">
        {place ? (
          <>
            <div className="mb-4 flex flex-wrap items-baseline gap-2">
              <h2 className="font-display text-xl font-semibold text-forest">{place.label}</h2>
              <span className="text-xs tabular-nums text-forest/45">
                {place.latitude.toFixed(4)}, {place.longitude.toFixed(4)}
              </span>
            </div>
            <ScenarioSimulator latitude={place.latitude} longitude={place.longitude} token={token} />
          </>
        ) : (
          <Card className="p-8 text-center">
            <p className="font-display text-base font-semibold text-forest">Pick a place to begin</p>
            <p className="mx-auto mt-1 max-w-md text-sm leading-relaxed text-forest/55">
              The simulator needs terrain and land-cover data for a specific point, so start by
              searching for one above.
            </p>
          </Card>
        )}
      </div>
    </div>
  );
}

export default function ScenariosPage() {
  return (
    <Suspense fallback={null}>
      <ScenariosInner />
    </Suspense>
  );
}
