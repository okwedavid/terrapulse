"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, CommunityReport } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Card, EmptyState, ErrorState, SectionHeading, Spinner } from "@/components/ui";
import { CoordinateEntry, LocationSearch, PickedPlace } from "@/components/LocationSearch";

const CATEGORIES = [
  { id: "flood", label: "Flooding", hint: "Water where it should not be" },
  { id: "waterlogging", label: "Waterlogging", hint: "Standing water in fields or roads" },
  { id: "blocked_drainage", label: "Blocked drainage", hint: "Blocked culvert, drain or canal" },
  { id: "erosion", label: "Erosion", hint: "Gully widening or bank collapse" },
  { id: "other", label: "Other", hint: "Something else" },
];

export default function CommunityPage() {
  const { token } = useAuth();
  const [reports, setReports] = useState<CommunityReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<{ total?: number; verified?: number; pending?: number } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.get<{ items: CommunityReport[] }>("/community/reports?limit=30");
      setReports(r.items);
      try {
        setStats(await api.get("/community/stats"));
      } catch {
        /* stats are optional */
      }
    } catch (e) {
      setError((e as { message?: string }).message || "Could not load community reports.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Ground truth"
        title="Community reports"
        description="What people are seeing on the ground. Every submission starts unverified and is labelled as such until a moderator reviews it — satellites miss what a resident can see."
      />

      <div className="mt-6 grid gap-5 lg:grid-cols-[1fr_380px]">
        <div>
          {loading && <Spinner label="Loading reports" />}
          {error && <ErrorState message={error} onRetry={load} />}
          {!loading && !error && reports.length === 0 && (
            <EmptyState
              title="No verified reports yet"
              body="Once reports are submitted and verified by a moderator, they appear here and on the map."
            />
          )}
          <div className="space-y-3">
            {reports.map((r) => (
              <Card key={r.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded-md bg-forest/6 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-forest/60">
                      {CATEGORIES.find((c) => c.id === r.category)?.label ?? r.category}
                    </span>
                    <span
                      className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
                        r.is_verified ? "bg-jade/15 text-jade-600" : "bg-amber/20 text-amber-600"
                      }`}
                    >
                      {r.is_verified ? "Verified" : "Unverified"}
                    </span>
                  </div>
                  <time className="text-[11px] tabular-nums text-forest/40">
                    {new Date(r.observed_at).toLocaleDateString("en-NG", {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </time>
                </div>
                <p className="mt-2 text-sm leading-relaxed text-charcoal/80">{r.description}</p>
                {r.verification_note && (
                  <p className="mt-2 rounded-lg bg-jade/8 px-3 py-1.5 text-[11px] text-jade-600">
                    Moderator: {r.verification_note}
                  </p>
                )}
                <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] text-forest/40">
                  <span className="tabular-nums">
                    {r.latitude.toFixed(4)}, {r.longitude.toFixed(4)}
                  </span>
                  {r.has_photo && <span>· includes photo</span>}
                </div>
              </Card>
            ))}
          </div>
        </div>

        <div className="space-y-4">
          {stats && (
            <Card className="p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-forest/45">
                Coverage
              </p>
              <div className="mt-2 grid grid-cols-3 gap-2 text-center">
                {[
                  ["Total", stats.total],
                  ["Verified", stats.verified],
                  ["Pending", stats.pending],
                ].map(([k, v]) => (
                  <div key={String(k)}>
                    <p className="font-display text-xl font-semibold tabular-nums text-forest">
                      {typeof v === "number" ? v : "—"}
                    </p>
                    <p className="text-[10px] uppercase tracking-wider text-forest/40">{String(k)}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}
          <SubmitForm token={token} onDone={load} />
        </div>
      </div>
    </div>
  );
}

function SubmitForm({ token, onDone }: { token: string | null; onDone: () => void }) {
  const [place, setPlace] = useState<PickedPlace | null>(null);
  const [category, setCategory] = useState("flood");
  const [description, setDescription] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [showCoords, setShowCoords] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!place) {
      setMsg({ kind: "err", text: "Choose the location on the map or enter coordinates." });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      const form = new FormData();
      form.append("category", category);
      form.append("description", description);
      form.append("latitude", String(place.latitude));
      form.append("longitude", String(place.longitude));
      if (photo) form.append("photo", photo);
      const res = await fetch("/api/proxy/v1/community/reports", {
        method: "POST",
        body: form,
        ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail || `Submission failed (${res.status})`);
      }
      setMsg({
        kind: "ok",
        text: "Thank you — your report is submitted and awaiting verification.",
      });
      setDescription("");
      setPhoto(null);
      onDone();
    } catch (err) {
      setMsg({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-4">
      <h2 className="font-display text-base font-semibold text-forest">Report what you see</h2>
      <p className="mt-0.5 text-[11px] leading-relaxed text-forest/50">
        Reports are unverified until reviewed. Be specific and only report what you observed.
      </p>

      <form onSubmit={submit} className="mt-3 space-y-3">
        <div>
          <label className="mb-1 block text-[11px] font-medium text-forest/60">Location</label>
          {place ? (
            <div className="flex items-center justify-between rounded-lg bg-jade/8 px-3 py-2">
              <span className="truncate text-xs font-medium text-forest/75">{place.label}</span>
              <button
                type="button"
                onClick={() => setPlace(null)}
                className="text-[11px] font-semibold text-jade-600 hover:underline"
              >
                change
              </button>
            </div>
          ) : (
            <>
              <LocationSearch onPick={setPlace} placeholder="Search for the location…" />
              <button
                type="button"
                onClick={() => setShowCoords((v) => !v)}
                className="mt-1.5 text-[11px] text-forest/45 underline-offset-2 hover:underline"
              >
                {showCoords ? "hide coordinates" : "use coordinates"}
              </button>
              {showCoords && (
                <div className="mt-2">
                  <CoordinateEntry onPick={setPlace} />
                </div>
              )}
            </>
          )}
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-medium text-forest/60">Category</label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm focus:border-jade focus:outline-none"
          >
            {CATEGORIES.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label} — {c.hint}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-medium text-forest/60">
            Description <span className="text-forest/35">(min 15 characters)</span>
          </label>
          <textarea
            required
            minLength={15}
            maxLength={2000}
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What did you see? How deep? Which road or landmark? When?"
            className="w-full resize-y rounded-lg border border-forest/15 px-3 py-2 text-sm focus:border-jade focus:outline-none"
          />
          <p className="mt-0.5 text-right text-[10px] text-forest/35">{description.length}/2000</p>
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-medium text-forest/60">
            Photo <span className="text-forest/35">(optional)</span>
          </label>
          <input
            type="file"
            accept="image/*"
            onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
            className="w-full text-[11px] text-forest/60 file:mr-2 file:rounded-md file:border-0 file:bg-forest/8 file:px-2.5 file:py-1.5 file:text-[11px] file:font-semibold file:text-forest"
          />
        </div>

        {msg && (
          <p
            className={`rounded-lg px-3 py-2 text-[11px] leading-relaxed ${
              msg.kind === "ok" ? "bg-jade/12 text-jade-600" : "bg-coral/8 text-coral-600"
            }`}
          >
            {msg.text}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-lg bg-forest py-2.5 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 disabled:opacity-60"
        >
          {busy ? "Submitting…" : "Submit report"}
        </button>
        {!token && (
          <p className="text-center text-[10px] text-forest/40">
            You can submit anonymously.{" "}
            <Link href="/login" className="font-semibold text-jade-600 hover:underline">
              Sign in
            </Link>{" "}
            to track your reports.
          </p>
        )}
      </form>
    </Card>
  );
}
