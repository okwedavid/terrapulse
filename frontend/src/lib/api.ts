/**
 * API client. All calls go through the same-origin /api/proxy rewrite, so the browser
 * never needs CORS exceptions and no credential ever appears in a client bundle.
 */
export const API_BASE = "/api/proxy/v1";

export type ApiError = { status: number; message: string; detail?: unknown };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let detail: unknown;
    try {
      const body = await res.json();
      message = body?.detail || body?.message || message;
      detail = body?.detail;
      if (Array.isArray(detail)) {
        message = detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ") || message;
      }
    } catch {
      /* non-JSON error body */
    }
    throw { status: res.status, message, detail } satisfies ApiError;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string, token?: string) =>
    request<T>(path, token ? { headers: { Authorization: `Bearer ${token}` } } : undefined),
  post: <T>(path: string, body?: unknown, token?: string) =>
    request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
      ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
    }),
  patch: <T>(path: string, body: unknown, token?: string) =>
    request<T>(path, {
      method: "PATCH",
      body: JSON.stringify(body),
      ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
    }),
  del: <T>(path: string, token?: string) =>
    request<T>(path, { method: "DELETE", ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}) }),
};

/* ------------------------------- types ------------------------------- */

export type Indicator = {
  key: string;
  label: string;
  value: unknown;
  unit: string | null;
  kind: "observed" | "reanalysis" | "forecast" | "predicted" | "simulated" | "reported";
  status: "ok" | "unavailable" | "degraded";
  source: string;
  provenance: { source_id: string; source_name: string; licence: string; attribution: string };
  detail?: Record<string, unknown>;
  error?: string;
};

export type Susceptibility = {
  probability: number;
  risk_category: string;
  regional_percentile: number | null;
  features: Record<string, number>;
  feature_contributions: {
    feature: string;
    value: number;
    reference_median: number;
    contribution: number;
    importance: number;
    method: string;
  }[];
  model_id: string;
  threshold: number;
  category_meaning?: string;
  notes: string[];
};

export type Assessment = {
  location: { latitude: number; longitude: number };
  assessed_at: string;
  duration_ms: number;
  data_mode: string;
  demonstration: boolean;
  susceptibility: { status: string; result?: Susceptibility; error?: string };
  indicators: Indicator[];
  nowcast: {
    value: number | null;
    label: string | null;
    guidance?: string;
    components: { component: string; raw: number; normalised: number; weight: number }[];
    note?: string;
    reason?: string;
  };
  data_quality: {
    indicators_ok: number;
    indicators_unavailable: number;
    indicators_degraded: number;
    unavailable: { key: string; source: string; error: string }[];
    degraded: { key: string; source: string; note: string }[];
  };
  definitions?: Record<string, string>;
  disclaimer: string;
  cached?: boolean;
};

export type GeocodeResult = {
  display_name: string | null;
  name: string | null;
  latitude: number;
  longitude: number;
  type: string | null;
  category: string | null;
  in_nigeria: boolean;
  source: string;
  /** Extra detail the offline gazetteer supplies; absent on remote geocoder results. */
  state?: string | null;
  population?: number | null;
  elevation_m?: number | null;
  distance_km?: number | null;
  score?: number | null;
};

export type SavedLocation = {
  id: string;
  name: string;
  kind: string;
  latitude: number;
  longitude: number;
  admin_area: string | null;
  notes: string | null;
  alert_enabled: boolean;
  created_at: string;
};

export type CommunityReport = {
  id: string;
  category: string;
  description: string;
  latitude: number;
  longitude: number;
  observed_at: string;
  status: string;
  verification_note: string | null;
  has_photo: boolean;
  label: string;
  is_verified: boolean;
  created_at: string;
};

export type ScenarioResult = {
  inputs: {
    rainfall_intensity_mm_h: number;
    duration_h: number;
    total_rainfall_mm: number;
    antecedent_saturation: number;
    drainage_capacity_mm_h: number;
    landcover_class: number;
    soil_group: string | null;
    soil_group_source: string;
    slope_deg: number;
    hand_m: number;
    rel_elev_m: number;
  };
  intermediate: {
    curve_number: number;
    runoff_mm: number;
    runoff_coefficient: number;
    retention_factor: number;
    drainage_loss_mm: number;
  };
  result: { ponding_depth_mm: number; ponding_depth_cm: number; band: string; meaning: string };
  engine: string;
  is_hypothetical: boolean;
  context: {
    landcover_class: number;
    landcover_label: string;
    landcover_source?: string;
    soil_group: string | null;
    soil_note: string;
    slope_deg: number;
    hand_m: number;
    rel_elev_m: number;
  };
  location?: { latitude: number; longitude: number };
  kind?: string;
  data_mode?: string;
  caveats: string[];
  scenario_id?: string;
};

export type TerrainLayers = {
  bounds: number[];
  shape: number[];
  summary: Record<string, Record<string, number>>;
  layers: Record<string, { values: number[][]; nodata?: number }>;
  provenance: { source_id: string; licence: string; attribution: string; note: string };
};

export type SourceSpec = {
  id: string;
  name: string;
  provider: string;
  category: string;
  licence: string;
  attribution: string;
  commercial_use: string;
  spatial_resolution: string | null;
  temporal_resolution: string | null;
  limitations: string | null;
  docs_url: string | null;
};
