import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { RiskBadge, KindChip, Stat, ProgressBar, DemoBanner } from "./ui";

describe("RiskBadge", () => {
  it("renders the category verbatim", () => {
    render(<RiskBadge category="Very High" />);
    expect(screen.getByText("Very High")).toBeInTheDocument();
  });

  it("falls back to Unavailable for an unknown category instead of rendering broken text", () => {
    render(<RiskBadge category={"Bogus" as unknown as string} />);
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
  });

  it("handles null without crashing", () => {
    render(<RiskBadge category={null} />);
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
  });
});

describe("KindChip", () => {
  it("spells out 'Model prediction' so a prediction is never mistaken for an observation", () => {
    render(<KindChip kind="predicted" />);
    expect(screen.getByText("Model prediction")).toBeInTheDocument();
  });

  it("labels simulated output as hypothetical", () => {
    render(<KindChip kind="simulated" />);
    expect(screen.getByText("Hypothetical")).toBeInTheDocument();
  });

  it("labels community data as reported", () => {
    render(<KindChip kind="reported" />);
    expect(screen.getByText("Community report")).toBeInTheDocument();
  });
});

describe("Stat", () => {
  it("never renders a value for an unavailable indicator", () => {
    render(<Stat label="Soil texture" value="42" unit="%" status="unavailable" hint="No coverage" />);
    expect(screen.queryByText("42")).not.toBeInTheDocument();
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
    expect(screen.getByText("No coverage")).toBeInTheDocument();
  });

  it("renders value and unit when available", () => {
    render(<Stat label="Rainfall" value="12.4" unit="mm" />);
    expect(screen.getByText("12.4")).toBeInTheDocument();
    expect(screen.getByText("mm")).toBeInTheDocument();
  });
});

describe("ProgressBar", () => {
  it("clamps out-of-range values rather than overflowing the track", () => {
    const { container } = render(<ProgressBar value={4.2} />);
    const fill = container.querySelector(".rounded-full.transition-\\[width\\]") as HTMLElement;
    expect(fill.style.width).toBe("100%");
  });

  it("clamps negative values to zero", () => {
    const { container } = render(<ProgressBar value={-1} />);
    const fill = container.querySelector(".rounded-full.transition-\\[width\\]") as HTMLElement;
    expect(fill.style.width).toBe("0%");
  });
});

describe("DemoBanner", () => {
  it("is hidden for real data", () => {
    const { container } = render(<DemoBanner mode="real" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is prominent for demonstration data", () => {
    render(<DemoBanner mode="demo" />);
    expect(screen.getByText(/DEMONSTRATION DATA/)).toBeInTheDocument();
  });
});
