"""
Data layer. Two interchangeable backends:

* SupabaseStore — the real shared database (used when SUPABASE_URL/KEY are set)
* LocalStore    — a JSON file on disk, for trying the site on your own computer

Both expose the same methods, so the UI never cares which one it's talking to.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from .datefmt import to_date

KEEP_RUNS = 5  # per person, per place searched


def location_of(zip_code) -> str:
    """Each place searched is its own track: a ZIP code, or 'default' for the default theaters."""
    return str(zip_code).strip() if zip_code else "default"


def location_label(loc) -> str:
    return "Default theaters" if loc in (None, "", "default") else "ZIP {}".format(loc)


def _same_place(run, loc) -> bool:
    return location_of(run.get("zip")) == loc
DEFAULT_PREFS = {"zip": None, "theatre_count": 5, "days": 90}
DEFAULT_DISPLAY = {"show_times": False}
CARD_FIELDS = ("poster", "rating", "runtime", "genre")
BUCKET = "run-screenshots"
BOOL_FIELDS = ("needs_refund", "needs_alternative")
# Pick-one columns: value is one of the options, or "" for blank
CHOICE_FIELDS = {"alist_available": ("YES", "NO"), "jonathan_purchased": ("NEEDS Purchase", "x")}
ROW_FIELDS = (*CHOICE_FIELDS, *BOOL_FIELDS)
PICK_FIELDS = ("theater", "showtime")  # the theater and showtime someone chose for the movie
EDITABLE = {"title", "users", "notes", "runtime", *ROW_FIELDS, *PICK_FIELDS}
# An extra showing copies everything from the movie's main row except THEATER and SHOWTIME.
EXTRA_COPY = ("amc_movie_id", "title", "users", "notes", "movie_url", "runtime", *ROW_FIELDS)


def share_dates(rows):
    """Extra showings use their main row's dates (they don't keep their own)."""
    by_id = {r["id"]: r for r in rows}
    for r in rows:
        main = by_id.get(r.get("dupe_of"))
        if main is not None:
            r["dates"] = list(main["dates"])
    return rows


def normalize_row(r):
    """Old data stored the two choice columns as checkboxes: ticked -> YES / x, else blank."""
    for f in PICK_FIELDS:
        r[f] = r.get(f) or ""
    r["dupe_of"] = r.get("dupe_of") or None
    for f, opts in CHOICE_FIELDS.items():
        v = r.get(f)
        if v is True:
            r[f] = opts[0] if f == "alist_available" else opts[1]
        elif not v:
            r[f] = ""
    return r


def short_theatre(name: str) -> str:
    """'AMC NewCity 14' -> 'NewCity', 'AMC DINE-IN Block 37' -> 'Block 37'."""
    n = re.sub(r"^AMC\s+(DINE-IN\s+|CLASSIC\s+)?", "", (name or "").strip(), flags=re.I)
    n = re.sub(r"\s+\d+$", "", n) if not re.search(r"Block\s+\d+$", n, re.I) else n
    return n or name


def auto_note(is_imax: bool, theatre_count: int, theatre_name: str = "", is_dolby: bool = False) -> str:
    parts = []
    if is_imax:
        parts.append("IMAX")
    if is_dolby:
        parts.append("DOLBY")
    if theatre_count == 1:
        parts.append("ONLY {}".format(short_theatre(theatre_name)) if theatre_name else "Only one theater")
    return "; ".join(parts)


def movie_note(movie) -> str:
    theatres = list((movie.get("theatres") or {}).values())
    only = theatres[0]["name"] if len(theatres) == 1 else ""
    return auto_note(bool(movie.get("is_imax")), int(movie.get("theatre_count") or 0), only,
                     "Dolby" in (movie.get("formats") or []))


_AUTO_PART = re.compile(r"^(IMAX|DOLBY|ONLY .+|Only one theater)$")


def merge_auto_note(notes: str, auto: str) -> str:
    """Swap the automatic part of a note (IMAX / DOLBY / ONLY NewCity) for a fresh one,
    keeping anything people typed: 'IMAX; seats G7-8' + 'ONLY NewCity' -> 'ONLY NewCity; seats G7-8'."""
    mine = [p for p in (x.strip() for x in (notes or "").split(";")) if p and not _AUTO_PART.match(p)]
    return "; ".join(([auto] if auto else []) + mine)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ══════════════════════════════════════════════════════════════════════════════
class SupabaseStore:
    kind = "supabase"

    def __init__(self, url: str, key: str):
        from supabase import create_client
        self.db = create_client(url, key)

    # users ───────────────────────────────────────────────────────────────────
    def list_users(self):
        return self.db.table("users").select("*").order("id").execute().data

    def get_user(self, slug):
        rows = self.db.table("users").select("*").eq("slug", slug).limit(1).execute().data
        return rows[0] if rows else None

    def save_prefs(self, slug, zip_code, theatre_count, days):
        self.db.table("users").update(
            {"zip": zip_code, "theatre_count": int(theatre_count), "days": int(days)}
        ).eq("slug", slug).execute()

    # tracker ─────────────────────────────────────────────────────────────────
    def list_tracker(self):
        rows = self.db.table("movies").select("*, movie_dates(show_date)").execute().data
        for r in rows:
            r["dates"] = sorted(to_date(d["show_date"]) for d in r.pop("movie_dates", []) or [])
            r["users"] = r.get("users") or []
            normalize_row(r)
        return share_dates(rows)

    def add_to_tracker(self, user_name, movie):
        self.db.rpc("add_movie_to_tracker", {
            "p_amc_movie_id": movie["amc_movie_id"],
            "p_title": movie["title"],
            "p_user": user_name,
            "p_dates": [str(d) for d in movie["dates"]],
            "p_note": movie_note(movie),
            "p_movie_url": movie.get("movie_url") or None,
        }).execute()

    def update_movie(self, movie_id, fields):
        fields = dict(fields)
        dates = fields.pop("dates", None)
        row = {k: v for k, v in fields.items() if k in EDITABLE}
        if row:
            row["updated_at"] = _now_iso()
            self.db.table("movies").update(row).eq("id", movie_id).execute()
        if dates is not None:
            self.db.table("movie_dates").delete().eq("movie_id", movie_id).execute()
            if dates:
                self.db.table("movie_dates").insert(
                    [{"movie_id": movie_id, "show_date": str(d)} for d in sorted(set(dates))]
                ).execute()

    def delete_movie(self, movie_id):
        self.db.table("movies").delete().eq("id", movie_id).execute()  # its extra showings go with it

    def add_extra(self, movie_id, fields=None):
        """Another row for the same movie (another theater/showtime). Returns the new row's id."""
        rows = self.db.table("movies").select("*").eq("id", movie_id).limit(1).execute().data
        if not rows:
            return None
        main = rows[0]
        if main.get("dupe_of"):  # asked from an extra: hang it off the main row
            rows = self.db.table("movies").select("*").eq("id", main["dupe_of"]).limit(1).execute().data
            if not rows:
                return None
            main = rows[0]
        row = {k: main.get(k) for k in EXTRA_COPY}
        row.update({"theater": "", "showtime": "", "dupe_of": main["id"]})
        row.update({k: v for k, v in (fields or {}).items() if k in EDITABLE})
        return self.db.table("movies").insert(row).execute().data[0]["id"]

    def add_dates(self, movie_id, dates):
        """Add show dates to a tracker row (keeps the ones it already has)."""
        self.db.table("movie_dates").upsert(
            [{"movie_id": movie_id, "show_date": str(d)} for d in dates],
            on_conflict="movie_id,show_date", ignore_duplicates=True).execute()

    def restore_movie(self, snap):
        """Put back a row removed from the tracker (Undo). Merges if it was re-added meanwhile."""
        row = {k: snap.get(k) for k in ("amc_movie_id", "title", "users", "notes", "movie_url", *ROW_FIELDS, *PICK_FIELDS)}
        existing = []
        if snap.get("amc_movie_id") is not None:
            existing = (self.db.table("movies").select("id, users").eq("amc_movie_id", snap["amc_movie_id"])
                        .is_("dupe_of", "null").execute().data)
        if existing:
            movie_id = existing[0]["id"]
            users = list(existing[0]["users"] or [])
            users += [u for u in snap.get("users") or [] if u not in users]
            self.update_movie(movie_id, {**{k: row[k] for k in ("notes", *ROW_FIELDS, *PICK_FIELDS)}, "users": users})
        else:
            movie_id = self.db.table("movies").insert(row).execute().data[0]["id"]
        if snap.get("dates"):
            self.db.table("movie_dates").upsert(
                [{"movie_id": movie_id, "show_date": str(d)} for d in snap["dates"]],
                on_conflict="movie_id,show_date", ignore_duplicates=True).execute()
        return movie_id

    def remove_from_tracker(self, user_name, amc_movie_id):
        """Undo an add: take this person off the movie (and its extra showings); drop rows nobody's left on."""
        rows = self.db.table("movies").select("id, users").eq("amc_movie_id", amc_movie_id).execute().data
        for r in rows:
            left = [u for u in (r.get("users") or []) if u != user_name]
            if left:
                self.db.table("movies").update({"users": left, "updated_at": _now_iso()}).eq("id", r["id"]).execute()
            else:
                self.delete_movie(r["id"])

    # runs ────────────────────────────────────────────────────────────────────
    def save_run(self, slug, meta, movies, png: bytes | None):
        user = self.get_user(slug)
        run_id = str(uuid.uuid4())
        path = None
        if png:
            path = "{}/{}.png".format(slug, run_id)
            self.db.storage.from_(BUCKET).upload(
                path=path, file=png, file_options={"content-type": "image/png"})
        self.db.table("runs").insert({
            "id": run_id, "user_id": user["id"], "run_at": meta["run_at"],
            "zip": meta.get("zip"), "theatre_count": meta.get("theatre_count"),
            "days": meta.get("days"), "theatres": meta.get("theatres", []),
            "movie_count": len(movies), "empty_days": meta.get("empty_days", 0),
            "screenshot_path": path,
        }).execute()
        rows = [{
            "run_id": run_id, "amc_movie_id": m.get("amc_movie_id"), "title": m["title"],
            "movie_url": m.get("movie_url"), "is_imax": bool(m.get("is_imax")),
            "formats": m.get("formats", []), "theatre_count": m.get("theatre_count", 0),
            "dates": [str(d) for d in m["dates"]], "theatres": m.get("theatres", {}),
            "is_new": bool(m.get("is_new")),
            **{f: m.get(f) or None for f in CARD_FIELDS},
        } for m in movies]
        for i in range(0, len(rows), 200):
            self.db.table("run_results").insert(rows[i:i + 200]).execute()
        self._prune(user["id"], location_of(meta.get("zip")))
        return run_id

    def _prune(self, user_id, loc):
        runs = (self.db.table("runs").select("id, zip, screenshot_path").eq("user_id", user_id)
                .order("run_at", desc=True).execute().data)
        old = [r for r in runs if _same_place(r, loc)][KEEP_RUNS:]
        if not old:
            return
        paths = [r["screenshot_path"] for r in old if r.get("screenshot_path")]
        if paths:
            try:
                self.db.storage.from_(BUCKET).remove(paths)
            except Exception:
                pass  # a leftover image is harmless; don't fail the run over it
        self.db.table("runs").delete().in_("id", [r["id"] for r in old]).execute()

    def flag_new(self, slug, movies, loc="default"):
        """Mark movies this person hasn't seen before at this place (m['is_new']) and remember them."""
        user = self.get_user(slug)
        ids = [m["amc_movie_id"] for m in movies if m.get("amc_movie_id")]
        seen = set()
        for i in range(0, len(ids), 150):
            rows = (self.db.table("seen_movies").select("amc_movie_id").eq("user_id", user["id"])
                    .eq("location", loc).in_("amc_movie_id", ids[i:i + 150]).execute().data)
            seen.update(r["amc_movie_id"] for r in rows)
        fresh = []
        for m in movies:
            m["is_new"] = m.get("amc_movie_id") not in seen
            if m["is_new"]:
                fresh.append({"user_id": user["id"], "location": loc,
                              "amc_movie_id": m["amc_movie_id"], "title": m["title"]})
        for i in range(0, len(fresh), 200):
            self.db.table("seen_movies").upsert(
                fresh[i:i + 200], on_conflict="user_id,location,amc_movie_id", ignore_duplicates=True).execute()
        return movies

    def reset_user(self, slug):
        """Delete this person's runs, screenshots and seen-history; settings back to defaults."""
        user = self.get_user(slug)
        runs = self.db.table("runs").select("id, screenshot_path").eq("user_id", user["id"]).execute().data
        paths = [r["screenshot_path"] for r in runs if r.get("screenshot_path")]
        if paths:
            try:
                self.db.storage.from_(BUCKET).remove(paths)
            except Exception:
                pass
        self.db.table("runs").delete().eq("user_id", user["id"]).execute()
        self.db.table("seen_movies").delete().eq("user_id", user["id"]).execute()
        self.db.table("users").update(DEFAULT_PREFS).eq("id", user["id"]).execute()
        try:
            self.db.table("users").update(DEFAULT_DISPLAY).eq("id", user["id"]).execute()
        except Exception:
            pass  # column added by update_3.sql; fine if not there yet

    def set_show_times(self, slug, on):
        self.db.table("users").update({"show_times": bool(on)}).eq("slug", slug).execute()

    def list_runs(self, slug, loc=None):
        """Newest first. loc=None: every place; otherwise just that place's last 5."""
        user = self.get_user(slug)
        if not user:
            return []
        runs = (self.db.table("runs").select("*").eq("user_id", user["id"])
                .order("run_at", desc=True).execute().data)
        return runs if loc is None else [r for r in runs if _same_place(r, loc)][:KEEP_RUNS]

    def movie_theatres(self, amc_movie_ids):
        """{amc_movie_id: {theatre_id: name}} — where each movie showed in everyone's saved runs."""
        out = {}
        ids = [i for i in amc_movie_ids if i]
        for k in range(0, len(ids), 100):
            rows = (self.db.table("run_results").select("amc_movie_id, theatres")
                    .in_("amc_movie_id", ids[k:k + 100]).execute().data)
            for r in rows:
                for tid, th in (r.get("theatres") or {}).items():
                    out.setdefault(r["amc_movie_id"], {})[str(tid)] = th.get("name", str(tid))
        return out

    def runtimes(self, amc_movie_ids):
        """{amc_movie_id: minutes} from saved runs, for movies that don't have a length yet."""
        out = {}
        ids = [i for i in amc_movie_ids if i]
        for k in range(0, len(ids), 150):
            rows = (self.db.table("run_results").select("amc_movie_id, runtime")
                    .in_("amc_movie_id", ids[k:k + 150]).not_.is_("runtime", "null").execute().data)
            for r in rows:
                out.setdefault(r["amc_movie_id"], r["runtime"])
        return out

    def run_coverage(self):
        """Every kept run (everyone's): which theaters it searched, when, and for how many days."""
        return self.db.table("runs").select("id, run_at, zip, days, theatres").execute().data

    def showtimes(self, amc_movie_id):
        """Saved showtimes for one movie from everyone's kept runs: [{run_id, run_at, meta_theatres, theatres}]."""
        rows = (self.db.table("run_results").select("run_id, theatres, runs(run_at, theatres, zip)")
                .eq("amc_movie_id", amc_movie_id).execute().data)
        return [{"run_id": r.get("run_id"), "run_at": (r.get("runs") or {}).get("run_at", ""),
                 "place": location_of((r.get("runs") or {}).get("zip")),
                 "meta_theatres": (r.get("runs") or {}).get("theatres") or [],
                 "theatres": r.get("theatres") or {}} for r in rows]

    def all_theatre_names(self):
        """Full names of every theater in anyone's saved runs."""
        names = set()
        for r in self.db.table("runs").select("theatres").execute().data:
            names.update(t.get("name") for t in (r.get("theatres") or []) if t.get("name"))
        return sorted(names)

    def all_places(self):
        """Every place anyone has a saved run for ('default' and ZIP codes), most recent first."""
        out = []
        for r in self.db.table("runs").select("zip, run_at").order("run_at", desc=True).execute().data:
            loc = location_of(r.get("zip"))
            if loc not in out:
                out.append(loc)
        return out

    def get_run(self, run_id):
        meta = self.db.table("runs").select("*").eq("id", run_id).limit(1).execute().data
        if not meta:
            return None, []
        movies = (self.db.table("run_results").select("*").eq("run_id", run_id)
                  .order("id").execute().data)
        return meta[0], movies

    def screenshot(self, path):
        if not path:
            return None
        try:
            return self.db.storage.from_(BUCKET).download(path)
        except Exception:
            return None


