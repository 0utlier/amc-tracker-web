"""All the screens: Home, Tracker, Settings, History, plus the run-results view."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from itertools import groupby

import pandas as pd
import streamlit as st

from . import amc, exports, report, snapshot
from .store import location_label, location_of, merge_auto_note, movie_note, short_theatre
from .config import secret, truthy
from .datefmt import compact, copy_line, friday_week_ranges, length_label, month_label, parse, showtime_date, to_date

SECTIONS = ["Home", "Tracker", "Settings", "History"]
DEFAULT_SLUGS = ["amc-river-east-21", "amc-roosevelt-collection-16", "amc-newcity-14"]


def default_slugs():
    raw = secret("DEFAULT_THEATRE_SLUGS", "")
    return [x.strip() for x in str(raw).split(",") if x.strip()] or DEFAULT_SLUGS
ICONS = {"Home": "🏠", "Tracker": "📋", "Settings": "⚙️", "History": "🕘"}
BLANK = " "  # how an empty choice shows in the table (the grid draws a truly empty value as "None")
CHOICE_COLS = {  # column -> (field, options); blank is always allowed
    "A-List AVAIL": ("alist_available", ["YES", "NO"]),
}
BOOL_COLS = {
    "NEEDS REFUND": "needs_refund",
    "NEEDS ALT": "needs_alternative",
}

EXTRA_COL = "+"  # add another showing (main row) / remove this extra showing (extra row)
TRACKER_COLUMNS = ["DATE", "MOVIE", "LENGTH", "THEATER", "SHOWTIME", "USER", "A-List AVAIL", "NEEDS ALT",
                   "NEEDS REFUND", EXTRA_COL, "NOTES"]

CSS = """
<style>
/* Full width, edge to edge. !important so it wins over Streamlit's own layout rules
   in every Streamlit version (they've renamed these containers over time). */
[data-testid="stMainBlockContainer"], [data-testid="stAppViewBlockContainer"],
.block-container, .stMainBlockContainer, section.main > div {
  max-width: 100% !important; width: 100% !important;
  padding-left: .5rem !important; padding-right: .5rem !important;
  padding-top: 4.5rem !important; padding-bottom: 4rem !important; }
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"], [data-testid="stAppViewBlockContainer"],
  .block-container, .stMainBlockContainer { padding-top: 4rem !important; }
  h1 { font-size: 1.55rem !important; }
  h3 { font-size: 1.15rem !important; }
}
.month-h { font-size: .8rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
  color: #00d4a8; margin: 1.6rem 0 .4rem; border-bottom: 1px solid rgba(255,255,255,.08);
  padding-bottom: .3rem; }
