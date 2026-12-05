"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Hero background: a looping render of the planet limb at sunrise.
 *
 * Behaviour that matters more than the art:
 *  - the poster frame paints immediately, so there is never an empty hero while 1 MB downloads;
 *  - `prefers-reduced-motion` gets the poster only - no video element is even mounted;
 *  - the clip pauses when scrolled out of view or when the tab is hidden, so a background
 *    decoration does not burn battery in a background tab;
 *  - if the video element cannot play (unsupported codec, blocked autoplay), the poster stays;
 *    nothing throws and the headline is unaffected.
 */
export function HeroBackdrop({
  poster = "/hero/terrapulse-hero-poster.jpg",
  mp4 = "/hero/terrapulse-hero.mp4",
  webm = "/hero/terrapulse-hero.webm",
}: {
  poster?: string;
  mp4?: string;
  webm?: string;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [reduced, setReduced] = useState(true); // assume reduced until told otherwise
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const apply = () => setReduced(mq.matches);
    apply();
    mq.addEventListener?.("change", apply);
    return () => mq.removeEventListener?.("change", apply);
  }, []);

  // Pause off-screen / hidden tab.
  useEffect(() => {
    const v = videoRef.current;
    const wrap = wrapRef.current;
    if (!v || !wrap || reduced) return;

    const sync = () => {
      const hidden = document.visibilityState === "hidden";
      if (hidden) {
        v.pause();
      } else if (visible.current) {
        void v.play().catch(() => undefined);
      }
    };
    const visible = { current: true };

    const io = new IntersectionObserver(
      ([entry]) => {
        visible.current = entry.isIntersecting;
        if (entry.isIntersecting && document.visibilityState !== "hidden") {
          void v.play().catch(() => undefined);
        } else {
          v.pause();
        }
      },
      { threshold: 0.05 },
    );
    io.observe(wrap);
    document.addEventListener("visibilitychange", sync);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
    };
  }, [reduced]);

  return (
    <div ref={wrapRef} aria-hidden className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      {/* Poster is a background image, not a <video poster>, so it also covers the
          reduced-motion case with no media element at all. */}
      <div
        className="absolute inset-0 bg-cover bg-center bg-no-repeat"
        style={{ backgroundImage: `url(${poster})` }}
      />
      {!reduced && (
        <video
          ref={videoRef}
          className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-700 ${
            ready ? "opacity-100" : "opacity-0"
          }`}
          autoPlay
          muted
          loop
          playsInline
          preload="auto"
          onCanPlay={() => setReady(true)}
          onError={() => setReady(false)}
        >
          <source src={webm} type="video/webm" />
          <source src={mp4} type="video/mp4" />
        </video>
      )}
      {/* Legibility scrim: darkens the left column under the headline and the bottom edge,
          while leaving the lit limb on the right untouched. */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(90deg, rgba(6,20,22,0.86) 0%, rgba(6,20,22,0.62) 34%, rgba(6,20,22,0.12) 62%, rgba(6,20,22,0) 82%)," +
            "linear-gradient(180deg, rgba(6,20,22,0.55) 0%, rgba(6,20,22,0) 22%, rgba(6,20,22,0) 84%, rgba(6,20,22,0.72) 100%)",
        }}
      />
    </div>
  );
}
