"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Wordmark } from "./Brand";
import { useAuth } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Assess" },
  { href: "/map", label: "Map" },
  { href: "/scenarios", label: "Scenarios" },
  { href: "/guide", label: "TerraGuide" },
  { href: "/community", label: "Community" },
];

// Roles are on the user object returned by /auth/login, so the header can show the console
// without another round trip. The page itself re-checks with the server.
const MOD_ROLES = new Set(["admin", "super_admin"]);

export function SiteHeader() {
  const pathname = usePathname();
  const { user, logout, ready } = useAuth();
  const [open, setOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-forest/8 glass">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
        <Link href="/" className="shrink-0" aria-label="TerraPulse home">
          <Wordmark />
        </Link>

        <nav className="hidden items-center gap-0.5 lg:flex" aria-label="Main">
          {NAV.concat(
            user && MOD_ROLES.has((user as { role?: string }).role || "")
              ? [{ href: "/moderation", label: "Moderation" }]
              : [],
          ).map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active ? "bg-forest/8 text-forest" : "text-forest/60 hover:bg-forest/5 hover:text-forest"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          {ready && user ? (
            <div className="hidden items-center gap-2 sm:flex">
              <Link
                href="/locations"
                className="rounded-lg px-3 py-2 text-sm font-medium text-forest/70 hover:bg-forest/5"
              >
                My places
              </Link>
              <span className="max-w-[140px] truncate text-xs text-forest/45" title={user.email}>
                {user.display_name || user.email}
              </span>
              <button
                onClick={logout}
                className="rounded-lg border border-forest/15 px-3 py-1.5 text-sm font-medium text-forest/70 hover:bg-forest/5"
              >
                Sign out
              </button>
            </div>
          ) : (
            <Link
              href="/login"
              className="hidden rounded-lg bg-forest px-4 py-2 text-sm font-semibold text-offwhite transition-colors hover:bg-forest-700 sm:block"
            >
              Sign in
            </Link>
          )}
          <button
            className="rounded-lg p-2 text-forest lg:hidden"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-label="Toggle navigation"
          >
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8">
              {open ? <path d="M5 5l10 10M15 5L5 15" /> : <path d="M3 6h14M3 10h14M3 14h14" />}
            </svg>
          </button>
        </div>
      </div>

      {open && (
        <nav className="border-t border-forest/8 bg-offwhite px-4 pb-4 pt-2 lg:hidden" aria-label="Mobile">
          {NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setOpen(false)}
              className="block rounded-lg px-3 py-2.5 text-sm font-medium text-forest/75 hover:bg-forest/5"
            >
              {item.label}
            </Link>
          ))}
          <Link
            href={user ? "/locations" : "/login"}
            onClick={() => setOpen(false)}
            className="mt-2 block rounded-lg bg-forest px-3 py-2.5 text-center text-sm font-semibold text-offwhite"
          >
            {user ? "My places" : "Sign in"}
          </Link>
        </nav>
      )}
    </header>
  );
}
