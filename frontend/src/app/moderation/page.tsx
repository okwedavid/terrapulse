"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, API_BASE } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Card, EmptyState, ErrorState, SectionHeading, Spinner } from "@/components/ui";

/** What the server says this session may do. Never trust it for enforcement - it only drives
 *  which controls are rendered; every action is re-checked server side. */
type Caps = { role: string; can_moderate: boolean; can_manage_users: boolean; email: string };

type QueueItem = {
  id: string;
  category: string;
  description: string;
  latitude: number;
  longitude: number;
  observed_at: string;
  created_at: string;
  status: string;
  age_hours: number;
  photo_url: string | null;
  possible_duplicate_of?: string | null;
  verification_note?: string | null;
};

const DECISIONS = [
  { id: "verified", label: "Verify", tone: "jade" },
  { id: "rejected", label: "Reject", tone: "coral" },
  { id: "duplicate", label: "Duplicate", tone: "amber" },
] as const;

const METHODS = [
  { id: "satellite_check", label: "Checked satellite imagery" },
  { id: "photo", label: "Assessed the submitted photo" },
  { id: "field_visit", label: "Field visit / saw it myself" },
  { id: "cross_reference", label: "Cross-referenced rainfall or reports" },
  { id: "other", label: "Other (explain below)" },
];

function ago(hours: number): string {
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  if (hours < 48) return `${Math.round(hours)} h`;
  return `${Math.round(hours / 24)} d`;
}

