/**
 * TerraPulse logo: a contour ring broken by a pulse line — earth observation crossed with
 * a signal. Drawn as inline SVG so it renders with no network and stays crisp at any size.
 */
export function Logo({ size = 36, className = "" }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      role="img"
      aria-label="TerraPulse logo"
      className={className}
    >
      <defs>
        <linearGradient id="tp-jade" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#3ED3B4" />
          <stop offset="100%" stopColor="#20B89A" />
        </linearGradient>
        <linearGradient id="tp-amber" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0%" stopColor="#E6B84A" />
          <stop offset="100%" stopColor="#F0C86A" />
        </linearGradient>
      </defs>
      {/* outer contour ring */}
      <circle cx="24" cy="24" r="20" fill="none" stroke="url(#tp-jade)" strokeWidth="2.5" strokeDasharray="94 32" strokeLinecap="round" transform="rotate(-38 24 24)" />
      {/* inner topographic contour */}
      <ellipse cx="24" cy="24" rx="13" ry="11" fill="none" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.6" transform="rotate(-24 24 24)" />
      <ellipse cx="24" cy="24" rx="7.5" ry="6" fill="none" stroke="currentColor" strokeOpacity="0.55" strokeWidth="1.6" transform="rotate(-24 24 24)" />
      {/* pulse trace */}
      <path d="M8 26 h6 l3.5-8 4 14 3.5-9 2.5 3 h12" fill="none" stroke="url(#tp-amber)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Wordmark({ light = false }: { light?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <Logo size={30} className={light ? "text-offwhite" : "text-forest"} />
      <span
        className={`font-display text-[19px] font-semibold tracking-[-0.02em] ${
          light ? "text-offwhite" : "text-forest"
        }`}
      >
        Terra<span className="text-jade">Pulse</span>
      </span>
    </span>
  );
}
