"""Offline Nigerian gazetteer built from the GeoNames dump (CC BY 4.0).

Why this exists: forward search used to be a thin proxy to Nominatim, which is rate-limited to
one request per second and only returns what OSM happens to have indexed well. That meant small
towns were unfindable and typing quickly produced nothing. This module answers instantly from a
local index of 63,997 Nigerian places, and Nominatim stays as the fallback for street-level
queries the gazetteer cannot cover.

Ranking blends three signals:
    - match quality  (exact > prefix > token-prefix > substring > fuzzy)
    - feature importance (a state capital should outrank a hamlet of the same name)
    - population     (log-scaled, so Lagos beats a village sharing its name)

Typo tolerance is a bounded Levenshtein distance computed only after the cheap filters, so a
query never scans all 64k rows with an edit-distance loop.
"""
from __future__ import annotations

import gzip
import json
import logging
import math
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[2] / "data" / "gazetteer" / "nigeria-gazetteer.json.gz"

# Feature codes ranked by how much a user likely means them.
CODE_WEIGHT = {
    "PPLC": 1.00,   # national capital
    "PPLA": 0.92,   # first-order admin seat (state capital)
    "PPLA2": 0.84,  # second-order (often LGA seat)
    "ADM1": 0.78,   # state boundary (below its capital city)
    "PPLA3": 0.72,
    "PPLA4": 0.64,
    "ADM2": 0.66,
    "ADM3": 0.54,
    "PPLA5": 0.52,
    "PPL": 0.45,    # ordinary populated place
    "PPLX": 0.30,   # section of a populated place
    "PPLQ": 0.24,   # abandoned
    "PPLL": 0.34,   # locality
    "ADMD": 0.30,
    "PCLI": 0.80,
}

TYPE_LABEL = {
    "PPLC": "Capital", "PPLA": "State capital", "PPLA2": "Town", "PPLA3": "Town",
    "PPLA4": "Town", "PPLA5": "Village", "PPL": "Town", "PPLX": "Area",
    "PPLQ": "Abandoned place", "PPLL": "Locality",
    "ADM1": "State", "ADM2": "LGA", "ADM3": "District", "ADMD": "Administrative area",
    "PCLI": "Country",
}


