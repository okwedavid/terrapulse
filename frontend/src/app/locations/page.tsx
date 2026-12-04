"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, SavedLocation } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Card, EmptyState, ErrorState, SectionHeading, Spinner } from "@/components/ui";

const KIND_LABEL: Record<string, string> = {
  home: "Home",
  farm: "Farm",
  business: "Business",
  community: "Community",
  other: "Other",
};

export default function LocationsPage() {
  const router = useRouter();
  const { user, token, ready, logout } = useAuth();
  const [items, setItems] = useState<SavedLocation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [editName, setEditName] = useState("");

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      setItems(await api.get<SavedLocation[]>("/locations", token));
    } catch (e) {
      setError((e as { message?: string }).message || "Could not load your places.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (ready && !user) router.replace("/login?next=/locations");
  }, [ready, user, router]);

  useEffect(() => {
    if (token) load();
  }, [token, load]);

  async function remove(id: string) {
    if (!token) return;
    await api.del(`/locations/${id}`, token).catch(() => null);
    setItems((xs) => xs.filter((x) => x.id !== id));
  }

  async function rename(id: string) {
    if (!token) return;
    const r = await api.patch<SavedLocation>(`/locations/${id}`, { name: editName }, token).catch(() => null);
    if (r) setItems((xs) => xs.map((x) => (x.id === id ? r : x)));
    setEditing(null);
  }

  async function toggleAlert(loc: SavedLocation) {
    if (!token) return;
    const r = await api
      .patch<SavedLocation>(`/locations/${loc.id}`, { alert_enabled: !loc.alert_enabled }, token)
      .catch(() => null);
    if (r) setItems((xs) => xs.map((x) => (x.id === loc.id ? r : x)));
  }

  if (!ready) return <div className="p-16"><Spinner label="Checking your session" /></div>;

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Your account"
        title="My places"
        description="Places you follow. Turn alerts on to be notified when conditions cross a threshold."
        right={
          <Link
            href="/"
            className="rounded-xl bg-forest px-4 py-2.5 text-sm font-semibold text-offwhite hover:bg-forest-700"
          >
            Add a place
          </Link>
        }
      />

      {loading && <div className="mt-8"><Spinner label="Loading your places" /></div>}
      {error && <div className="mt-6"><ErrorState message={error} onRetry={load} /></div>}

      {!loading && !error && items.length === 0 && (
        <div className="mt-8">
          <EmptyState
            title="No saved places yet"
            body="Assess a place from the home page and save it — then it appears here with alerts and quick access."
            action={
              <Link href="/" className="rounded-lg bg-forest px-4 py-2 text-sm font-semibold text-offwhite">
                Assess a place
              </Link>
            }
          />
        </div>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        {items.map((loc) => (
          <Card key={loc.id} className="p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                {editing === loc.id ? (
                  <div className="flex gap-1.5">
                    <input
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      autoFocus
                      className="min-w-0 flex-1 rounded-md border border-forest/15 px-2 py-1 text-sm"
                      onKeyDown={(e) => e.key === "Enter" && rename(loc.id)}
                    />
                    <button
                      onClick={() => rename(loc.id)}
                      className="rounded-md bg-forest px-2 py-1 text-[11px] font-semibold text-offwhite"
                    >
                      Save
                    </button>
                  </div>
                ) : (
                  <h3 className="truncate font-display text-base font-semibold text-forest">{loc.name}</h3>
                )}
                <p className="mt-0.5 text-[11px] text-forest/45">
                  {KIND_LABEL[loc.kind] ?? loc.kind} ·{" "}
                  <span className="tabular-nums">
                    {loc.latitude.toFixed(4)}, {loc.longitude.toFixed(4)}
                  </span>
                </p>
                {loc.admin_area && <p className="text-[11px] text-forest/40">{loc.admin_area}</p>}
              </div>
              <button
                onClick={() => toggleAlert(loc)}
                aria-pressed={loc.alert_enabled}
                title={loc.alert_enabled ? "Alerts on" : "Alerts off"}
                className={`rounded-lg px-2 py-1 text-[10px] font-bold uppercase tracking-wider transition-colors ${
                  loc.alert_enabled
                    ? "bg-jade/15 text-jade-600"
                    : "bg-forest/6 text-forest/40 hover:bg-forest/10"
                }`}
              >
                {loc.alert_enabled ? "Alerts on" : "Alerts off"}
              </button>
            </div>

            <div className="mt-3 flex flex-wrap gap-1.5">
              <Link
                href={`/?lat=${loc.latitude}&lon=${loc.longitude}&name=${encodeURIComponent(loc.name)}`}
                className="rounded-md bg-forest px-2.5 py-1.5 text-[11px] font-semibold text-offwhite hover:bg-forest-700"
              >
                Assess
              </Link>
              <Link
                href={`/scenarios?lat=${loc.latitude}&lon=${loc.longitude}&name=${encodeURIComponent(loc.name)}`}
                className="rounded-md bg-forest/8 px-2.5 py-1.5 text-[11px] font-semibold text-forest hover:bg-forest/12"
              >
                Scenario
              </Link>
              <button
                onClick={() => {
                  setEditing(loc.id);
                  setEditName(loc.name);
                }}
                className="rounded-md bg-forest/8 px-2.5 py-1.5 text-[11px] font-semibold text-forest hover:bg-forest/12"
              >
                Rename
              </button>
              <button
                onClick={() => remove(loc.id)}
                className="ml-auto rounded-md px-2.5 py-1.5 text-[11px] font-semibold text-coral-600 hover:bg-coral/8"
              >
                Remove
              </button>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-8 p-5">
        <h2 className="font-display text-base font-semibold text-forest">Your account</h2>
        <dl className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-[11px] text-forest/45">Email</dt>
            <dd className="text-forest/75">{user?.email}</dd>
          </div>
          <div>
            <dt className="text-[11px] text-forest/45">Role</dt>
            <dd className="text-forest/75">{user?.role}</dd>
          </div>
        </dl>
        <p className="mt-3 text-[11px] leading-relaxed text-forest/45">
          We store your email, a bcrypt password hash and the places you save. You can export
          everything we hold about you at any time.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <a
            href="/api/proxy/v1/auth/me/export"
            className="rounded-lg border border-forest/15 px-3 py-1.5 text-[11px] font-semibold text-forest hover:bg-forest/5"
            onClick={(e) => {
              // Export needs the auth header, so fetch and download as a blob.
              e.preventDefault();
              if (!token) return;
              fetch("/api/proxy/v1/auth/me/export", { headers: { Authorization: `Bearer ${token}` } })
                .then((r) => r.blob())
                .then((blob) => {
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = "terrapulse-account-export.json";
                  a.click();
                  URL.revokeObjectURL(url);
                });
            }}
          >
            Download my data
          </a>
          <button
            onClick={() => {
              logout();
              router.push("/");
            }}
            className="rounded-lg border border-forest/15 px-3 py-1.5 text-[11px] font-semibold text-forest/70 hover:bg-forest/5"
          >
            Sign out
          </button>
        </div>
      </Card>
    </div>
  );
}
