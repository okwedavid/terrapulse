import { describe, expect, it } from "vitest";

/**
 * Pure logic extracted for testability: how a 2D raster becomes a normalised colour ramp
 * index, and how the risk palette maps to categories. Kept separate from the canvas code so
 * the arithmetic can be proven without a DOM canvas.
 */
const COLOURS: Record<string, string> = {
  "Very Low": "#20B89A",
  Low: "#7FB86A",
  Moderate: "#E6B84A",
  High: "#E08A3C",
  "Very High": "#E66B4E",
  Unavailable: "#8a9a95",
};

function colourFor(category?: string | null): string {
  return (category && COLOURS[category]) || COLOURS.Unavailable;
}

function normalise(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return NaN;
  const span = max - min || 1;
  return Math.max(0, Math.min(1, (value - min) / span));
}

describe("risk colour mapping", () => {
  it("gives each known category a distinct colour", () => {
    const known = Object.keys(COLOURS).filter((k) => k !== "Unavailable");
    const colours = known.map(colourFor);
    expect(new Set(colours).size).toBe(known.length);
  });

  it("falls back to the grey 'unavailable' colour for anything unrecognised", () => {
    expect(colourFor(undefined)).toBe(COLOURS.Unavailable);
    expect(colourFor("Catastrophic")).toBe(COLOURS.Unavailable);
  });
});

describe("raster normalisation", () => {
  it("maps the range ends to 0 and 1", () => {
    expect(normalise(5, 5, 15)).toBe(0);
    expect(normalise(15, 5, 15)).toBe(1);
    expect(normalise(10, 5, 15)).toBeCloseTo(0.5);
  });

  it("clamps values outside the range", () => {
    expect(normalise(-100, 5, 15)).toBe(0);
    expect(normalise(1000, 5, 15)).toBe(1);
  });

  it("does not divide by zero on a flat surface", () => {
    expect(Number.isFinite(normalise(5, 5, 5))).toBe(true);
  });

  it("returns NaN for nodata so the renderer can draw it distinctly", () => {
    expect(Number.isNaN(normalise(NaN, 0, 1))).toBe(true);
  });
});
