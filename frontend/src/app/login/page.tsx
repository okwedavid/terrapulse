"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Logo } from "@/components/Brand";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      router.push(params.get("next") || "/locations");
    } catch (err) {
      setError((err as { message?: string }).message || "Sign in failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-sm">
      <div className="mb-7 flex flex-col items-center">
        <Logo size={44} className="text-forest" />
        <h1 className="mt-3 font-display text-2xl font-semibold tracking-tight text-forest">Welcome back</h1>
        <p className="mt-1 text-sm text-forest/55">Sign in to keep track of the places you care about.</p>
      </div>

      <div className="rounded-2xl bg-white p-6 shadow-panel ring-1 ring-forest/5">
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-forest/60">Email</span>
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-lg border border-forest/15 px-3 py-2.5 text-sm focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/20"
          />
        </label>
        <label className="mt-3 block">
          <span className="mb-1 block text-xs font-medium text-forest/60">Password</span>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-forest/15 px-3 py-2.5 text-sm focus:border-jade focus:outline-none focus:ring-2 focus:ring-jade/20"
          />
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
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </div>

      <p className="mt-4 text-center text-xs text-forest/50">
        No account?{" "}
        <Link href="/register" className="font-semibold text-jade-600 hover:underline">
          Create one free
        </Link>
      </p>
      <p className="mt-3 rounded-lg bg-forest/4 px-3 py-2 text-center text-[11px] text-forest/45">
        Demo account: <code className="font-mono">demo@example.com</code> / <code className="font-mono">demo12345</code>
      </p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid-field flex min-h-[calc(100dvh-4rem)] items-center justify-center px-4 py-12">
      <Suspense fallback={null}>
        <LoginForm />
      </Suspense>
    </div>
  );
}
