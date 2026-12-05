import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { LocationSearch } from "./LocationSearch";

const results = [
  { display_name: "Lagos, Nigeria", name: "Lagos", latitude: 6.45, longitude: 3.39, type: "Town", category: "place", in_nigeria: true, source: "geonames", state: "Lagos State", population: 15388000 },
  { display_name: "Lagos State, Nigeria", name: "Lagos State", latitude: 6.5, longitude: 3.4, type: "State", category: "boundary", in_nigeria: true, source: "geonames", state: "Lagos State" },
];

vi.mock("@/lib/api", () => ({
  api: { get: vi.fn(async () => results) },
}));

describe("LocationSearch", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows local suggestions with state context", async () => {
    render(<LocationSearch onPick={() => {}} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "Lagos" } });
    await waitFor(() => expect(screen.getByText("Lagos")).toBeInTheDocument());
    expect(screen.getByText(/Lagos State · Town/)).toBeInTheDocument();
  });

  it("picks the top result on Enter without arrowing first", async () => {
    const onPick = vi.fn();
    render(<LocationSearch onPick={onPick} />);
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "Lagos" } });
    await waitFor(() => expect(screen.getByText("Lagos")).toBeInTheDocument());
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onPick).toHaveBeenCalledWith({ latitude: 6.45, longitude: 3.39, label: "Lagos" });
  });

  it("does not search a single character", async () => {
    const { api } = await import("@/lib/api");
    render(<LocationSearch onPick={() => {}} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "L" } });
    await new Promise((r) => setTimeout(r, 250));
    expect(api.get).not.toHaveBeenCalled();
  });
});
