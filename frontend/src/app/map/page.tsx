"use client";

import dynamic from "next/dynamic";
import { SectionHeading, Card } from "@/components/ui";
import { Spinner } from "@/components/ui";

// MapLibre touches window/canvas at import time, so it must not be server-rendered.
const RiskMap = dynamic(() => import("@/components/RiskMap").then((m) => m.RiskMap), {
  ssr: false,
  loading: () => (
    <div className="flex h-[560px] items-center justify-center rounded-2xl bg-forest/5">
      <Spinner label="Loading map" />
    </div>
  ),
});

export default function MapPage() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Spatial view"
        title="Risk across Nigeria"
        description="Sample assessments across the country, plus verified community reports. Click any point to open its full assessment."
      />
      <div className="mt-6">
        <RiskMap />
      </div>
      <Card className="mt-4 p-4">
        <p className="text-[11px] leading-relaxed text-forest/50">
          <strong className="text-forest/70">Reading this map:</strong> marker colour shows
          susceptibility category for a specific surveyed point — it is not a continuous raster
          surface, and areas between markers are unassessed. Community reports are user-submitted
          and clearly labelled until a moderator verifies them.
        </p>
      </Card>
    </div>
  );
}
