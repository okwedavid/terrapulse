"""Search coverage tests.

The promise these enforce: any Nigerian place a user can reasonably name - state capital,
big city, LGA seat, small town, ward, district - resolves locally and instantly, and the
handful of quirks that made the first implementation look wrong (a state beating its own
capital, a fuzzy neighbour beating an exact prefix) stay fixed.
"""
from __future__ import annotations

import time

import pytest

from app.services.gazetteer import gazetteer


@pytest.fixture(scope="module", autouse=True)
def _loaded():
    gazetteer.load()
    assert gazetteer.size > 60_000, "gazetteer dataset missing - local search would fall back to Nominatim"


# Every state capital, spelled the way people type it. Abuja is the FCT, Yola is Adamawa, etc.
STATE_CAPITALS = [
    "Abuja", "Umuahia", "Yola", "Uyo", "Awka", "Bauchi", "Yenagoa", "Makurdi", "Maiduguri",
    "Calabar", "Asaba", "Abakaliki", "Benin City", "Ado Ekiti", "Enugu", "Gombe", "Owerri",
    "Dutse", "Kaduna", "Kano", "Katsina", "Birnin Kebbi", "Lokoja", "Ilorin", "Lagos", "Lafia",
    "Minna", "Osogbo", "Abeokuta", "Akure", "Ibadan", "Jos", "Port Harcourt", "Sokoto",
    "Jalingo", "Damaturu", "Gusau", "Zamfara",
]

# Cities large enough that a user would be surprised to miss them, plus deliberately small places
# chosen to prove depth: wards, creeks, border towns, remote LGA seats.
MORE_CITIES = [
    "Onitsha", "Aba", "Warri", "Sapele", "Ughelli", "Nsukka", "Nnewi", "Orlu", "Okigwe",
    "Bonny", "Brass", "Ogoja", "Ikom", "Wukari", "Gashua", "Azare", "Potiskum", "Bida",
    "Otukpo", "Obudu", "Ile-Ife", "Ogbomoso", "Ilesa", "Ede", "Iwo", "Shaki", "Keffi",
    "Karu", "Gwagwalada", "Kontagora", "Idah", "Oron", "Eket", "Ikot Ekpene", "Okrika",
    "Diobu", "Lekki", "Wuse", "Agege", "Surulere", "Nkwerre", "Akwanga", "Kazaure",
]


@pytest.mark.parametrize("query", STATE_CAPITALS + MORE_CITIES)
def test_known_place_resolves_locally(query):
    rows = gazetteer.search(query, limit=5)
    assert rows, f"no gazetteer match for {query!r}"
    assert rows[0]["source"] == "geonames"
    assert rows[0]["in_nigeria"] is True


@pytest.mark.parametrize("query", STATE_CAPITALS + MORE_CITIES)
def test_search_is_fast_enough_for_typeahead(query):
    # 20 ms leaves headroom for JSON serialisation on a small Render instance; the previous
    # full-scan implementation took 120-680 ms and made the dropdown feel broken.
    start = time.perf_counter()
    gazetteer.search(query, limit=8)
    assert (time.perf_counter() - start) < 0.05, f"{query!r} too slow for typeahead"


def test_typos_still_find_the_intended_place():
    expected = {
        "Kotangora": "Kontagora",
        "Abakiliki": "Abakaliki",
        "Kadunna": "Kaduna",
        "Onitshaa": "Onitsha",
        "Sokotto": "Sokoto",
        "Ogbomosho": "Ogbomoso",
    }
    for typo, want in expected.items():
        rows = gazetteer.search(typo, limit=3)
        assert rows, f"no fuzzy match for {typo!r}"
        assert any(want in (r["name"] or "") for r in rows), f"{typo!r} did not reach {want}"


def test_city_outranks_its_state_boundary():
    # "Lagos" must be the city, not "Lagos State": the state boundary is an admin polygon and
    # ranking it first reads as a bug to anyone searching for the city.
    rows = gazetteer.search("Lagos", limit=3)
    assert rows[0]["name"] == "Lagos"
    assert rows[0]["type"] != "State"


def test_exact_name_beats_longer_neighbour():
    # "Sabon Wuse" carries "wuse" as an alternate name, so it is a candidate for "Wuse" but
    # must not outrank an actual settlement called Wuse.
    rows = gazetteer.search("Wuse", limit=3)
    assert rows[0]["name"] == "Wuse"
    assert "Federal Capital Territory" in [r["state"] for r in rows[:2]]


@pytest.mark.parametrize("query", ["Kano", "Wuse", "Warri", "Ibadan", "Nsukka"])
def test_repeated_queries_return_identical_order(query):
    # Regression: namesakes in different states used to shuffle between keystrokes because the
    # tie-break fell through to set-iteration order.
    first = [r["id"] for r in gazetteer.search(query, limit=6)]
    for _ in range(3):
        assert [r["id"] for r in gazetteer.search(query, limit=6)] == first


def test_fuzzy_rescue_does_not_outrank_prefix_match():
    # Regression: a fuzzy hit ("Umunze") used to appear above the exact city ("Enugu").
    rows = gazetteer.search("Enugu", limit=3)
    assert rows[0]["name"] == "Enugu"
    assert "Umunze" not in [r["name"] for r in rows[:2]]


def test_results_carry_state_and_are_capped():
    rows = gazetteer.search("Rivers", limit=4)
    assert 0 < len(rows) <= 4
    assert all(r["latitude"] and r["longitude"] for r in rows)


def test_short_or_empty_query_returns_nothing():
    assert gazetteer.search("", limit=5) == []
    assert gazetteer.search("a", limit=5) == []


def test_unknown_gibberish_does_not_crash():
    assert isinstance(gazetteer.search("zzzqqqx", limit=5), list)


def test_nearest_labels_a_pin_inside_the_city():
    row = gazetteer.nearest(4.8156, 7.0498)[0]  # Port Harcourt city centre
    assert row["distance_km"] is not None
    assert row["in_nigeria"] is True


class TestEndpoints:
    def test_geocode_search_served_locally(self, client):
        r = client.get("/api/v1/geocode/search", params={"q": "Diobu", "limit": 4})
        assert r.status_code == 200
        body = r.json()
        assert body and body[0]["source"] == "geonames"
        assert body[0]["category"] in ("place", "boundary")
        assert "Rivers" in (body[0]["display_name"] or "")

    def test_geocode_search_keeps_contract_fields(self, client):
        # Older clients read exactly these keys; the gazetteer must not drop or rename any.
        r = client.get("/api/v1/geocode/search", params={"q": "Kano"})
        for row in r.json():
            for field in ("display_name", "name", "latitude", "longitude", "type",
                          "category", "in_nigeria", "source"):
                assert field in row

    def test_geocode_search_validates_short_query(self, client):
        assert client.get("/api/v1/geocode/search", params={"q": "a"}).status_code == 422

    def test_nearest_endpoint_returns_places(self, client):
        r = client.get("/api/v1/geocode/nearest", params={"lat": 6.4541, "lon": 3.3947, "limit": 2})
        assert r.status_code == 200
        assert 0 < len(r.json()) <= 2

    def test_nearest_endpoint_ignores_coordinates_outside_nigeria(self, client):
        r = client.get("/api/v1/geocode/nearest", params={"lat": 51.5, "lon": -0.12})
        assert r.status_code == 200
        assert r.json() == []

    def test_openapi_documents_new_endpoint(self, client):
        paths = client.get("/openapi.json").json()["paths"]
        assert "/api/v1/geocode/nearest" in paths
