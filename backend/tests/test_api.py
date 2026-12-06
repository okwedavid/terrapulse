"""API contract tests. Network-dependent endpoints are skipped when offline."""
from __future__ import annotations

import pytest


class TestSystem:
    def test_health(self, client):
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_ready_reports_model_presence(self, client):
        r = client.get("/api/v1/ready")
        assert r.status_code in (200, 503)
        body = r.json()
        assert "database" in body["checks"]
        assert body["checks"]["database"]["database"] == "up"

    def test_info_lists_capabilities(self, client):
        r = client.get("/api/v1/info")
        assert r.status_code == 200
        assert "features" in r.json()

    def test_root_notice_present(self, client):
        r = client.get("/")
        assert "not an official" in r.json()["notice"].lower()

    def test_correlation_id_header(self, client):
        r = client.get("/api/v1/health")
        assert r.headers.get("X-Correlation-ID")

    def test_security_headers(self, client):
        r = client.get("/api/v1/health")
        assert r.headers.get("X-Content-Type-Options") == "nosniff"

    def test_openapi_schema_valid(self, client):
        spec = client.get("/openapi.json").json()
        assert spec["openapi"].startswith("3.")
        assert len(spec["paths"]) > 30


class TestProvenance:
    def test_every_source_has_licence_and_attribution(self, client):
        r = client.get("/api/v1/provenance/sources")
        assert r.status_code == 200
        for s in r.json()["sources"]:
            assert s["licence"] and s["attribution"], f"{s['id']} missing provenance"
            assert s["commercial_use"], f"{s['id']} missing commercial-use status"

    def test_commercial_blockers_are_reported(self, client):
        r = client.get("/api/v1/provenance/sources")
        blockers = r.json()["commercial_blockers"]
        # Open-Meteo's free tier is non-commercial; that must be surfaced, not buried
        assert any(b["id"].startswith("open_meteo") for b in blockers)

    def test_unknown_source_404(self, client):
        assert client.get("/api/v1/provenance/sources/nope").status_code == 404


class TestValidation:
    @pytest.mark.parametrize("lat,lon", [(91, 0), (0, 181), (-91, 0), (0, -181)])
    def test_out_of_range_coordinates_rejected(self, client, lat, lon):
        r = client.get(f"/api/v1/assess/quick?lat={lat}&lon={lon}")
        assert r.status_code == 422

    def test_scenario_rejects_absurd_rainfall(self, client):
        r = client.post("/api/v1/scenarios/simulate", json={
            "latitude": 5, "longitude": 6, "rainfall_intensity_mm_h": 9999,
            "duration_h": 1, "antecedent_saturation": 0.5})
        assert r.status_code == 422

    def test_scenario_rejects_bad_saturation(self, client):
        r = client.post("/api/v1/scenarios/simulate", json={
            "latitude": 5, "longitude": 6, "rainfall_intensity_mm_h": 10,
            "duration_h": 1, "antecedent_saturation": 3})
        assert r.status_code == 422

    def test_community_rejects_unknown_category(self, client):
        r = client.post("/api/v1/community/reports", data={
            "category": "alien_landing", "description": "x" * 20,
            "latitude": 5, "longitude": 6})
        assert r.status_code == 422

    def test_community_rejects_short_description(self, client):
        r = client.post("/api/v1/community/reports", data={
            "category": "flood", "description": "short", "latitude": 5, "longitude": 6})
        assert r.status_code == 422

    def test_community_rejects_future_observation(self, client):
        r = client.post("/api/v1/community/reports", data={
            "category": "flood", "description": "Water everywhere on the road today.",
            "latitude": 5, "longitude": 6, "observed_at": "2099-01-01T00:00:00Z"})
        assert r.status_code == 422