def _norm(s: str) -> str:
    """Lowercase, strip diacritics and punctuation, collapse whitespace."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("-", " ").replace("'", "").replace(".", " ")
    return " ".join(s.split())


@dataclass(slots=True)
class Place:
    id: str
    name: str
    ascii_name: str
    lat: float
    lon: float
    code: str
    state: str
    population: int
    elevation: int | None
    alternates: tuple[str, ...]
    idx: int = 0

    @property
    def type_label(self) -> str:
        return TYPE_LABEL.get(self.code, "Place")

    @property
    def category(self) -> str:
        """Nominatim-style bucket, so gazetteer rows satisfy the same response schema."""
        if self.code.startswith("ADM") or self.code == "PCLI":
            return "boundary"
        return "place"


# GeoNames files Abuја's districts under the wider "Federal Capital Territory" box. Users type
# the names they know, so the short forms are registered as extra searchable aliases.
_STATE_BOXES = {
    "Federal Capital Territory": ("abuja", "fct"),
    "Nasarawa State": ("nasarawa",),
    "Akwa Ibom State": ("akwa ibom",),
    "Cross River State": ("cross river",),
    "Benue State": ("benue",),
    "Plateau State": ("plateau",),
    "Kaduna State": ("kaduna",),
    "Akwa Ibom": ("akwa ibom",),
}


class Gazetteer:
    """In-memory index. Loaded once per process; ~64k rows costs a few tens of MB."""

    def __init__(self, path: Path = DATA):
        self._path = path
        self._lock = threading.Lock()
        self._places: list[Place] = []
        self._keys: list[tuple[str, ...]] = []          # normalised name variants per place
        self._exact: dict[str, list[int]] = {}          # full normalised name -> indices
        self._tokens: dict[str, list[int]] = {}         # single token -> indices
        self._loaded = False

    # ------------------------------------------------------------------ load
    def load(self) -> None:
        with self._lock:
            if self._loaded:
                return
            if not self._path.exists():
                log.warning("gazetteer missing at %s - search falls back to the remote geocoder",
                            self._path)
                self._loaded = True
                return
            with gzip.open(self._path, "rb") as fh:
                rows = json.load(fh)
            for r in rows:
                idx = len(self._places)
                place = Place(
                    id=r["id"], name=r["n"], ascii_name=r.get("a") or r["n"],
                    lat=r["lat"], lon=r["lon"], code=r["c"], state=r.get("s", ""),
                    population=r.get("p", 0), elevation=r.get("e"),
                    alternates=tuple(r.get("alt") or ()), idx=idx,
                )
                self._places.append(place)
                # Precompute every normalised name variant once; doing this per query was the
                # dominant cost in the first implementation.
                variants = {_norm(r["n"]), _norm(r.get("a") or r["n"])}
                for alt in r.get("alt") or ():
                    variants.add(_norm(alt))
                variants.discard("")
                keys = tuple(variants)
                self._keys.append(keys)
                for key in keys:
                    self._exact.setdefault(key, []).append(idx)
                    for tok in key.split():
                        self._tokens.setdefault(tok, []).append(idx)

                # Expand the handful of boxes GeoNames abbreviates ("FCT", "Nasarawa") but only
                # on the state record itself. Attaching the alias to every place inside the box
                # made "Abuja" match Kuje and Kwali too, which looked like a ranking bug.
                for bare in (_STATE_BOXES.get(place.state, ()) if place.code == "ADM1" else ()):
                    if bare in keys or bare == _norm(place.name):
                        continue
                    keys = keys + (bare,)
                    self._exact.setdefault(bare, []).append(idx)
                    for tok in bare.split():
                        self._tokens.setdefault(tok, []).append(idx)
                self._keys[-1] = keys
            self._loaded = True
            log.info("gazetteer loaded: %d places, %d names, %d tokens",
                     len(self._places), len(self._exact), len(self._tokens))

    @property
    def size(self) -> int:
        self.load()
        return len(self._places)

    # ------------------------------------------------------------- matching
    @staticmethod
    def _levenshtein(a: str, b: str, cap: int = 3) -> int:
        """Bounded Levenshtein; returns cap+1 as soon as the bound is exceeded."""
        if abs(len(a) - len(b)) > cap:
            return cap + 1
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            best = cur[0]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
                best = min(best, cur[j])
            if best > cap:
                return cap + 1
            prev = cur
        return prev[-1]

    def _quality(self, q: str, place: Place) -> float | None:
        """Match quality in 0..1 for an already-shortlisted candidate."""
        best: float | None = None
        for cand in self._keys[place.idx]:  # type: ignore[attr-defined]
            if not cand:
                continue
            if cand == q:
                return 1.00
            if cand.startswith(q):
                s = 0.90 - 0.10 * (len(cand) - len(q)) / max(1, len(cand))
            elif any(tok.startswith(q) for tok in cand.split()):
                s = 0.76
            elif q in cand:
                s = 0.62
            else:
                s = None
            if s is not None and (best is None or s > best):
                best = s
        return best

    def _fuzzy_quality(self, q: str, place: Place) -> float | None:
        """Bounded edit-distance match, only run on a shortlist."""
        cap = 1 if len(q) <= 5 else 2
        for cand in self._keys[place.idx]:  # type: ignore[attr-defined]
            if not cand or abs(len(cand) - len(q)) > cap:
                continue
            if self._levenshtein(q, cand, cap) <= cap:
                return 0.55 - 0.05 * cap
        return None

    def _candidates(self, q: str) -> list[int]:
        """Shortlist place indices via exact and prefix indexes, never a full scan."""
        found: set[int] = set(self._exact.get(q, ()))

        # token-prefix scan: the index has tens of thousands of keys, so this stays in the
        # low milliseconds and avoids Levenshtein over every place.
        for tok, idxs in self._tokens.items():
            if tok.startswith(q):
                found.update(idxs)

        # multi-word queries: intersect on every token if they are all known
        parts = q.split()
        if len(parts) > 1:
            sets = []
            for part in parts:
                hit: set[int] = set()
                for tok, idxs in self._tokens.items():
                    if tok.startswith(part):
                        hit.update(idxs)
                if not hit:
                    break
                sets.append(hit)
            if sets:
                found.update(set.intersection(*sets))

        # substring matches on the full name (only when the shortlist is thin)
        if len(found) < 12:
            for key, idxs in self._exact.items():
                if q in key:
                    found.update(idxs)
        return list(found)

    def search(self, query: str, limit: int = 8) -> list[dict]:
        self.load()
        q = _norm(query)
        if len(q) < 2:
            return []

        idxs = self._candidates(q)
        scored: list[tuple[float, Place]] = []
        strong = 0          # candidates matched exactly / by prefix
        for idx in idxs:
            place = self._places[idx]
            place.idx = idx
            quality = self._quality(q, place)
            if quality is None:
                continue
            if quality >= 0.85:
                strong += 1
            scored.append((self._blend(quality, place, q), place))

        # Typo tolerance is a rescue path, not a competitor: it only runs when nothing matched
        # well. Previously a fuzzy hit ("Umunze" for "Enugu") could outrank a real prefix match
        # and appear first, which made the whole list look wrong.
        if strong == 0 and len(q) >= 4:
            already = {p.id for _, p in scored}
            first = q[0]
            for key, idx_list in self._exact.items():
                if not key.startswith(first):
                    continue
                for idx in idx_list:
                    place = self._places[idx]
                    if place.id in already:
                        continue
                    place.idx = idx
                    fuzzy = self._fuzzy_quality(q, place)
                    if fuzzy is not None:
                        scored.append((self._blend(fuzzy, place, q), place))
                        already.add(place.id)

        # Tie-break all the way down to the id: two villages of the same name in different states
        # otherwise came back in random order (set iteration), making the dropdown flicker
        # between identical results on consecutive keystrokes.
        scored.sort(key=lambda t: (-t[0], -(t[1].population or 0), t[1].name, t[1].id))
        out = []
        seen = set()
        for score, p in scored:
            sig = (_norm(p.name), round(p.lat, 1), round(p.lon, 1))
            if sig in seen:
                continue
            seen.add(sig)
            out.append({
                "id": p.id, "name": p.name, "display_name": self._display(p),
                "latitude": p.lat, "longitude": p.lon,
                "type": p.type_label, "category": p.category, "code": p.code,
                "state": p.state, "population": p.population or None,
                "elevation_m": p.elevation, "score": round(score, 4),
                "source": "geonames", "in_nigeria": True,
            })
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _blend(quality: float, place: Place, q: str = "") -> float:
        """Combine match quality with how important the place probably is.

        A populated place wins ties against an administrative area of the same name (a search
        for "Lagos" wants the city, not the state boundary), and a longer name that merely
        contains the query ("Lagos State", "Sabon Wuse") is nudged down.
        """
        code_w = CODE_WEIGHT.get(place.code, 0.35)
        pop_w = min(1.0, math.log10(place.population + 10) / 7.2)
        score = quality * 0.58 + code_w * 0.27 + pop_w * 0.15
        if q:
            normed = _norm(place.name)
            if normed != q:
                # Longer names that merely *contain* the query lose to the place itself:
                # "Sabon Wuse" (which carries "Wuse" as an alias) must not beat Wuse, Abuja.
                score -= 0.05 * min(3, len(normed) - len(q))
        return score

    @staticmethod
    def _display(p: Place) -> str:
        bits = [p.name]
        if p.state and p.state.replace(" State", "").lower() not in p.name.lower():
            bits.append(p.state)
        bits.append("Nigeria")
        return ", ".join(bits)

    def nearest(self, lat: float, lon: float, limit: int = 1) -> list[dict]:
        """Nearest named places, used to label a dropped pin or a GPS fix."""
        self.load()
        cos_lat = math.cos(math.radians(lat))
        scored = []
        for p in self._places:
            # Cheap planar approximation, adequate for ranking within Nigeria. Important places
            # get a small distance credit (up to 3 km) so a pin dropped in a city centre labels
            # itself "Port Harcourt" instead of an adjoining village a few hundred metres nearer.
            dy = (p.lat - lat) * 111.0
            dx = (p.lon - lon) * 111.0 * cos_lat
            dist_km = math.hypot(dx, dy)
            credit = 3.0 * CODE_WEIGHT.get(p.code, 0.0)
            scored.append((dist_km - credit, dist_km, p))
        scored.sort(key=lambda t: (t[0], -(t[2].population or 0)))
        out = []
        for _rank, dist_km, p in scored[:limit]:
            out.append({
                "id": p.id, "name": p.name, "display_name": self._display(p),
                "latitude": p.lat, "longitude": p.lon,
                "type": p.type_label, "category": p.category, "state": p.state,
                "population": p.population or None,
                "distance_km": round(dist_km, 2),
                "source": "geonames", "in_nigeria": True,
            })
        return out


gazetteer = Gazetteer()
