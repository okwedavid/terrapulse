"""Moderation and role permissions.

The point of these tests is not that a moderator can verify a report - it is that the system
refuses the shortcuts: no rubber-stamp verification, no reviewing your own submission, no
moderator minting moderators, and no way to lock the owner out.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import CommunityReport, User


@pytest.fixture()
def make_user(db):
    def _make(email: str, role: str = "public", *, active: bool = True) -> User:
        u = User(email=email, password_hash=hash_password("Password123!"),
                 display_name=email.split("@")[0], role=role, is_active=active, is_verified=True)
        db.add(u)
        db.commit()
        return u

    return _make


@pytest.fixture()
def auth_headers(client):
    def _login(email: str, password: str = "Password123!") -> dict:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _login


@pytest.fixture()
def submitted_report(client):
    def _submit(headers: dict | None = None, category: str = "flood") -> dict:
        r = client.post("/api/v1/community/reports",
                        data={"category": category,
                              "description": "Water covering the road outside my house, knee deep.",
                              "latitude": "4.7770", "longitude": "6.9980"},
                        headers=headers or {})
        assert r.status_code == 201, r.text
        return r.json()

    return _submit


class TestCapabilities:
    def test_public_user_cannot_moderate(self, client, make_user, auth_headers):
        make_user("pleb@example.com")
        h = auth_headers("pleb@example.com")
        assert client.get("/api/v1/admin/me", headers=h).json()["can_moderate"] is False
        assert client.get("/api/v1/community/moderation/queue", headers=h).status_code == 403

    def test_admin_can_moderate_but_not_manage_users(self, client, make_user, auth_headers):
        make_user("mod@example.com", "admin")
        h = auth_headers("mod@example.com")
        caps = client.get("/api/v1/admin/me", headers=h).json()
        assert caps["can_moderate"] is True and caps["can_manage_users"] is False
        assert client.get("/api/v1/community/moderation/queue", headers=h).status_code == 200
        assert client.get("/api/v1/admin/users", headers=h).status_code == 403

    def test_super_admin_can_do_both(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        h = auth_headers("owner@example.com")
        caps = client.get("/api/v1/admin/me", headers=h).json()
        assert caps["can_moderate"] is True and caps["can_manage_users"] is True
        assert client.get("/api/v1/admin/users", headers=h).status_code == 200


class TestReviewRules:
    def test_submission_starts_unverified_and_off_the_public_map(self, client, submitted_report):
        body = submitted_report()
        assert body["status"] == "unverified"
        assert body["label"] == "UNVERIFIED COMMUNITY REPORT"
        public = client.get("/api/v1/community/reports").json()
        assert all(i["status"] == "verified" for i in public["items"])

    def test_it_lands_in_the_moderation_queue(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        report = submitted_report()
        q = client.get("/api/v1/community/moderation/queue",
                       headers=auth_headers("mod@example.com")).json()
        assert q["total"] >= 1
        assert report["id"] in [i["id"] for i in q["items"]]
        assert q["items"][0]["age_hours"] is not None

    def test_verify_requires_a_method_and_rationale(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        report = submitted_report()
        h = auth_headers("mod@example.com")
        url = f"/api/v1/community/reports/{report['id']}/review"
        assert client.post(url, json={"decision": "verified"}, headers=h).status_code == 422
        assert client.post(url, json={"decision": "verified", "method": "satellite_check"},
                           headers=h).status_code == 422
        ok = client.post(url, json={"decision": "verified", "method": "satellite_check",
                                    "rationale": "Sentinel-1 pass 2026-12-03 shows standing water."},
                         headers=h)
        assert ok.status_code == 200, ok.text
        assert ok.json()["status"] == "verified"
        assert ok.json()["verification_method"] == "satellite_check"
        assert ok.json()["is_verified"] is True

    def test_rejection_requires_a_reason(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        report = submitted_report()
        h = auth_headers("mod@example.com")
        url = f"/api/v1/community/reports/{report['id']}/review"
        assert client.post(url, json={"decision": "rejected"}, headers=h).status_code == 422
        r = client.post(url, json={"decision": "rejected",
                                   "rationale": "Photos show a different street; coordinates wrong."},
                        headers=h)
        assert r.status_code == 200 and r.json()["status"] == "rejected"

    def test_moderator_cannot_review_their_own_report(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        h = auth_headers("mod@example.com")
        report = submitted_report(headers=h)
        r = client.post(f"/api/v1/community/reports/{report['id']}/review",
                        json={"decision": "verified", "method": "field_visit",
                              "rationale": "I was there."}, headers=h)
        assert r.status_code == 409

    def test_verified_report_becomes_visible_and_carries_the_label(self, client, make_user,
                                                                   auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        h = auth_headers("mod@example.com")
        report = submitted_report()
        client.post(f"/api/v1/community/reports/{report['id']}/review",
                    json={"decision": "verified", "method": "cross_reference",
                          "rationale": "Matches NiMet daily rainfall for the area."}, headers=h)
        public = client.get("/api/v1/community/reports").json()
        mine = [i for i in public["items"] if i["id"] == report["id"]]
        assert mine and mine[0]["is_verified"] is True
        assert mine[0]["label"] == "VERIFIED"

    def test_queue_health_reports_the_backlog(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        submitted_report()
        stats = client.get("/api/v1/community/moderation/stats",
                           headers=auth_headers("mod@example.com")).json()
        assert stats["pending"] >= 1
        assert set(stats) >= {"pending", "verified", "rejected", "duplicate", "oldest_pending_hours"}

    def test_reviewer_ledger_attributes_decisions(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        h = auth_headers("mod@example.com")
        report = submitted_report()
        client.post(f"/api/v1/community/reports/{report['id']}/review",
                    json={"decision": "verified", "method": "photo",
                          "rationale": "Reporter photo shows the flooded junction."}, headers=h)
        ledger = client.get("/api/v1/community/moderation/reviewers", headers=h).json()
        assert ledger["reviewers"] and ledger["reviewers"][0]["verified"] >= 1

    def test_photo_is_moderator_only(self, client, make_user, auth_headers, submitted_report):
        make_user("mod@example.com", "admin")
        report = submitted_report()
        # anonymous callers get 401 (not authenticated), never the file
        assert client.get(f"/api/v1/community/reports/{report['id']}/photo").status_code == 401
        assert client.get(f"/api/v1/community/reports/{report['id']}/photo",
                          headers=auth_headers("mod@example.com")).status_code == 404


class TestRoleManagement:
    def test_super_admin_promotes_a_moderator(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        target = make_user("helper@example.com")
        r = client.patch(f"/api/v1/admin/users/{target.id}/role", json={"role": "admin"},
                         headers=auth_headers("owner@example.com"))
        assert r.status_code == 200, r.text
        assert r.json()["changed"] is True and r.json()["user"]["role"] == "admin"
        # and the new moderator can immediately work the queue
        assert client.get("/api/v1/community/moderation/queue",
                          headers=auth_headers("helper@example.com")).status_code == 200

    def test_admin_cannot_promote_anyone(self, client, make_user, auth_headers):
        make_user("mod@example.com", "admin")
        target = make_user("other@example.com")
        r = client.patch(f"/api/v1/admin/users/{target.id}/role", json={"role": "admin"},
                         headers=auth_headers("mod@example.com"))
        assert r.status_code == 403

    def test_role_cannot_be_escalated_to_super_admin_via_api(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        target = make_user("greedy@example.com")
        r = client.patch(f"/api/v1/admin/users/{target.id}/role", json={"role": "super_admin"},
                         headers=auth_headers("owner@example.com"))
        assert r.status_code == 422

    def test_owner_cannot_demote_themselves(self, client, make_user, auth_headers):
        owner = make_user("owner@example.com", "super_admin")
        r = client.patch(f"/api/v1/admin/users/{owner.id}/role", json={"role": "public"},
                         headers=auth_headers("owner@example.com"))
        assert r.status_code == 409

    def test_owner_account_is_immune_to_api_changes(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        other_owner = make_user("owner2@example.com", "super_admin")
        r = client.patch(f"/api/v1/admin/users/{other_owner.id}/role", json={"role": "public"},
                         headers=auth_headers("owner@example.com"))
        assert r.status_code == 409

    def test_disabling_an_account_blocks_login(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        target = make_user("spam@example.com")
        h = auth_headers("owner@example.com")
        assert client.patch(f"/api/v1/admin/users/{target.id}/active?active=false",
                            headers=h).status_code == 200
        r = client.post("/api/v1/auth/login",
                        json={"email": "spam@example.com", "password": "Password123!"})
        assert r.status_code == 403

    def test_role_change_is_audited(self, client, make_user, auth_headers, db):
        make_user("owner@example.com", "super_admin")
        target = make_user("helper@example.com")
        client.patch(f"/api/v1/admin/users/{target.id}/role", json={"role": "admin"},
                     headers=auth_headers("owner@example.com"))
        log = client.get("/api/v1/admin/audit", headers=auth_headers("owner@example.com")).json()
        actions = [i["action"] for i in log["items"]]
        assert "admin.user.role_change" in actions

    def test_user_search_filters_by_role(self, client, make_user, auth_headers):
        make_user("owner@example.com", "super_admin")
        make_user("mod@example.com", "admin")
        h = auth_headers("owner@example.com")
        body = client.get("/api/v1/admin/users?role=admin", headers=h).json()
        assert [u["email"] for u in body["items"]] == ["mod@example.com"]
        assert client.get("/api/v1/admin/users?q=nomatch", headers=h).json()["total"] == 0


class TestSeedOwner:
    def test_seed_creates_and_repairs_the_owner(self, db, monkeypatch):
        from app.config import get_settings
        from ml.seed import seed

        settings = get_settings()
        monkeypatch.setattr(settings, "super_admin_email", "owner@example.com", raising=False)
        monkeypatch.setattr(settings, "super_admin_password", "OwnerPass123", raising=False)
        monkeypatch.setattr(settings, "admin_email", None, raising=False)
        monkeypatch.setattr(settings, "admin_password", None, raising=False)

        seed(db, allow_demo=False)
        owner = db.execute(select(User).where(User.email == "owner@example.com")).scalar_one()
        assert owner.role == "super_admin" and owner.is_verified and owner.is_active

        # a hand-edited role is repaired on the next boot
        owner.role = "public"
        db.commit()
        seed(db, allow_demo=False)
        db.refresh(owner)
        assert owner.role == "super_admin"

    def test_report_review_rows_are_written(self, client, make_user, auth_headers, submitted_report, db):
        make_user("mod@example.com", "admin")
        h = auth_headers("mod@example.com")
        report = submitted_report()
        client.post(f"/api/v1/community/reports/{report['id']}/review",
                    json={"decision": "duplicate", "rationale": "Same junction, reported twice."},
                    headers=h)
        rec = db.get(CommunityReport, report["id"])
        assert rec.status == "duplicate" and rec.reviewed_at is not None
        assert len(rec.reviews) == 1 and rec.reviews[0].decision == "duplicate"