class TestCommunityWorkflow:
    def test_submission_is_unverified_by_default(self, client):
        r = client.post("/api/v1/community/reports", data={
            "category": "blocked_drainage",
            "description": "Drain blocked by refuse for over a week now.",
            "latitude": 4.7970, "longitude": 6.9850})
        assert r.status_code == 201
        body = r.json()
        assert body["status"] == "unverified"
        assert body["label"] == "UNVERIFIED COMMUNITY REPORT"
        assert body["is_verified"] is False

    def test_unverified_reports_not_in_public_default_feed(self, client):
        client.post("/api/v1/community/reports", data={
            "category": "flood", "description": "Water rising near the junction right now.",
            "latitude": 4.70, "longitude": 6.90})
        r = client.get("/api/v1/community/reports")
        assert r.status_code == 200
        assert all(i["status"] == "verified" for i in r.json()["items"])

    def test_duplicate_detection_flags_nearby_same_category(self, client):
        first = client.post("/api/v1/community/reports", data={
            "category": "flood", "description": "Flooding on the main road near the school.",
            "latitude": 5.1000, "longitude": 6.1000})
        assert first.status_code == 201
        second = client.post("/api/v1/community/reports", data={
            "category": "flood", "description": "Water on the same road by the school gate.",
            "latitude": 5.1005, "longitude": 6.1003})
        assert second.status_code == 201
        assert second.json()["possible_duplicate_of"] == first.json()["id"]

    def test_moderation_transitions(self, client, admin_token):
        created = client.post("/api/v1/community/reports", data={
            "category": "erosion", "description": "Gully widening after the last storm.",
            "latitude": 5.5, "longitude": 5.8}).json()
        r = client.post(f"/api/v1/community/reports/{created['id']}/review",
                        headers={"Authorization": f"Bearer {admin_token}"},
                        # a verdict now has to say *how* it was checked; "Confirmed on site."
                        # with no method was the rubber stamp this contract forbids.
                        json={"decision": "verified", "method": "field_visit",
                              "rationale": "Confirmed on site."})
        assert r.status_code == 200
        assert r.json()["status"] == "verified"
        assert r.json()["is_verified"] is True

    def test_geojson_export_shape(self, client, admin_token):
        created = client.post("/api/v1/community/reports", data={
            "category": "waterlogging", "description": "Field under water for three days.",
            "latitude": 7.73, "longitude": 8.53}).json()
        client.post(f"/api/v1/community/reports/{created['id']}/review",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    json={"decision": "verified", "method": "satellite_check",
                          "rationale": "Radar surface water over this field on the 3rd."})
        r = client.get("/api/v1/community/reports/geojson")
        assert r.json()["type"] == "FeatureCollection"
        assert r.json()["features"][0]["geometry"]["type"] == "Point"

    def test_photo_upload_rejects_non_image(self, client):
        r = client.post("/api/v1/community/reports",
                        data={"category": "flood", "description": "Water on the road again today.",
                              "latitude": 5, "longitude": 6},
                        files={"photo": ("evil.jpg", b"<script>alert(1)</script>", "image/jpeg")})
        assert r.status_code == 422
        assert "not a readable image" in r.text


class TestReports:
    def test_pdf_generation_returns_valid_pdf(self, client, user_token):
        r = client.post("/api/v1/reports/generate",
                        headers={"Authorization": f"Bearer {user_token}"},
                        json={"latitude": 4.777, "longitude": 6.998, "save": False})
        if r.status_code == 503:
            pytest.skip("requires live providers for the assessment")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert r.content[:4] == b"%PDF"
        assert r.headers.get("X-TerraPulse-Checksum")


class TestLocations:
    def test_crud_and_ownership(self, client, user_token):
        h = {"Authorization": f"Bearer {user_token}"}
        created = client.post("/api/v1/locations", headers=h,
                              json={"name": "Home", "latitude": 4.8, "longitude": 7.0}).json()
        assert client.get("/api/v1/locations", headers=h).json()[0]["name"] == "Home"
        updated = client.patch(f"/api/v1/locations/{created['id']}", headers=h,
                               json={"name": "Home (renamed)"})
        assert updated.json()["name"] == "Home (renamed)"
        assert client.delete(f"/api/v1/locations/{created['id']}", headers=h).status_code == 204
        assert client.get("/api/v1/locations", headers=h).json() == []

    def test_duplicate_location_name_conflict(self, client, user_token):
        h = {"Authorization": f"Bearer {user_token}"}
        payload = {"name": "Farm", "latitude": 7.7, "longitude": 8.5}
        assert client.post("/api/v1/locations", headers=h, json=payload).status_code == 201
        assert client.post("/api/v1/locations", headers=h, json=payload).status_code == 409

    def test_location_geojson_export(self, client, user_token):
        h = {"Authorization": f"Bearer {user_token}"}
        created = client.post("/api/v1/locations", headers=h,
                              json={"name": "Shop", "latitude": 5.5, "longitude": 5.7}).json()
        r = client.get(f"/api/v1/locations/{created['id']}/export", headers=h)
        assert r.json()["type"] == "Feature"
        assert r.json()["geometry"]["coordinates"] == [5.7, 5.5]
