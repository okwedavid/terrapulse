"use client";

export default function GlobalError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center px-4 py-24 text-center">
      <h1 className="font-display text-2xl font-semibold text-forest">Something went wrong</h1>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-forest/60">
        TerraPulse could not finish that request. Your data is safe — nothing was submitted.
      </p>
      <p className="mt-2 rounded-lg bg-forest/5 px-3 py-2 font-mono text-[11px] text-forest/50">
        {error.message || "Unknown error"}
      </p>
      <button
        onClick={reset}
        className="mt-6 rounded-xl bg-forest px-4 py-2.5 text-sm font-semibold text-offwhite hover:bg-forest-700"
      >
        Try again
      </button>
    </div>
  );
}
