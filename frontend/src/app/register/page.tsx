"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Logo } from "@/components/Brand";

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [form, setForm] = useState({ email: "", password: "", displayName: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const strong = form.password.length >= 10;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(form.email, form.password, form.displayName || form.email.split("@")[0]);
      router.push("/locations");
    } catch (err) {
      setError((err as { message?: string }).message || "Could not create your account.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid-field flex min-h-[calc(100dvh-4rem)] items-center justify-center px-4 py-12">
      <form onSubmit={submit} className="w-full max-w-sm">
        <div className="mb-7 flex flex-col items-center">
          <Logo size={44} className="text-forest" />
          <h1 className="mt-3 font-display text-2xl font-semibold tracking-tight text-forest">
            Create your account
          </h1>
          <p className="mt-1 text-center text-sm text-forest/55">
            Save places, track changes and contribute what you see on the ground.
          </p>
        </div>

        <div className="rounded-2xl bg-white p-6 shadow-panel ring-1 ring-forest/5">
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-forest/60">Display name</span>
            <input
              value={form.displayName}
              onChange={(e) => setForm({ ...form, displayName: e.target.value })}
              placeholder="Optional"
              className="w-full rounded-lg border border-forest/15 px-3 py-2.5 text-sm focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/20"
            />
          </label>
          <label className="mt-3 block">
            <span className="mb-1 block text-xs font-medium text-forest/60">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="w-full rounded-lg border border-forest/15 px-3 py-2.5 text-sm focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/20"
            />
          </label>
          <label className="mt-3 block">
            <span className="mb-1 block text-xs font-medium text-forest/60">Password</span>
            <input
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              className="w-full rounded-lg border border-forest/15 px-3 py-2.5 text-sm focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/20"
            />
            <span className={`mt-1 block text-[11px] ${strong ? "text-jade-600" : "text-forest/40"}`}>
              {form.password.length === 0
                ? "At least 8 characters."
                : strong
                  ? "Good length."
                  : "Aim for 10 characters or more."}
            </span>
          </label>
          {error && (
            <p role="alert" className="mt-3 rounded-lg bg-coral/8 px-3 py-2 text-xs text-coral-600">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={busy}
            className="mt-4 w-full rounded-lg bg-forest py-2.5 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 disabled:opacity-60"
          >
            {busy ? "Creating…" : "Create account"}
          </button>
          <p className="mt-3 text-[11px] leading-relaxed text-forest/40">
            We store your email and password hash only. You can export or delete your data at any
            time from My places.
          </p>
        </div>

        <p className="mt-4 text-center text-xs text-forest/50">
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-jade-600 hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </div>
  );
}