# ══════════════════════════════════════════════════════════════════════════════
class LocalStore:
    """Same API, stored in a JSON file. Good for trying it out; not shared."""
    kind = "local"
    _lock = threading.Lock()

    def __init__(self, folder: str | Path = "local_data"):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "screenshots").mkdir(exist_ok=True)
        self.file = self.folder / "db.json"
        if not self.file.exists():
            self._write({
                "users": [
                    {"id": 1, "slug": "jd", "display_name": "JD", "zip": None, "theatre_count": 5, "days": 90},
                    {"id": 2, "slug": "meagan", "display_name": "Meagan", "zip": None, "theatre_count": 5, "days": 90},
                    {"id": 3, "slug": "kevin", "display_name": "Kevin", "zip": None, "theatre_count": 5, "days": 90},
                ],
                "movies": [], "runs": [], "run_results": [], "seen": {}, "next_id": 1,
            })

    def _read(self):
        return json.loads(self.file.read_text())

    def _write(self, data):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, default=str))
        tmp.replace(self.file)

    # users
    def list_users(self):
        return self._read()["users"]

    def get_user(self, slug):
        return next((u for u in self.list_users() if u["slug"] == slug), None)

    def save_prefs(self, slug, zip_code, theatre_count, days):
        with self._lock:
            data = self._read()
            for u in data["users"]:
                if u["slug"] == slug:
                    u.update(zip=zip_code, theatre_count=int(theatre_count), days=int(days))
            self._write(data)

    def set_show_times(self, slug, on):
        with self._lock:
            data = self._read()
            for u in data["users"]:
                if u["slug"] == slug:
                    u["show_times"] = bool(on)
            self._write(data)

    # tracker
    def list_tracker(self):
        rows = self._read()["movies"]
        for r in rows:
            r["dates"] = sorted(to_date(d) for d in r["dates"])
            normalize_row(r)
        return share_dates(rows)

    def add_to_tracker(self, user_name, movie):
        with self._lock:
            data = self._read()
            row = next((m for m in data["movies"] if m["amc_movie_id"] == movie["amc_movie_id"]
                        and not m.get("dupe_of")), None)
            if row is None:
                row = {
                    "id": data["next_id"], "amc_movie_id": movie["amc_movie_id"],
                    "title": movie["title"], "users": [user_name],
                    **{f: False for f in BOOL_FIELDS}, **{f: "" for f in CHOICE_FIELDS},
                    **{f: "" for f in PICK_FIELDS},
                    "notes": movie_note(movie),
                    "movie_url": movie.get("movie_url"), "dates": [],
                }
                data["next_id"] += 1
                data["movies"].append(row)
            elif user_name not in row["users"]:
                row["users"].append(user_name)
            row["dates"] = sorted({*map(str, row["dates"]), *map(str, movie["dates"])})
            self._write(data)

    def update_movie(self, movie_id, fields):
        with self._lock:
            data = self._read()
            for m in data["movies"]:
                if m["id"] == movie_id:
                    for k, v in fields.items():
                        if k == "dates":
                            m["dates"] = sorted({str(d) for d in v})
                        elif k in EDITABLE:
                            m[k] = v
            self._write(data)

    def restore_movie(self, snap):
        with self._lock:
            data = self._read()
            row = next((m for m in data["movies"] if m["amc_movie_id"] == snap.get("amc_movie_id")
                        and not m.get("dupe_of")), None)
            if row is None:
                row = {k: snap.get(k) for k in ("amc_movie_id", "title", "users", "notes", "movie_url", *ROW_FIELDS, *PICK_FIELDS)}
                row["id"] = data["next_id"]
                data["next_id"] += 1
                row["dates"] = []
                data["movies"].append(row)
            else:
                row["users"] += [u for u in snap.get("users") or [] if u not in row["users"]]
            row["dates"] = sorted({*map(str, row["dates"]), *map(str, snap.get("dates") or [])})
            self._write(data)
            return row["id"]

    def remove_from_tracker(self, user_name, amc_movie_id):
        with self._lock:
            data = self._read()
            keep = []
            for m in data["movies"]:
                if m["amc_movie_id"] == amc_movie_id:
                    m["users"] = [u for u in m["users"] if u != user_name]
                    if not m["users"]:
                        continue
                keep.append(m)
            gone = {m["id"] for m in data["movies"]} - {m["id"] for m in keep}
            data["movies"] = [m for m in keep if m.get("dupe_of") not in gone]
            self._write(data)

    def add_dates(self, movie_id, dates):
        with self._lock:
            data = self._read()
            for m in data["movies"]:
                if m["id"] == movie_id:
                    m["dates"] = sorted({*map(str, m["dates"]), *map(str, dates)})
            self._write(data)

    def delete_movie(self, movie_id):
        with self._lock:
            data = self._read()
            data["movies"] = [m for m in data["movies"] if m["id"] != movie_id and m.get("dupe_of") != movie_id]
            self._write(data)

    def add_extra(self, movie_id, fields=None):
        with self._lock:
            data = self._read()
            main = next((m for m in data["movies"] if m["id"] == movie_id), None)
            if main and main.get("dupe_of"):
                main = next((m for m in data["movies"] if m["id"] == main["dupe_of"]), None)
            if main is None:
                return None
            row = {k: main.get(k) for k in EXTRA_COPY}
            row.update({"id": data["next_id"], "theater": "", "showtime": "", "dupe_of": main["id"], "dates": []})
            row.update({k: v for k, v in (fields or {}).items() if k in EDITABLE})
            data["next_id"] += 1
            data["movies"].append(row)
            self._write(data)
            return row["id"]

    # runs
    def save_run(self, slug, meta, movies, png):
        with self._lock:
            data = self._read()
            user = next(u for u in data["users"] if u["slug"] == slug)
            run_id = str(uuid.uuid4())
            path = None
            if png:
                path = "{}_{}.png".format(slug, run_id)
                (self.folder / "screenshots" / path).write_bytes(png)
            data["runs"].append({
                "id": run_id, "user_id": user["id"], "run_at": meta["run_at"],
                "zip": meta.get("zip"), "theatre_count": meta.get("theatre_count"),
                "days": meta.get("days"), "theatres": meta.get("theatres", []),
                "movie_count": len(movies), "empty_days": meta.get("empty_days", 0),
                "screenshot_path": path,
            })
            for m in movies:
                data["run_results"].append({**m, "run_id": run_id,
                                            "dates": [str(d) for d in m["dates"]]})
            loc = location_of(meta.get("zip"))
            mine = sorted((r for r in data["runs"] if r["user_id"] == user["id"] and _same_place(r, loc)),
                          key=lambda r: r["run_at"], reverse=True)
            drop = {r["id"] for r in mine[KEEP_RUNS:]}
            for r in mine[KEEP_RUNS:]:
                if r.get("screenshot_path"):
                    (self.folder / "screenshots" / r["screenshot_path"]).unlink(missing_ok=True)
            data["runs"] = [r for r in data["runs"] if r["id"] not in drop]
            data["run_results"] = [r for r in data["run_results"] if r["run_id"] not in drop]
            self._write(data)
            return run_id

    def flag_new(self, slug, movies, loc="default"):
        key = "{}|{}".format(slug, loc)
        with self._lock:
            data = self._read()
            seen = set(data.setdefault("seen", {}).get(key, []))
            for m in movies:
                m["is_new"] = m.get("amc_movie_id") not in seen
                seen.add(m.get("amc_movie_id"))
            data["seen"][key] = sorted(x for x in seen if x is not None)
            self._write(data)
        return movies

    def reset_user(self, slug):
        with self._lock:
            data = self._read()
            user = next(u for u in data["users"] if u["slug"] == slug)
            user.update(DEFAULT_PREFS, **DEFAULT_DISPLAY)
            mine = {r["id"] for r in data["runs"] if r["user_id"] == user["id"]}
            for r in data["runs"]:
                if r["id"] in mine and r.get("screenshot_path"):
                    (self.folder / "screenshots" / r["screenshot_path"]).unlink(missing_ok=True)
            data["runs"] = [r for r in data["runs"] if r["id"] not in mine]
            data["run_results"] = [r for r in data["run_results"] if r["run_id"] not in mine]
            data["seen"] = {k: v for k, v in data.setdefault("seen", {}).items()
                            if k != slug and not k.startswith(slug + "|")}
            self._write(data)

    def list_runs(self, slug, loc=None):
        user = self.get_user(slug)
        if not user:
            return []
        runs = sorted((r for r in self._read()["runs"] if r["user_id"] == user["id"]),
                      key=lambda r: r["run_at"], reverse=True)
        return runs if loc is None else [r for r in runs if _same_place(r, loc)][:KEEP_RUNS]

    def movie_theatres(self, amc_movie_ids):
        want, out = set(amc_movie_ids), {}
        for r in self._read()["run_results"]:
            if r.get("amc_movie_id") in want:
                for tid, th in (r.get("theatres") or {}).items():
                    out.setdefault(r["amc_movie_id"], {})[str(tid)] = th.get("name", str(tid))
        return out

    def runtimes(self, amc_movie_ids):
        want = set(amc_movie_ids)
        return {r["amc_movie_id"]: r["runtime"] for r in self._read()["run_results"]
                if r.get("amc_movie_id") in want and r.get("runtime")}

    def run_coverage(self):
        return [{k: r.get(k) for k in ("id", "run_at", "zip", "days", "theatres")} for r in self._read()["runs"]]

    def showtimes(self, amc_movie_id):
        data = self._read()
        runs = {r["id"]: r for r in data["runs"]}
        return [{"run_id": r["run_id"], "run_at": runs[r["run_id"]]["run_at"], "place": location_of(runs[r["run_id"]].get("zip")),
                 "meta_theatres": runs[r["run_id"]].get("theatres") or [], "theatres": r.get("theatres") or {}}
                for r in data["run_results"] if r.get("amc_movie_id") == amc_movie_id and r["run_id"] in runs]

    def all_theatre_names(self):
        return sorted({t.get("name") for r in self._read()["runs"] for t in (r.get("theatres") or [])
                       if t.get("name")})

    def all_places(self):
        out = []
        for r in sorted(self._read()["runs"], key=lambda r: r["run_at"], reverse=True):
            loc = location_of(r.get("zip"))
            if loc not in out:
                out.append(loc)
        return out

    def get_run(self, run_id):
        data = self._read()
        meta = next((r for r in data["runs"] if r["id"] == run_id), None)
        return meta, [r for r in data["run_results"] if r["run_id"] == run_id]

    def screenshot(self, path):
        p = self.folder / "screenshots" / (path or "")
        return p.read_bytes() if path and p.exists() else None
