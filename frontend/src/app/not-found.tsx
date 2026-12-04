import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center px-4 py-24 text-center">
      <p className="font-display text-6xl font-semibold text-forest/15">404</p>
      <h1 className="mt-3 font-display text-2xl font-semibold text-forest">This path leads nowhere</h1>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-forest/60">
        The page you were looking for does not exist. Head back and assess a place, or ask
        TerraGuide what you need.
      </p>
      <div className="mt-6 flex gap-2">
        <Link href="/" className="rounded-xl bg-forest px-4 py-2.5 text-sm font-semibold text-offwhite hover:bg-forest-700">
          Assess a place
        </Link>
        <Link href="/guide" className="rounded-xl border border-forest/20 px-4 py-2.5 text-sm font-semibold text-forest hover:bg-forest/5">
          TerraGuide
        </Link>
      </div>
    </div>
  );
}
