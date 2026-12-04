import Link from "next/link";
import { Logo } from "./Brand";

export function SiteFooter() {
  return (
    <footer className="mt-16 border-t border-forest/10 bg-forest text-offwhite">
      <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="grid gap-10 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <div className="flex items-center gap-2.5">
              <Logo size={28} />
              <span className="font-display text-lg font-semibold">
                Terra<span className="text-jade">Pulse</span>
              </span>
            </div>
            <p className="mt-3 max-w-xs text-sm leading-relaxed text-offwhite/55">
              Environmental intelligence for a changing Nigeria. Built on open satellite data and
              honest about what it cannot see.
            </p>
          </div>

          {[
            {
              title: "Product",
              links: [
                { href: "/", label: "Assess a place" },
                { href: "/map", label: "Risk map" },
                { href: "/scenarios", label: "Rainfall scenarios" },
                { href: "/guide", label: "TerraGuide" },
              ],
            },
            {
              title: "Trust",
              links: [
                { href: "/methodology", label: "How it works" },
                { href: "/provenance", label: "Data sources" },
                { href: "/limits", label: "Limitations" },
              ],
            },
            {
              title: "Account",
              links: [
                { href: "/login", label: "Sign in" },
                { href: "/register", label: "Create account" },
                { href: "/locations", label: "My places" },
                { href: "/community", label: "Community reports" },
              ],
            },
          ].map((group) => (
            <div key={group.title}>
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-jade">{group.title}</p>
              <ul className="mt-3 space-y-2">
                {group.links.map((l) => (
                  <li key={l.href}>
                    <Link href={l.href} className="text-sm text-offwhite/60 transition-colors hover:text-offwhite">
                      {l.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="mt-10 border-t border-offwhite/12 pt-6">
          <p className="max-w-3xl text-xs leading-relaxed text-offwhite/45">
            <strong className="text-offwhite/75">Decision support only.</strong> TerraPulse is not an
            official emergency authority and does not issue flood forecasts or warnings. For
            warnings and evacuation guidance, follow NiMet, NIHSA and NEMA. Susceptibility is a
            long-term land predisposition; it is not a prediction that a flood will occur today.
          </p>
          <p className="mt-4 text-[11px] text-offwhite/35">
            © {new Date().getFullYear()} TerraPulse. Satellite data © ESA / Copernicus, NASA, USGS,
            JAXA and UNOSAT under their respective open licences.
          </p>
        </div>
      </div>
    </footer>
  );
}