.month-h .weeks { color: #a9a9b2; }  /* same grey as the table's column titles */
.month-h .wk-n { font-weight: 800; }
.month-h .wk-n.over { color: #e6ff00; text-shadow: 0 0 6px rgba(230, 255, 0, .75); }  /* neon yellow */
.month-h.archived { color: #c5c5d4; margin-top: 2.6rem; }
.muted { color: #c5c5d4; font-size: .85rem; }
.pill { display: inline-block; font-size: .68rem; font-weight: 700; padding: 1px 7px;
  border-radius: 4px; background: #000; color: #fff; font-style: italic; letter-spacing: .1em; }
.stButton > button, .stDownloadButton > button { min-height: 2.8rem; }
[class*="st-key-reset_zone"] button { background: #b3261e !important; border-color: #b3261e !important;
  color: #fff !important; }
[class*="st-key-reset_zone"] button:hover { background: #d93025 !important; border-color: #d93025 !important; }
.summary { display: flex; gap: .6rem; margin: .4rem 0 1rem; }
.summary > div { flex: 1; background: #1e1e32; border: 1px solid rgba(255,255,255,.08);
  border-radius: 12px; padding: .7rem .5rem; text-align: center; }
.summary b { display: block; font-size: 1.45rem; }
.summary span { font-size: .75rem; color: #c5c5d4; }
/* Streamlit's grey text (captions, disabled labels), brought halfway to white */
[data-testid="stCaptionContainer"] { opacity: .8 !important; }
label[data-testid="stWidgetLabel"][disabled] p { color: rgba(232, 232, 240, .7) !important; }
</style>
"""


# ── Shared resources ──────────────────────────────────────────────────────────
def get_store():
    # The code's timestamp is part of the cache key, so after an update the site
    # builds a fresh connection instead of reusing one made by the old code.
    from pathlib import Path
    stamp = max(Path(__file__).with_name(n).stat().st_mtime for n in ("store.py", "ui.py"))
    return _make_store(stamp)


@st.cache_resource(max_entries=1)
def _make_store(stamp):  # no leading underscore: Streamlit must include it in the cache key
    import importlib
    from . import store as store_mod
    importlib.reload(store_mod)  # always build from the newest code
    url, key = secret("SUPABASE_URL"), secret("SUPABASE_KEY")
    if url and key:
        return store_mod.SupabaseStore(url, key)
    return store_mod.LocalStore(secret("LOCAL_DATA_DIR", "local_data"))


@st.cache_data(max_entries=40, show_spinner=False)
def _cached_run(_store, run_id, kind):
    # Saved runs never change, so each one is fetched from the database only once.
    meta, movies = _store.get_run(run_id)
    return meta, movies, (_store.screenshot(meta.get("screenshot_path")) if meta else None)


# The run report is shown as its own page inside a frame, exactly like opening the
# .html file: the browser scrolls it on its own, separate from Streamlit's page, and
# it's created once and never reloaded. Taps on +/- and "Open shared list" come out
# through window.__amcrSend; who-has-what goes in through __amcrApply.
REPORT_JS = r"""
export default function (component) {
  const { data, setTriggerValue, parentElement } = component;
  window.__amcrSend = setTriggerValue;
  window.__amcrState = { tracked: data.tracked, me: data.me, colors: data.colors };
  let fr = parentElement.querySelector(':scope > iframe.amcr-frame');
  if (!fr) {
    fr = document.createElement('iframe');
    fr.className = 'amcr-frame';
    fr.title = 'Run report';
    fr.style.cssText = 'width:100%;border:0;display:block;border-radius:12px;background:#0d0d12;' +
                       'height:calc(100dvh - 90px);min-height:520px';
    parentElement.appendChild(fr);
  }
  if (fr.__html !== data.html) {
    fr.__html = data.html;
    fr.srcdoc = data.html;
  }
  try {
    if (fr.contentWindow && fr.contentWindow.__amcrApply) fr.contentWindow.__amcrApply(window.__amcrState);
  } catch (e) {}
}
"""
_report_component = st.components.v2.component("amc_run_report", js=REPORT_JS, isolate_styles=False)


# Phones: the report sits right in the page (scrolls with it, like the first version).
# iPhones draw this smoothly; the frame above is only needed for desktop browsers.
INLINE_JS = r"""
export default function (component) {
  const { data, setTriggerValue, parentElement } = component;
  let box = parentElement.querySelector(':scope > .amcr-host');
  if (!box) {
    box = document.createElement('div');
    box.className = 'amcr-host';
    parentElement.appendChild(box);
  }
  box.__send = setTriggerValue;
  box.__data = data;
  if (box.__html !== data.html) { box.__html = data.html; box.innerHTML = data.html; }
  if (!box.__bound) { bind(box); box.__bound = true; }
  applyState(box);

  function names(list) {
    return list.length < 2 ? list.join('') : list.slice(0, -1).join(', ') + ' & ' + list[list.length - 1];
  }

  function paintTags(root, tracked, colors, me) {
    root.querySelectorAll('.who-tags[data-mid]').forEach(function (box) {
      var users = (tracked[box.dataset.mid] || []).filter(function (u) { return u !== me; });
      var key = users.join('|');
      if (box.__key === key) return;
      box.__key = key;
      box.textContent = '';
      users.forEach(function (u) {
        var t = document.createElement('span');
        t.className = 'utag';
        t.textContent = (u || '?').charAt(0).toUpperCase();
        t.title = u + ' added this';
        t.style.background = (colors && colors[u]) || '#9ca3af';
        box.appendChild(t);
      });
    });
  }
  function applyState(box) {
    const tracked = (box.__data && box.__data.tracked) || {}, me = box.__data && box.__data.me;
    paintTags(box, tracked, box.__data && box.__data.colors, me);
    box.querySelectorAll('.list-btn[data-mid]').forEach(function (b) {
      const users = tracked[b.dataset.mid] || [];
      const mine = users.indexOf(me) >= 0;
      const others = users.filter(function (u) { return u !== me; });
      b.disabled = false;
      b.classList.toggle('remove', mine);
      b.classList.toggle('add', !mine);
      b.textContent = mine ? '−' : '+';
      b.title = mine ? 'Remove from the shared list'
                     : 'Add to the shared list' + (others.length ? ' (' + names(others) + ' has it)' : '');
    });
    box.querySelectorAll('.who-too[data-mid]').forEach(function (el) {
      const users = tracked[el.dataset.mid] || [];
      const others = users.filter(function (u) { return u !== me; });
      el.textContent = others.length
        ? '👥 ' + names(others) + (users.indexOf(me) >= 0 ? ' added this too!' : ' already added this')
        : '';
    });
  }
  function closeAll() {
    document.querySelectorAll('.amcr-overlay.open').forEach(function (m) { m.classList.remove('open'); });
    document.body.style.overflow = '';
  }
  function applyFilter(root) {
    const active = Array.from(root.querySelectorAll('.theatre-toggle.active')).map(function (b) { return b.dataset.amcrTid; });
    root.querySelectorAll('.card').forEach(function (card) {
      const tids = (card.dataset.theatres || '').split(',');
      card.classList.toggle('dimmed', !tids.some(function (t) { return active.indexOf(t) >= 0; }));
    });
  }
  function bind(box) {
    if (!window.__amcrEsc) {
      window.__amcrEsc = true;
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeAll(); });
    }
    box.addEventListener('click', function (e) {
      const t = e.target;
      if (!t || !t.closest) return;
      const lb = t.closest('.list-btn[data-mid]');
      if (lb) {
        if (lb.disabled) return;
        const act = lb.classList.contains('remove') ? 'remove' : 'add';
        box.querySelectorAll('.list-btn[data-mid="' + lb.dataset.mid + '"]').forEach(function (b) {
          b.disabled = true; b.textContent = '…';
        });
        box.__send('toggle', act + ':' + lb.dataset.mid + ':' + Date.now());
        return;
      }
      if (t.closest('[data-amcr-goto]')) {
        closeAll();
        window.scrollTo(0, 0);
        box.__send('goto', 'tracker:' + Date.now());
        return;
      }
      const opener = t.closest('[data-amcr-open]');
      if (opener) {
        const m = box.querySelector('#' + CSS.escape(opener.dataset.amcrOpen));
        if (m) { m.classList.add('open'); document.body.style.overflow = 'hidden'; }
        return;
      }
      if (t.closest('[data-amcr-close]') || t.classList.contains('amcr-overlay')) { closeAll(); return; }
      const tog = t.closest('[data-amcr-tid]');
      if (tog) {
        const root = tog.closest('.amcr');
        if (tog.classList.contains('active') && root.querySelectorAll('.theatre-toggle.active').length === 1) return;
        tog.classList.toggle('active');
        applyFilter(root);
        return;
      }
      const reset = t.closest('[data-amcr-reset]');
      if (reset) {
        const r = reset.closest('.amcr');
        r.querySelectorAll('.theatre-toggle').forEach(function (b) { b.classList.add('active'); });
        applyFilter(r);
      }
    });
  }
}
"""
_inline_component = st.components.v2.component("amc_run_report_inline", js=INLINE_JS, isolate_styles=False)


@st.cache_data(max_entries=20, show_spinner=False)
def _report_html(user_name, run_id, show_times, when, phone, _meta, _movies):
    # Built once per run (+ setting), so the page sends identical HTML and the browser keeps it.
    if phone:
        return report.render_fragment(user_name, _meta, _movies, prefix="r", when_text=when,
                                      show_times=show_times, interactive=True)
    return report.render_frame_page(user_name, _meta, _movies, when, show_times)


def demo_mode() -> bool:
    return truthy(secret("DEMO_MODE", "")) or not secret("AMC_VENDOR_KEY")


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _all_theatres(vendor_key):
    return amc.AmcClient(vendor_key).all_theatres()


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False)
def _geocode(zip_code):
    return amc.geocode_zip(zip_code)


def _is_phone() -> bool:
    try:
        ua = st.context.headers.get("User-Agent", "")
    except Exception:
        return False
    return any(k in ua for k in ("iPhone", "Android", "Mobile"))


def _when(iso) -> str:
    try:
        dt = datetime.fromisoformat(str(iso))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        tz = st.context.timezone
        if tz:
            from zoneinfo import ZoneInfo
            dt = dt.astimezone(ZoneInfo(tz))
        return dt.strftime("%a %b %-d · %-I:%M %p")
    except Exception:
        return str(iso)[:16]


def _go(section):
    st.session_state["section"] = section


def _names(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " & " + names[-1]


def _blip(title, action, extra=""):
    """Toast text: movie title, then what happened, then who else (each on its own line)."""
    lines = ["**{}**".format(title.replace("*", "\\*")), action] + ([extra] if extra else [])
    return "  \n".join(lines)


USER_COLORS = ["#38bdf8", "#f472b6", "#facc15", "#a3e635", "#fb923c", "#c084fc", "#2dd4bf", "#f87171"]


@st.cache_data(ttl=300, show_spinner=False)
def _user_colors_cached(kind, names):
    return {n: USER_COLORS[i % len(USER_COLORS)] for i, n in enumerate(names)}


def _user_colors(store):
    """Each person's letter color on the posters (same order as they were added: JD, Meagan, Kevin…)."""
    names = tuple(u["display_name"] for u in store.list_users())
    return _user_colors_cached(store.kind, names)


def _fill_lengths(store, movies):
    """Movies on the list without a length get it from saved runs (once; then it's stored)."""
    missing = [m for m in movies if not m.get("runtime") and m.get("amc_movie_id")]
    if not missing:
        return
    try:
        found = store.runtimes([m["amc_movie_id"] for m in missing])
        for m in missing:
            if found.get(m["amc_movie_id"]):
                m["runtime"] = found[m["amc_movie_id"]]
                store.update_movie(m["id"], {"runtime": m["runtime"]})
    except Exception:
        pass  # before update_7.sql is run there's nowhere to store it; the column just stays blank


def _refresh_tracker_dates(store, run_movies, zip_code=None):
    """Movies already on the shared list get any new show dates this run found.
    After a default-theater search, their automatic notes (IMAX / DOLBY / ONLY NewCity) are
    refreshed too, so 'ONLY …' stays right as theaters add or drop a movie. Typed notes are kept."""
    found = {m.get("amc_movie_id"): m for m in run_movies}
    default_search = location_of(zip_code) == "default"
    changed = 0
    for t in store.list_tracker():
        m = found.get(t["amc_movie_id"])
        if m is None:
            continue
        if default_search:
            note = merge_auto_note(t.get("notes") or "", movie_note(m))
            if note != (t.get("notes") or ""):
                store.update_movie(t["id"], {"notes": note})
        if t.get("dupe_of"):
            continue  # extra showings share their movie's dates
        new = {to_date(d) for d in m["dates"]} - set(t["dates"])
        if new:
            store.add_dates(t["id"], sorted(new))
            changed += 1
    return changed


def _sync_alist(store, amc_ids=None):
    """Set A-List AVAIL from AMC for movies on the shared list (every movie that still has upcoming
    dates, or just amc_ids). AMC's clear YES/NO overwrites what's there; unclear answers change nothing.
    Returns how many rows changed. Never raises — a failed check just leaves the column alone."""
    if demo_mode():
        return 0
    try:
        rows = store.list_tracker()
        if amc_ids is not None:
            want = set(amc_ids)
            rows = [r for r in rows if r["amc_movie_id"] in want]
        else:
            today = _today()
            rows = [r for r in rows if not r["dates"] or max(r["dates"]) >= today]
        flags = amc.AmcClient(secret("AMC_VENDOR_KEY")).a_list([r["amc_movie_id"] for r in rows])
        changed = 0
        for r in rows:
            flag = flags.get(r["amc_movie_id"])
            if flag is None:
                continue
            value = "YES" if flag else "NO"
            if r.get("alist_available") != value:
                store.update_movie(r["id"], {"alist_available": value})
                changed += 1
        if changed:
            st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
        return changed
    except Exception:
        return 0


BATTERY = ["#22c55e", "#a3e635", "#facc15", "#fb923c", "#ef4444"]  # 0 green ... 4 red


def _weeks_with_counts(key, picked, today):
    """'4-10 [2], 11-17 [0], …' — how many showtimes on the list fall in each Friday-Thursday week.
    Weeks that are over (their Thursday has passed) are left off."""
    parts = []
    for a, b in friday_week_ranges(*key):
        if b < today:
            continue
        n = sum(1 for d in picked if a <= d <= b)
        if n >= 5:
            num = '<span class="wk-n over">{}!</span>'.format(n)
        else:
            num = '<span class="wk-n" style="color:{}">{}</span>'.format(BATTERY[n], n)
        parts.append("{}-{} [{}]".format(a.day, b.day, num))
    return ", ".join(parts)


def _today():
    """Today in the viewer's time zone (falls back to the server's)."""
    from datetime import date as _date, datetime as _dt
    try:
        tz = st.context.timezone
        if tz:
            from zoneinfo import ZoneInfo
            return _dt.now(ZoneInfo(tz)).date()
    except Exception:
        pass
    return _date.today()


def _go_to_tracker():
    st.session_state["section"] = "Tracker"


# ── Landing page (the bare URL) ───────────────────────────────────────────────
def landing(user_pages):
    st.markdown(CSS, unsafe_allow_html=True)
    st.title("🎬 AMC Movie Tracker")
    st.write("Who's this?")
    for page in user_pages:
        st.page_link(page, label=page.title, icon="🍿")
    st.caption("Tip: bookmark your own page, or add it to your iPhone Home Screen "
               "(Share → Add to Home Screen).")


# ── Per-user page ─────────────────────────────────────────────────────────────
def user_page(slug):
    st.markdown(CSS, unsafe_allow_html=True)
    store = get_store()
    user = store.get_user(slug)
    if not user:
        st.error("No user called '{}'.".format(slug))
        return

    if st.session_state.get("slug") != slug:  # one browser visiting a different person's page
        for k in [k for k in st.session_state if k.startswith(("set_", "run_", "trk_"))]:
            del st.session_state[k]
        st.session_state["slug"] = slug
        st.session_state["section"] = st.query_params.get("tab", "Home").title()
        st.session_state.pop("current_run", None)
    if st.session_state.pop("goto_home", False):  # set before the tab bar is drawn
        st.session_state["section"] = "Home"
    if st.session_state.get("section") not in SECTIONS:  # e.g. tapped the selected tab again
        st.session_state["section"] = st.session_state.get("section_last", "Home")
    st.session_state["section_last"] = st.session_state["section"]

    if store.kind == "local":
        st.info("Local test mode — data is saved on this computer only. Add Supabase keys to share it.",
                icon="💾")
    if demo_mode():
        st.warning("Demo mode — searches return sample movies, not real AMC data.", icon="🧪")

    st.segmented_control(
        "Section", SECTIONS, key="section", label_visibility="collapsed",
        format_func=(lambda s: s) if _is_phone() else (lambda s: "{} {}".format(ICONS[s], s)),
    )
    section = st.session_state.get("section") or "Home"
    st.query_params["tab"] = section.lower()

    {"Home": home, "Tracker": tracker, "Settings": settings,
     "History": history}[section](store, user)


# ── Home ──────────────────────────────────────────────────────────────────────
def _places(store, slug):
    """Places this person has searched, most recent first: 'default' and/or ZIP codes."""
    out = []
    for r in store.list_runs(slug):
        loc = location_of(r.get("zip"))
        if loc not in out:
            out.append(loc)
    return out


def _switch_place(store, slug, key):
    latest = store.list_runs(slug, st.session_state[key])[:1]
    if latest:
        st.session_state["current_run"] = latest[0]["id"]


def home(store, user):
    slug = user["slug"]
    if not st.session_state.get("current_run"):
        # Coming back to the site: show the latest run for the saved setting (its own track),
        # or the latest run anywhere if that place hasn't been searched yet.
        latest = store.list_runs(slug, location_of(user.get("zip")))[:1]
        if latest:
            st.session_state["current_run"] = latest[0]["id"]
    run_id = st.session_state.get("current_run")
    meta = _cached_run(store, run_id, store.kind)[0] if run_id else None
    if run_id and not meta:  # that run was deleted (e.g. pruned)
        st.session_state.pop("current_run", None)
        _cached_run.clear()
        st.rerun()
    if meta:
        # Results showing: one slim line, so the report starts near the top of the page.
        loc = location_of(meta.get("zip"))
        days = user["days"]  # always the saved setting, so a new day count takes effect on the next run
        bar = st.container(horizontal=True, vertical_alignment="center", key="results_bar")
        phone = _is_phone()
        bar.markdown("**{}**".format(user["display_name"]) if phone
                     else "**Hi, {}**".format(user["display_name"]))
        places = _places(store, slug)
        if len(places) > 1:  # switch between the places you've searched
            pkey = "home_place_{}".format(run_id)
            bar.selectbox("Place", places, index=places.index(loc) if loc in places else 0,
                          format_func=location_label, key=pkey, label_visibility="collapsed",
                          width=170 if phone else 210, on_change=_switch_place, args=(store, slug, pkey))
        else:
            bar.markdown(location_label(loc))
        bar.markdown("{}d".format(days) if phone else "{} days".format(days))
        if bar.button("▶️" if phone else "▶️ Run again", type="primary",
                      help="Search {} again".format(location_label(loc))):
            if run_search(store, user, meta.get("zip"), user["theatre_count"], days):
                st.rerun()
            return
        render_run(store, user, run_id, key="home", show_shot=False, toolbar=bar)
        return

    st.title("Hi, {} 👋".format(user["display_name"]))
    st.markdown(
        '<div class="summary"><div><b>{}</b><span>ZIP code</span></div>'
        '<div><b>{}</b><span>Theaters</span></div><div><b>{}</b><span>Days ahead</span></div></div>'
        .format(user.get("zip") or "Default",
                user["theatre_count"] if user.get("zip") else len(default_slugs()),
                user["days"]), unsafe_allow_html=True)
    if not user.get("zip"):
        st.caption("No ZIP set, so searches use the default theaters: River East, Roosevelt Collection "
                   "and NewCity.")

    if st.button("▶️  Run Using My Defaults", type="primary", width="stretch"):
        if run_search(store, user, user.get("zip"), user["theatre_count"], user["days"]):
            st.rerun()
    b1, b2 = st.columns(2)
    b1.button("⚙️  Change Search Settings", width="stretch", on_click=_go, args=("Settings",))
    b2.button("🕘  My Last 5 Runs", width="stretch", on_click=_go, args=("History",))


def run_search(store, user, zip_code, count, days):
    """Runs the AMC search, saves it to history, and shows it on Home. Returns True on success."""
    ok = False
    with st.status("Searching AMC…", expanded=True) as status:
        try:
            if demo_mode():
                theatres = amc.demo_theatres(count if zip_code else len(default_slugs()), not zip_code)
            elif not zip_code:
                st.write("🎬 Using the default theaters…")
                theatres = amc.by_slugs(_all_theatres(secret("AMC_VENDOR_KEY")), default_slugs())
                if not theatres:
                    status.update(label="Couldn't find the default theaters on AMC", state="error")
                    return
                count = len(theatres)
            else:
                st.write("📍 Finding theaters near {}…".format(zip_code))
                lat, lon = _geocode(zip_code)
                if lat is None:
                    status.update(label="Couldn't find ZIP {}".format(zip_code), state="error")
                    return
                theatres = amc.nearest(_all_theatres(secret("AMC_VENDOR_KEY")), lat, lon, count)
                if not theatres:
                    status.update(label="No AMC theaters found near {}".format(zip_code), state="error")
                    return
            for t in theatres:
                st.write("• {}{}".format(t["name"], "" if t.get("miles") is None
                                          else " — {:.1f} mi".format(t["miles"])))

            bar = st.progress(0.0, text="Checking showtimes…")
            prog = lambda frac, msg: bar.progress(min(frac, 1.0), text=msg)
            if demo_mode():
                results = amc.demo_scan(theatres, days, prog)
            else:
                results = amc.AmcClient(secret("AMC_VENDOR_KEY")).scan(theatres, days, prog)

            meta = {"run_at": datetime.now(timezone.utc).isoformat(), "zip": zip_code,
                    "theatre_count": count, "days": days, "theatres": theatres,
                    "empty_days": results["empty_days"]}
            store.flag_new(user["slug"], results["movies"], location_of(zip_code))
            st.write("📸 Saving screenshot & history…")
            png = snapshot.render(user["display_name"], meta, results["movies"], st.context.timezone)
            run_id = store.save_run(user["slug"], meta, results["movies"], png)
            st.session_state["current_run"] = run_id
            n = _refresh_tracker_dates(store, results["movies"], zip_code)
            if n:
                st.write("📋 Added new show dates to {} movie{} on the shared list".format(n, "" if n == 1 else "s"))
            st.write("🎟️ Checking A-List for the shared list…")
            n = _sync_alist(store)
            if n:
                st.write("🎟️ Updated A-List AVAIL on {} row{}".format(n, "" if n == 1 else "s"))
            status.update(label="Found {} movies".format(len(results["movies"])),
                          state="complete", expanded=False)
            ok = True
        except amc.AmcError as e:
            status.update(label="AMC error: {}".format(e), state="error")
        except Exception as e:  # keep the page alive and show what broke
            status.update(label="Something went wrong: {}".format(e), state="error")
            st.exception(e)
    return ok


# ── Run results (used on Home and in History) ────────────────────────────────
def render_run(store, user, run_id, key, show_shot=True, toolbar=None):
    meta, movies, png = _cached_run(store, run_id, store.kind)
    if not meta:
        _cached_run.clear()
        st.warning("That run is no longer saved.")
        return
    movies = sorted(movies, key=lambda m: (str(m["dates"][0]) if m["dates"] else "", m["title"].lower()))
    when = _when(meta["run_at"])
    show_times = bool(user.get("show_times"))

    stamp = str(meta["run_at"])[:16].replace(":", "").replace("T", "_")
    name = user["display_name"]
    with (toolbar or st.container()).popover("⬇️" if _is_phone() else "⬇️ Download", help="Download this run"):
        st.download_button("🌐 Report (.html)", lambda: report.render_page(name, meta, movies, when, show_times),
                           "amc_report_{}.html".format(stamp), "text/html", key="{}_html".format(key),
                           on_click="ignore", width="stretch")
        st.download_button("📊 Excel", lambda: exports.run_xlsx(name, meta, movies, png),
                           "amc_run_{}.xlsx".format(stamp), key="{}_xlsx".format(key), on_click="ignore",
                           width="stretch")
        st.download_button("📄 CSV", lambda: exports.run_csv(meta, movies), "amc_run_{}.csv".format(stamp),
                           "text/csv", key="{}_csv".format(key), on_click="ignore", width="stretch")
        if png:
            st.download_button("📸 Screenshot", png, "amc_run_{}.png".format(stamp), "image/png",
                               key="{}_png".format(key), on_click="ignore", width="stretch")
            if show_shot:
                st.image(png, width="stretch")

    tracked = {str(t["amc_movie_id"]): list(t["users"]) for t in store.list_tracker() if not t.get("dupe_of")}
    phone = _is_phone()
    html = _report_html(user["display_name"], run_id, show_times, when, phone, meta, movies)
    res = (_inline_component if phone else _report_component)(
                            key="report_{}_{}".format(key, "phone" if phone else "desk"),
                            data={"html": html, "tracked": tracked, "me": user["display_name"],
                                  "colors": _user_colors(store)},
                            on_toggle_change=lambda: None, on_goto_change=_go_to_tracker)
    if res and res.toggle:
        action, mid = res.toggle.split(":")[:2]
        m = next((x for x in movies if str(x.get("amc_movie_id")) == mid), None)
        if m and action == "add":
            others = [u for u in tracked.get(mid, []) if u != user["display_name"]]
            store.add_to_tracker(user["display_name"], {**m, "dates": [to_date(d) for d in m["dates"]]})
            _sync_alist(store, [m["amc_movie_id"]])
            st.toast(_blip(m["title"], "Added to the list",
                           "{} added it too!".format(_names(others)) if others else ""), icon="✅")
        elif m and action == "remove":
            others = [u for u in tracked.get(mid, []) if u != user["display_name"]]
            store.remove_from_tracker(user["display_name"], m["amc_movie_id"])
            st.toast(_blip(m["title"], "Removed from the list",
                           "{} still {} it".format(_names(others), "has" if len(others) == 1 else "have")
                           if others else ""), icon="➖")
        st.rerun()  # refresh the +/- state from the database


# ── Shared tracker ────────────────────────────────────────────────────────────
def _tracker_changed(store, ed_key, ids, headers):
    changes = st.session_state[ed_key].get("edited_rows", {})
    saved = 0
    for idx, change in changes.items():
        movie_id = ids[int(idx)]
        header = headers[int(idx)]
        fields = {}
        for col, val in change.items():
            if col == "DATE":
                try:
                    fields["dates"] = parse(val, header)
                except ValueError as e:
                    st.toast("Date not saved: {}".format(e), icon="⚠️")
            elif col == "MOVIE":
                if (val or "").strip():
                    fields["title"] = val.strip()
            elif col == "USER":
                fields["users"] = [u.strip() for u in (val or "").split(",") if u.strip()]
            elif col == "NOTES":
                fields["notes"] = val or ""
            elif col in CHOICE_COLS:
                fields[CHOICE_COLS[col][0]] = (val or "").strip()
            elif col == "THEATER":
                fields["theater"] = (val or "").strip()
                fields["showtime"] = ""  # the old time belonged to the old theater
            elif col in BOOL_COLS:
                fields[BOOL_COLS[col]] = bool(val)
        if fields:
            store.update_movie(movie_id, fields)
            saved += 1
    st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
    if saved:
        st.toast("Saved", icon="✅")


def _card_theater(store, movie_id, wkey):
    store.update_movie(movie_id, {"theater": st.session_state[wkey] or "", "showtime": ""})
    st.toast("Saved", icon="✅")


def _card_changed(store, movie_id, field, wkey):
    val = st.session_state[wkey]
    store.update_movie(movie_id, {field: ("" if val is None else val)})
    st.toast("Saved", icon="✅")


def tracker(store, user):
    st.title("📋 Shared tracker")
    all_movies = exports.sort_tracker(store.list_tracker())
    _fill_lengths(store, all_movies)
    movies = all_movies

    bar = st.container(horizontal=True, vertical_alignment="center")
    view = bar.segmented_control("View", ["Table", "Cards"], key="trk_view",
                                 default="Table",
                                 label_visibility="collapsed") or "Table"
    places = store.all_places()
    if places:
        mine = location_of(user.get("zip"))
        if st.session_state.get("trk_place") not in places:
            st.session_state["trk_place"] = mine if mine in places else places[0]
        bar.selectbox("Showtimes from", places, key="trk_place", format_func=location_label,
                      label_visibility="collapsed", width=200,
                      help="Which search's theaters the showtimes pop-up shows")
    bar.button("🔄", help="Refresh to see everyone's latest changes")
    today = _today()
    with bar.popover("⬇️ Export"):
        st.download_button("📊 Excel (.xlsx)", lambda: exports.tracker_xlsx(all_movies, today), "amc_tracker.xlsx",
                           width="stretch", on_click="ignore")
        st.download_button("📄 CSV (.csv)", lambda: exports.tracker_csv(all_movies, today), "amc_tracker.csv",
                           "text/csv", width="stretch", on_click="ignore")

    if all_movies and not movies:
        st.info("No movies on the list are showing at the theaters you picked.")
        return
    if not movies:
        st.info("The tracker is empty. Run a search on Home and add movies from the results.")
        undo = st.session_state.get("trk_undo")
        if undo:  # removed the last one: still offer Undo
            row = st.container(horizontal=True, vertical_alignment="center")
            row.button("↩️ Undo", key="trk_undo_btn", type="primary", on_click=_undo_remove, args=(store,))
            row.caption(_undo_label(undo))
        return
    st.caption("Edits save automatically. Click a movie's dates to see every showtime.")

    ver = st.session_state.get("trk_ver", 0)
    click = _date_click(key="trk_date_click", on_open_change=lambda: None)
    then_pick = st.session_state.pop("trk_then_pick", None)  # "Save & select showtime" was pressed
    then_theater = st.session_state.pop("trk_then_theater", None)  # a new extra showing was just added
    if then_theater:
        hit = next((m for m in movies if m["id"] == then_theater), None)
        if hit:
            _theater_dialog(store, hit, "new-extra-{}".format(ver))
    elif then_pick:
        hit = next((m for m in movies if m["id"] == then_pick), None)
        if hit:
            _pick_dialog(store, hit, "after-theater-{}".format(ver))
    elif click and click.open:
        kind, mid = click.open.split(":")[:2]
        hit = next((m for m in movies if m["id"] == int(mid)), None)
        if hit and kind == "dup":
            _add_extra(store, hit)
        elif hit and kind == "undup":
            _remove_extra(store, hit)
        elif hit and kind == "pick":
            _pick_dialog(store, hit, click.open)
        elif hit and kind == "theater":
            _theater_dialog(store, hit, click.open)
        elif hit:
            _showtimes_dialog(store, hit, st.session_state.get("trk_place"), click.open)

    # showtimes chosen on the list, by date — counted per A-List week beside each month
    picked = [d for d in (showtime_date(m.get("showtime"), today) for m in all_movies) if d]

    for label, key, group in exports.tracker_groups(movies, today):
        archived = key == exports.ARCHIVE
        if archived:
            st.markdown('<div class="month-h archived">🗄️ Archived · {} movie{} whose last date has passed</div>'
                        .format(len(group), "" if len(group) == 1 else "s"), unsafe_allow_html=True)
        else:
            wk = _weeks_with_counts(key, picked, today) if key[0] != 9999 else ""
            weeks = ' <span class="weeks">({})</span>'.format(wk) if wk else ""
            st.markdown('<div class="month-h">{}{}</div>'.format(label, weeks), unsafe_allow_html=True)
        if view == "Table":
            _month_table(store, key, group, ver)
        else:
            for m in group:
                _movie_card(store, key, m, ver)

    undo = st.session_state.get("trk_undo")
    with st.expander("✏️ Edit a movie's dates"):
        opts = {m["id"]: m["title"] for m in all_movies if not m.get("dupe_of")}
        eid = st.selectbox("Movie", list(opts), format_func=opts.get, key="trk_edit_pick")
        em = next(m for m in all_movies if m["id"] == eid)
        etext = st.text_input("Dates", value=compact(em["dates"], exports.ARCHIVE),
                              key="trk_edit_text_{}_{}".format(eid, ver),
                              help="Like: Nov 16-19, 26-30, Dec 1-3  (or 16-19 & 21 for this month)")
        if st.button("Save dates", key="trk_edit_save"):
            first = em["dates"][0] if em["dates"] else _today()
            try:
                store.update_movie(eid, {"dates": parse(etext, (first.year, first.month))})
                st.session_state["trk_ver"] = ver + 1
                st.toast(_blip(em["title"], "Dates updated"), icon="✅")
                st.rerun()
            except ValueError as e:
                st.error("Couldn't read those dates: {}".format(e))

    with st.expander("🗑️ Remove a movie from the tracker", expanded=bool(undo)):
        options = {m["id"]: "{} ({})".format(m["title"], compact(m["dates"])) for m in movies
                   if not m.get("dupe_of")}
        mid = st.selectbox("Movie", list(options), format_func=options.get, key="trk_del_pick")
        row = st.container(horizontal=True, vertical_alignment="center")
        if row.button("Remove it", key="trk_del_btn"):
            target = next(m for m in movies if m["id"] == mid)
            target = {**target, "extras": [dict(m) for m in all_movies if m.get("dupe_of") == mid]}
            others = [u for u in target["users"] if u != user["display_name"]]
            if others or user["display_name"] not in target["users"]:
                _confirm_remove(store, user, target, others)
            else:
                _remove_row(store, target)
        if undo:
            row.button("↩️ Undo", key="trk_undo_btn", type="primary", on_click=_undo_remove, args=(store,))
            row.caption(_undo_label(undo))


def _add_extra(store, movie):
    new_id = store.add_extra(movie["id"])
    st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
    if new_id:
        st.session_state["trk_then_theater"] = new_id  # go straight to picking its theater
        st.toast(_blip(movie["title"], "Extra showing added", "Pick its theater and showtime"), icon="➕")
    st.rerun()


def _remove_extra(store, extra):
    store.delete_movie(extra["id"])
    st.session_state["trk_undo"] = dict(extra)
    st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
    when = " · ".join(x for x in (extra.get("theater"), extra.get("showtime")) if x)
    st.toast(_blip(extra["title"], "Extra showing removed", when), icon="➖")
    st.rerun()


def _remove_row(store, target):
    store.delete_movie(target["id"])  # its extra showings go with it
    st.session_state["trk_undo"] = dict(target)  # full copy: names, dates, checkboxes, notes, extras
    st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
    st.toast(_blip(target["title"], "Removed from the list", "Tap Undo to put it back"), icon="🗑️")
    st.rerun()


def _undo_label(snap):
    if snap.get("dupe_of"):
        return "Removed an extra showing of “{}”".format(snap["title"])
    return "Removed “{}”".format(snap["title"])


def _undo_remove(store):
    snap = st.session_state.pop("trk_undo", None)
    keep = ("users", "notes", "runtime", "theater", "showtime", "alist_available", "jonathan_purchased",
            "needs_refund", "needs_alternative")
    if snap and snap.get("dupe_of"):  # one extra showing
        if store.add_extra(snap["dupe_of"], {k: snap.get(k) for k in keep}) is None:
            st.toast("Couldn't put it back: its movie is no longer on the list", icon="⚠️")
            return
        st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
        st.toast(_blip(snap["title"], "Extra showing put back"), icon="↩️")
    elif snap:
        new_id = store.restore_movie(snap)
        for x in snap.get("extras") or []:
            if new_id:
                store.add_extra(new_id, {k: x.get(k) for k in keep})
        st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
        st.toast(_blip(snap["title"], "Put back on the list"), icon="↩️")


@st.dialog("Remove this movie?")
def _confirm_remove(store, user, target, others):
    st.write("**{}**".format(target["title"]))
    if others:
        st.warning("{} {} added this movie. Removing it takes it off the list for everyone.".format(
            _names(others), "has" if len(others) == 1 else "have"), icon="👥")
    if user["display_name"] not in target["users"]:
        st.caption("You haven't added this one yourself.")
    n = len(target.get("extras") or [])
    if n:
        st.caption("Its {} extra showing{} will be removed too.".format(n, "" if n == 1 else "s"))
    with st.container(key="reset_zone_remove"):
        if st.button("Yes, remove it", width="stretch"):
            _remove_row(store, target)
    if st.button("Cancel", width="stretch"):
        st.rerun()


# The tracker's DATE cells are drawn as links; this catches their click and opens the
# showtimes pop-up on this page instead of a new browser tab.
_DATE_CLICK_JS = """
export default function (component) {
  const { setTriggerValue } = component;
  window.__amcDateSend = setTriggerValue;
  if (window.__amcOpenPatched) return;
  window.__amcOpenPatched = true;
  const realOpen = window.open;
  window.open = function (url) {
    const m = String(url || '').match(/#amc-(showtimes|pick|theater|dup|undup)=(\\d+)#/);
    if (m && window.__amcDateSend) { window.__amcDateSend('open', m[1] + ':' + m[2] + ':' + Date.now()); return null; }
    return realOpen.apply(window, arguments);
  };
}
"""
_date_click = st.components.v2.component("amc_tracker_date_click", js=_DATE_CLICK_JS, isolate_styles=False)


def _run_window(run):
    """The dates a run searched. Counted narrowly (the server may run on UTC while we're on Chicago
    time), so a day is only treated as searched when it surely was."""
    from datetime import datetime as _dt, timedelta as _td
    from zoneinfo import ZoneInfo
    try:
        at = _dt.fromisoformat(str(run["run_at"]).replace("Z", "+00:00"))
        if at.tzinfo is None:
            at = at.replace(tzinfo=ZoneInfo("UTC"))
        days = int(run.get("days") or 0)
    except (TypeError, ValueError):
        return None
    if days < 1:
        return None
    start = max(at.astimezone(ZoneInfo("UTC")).date(), at.astimezone(ZoneInfo("America/Chicago")).date())
    end = min(at.astimezone(ZoneInfo("UTC")).date(), at.astimezone(ZoneInfo("America/Chicago")).date()) \
        + _td(days=days - 1)
    return start, end


def _current_showtimes(store, movie):
    """Upcoming showtimes for a movie as of the latest searches.

    For each theater and date, only the NEWEST saved run that searched that theater on that day counts —
    even when the movie isn't in that run at all. So a showtime AMC cancelled (or a day the movie
    stopped playing) drops off instead of lingering from an older run.
    Returns ({tid: {"name", "dates": {date_str: shows}}}, {tid: theatre meta}, {tid: {places}})."""
    from datetime import timedelta as _td
    today = _today()
    results = {r.get("run_id"): r for r in store.showtimes(movie["amc_movie_id"])}
    newest = {}  # (tid, date) -> run id of the newest run that searched it
    info, places = {}, {}
    for run in sorted(store.run_coverage(), key=lambda r: str(r["run_at"]), reverse=True):
        place = location_of(run.get("zip"))
        for t in run.get("theatres") or []:
            info.setdefault(str(t["id"]), t)
            places.setdefault(str(t["id"]), set()).add(place)
        win = _run_window(run)
        if not win:
            continue
        d = max(win[0], today)
        while d <= win[1]:
            for t in run.get("theatres") or []:
                newest.setdefault((str(t["id"]), str(d)), run["id"])
            d += _td(days=1)
    out = {}
    for r in sorted(results.values(), key=lambda r: str(r["run_at"]), reverse=True):
        for tid, th in (r.get("theatres") or {}).items():
            for d, shows in (th.get("dates") or {}).items():
                if to_date(d) < today or not shows:
                    continue
                owner = newest.get((str(tid), d))
                if owner is not None and owner != r.get("run_id"):
                    continue  # a newer search of this theater/day didn't have it (or had other times)
                out.setdefault(str(tid), {"name": th.get("name", str(tid)), "dates": {}})["dates"] \
                    .setdefault(d, shows)
    return out, info, places


def _merged_showtimes(store, movie, place=None):
    """Current showtimes for a tracked movie at one place's theaters, limited to its list dates."""
    keep = {str(d) for d in movie["dates"] if d >= _today()}
    cur, info, places = _current_showtimes(store, movie)
    merged = {}
    for tid, th in cur.items():
        if place and place not in places.get(tid, {place}):
            continue  # only the theaters from the search picked on the tracker
        dates = {d: v for d, v in th["dates"].items() if d in keep}
        if dates:
            merged[tid] = {"name": th["name"], "dates": dates}
    return merged, info


@st.dialog("🎟️ Showtimes", width="large")
def _showtimes_dialog(store, movie, place=None, opened=""):
    title = movie["title"]
    st.markdown("### [{}]({})".format(title, movie["movie_url"]) if movie.get("movie_url") else "### " + title)
    upcoming = [d for d in movie["dates"] if d >= _today()]
    merged, info = _merged_showtimes(store, movie, place)
    line = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
    line.caption(" · ".join(x for x in (compact(upcoming, exports.ARCHIVE) or "no upcoming dates",
                                        ", ".join(movie["users"]) or "nobody yet",
                                        length_label(movie.get("runtime"))) if x))
    show_aud = False
    if report.has_auditoriums(merged):
        # a fresh key for every opening, so it always starts switched off
        show_aud = line.toggle("Show theater numbers", value=False, key="aud_{}_{}".format(movie["id"], opened))
    covered = {d for th in merged.values() for d in th["dates"]}
    other = [d for d in movie["dates"] if d >= _today() and str(d) not in covered]
    # "IMAX only" / "DOLBY only", like the showtime picker — only when there are such showings
    have = {f for th in merged.values() for shows in th["dates"].values() for x in shows
            for f in (x.get("formats") or []) if f in report.PREMIUM}
    on = [f for f in report.PREMIUM if f in have and line.toggle(
        "{} only".format(f.upper()), value=False, key="dprem_{}_{}_{}".format(f, movie["id"], opened))]
    if on:
        merged = report.only_formats(merged, on)
    if place:
        st.caption("Showtimes from **{}** searches (change it with the dropdown on the tracker)."
                   .format(location_label(place)))
    if not merged:
        st.info("No saved showtimes for these dates from {} yet. They'll appear after a search "
                "there includes this movie.".format(location_label(place) if place else "any search"))
    st.html(report.showtimes_panel(merged, info, other, show_aud=show_aud,
                                   dim=[f for f in report.PREMIUM if on and f not in on]))


@st.cache_data(ttl=300, show_spinner=False)
def _theater_options_cached(kind):
    return sorted({short_theatre(n) for n in get_store().all_theatre_names()})


def _theater_options():
    """Short theater names (NewCity, River East, …) from everyone's saved searches."""
    try:
        return _theater_options_cached(get_store().kind)
    except Exception:
        return []


def _theater_link(m):
    return "https://www.amctheatres.com/#amc-theater={}#{}".format(m["id"], m.get("theater") or "—")


def _movie_theaters(store, movie, place=None):
    """Short names of theaters with upcoming saved showtimes for this movie, from searches of
    one place (the tracker's dropdown: default theaters or a ZIP) — same set as the DATE pop-up."""
    return sorted(n for n in _movie_theater_formats(store, movie, place) if n)


def _movie_theater_formats(store, movie, place=None):
    """{short theater name: {'IMAX', 'Dolby'…}} for theaters with upcoming showtimes (one place)."""
    out = {}
    cur, _info, places = _current_showtimes(store, movie)
    for tid, th in cur.items():
        if place and place not in places.get(tid, {place}):
            continue
        fm = out.setdefault(short_theatre(th.get("name", "")), set())
        fm.update(f for shows in th["dates"].values() for s in shows for f in (s.get("formats") or [])
                  if f in ("IMAX", "Dolby"))
    return out


def _fmt_marks(formats):
    """Markdown badges for pick lists: IMAX on dark, DOLBY on blue."""
    marks = []
    if "IMAX" in formats:
        marks.append(":gray-background[***IMAX***]")
    if "Dolby" in formats:
        marks.append(":blue-background[***DOLBY***]")
    return " ".join(marks)


def _save_theater(store, movie, theater):
    fields = {"theater": theater}
    if theater != movie.get("theater"):
        fields["showtime"] = ""  # the old time belonged to the old theater
    store.update_movie(movie["id"], fields)
    st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1


@st.dialog("🏢 Choose a theater")
def _theater_dialog(store, movie, opened=""):
    st.markdown("**{}**".format(movie["title"]))
    place = st.session_state.get("trk_place")
    tfmts = _movie_theater_formats(store, movie, place)
    names = sorted(n for n in tfmts if n)
    where = location_label(place) if place else "saved searches"
    if not names:
        st.info("No saved upcoming showtimes for this movie from {} yet, so there are no theaters to pick. "
                "Change the dropdown on the tracker to see another search's theaters.".format(where))
        return
    st.caption("Theaters showing it in **{}** searches (change it with the dropdown on the tracker)".format(where))
    current = movie.get("theater")
    choice = st.radio("Theater", names, index=names.index(current) if current in names else None,
                      key="theater_{}_{}".format(movie["id"], opened), label_visibility="collapsed",
                      format_func=lambda n: "{} {}".format(n, _fmt_marks(tfmts.get(n, ()))).strip())
    row = st.container(horizontal=True)
    if row.button("Save", type="primary", disabled=not choice):
        _save_theater(store, movie, choice)
        st.toast(_blip(movie["title"], "Theater set", choice), icon="🏢")
        st.rerun()
    if row.button("Save & select showtime", disabled=not choice):
        _save_theater(store, movie, choice)
        st.session_state["trk_then_pick"] = movie["id"]  # open the showtime picker next
        st.rerun()
    if current and st.button("Clear theater", type="tertiary"):
        _save_theater(store, movie, "")
        st.rerun()


def _pick_link(m):
    if m.get("showtime"):
        label = m["showtime"]
    elif m.get("theater"):
        label = "Choose…"
    else:
        label = "—"
    return "https://www.amctheatres.com/#amc-pick={}#{}".format(m["id"], label)


def _theater_showtimes(store, movie, theater):
    """Current upcoming showtimes for a movie at one theater (by short name), as of the latest searches:
    [(label, date, time, aud, url)] in date/time order."""
    seen, out = set(), []
    cur, _info, _places = _current_showtimes(store, movie)
    for th in cur.values():
        if short_theatre(th.get("name", "")) != theater:
            continue
        for d, shows in th["dates"].items():
            for s in shows:
                if (d, s["time"]) in seen:
                    continue
                seen.add((d, s["time"]))
                prem = [f.upper() for f in ("IMAX", "Dolby") if f in (s.get("formats") or [])]
                label = "{} · {}{}{}".format(to_date(d).strftime("%a %b %-d"), s["time"],
                                             " · T{}".format(s["aud"]) if s.get("aud") is not None else "",
                                             "".join(" " + p for p in prem))
                out.append((label, d, s.get("sort") or _time_key(s["time"]), s.get("url"),
                            {"theater": th.get("name", theater), "time": s["time"], "aud": s.get("aud"),
                             "premium": prem[0] if prem else None, "premiums": prem}))
    out.sort(key=lambda x: (x[1], x[2]))
    return out


def _style_showtime(label, dim=()):
    """'Tue Dec 8 · 7:20 PM · T2 IMAX' -> the same with IMAX/DOLBY drawn as badges.
    dim: formats the IMAX/DOLBY-only switches aren't showing, drawn in plain grey instead."""
    out = label
    if out.endswith(" DOLBY"):
        out = out[:-6] + (" :gray[*DOLBY*]" if "DOLBY" in dim else " :blue-background[***DOLBY***]")
    if " IMAX" in out:
        out = out.replace(" IMAX", " :gray[*IMAX*]" if "IMAX" in dim else " :gray-background[***IMAX***]", 1)
    return out


def _time_key(t):
    try:
        from datetime import datetime as _dt
        return _dt.strptime(t, "%I:%M %p").strftime("%H:%M")
    except ValueError:
        return t


@st.dialog("🕒 Choose a showtime")
def _pick_dialog(store, movie, opened=""):
    st.markdown("**{}**".format(movie["title"]))
    theater = movie.get("theater")
    if not theater:
        st.info("Pick a THEATER in that row first, then click SHOWTIME again.")
        return
    shows = _theater_showtimes(store, movie, theater)
    head = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
    head.caption("Upcoming showtimes at **{}**".format(theater))
    # "IMAX only" / "DOLBY only" — offered only when there are such showings; a fresh key per opening
    # so they always start switched off
    on = [p for p in ("IMAX", "DOLBY") if any(p in s[4]["premiums"] for s in shows)
          and head.toggle("{} only".format(p), value=False, key="prem_{}_{}_{}".format(p, movie["id"], opened))]
    if on:
        shows = [s for s in shows if set(s[4]["premiums"]) & set(on)]
    if not shows:
        st.info("No saved upcoming showtimes for this movie at {}. They come from searches that include "
                "that theater.".format(theater))
    else:
        labels = [s[0] for s in shows]
        current = movie.get("showtime")
        choice = st.radio("Showtime", labels, index=labels.index(current) if current in labels else None,
                          key="pick_{}_{}".format(movie["id"], opened), label_visibility="collapsed",
                          format_func=lambda l: _style_showtime(l, [p for p in ("IMAX", "DOLBY")
                                                                      if on and p not in on]))
        url = next((s[3] for s in shows if s[0] == choice), None)
        info = next((s[4] for s in shows if s[0] == choice), None)
        if info:  # a ready-to-paste line; the copy button is at the right end of the box
            st.code(copy_line(movie["title"], info["theater"], info["time"], movie.get("runtime"),
                              info["aud"], info["premium"]), language=None, wrap_lines=True)
        row = st.container(horizontal=True)
        if row.button("Save", type="primary", disabled=not choice):
            store.update_movie(movie["id"], {"showtime": choice})
            st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
            st.toast(_blip(movie["title"], "Showtime set", choice), icon="🕒")
            st.rerun()
        if url and choice:
            row.link_button("🎟️ Tickets", url)
    if movie.get("showtime") and st.button("Clear showtime", type="tertiary"):
        store.update_movie(movie["id"], {"showtime": ""})
        st.session_state["trk_ver"] = st.session_state.get("trk_ver", 0) + 1
        st.rerun()


def _date_link(m, header):
    text = compact(m["dates"], header) if m["dates"] else ""
    return "https://www.amctheatres.com/#amc-showtimes={}#{}".format(m["id"], text) if text else None


def _extra_link(m):
    if m.get("dupe_of"):
        return "https://www.amctheatres.com/#amc-undup={}#－".format(m["id"])
    return "https://www.amctheatres.com/#amc-dup={}#＋".format(m["id"])


def _month_table(store, header, group, ver):
    df = pd.DataFrame([{
        "DATE": _date_link(m, header),
        "MOVIE": "{}#{}".format(m.get("movie_url") or "https://www.amctheatres.com/movies", m["title"]),
        "LENGTH": length_label(m.get("runtime")),
        "THEATER": _theater_link(m),
        "SHOWTIME": _pick_link(m),
        "USER": ", ".join(m["users"]),
        **{col: (m.get(field) or BLANK) for col, (field, _) in CHOICE_COLS.items()},
        **{col: bool(m[field]) for col, field in BOOL_COLS.items()},
        EXTRA_COL: _extra_link(m),
        "NOTES": m.get("notes") or "",
    } for m in group])
    ed_key = "trk_{}_{}_{}".format(header[0], header[1], ver)
    # Typed dates are read relative to the row's own first month (matters in Archived).
    parse_headers = [header if header != exports.ARCHIVE or not m["dates"]
                     else (m["dates"][0].year, m["dates"][0].month) for m in group]
    st.data_editor(
        df, key=ed_key, hide_index=True, width="stretch", num_rows="fixed",
        disabled=["DATE", "MOVIE", "LENGTH", "THEATER", "SHOWTIME", EXTRA_COL], column_order=TRACKER_COLUMNS,
        height=36 * (len(df) + 1) + 4,
        on_change=_tracker_changed, args=(store, ed_key, [m["id"] for m in group], parse_headers),
        column_config={
            "DATE": st.column_config.LinkColumn("DATE", width=140, display_text=r"#amc-showtimes=\d+#(.*)$",
                                                help="Click to see every showtime"),
            "MOVIE": st.column_config.LinkColumn("MOVIE", width=190, display_text=r"#(.*)$",
                                                 help="Opens the movie on AMC"),
            "LENGTH": st.column_config.TextColumn("LENGTH", width=80, help="Hours:minutes"),
            "THEATER": st.column_config.LinkColumn("THEATER", width=130, display_text=r"#amc-theater=\d+#(.*)$",
                                                   help="Click to choose a theater showing this movie"),
            "SHOWTIME": st.column_config.LinkColumn("SHOWTIME", width=200, display_text=r"#amc-pick=\d+#(.*)$",
                                                    help="Click to choose a showtime at the row's theater"),
            "USER": st.column_config.TextColumn("USER", width=110),
            **{c: st.column_config.SelectboxColumn(c, options=[*opts, BLANK], required=True, width=95,
                                                   help="Pick one, or the empty choice to leave it blank")
               for c, (_, opts) in CHOICE_COLS.items()},
            **{c: st.column_config.CheckboxColumn(c, width=100 if c == "NEEDS ALT" else 128) for c in BOOL_COLS},
            EXTRA_COL: st.column_config.LinkColumn(EXTRA_COL, width=40, display_text=r"#amc-(?:un)?dup=\d+#(.*)$",
                                                   help="＋ adds another showing of this movie (a row of its "
                                                        "own for another theater/showtime). － removes that "
                                                        "extra showing."),
            "NOTES": st.column_config.TextColumn("NOTES", width=210),
        },
    )


def _movie_card(store, header, m, ver):
    with st.container(border=True):
        title = "[{}]({})".format(m["title"], m["movie_url"]) if m.get("movie_url") else m["title"]
        st.markdown("**{}**".format(title))
        if m["dates"]:
            if st.button("📅 {}".format(compact(m["dates"], header)), key="trk_c_{}_dates_{}".format(m["id"], ver),
                         type="tertiary", help="See every showtime"):
                st.session_state["trk_opened"] = st.session_state.get("trk_opened", 0) + 1
                _showtimes_dialog(store, m, st.session_state.get("trk_place"), st.session_state["trk_opened"])
        st.markdown('<div class="muted">{}👤 {}</div>'.format(
            "⏱ {} &nbsp;·&nbsp; ".format(length_label(m.get("runtime"))) if m.get("runtime") else "",
            ", ".join(m["users"]) or "—"),
                    unsafe_allow_html=True)
        if st.button("🏢 {}".format(m.get("theater") or "Choose a theater"),
                     key="trk_c_{}_theater_{}".format(m["id"], ver), type="tertiary"):
            st.session_state["trk_opened"] = st.session_state.get("trk_opened", 0) + 1
            _theater_dialog(store, m, st.session_state["trk_opened"])
        if m.get("theater"):
            if st.button("🕒 {}".format(m.get("showtime") or "Choose a showtime"),
                         key="trk_c_{}_pick_{}".format(m["id"], ver), type="tertiary"):
                st.session_state["trk_opened"] = st.session_state.get("trk_opened", 0) + 1
                _pick_dialog(store, m, st.session_state["trk_opened"])
        for label, (field, opts) in CHOICE_COLS.items():
            wkey = "trk_c_{}_{}_{}".format(m["id"], field, ver)
            st.segmented_control(label, opts, default=m.get(field) or None, key=wkey,
                                 on_change=_card_changed, args=(store, m["id"], field, wkey),
                                 help="Tap the selected one again to clear it")
        for label, field in BOOL_COLS.items():
            wkey = "trk_c_{}_{}_{}".format(m["id"], field, ver)
            st.checkbox(label, value=bool(m[field]), key=wkey,
                        on_change=_card_changed, args=(store, m["id"], field, wkey))
        nkey = "trk_c_{}_notes_{}".format(m["id"], ver)
        st.text_input("NOTES", value=m.get("notes") or "", key=nkey, placeholder="Notes",
                      label_visibility="collapsed",
                      on_change=_card_changed, args=(store, m["id"], "notes", nkey))
        if m.get("dupe_of"):
            if st.button("－ Remove this extra showing", key="trk_c_{}_undup_{}".format(m["id"], ver),
                         type="tertiary"):
                _remove_extra(store, m)
        elif st.button("＋ Add another showing", key="trk_c_{}_dup_{}".format(m["id"], ver), type="tertiary"):
            _add_extra(store, m)


# ── Settings ──────────────────────────────────────────────────────────────────
def _load_saved(user):
    st.session_state["set_zip"] = user.get("zip") or ""
    st.session_state["set_count"] = int(user["theatre_count"])
    st.session_state["set_days"] = int(user["days"])


def _save_show_times(store, user):
    try:
        store.set_show_times(user["slug"], bool(st.session_state["set_show_times"]))
        st.toast("Saved", icon="✅")
    except Exception:
        st.toast("Couldn't save. Has update_3.sql been run in Supabase?", icon="⚠️")


def _clear_zip():
    st.session_state["set_zip"] = ""


@st.dialog("Reset everything for this person?")
def _confirm_reset(store, user):
    st.write("This permanently deletes **{}**'s last 5 runs and screenshots, forgets which movies "
             "they've already seen (so everything shows as NEW again), and puts settings back to "
             "the defaults: no ZIP (the 3 default theaters), 5 theaters, 90 days, showtimes hidden.".format(user["display_name"]))
    st.caption("The shared tracker isn't touched.")
    with st.container(key="reset_zone_confirm"):
        if st.button("Yes, reset {}".format(user["display_name"]), width="stretch"):
            store.reset_user(user["slug"])
            for k in [k for k in st.session_state if k.startswith(("set_", "run_"))]:
                del st.session_state[k]
            st.session_state.pop("current_run", None)
            st.session_state["just_reset"] = True
            st.rerun()
    if st.button("Cancel", width="stretch"):
        st.rerun()


def settings(store, user):
    st.title("⚙️ Search settings")
    if st.session_state.pop("just_reset", False):
        st.success("Reset done. Everything is back to the defaults.")
    if "set_zip" not in st.session_state:
        _load_saved(user)

    z = st.session_state["set_zip"].strip()
    st.text_input("ZIP code", key="set_zip", max_chars=5,
                  placeholder="Leave blank for the 3 default theaters")
    if z:
        st.button("✖ Remove ZIP (use default theaters)", on_click=_clear_zip)
    else:
        st.caption("No ZIP: searches River East 21, Roosevelt Collection 16 and NewCity 14.")
    st.number_input("Number of theaters", min_value=1, max_value=12, step=1, key="set_count",
                    disabled=not z, help="Only used when a ZIP is set.")
    st.number_input("Days to search", min_value=1, max_value=120, step=1, key="set_days")
    st.caption("Saved defaults: {} · {} days".format(
        "ZIP {} · {} theaters".format(user["zip"], user["theatre_count"]) if user.get("zip")
        else "default theaters", user["days"]))

    valid = (not z) or bool(re.fullmatch(r"\d{5}", z))
    if not valid:
        st.error("ZIP code should be 5 digits, or leave it blank.")

    c1, c2 = st.columns(2)
    if c1.button("💾 Save My Defaults", type="primary", width="stretch", disabled=not valid):
        store.save_prefs(user["slug"], z or None, st.session_state["set_count"], st.session_state["set_days"])
        st.session_state.pop("current_run", None)  # Home now follows the newly saved setting
        st.toast("Defaults saved", icon="✅")
        st.rerun()
    c2.button("↩️ Restore My Defaults", width="stretch", on_click=_load_saved, args=(user,))

    st.divider()
    st.caption("Want a one-off search without changing your defaults?")
    if st.button("▶️ Run with these settings (don't save)", width="stretch", disabled=not valid):
        if run_search(store, user, z or None, int(st.session_state["set_count"]),
                      int(st.session_state["set_days"])):
            st.session_state["goto_home"] = True
            st.rerun()

    st.divider()
    st.markdown("**Display**")
    st.toggle("Show showtimes in the date pop-up", value=bool(user.get("show_times")),
              key="set_show_times", on_change=_save_show_times, args=(store, user),
              help="Off: each date shows just the date, like the original report. "
                   "On: each date also lists its times, which link to AMC tickets.")

    st.divider()
    st.markdown("**Reset**")
    st.caption("Deletes {}'s run history and puts every setting back to the defaults.".format(
        user["display_name"]))
    with st.container(key="reset_zone"):
        if st.button("🗑️ Reset {} to defaults".format(user["display_name"]), width="stretch"):
            _confirm_reset(store, user)


# ── History ───────────────────────────────────────────────────────────────────
def history(store, user):
    places = _places(store, user["slug"])
    if not places:
        st.info("No runs yet. Hit “Run Using My Defaults” on Home.")
        return
    phone = _is_phone()
    bar = st.container(horizontal=True, vertical_alignment="center", key="results_bar_hist")
    if len(places) > 1:  # each place keeps its own last 5 runs
        loc = bar.selectbox("Place", places, format_func=location_label, key="hist_place",
                            label_visibility="collapsed", width=150 if phone else 210)
    else:
        loc = places[0]
    runs = store.list_runs(user["slug"], loc)
    if phone:  # short labels so the pickers and download menu fit
        labels = {r["id"]: "{} · {} movies".format(_when(r["run_at"]), r.get("movie_count", 0)) for r in runs}
    else:
        labels = {r["id"]: "{}  ·  {} theaters · {} days · {} movies".format(
            _when(r["run_at"]), r.get("theatre_count"), r.get("days"), r.get("movie_count", 0)) for r in runs}
    run_id = bar.selectbox("Run", list(labels), format_func=labels.get, key="run_hist_pick_{}".format(loc),
                           label_visibility="collapsed", width=230 if phone else 420)
    render_run(store, user, run_id, key="hist", show_shot=True, toolbar=bar)
