"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Card, EmptyState, ErrorState, SectionHeading, Spinner } from "@/components/ui";

type UserRow = {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
  organisation: string | null;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
};

const ROLE_LABEL: Record<string, string> = {
  public: "Public",
  farmer: "Farmer",
  business: "Business",
  admin: "Moderator",
  super_admin: "Owner",
};

export default function AdminUsersPage() {
  const { token, ready } = useAuth();
  const [caps, setCaps] = useState<{ can_manage_users: boolean; email: string } | null>(null);
  const [rows, setRows] = useState<UserRow[]>([]);
  const [q, setQ] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const c = await api.get<{ can_manage_users: boolean; email: string }>("/admin/me", token);
      setCaps(c);
      if (!c.can_manage_users) return;
      const params = new URLSearchParams({ page_size: "50" });
      if (q.trim()) params.set("q", q.trim());
      if (roleFilter) params.set("role", roleFilter);
      const r = await api.get<{ items: UserRow[] }>(`/admin/users?${params}`, token);
      setRows(r.items);
    } catch (e) {
      setError((e as { message?: string }).message || "Could not load users.");
    } finally {
      setLoading(false);
    }
  }, [token, q, roleFilter]);

  useEffect(() => {
    if (ready) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, token, roleFilter]);

  async function changeRole(u: UserRow, role: string) {
    setBusy(u.id);
    setToast(null);
    try {
      await api.patch(`/admin/users/${u.id}/role`, { role }, token || undefined);
      setToast(`${u.email} is now ${ROLE_LABEL[role] || role}.`);
      await load();
    } catch (e) {
      setToast((e as { message?: string }).message || "Role change was refused.");
    } finally {
      setBusy(null);
    }
  }

  async function toggleActive(u: UserRow) {
    setBusy(u.id);
    setToast(null);
    try {
      await api.patch(`/admin/users/${u.id}/active?active=${!u.is_active}`, {}, token || undefined);
      setToast(`${u.email} ${u.is_active ? "disabled" : "enabled"}.`);
      await load();
    } catch (e) {
      setToast((e as { message?: string }).message || "That change was refused.");
    } finally {
      setBusy(null);
    }
  }

  if (!ready) return <div className="mx-auto max-w-3xl px-4 py-16"><Spinner label="Checking your session" /></div>;

  if (!token || (caps && !caps.can_manage_users)) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 sm:px-6">
        <SectionHeading eyebrow="Administration" title="Owner access only" description="Role management is restricted to the TerraPulse owner account." />
        <Card className="mt-6 p-6 text-sm text-forest/70">
          {token ? `You are signed in as ${caps?.email || "a user"} without permission to manage roles.` : "Sign in with the owner account."}
          <div className="mt-4">
            <Link href={token ? "/moderation" : "/login?next=/admin/users"} className="rounded-lg bg-forest px-3.5 py-2 text-sm font-semibold text-offwhite hover:bg-forest-700">
              {token ? "Go to the review queue" : "Sign in"}
            </Link>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <SectionHeading
        eyebrow="Administration"
        title="People and permissions"
        description="Grant moderation to people you trust, and see who has been checking reports. Every change here is written to the audit log."
      />

      <div className="mt-5 flex flex-wrap gap-2">
        <form onSubmit={(e) => { e.preventDefault(); load(); }} className="flex flex-1 gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search email or name…"
            className="min-w-0 flex-1 rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm focus:border-jade focus:outline-none" />
          <button type="submit" className="rounded-lg bg-forest px-3.5 py-2 text-sm font-semibold text-offwhite hover:bg-forest-700">Search</button>
        </form>
        <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}
          className="rounded-lg border border-forest/15 bg-white px-3 py-2 text-sm text-forest focus:border-jade focus:outline-none">
          <option value="">All roles</option>
          {Object.entries(ROLE_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>

      {toast && <p role="status" className="mt-3 rounded-lg bg-jade/10 px-3 py-2 text-sm text-jade-600">{toast}</p>}

      <div className="mt-6">
        {loading && <Spinner label="Loading users" />}
        {error && <ErrorState message={error} onRetry={load} />}
        {!loading && !error && rows.length === 0 && <EmptyState title="No users match" body="Try a different search or role filter." />}

        <ul className="space-y-3">
          {rows.map((u) => (
            <li key={u.id}>
              <Card className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-forest">{u.display_name || u.email}</p>
                  <p className="truncate text-xs text-forest/50">{u.email}</p>
                  <p className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-forest/40">
                    <span className={`rounded px-1.5 py-0.5 font-semibold uppercase tracking-wide ${
                      u.role === "super_admin" ? "bg-amber/20 text-amber-600"
                        : u.role === "admin" ? "bg-jade/15 text-jade-600" : "bg-forest/6 text-forest/60"
                    }`}>{ROLE_LABEL[u.role] || u.role}</span>
                    {!u.is_active && <span className="rounded bg-coral/15 px-1.5 py-0.5 text-coral-600">disabled</span>}
                    <span>last login {u.last_login_at ? new Date(u.last_login_at).toLocaleDateString() : "never"}</span>
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <select value={u.role} disabled={busy === u.id || u.role === "super_admin"}
                    onChange={(e) => changeRole(u, e.target.value)}
                    aria-label={`Role for ${u.email}`}
                    className="rounded-lg border border-forest/15 bg-white px-2.5 py-1.5 text-xs text-forest focus:border-jade focus:outline-none disabled:opacity-50">
                    {/* the owner role is not assignable through the API, by design */}
                    {Object.entries(ROLE_LABEL).filter(([v]) => v !== "super_admin").map(([v, l]) => (
                      <option key={v} value={v}>{l}</option>
                    ))}
                    {u.role === "super_admin" && <option value="super_admin">Owner</option>}
                  </select>
                  <button type="button" onClick={() => toggleActive(u)}
                    disabled={busy === u.id || u.role === "super_admin"}
                    className="rounded-lg border border-forest/15 px-2.5 py-1.5 text-xs font-medium text-forest/70 hover:bg-forest/5 disabled:opacity-40">
                    {u.is_active ? "Disable" : "Enable"}
                  </button>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      </div>

      <p className="mt-6 text-xs leading-relaxed text-forest/45">
        The owner role cannot be granted from this screen — it is set by the deployment environment so
        there is always exactly one accountable owner. Moderators can verify reports but cannot change roles,
        and nobody can review their own submission.
      </p>
    </div>
  );
}