export default function ModerationPage() {
  const { token, ready, user } = useAuth();
  const [caps, setCaps] = useState<Caps | null>(null);
  const [items, setItems] = useState<QueueItem[]>([]);
  const [stats, setStats] = useState<Record<string, number | null> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // per-report draft: decision, method, rationale
  const [drafts, setDrafts] = useState<Record<string, { decision: string; method: string; rationale: string }>>({});

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const c = await api.get<Caps>("/admin/me", token);
      setCaps(c);
      if (!c.can_moderate) {
        setLoading(false);
        return;
      }
      const q = await api.get<{ items: QueueItem[] }>("/community/moderation/queue?page_size=50", token);
      setItems(q.items);
      try {
        setStats(await api.get<Record<string, number | null>>("/community/moderation/stats", token));
      } catch {
        /* stats are optional */
      }
    } catch (e) {
      setError((e as { message?: string }).message || "Could not load the moderation queue.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (ready) load();
  }, [ready, load]);

  function draft(id: string) {
    return drafts[id] || { decision: "verified", method: "", rationale: "" };
  }
  function setDraft(id: string, patch: Partial<{ decision: string; method: string; rationale: string }>) {
    setDrafts((d) => ({ ...d, [id]: { ...draft(id), ...patch } }));
  }

  async function decide(id: string) {
    const d = draft(id);
    setBusyId(id);
    setToast(null);
    try {
      await api.post(`/community/reports/${id}/review`,
        { decision: d.decision, method: d.method || undefined, rationale: d.rationale || undefined },
        token || undefined);
      setToast(d.decision === "verified" ? "Verified — it is now on the public map." : `Marked ${d.decision}.`);
      setItems((xs) => xs.filter((x) => x.id !== id));
      const next = await api
        .get<Record<string, number | null>>("/community/moderation/stats", token || undefined)
        .catch(() => null);
      if (next) setStats(next);
    } catch (e) {
      setToast((e as { message?: string }).message || "That decision was rejected.");
    } finally {
      setBusyId(null);
    }
  }

  if (!ready) return <div className="mx-auto max-w-3xl px-4 py-16"><Spinner label="Checking your session" /></div>;

  if (!token || (caps && !caps.can_moderate)) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 sm:px-6">
        <SectionHeading eyebrow="Moderation" title="Reviewer access only"
          description="Community reports are published only after a moderator checks them. This console is where that happens." />
        <Card className="mt-6 p-6">
          <p className="text-sm text-forest/70">
            {token
              ? `You are signed in as ${user?.email || "a user"} without a moderator role. Ask the owner for access.`
              : "Sign in with a moderator account to review submissions."}
          </p>
          <div className="mt-4 flex gap-2">
            {!token && (
              <Link href="/login?next=/moderation" className="rounded-lg bg-forest px-3.5 py-2 text-sm font-semibold text-offwhite hover:bg-forest-700">
                Sign in
              </Link>
            )}
            <Link href="/community" className="rounded-lg border border-forest/15 px-3.5 py-2 text-sm font-medium text-forest hover:bg-forest/5">
              Back to community reports
            </Link>
          </div>
        </Card>
      </div>
    );
  }

  const pending = Number(stats?.pending ?? items.length);
  const oldest = stats?.oldest_pending_hours as number | null | undefined;

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Moderation"
        title="Review queue"
        description="Nothing here is on the public map yet. Verify what you can check, reject what is wrong, and say how you checked — the method is stored with the verdict."
      />

      {/* queue health */}
      <div className="mt-5 grid gap-3 sm:grid-cols-4">
        {[
          ["Waiting", pending],
          ["Verified", Number(stats?.verified ?? 0)],
          ["Rejected", Number(stats?.rejected ?? 0)],
          ["Oldest", oldest != null ? `${ago(oldest)}` : "—"],
        ].map(([k, v]) => (
          <Card key={String(k)} className="px-4 py-3">
            <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-forest/45">{k}</p>
            <p className="mt-1 font-display text-2xl font-semibold text-forest">{v}</p>
          </Card>
        ))}
      </div>

      {caps?.can_manage_users && (
        <Link href="/admin/users"
          className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-jade-600 hover:underline">
          Manage moderators and users →
        </Link>
      )}

      {toast && (
        <p role="status" className="mt-4 rounded-lg bg-jade/10 px-3 py-2 text-sm text-jade-600">{toast}</p>
      )}

      <div className="mt-6">
        {loading && <Spinner label="Loading the queue" />}
        {error && <ErrorState message={error} onRetry={load} />}
        {!loading && !error && items.length === 0 && (
          <EmptyState title="Queue is clear" body="Every submitted report has been reviewed. New submissions land here automatically." />
        )}

        <ul className="space-y-4">
          {items.map((r) => {
            const d = draft(r.id);
            return (
              <li key={r.id}>
                <Card className="p-4 sm:p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded bg-forest/6 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-forest/60">
                          {r.category.replace("_", " ")}
                        </span>
                        <span className="text-[11px] text-forest/40">waiting {ago(r.age_hours)}</span>
                        {r.possible_duplicate_of && (
                          <span className="rounded bg-amber/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-600">
                            possible duplicate
                          </span>
                        )}
                      </div>
                      <p className="mt-2 text-sm leading-relaxed text-forest">{r.description}</p>
                      <p className="mt-1.5 font-mono text-[11px] text-forest/45">
                        {r.latitude.toFixed(4)}, {r.longitude.toFixed(4)} · observed{" "}
                        {new Date(r.observed_at).toLocaleString()}
                      </p>
                      {r.photo_url && (
                        <a href={`${API_BASE}${r.photo_url}`} target="_blank" rel="noreferrer"
                           className="mt-1.5 inline-block text-[11px] font-medium text-jade-600 hover:underline">
                          Open submitted photo ↗
                        </a>
                      )}
                    </div>
                  </div>

                  {/* decision controls */}
                  <div className="mt-4 grid gap-2 border-t border-forest/8 pt-3 sm:grid-cols-[auto_1fr]">
                    <div className="flex flex-wrap gap-1 self-start">
                      {DECISIONS.map((opt) => (
                        <button key={opt.id} type="button" onClick={() => setDraft(r.id, { decision: opt.id })}
                          aria-pressed={d.decision === opt.id}
                          className={`self-start rounded-md px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                            d.decision === opt.id
                              ? opt.tone === "jade" ? "bg-jade text-white"
                                : opt.tone === "coral" ? "bg-coral-600 text-white"
                                : "bg-amber-600 text-white"
                              : "bg-forest/5 text-forest/60 hover:bg-forest/10"
                          }`}>
                          {opt.label}
                        </button>
                      ))}
                    </div>

                    <div className="grid gap-2">
                      {d.decision === "verified" && (
                        <select value={d.method} onChange={(e) => setDraft(r.id, { method: e.target.value })}
                          aria-label="How did you check this?"
                          className="rounded-lg border border-forest/15 bg-white px-2.5 py-1.5 text-xs text-forest focus:border-jade focus:outline-none">
                          <option value="">How did you check it? (required)</option>
                          {METHODS.map((m) => (
                            <option key={m.id} value={m.id}>{m.label}</option>
                          ))}
                        </select>
                      )}
                      <input value={d.rationale} onChange={(e) => setDraft(r.id, { rationale: e.target.value })}
                        placeholder={d.decision === "verified" ? "What did you see? (required)" : d.decision === "rejected" ? "Why is it wrong? (required)" : "Which report is it a duplicate of? (optional)"}
                        className="rounded-lg border border-forest/15 bg-white px-2.5 py-1.5 text-xs text-forest placeholder:text-forest/35 focus:border-jade focus:outline-none" />
                      <button type="button" onClick={() => decide(r.id)} disabled={busyId === r.id}
                        className="justify-self-start rounded-lg bg-forest px-3 py-1.5 text-xs font-semibold text-offwhite hover:bg-forest-700 disabled:opacity-50">
                        {busyId === r.id ? "Saving…" : `Confirm ${DECISIONS.find((x) => x.id === d.decision)?.label.toLowerCase()}`}
                      </button>
                    </div>
                  </div>
                </Card>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
