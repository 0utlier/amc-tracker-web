"""
The original amc_tracker.py HTML report, ported to the website.

render_fragment() returns the report as a self-contained block that can sit
inside a Streamlit page (styles are scoped under .amcr so they don't leak).
render_page() wraps the same block in a full HTML file for download.
"""
from __future__ import annotations

import html
import re
from datetime import datetime

from .datefmt import length_label, to_date

FMT_LABEL = {"IMAX": "IMAX", "Dolby": "DOLBY", "ScreenX": "ScreenX", "4DX": "4DX",
             "PLF": "PLF", "Laser": "LASER", "Prime": "PRIME", "Dine-In": "DINE-IN", "70mm": "70MM"}
FMT_CSS = {"IMAX": "imax", "Dolby": "dolby", "ScreenX": "screenx", "4DX": "4dx", "PLF": "plf",
           "Laser": "laser", "Prime": "prime", "Dine-In": "dinein", "70mm": "70mm"}

CSS = """
<style>
.amcr{--bg:#0d0d12;--surface:#18182a;--card:#1e1e32;--accent:#e94560;--new:#00d4a8;
  --text:#e8e8f0;--muted:#b5b5c4;--border:rgba(255,255,255,.07);
  color:var(--text);font-family:-apple-system,"Segoe UI",system-ui,sans-serif;line-height:1.4}
.amcr *{box-sizing:border-box}
.amcr a{color:inherit;text-decoration:none}
.amcr .r-h1{font-size:1.9rem;font-weight:700;color:var(--accent);letter-spacing:-.02em;margin:0}
.amcr .r-h1 span{font-weight:400;opacity:.7}
.amcr .r-sub{color:var(--muted);margin-top:6px;font-size:.9rem}
.amcr .stats{display:flex;flex-wrap:wrap;gap:14px;margin:24px 0}
.amcr .stat{background:var(--surface);border:1px solid var(--border);border-radius:12px;
  padding:14px 18px;text-align:center;flex:1;min-width:120px}
.amcr .stat .n{font-size:1.9rem;font-weight:700}
.amcr .stat .l{font-size:.78rem;color:var(--muted);margin-top:3px}
.amcr .filter-bar{margin:20px 0 8px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.amcr .filter-label{font-size:.75rem;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-right:4px}
.amcr .theatre-toggle{background:var(--surface);border:1px solid rgba(255,255,255,.1);border-radius:20px;
  padding:6px 14px;cursor:pointer;font-size:.8rem;color:var(--muted);display:flex;align-items:center;
  gap:6px;transition:all .15s;white-space:nowrap;font-family:inherit}
.amcr .theatre-toggle.active{color:var(--text);border-color:var(--tc);
  background:color-mix(in srgb,var(--tc) 12%,var(--surface))}
.amcr .theatre-toggle:hover{border-color:var(--tc);color:var(--text)}
.amcr .toggle-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0;opacity:.4;transition:opacity .15s}
.amcr .theatre-toggle.active .toggle-dot{opacity:1}
.amcr .filter-reset{background:none;border:none;color:var(--muted);font-size:.75rem;cursor:pointer;
  padding:4px 8px;margin-left:4px;font-family:inherit}
.amcr .filter-reset:hover{color:var(--text)}
.amcr .r-section{margin-top:32px}
.amcr .r-h2{font-size:.8rem;font-weight:600;margin:0 0 16px;letter-spacing:.09em;text-transform:uppercase}
.amcr .r-h2.new{color:var(--new)} .amcr .r-h2.all{color:var(--muted)}
.amcr .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px}
.amcr .card{background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:hidden;
  position:relative;transition:transform .12s,border-color .12s,opacity .2s;display:flex;flex-direction:column}
.amcr .card:hover{transform:translateY(-2px);border-color:rgba(255,255,255,.14)}
.amcr .card.isnew{border-color:rgba(0,212,168,.3)}
.amcr .card.dimmed{opacity:.25}
.amcr .poster{width:100%;aspect-ratio:2/3;object-fit:cover;display:block;background:var(--surface)}
.amcr .no-poster{width:100%;aspect-ratio:2/3;background:var(--surface);display:flex;align-items:center;
  justify-content:center;font-size:2rem;color:var(--muted)}
.amcr .badge{position:absolute;top:8px;right:8px;background:var(--new);color:#002e27;font-size:.6rem;
  font-weight:700;padding:3px 8px;border-radius:20px;letter-spacing:.05em}
.amcr .who-tags{position:absolute;top:8px;right:8px;display:flex;gap:4px;z-index:2}
.amcr .card.isnew .who-tags{top:34px}
.amcr .utag{width:22px;height:22px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  font-size:.72rem;font-weight:800;color:#111;border:1.5px solid rgba(0,0,0,.45);
  box-shadow:0 1px 3px rgba(0,0,0,.5);font-family:inherit;line-height:1}
.amcr .theatre-dots{position:absolute;top:8px;left:8px;display:flex;gap:4px}
.amcr .tdot{width:9px;height:9px;border-radius:50%;border:1.5px solid rgba(0,0,0,.4)}
.amcr .info{padding:10px 12px;flex:1;display:flex;flex-direction:column;gap:4px}
.amcr .info .title{font-weight:600;font-size:.88rem;line-height:1.35}
.amcr .info .meta{font-size:.72rem;color:var(--muted)}
.amcr .first-seen{font-size:.7rem;color:var(--muted);margin-top:2px}
.amcr .card-formats{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}
.amcr .dates-btn{margin-top:auto;background:none;border:none;border-top:1px solid var(--border);
  color:var(--muted);font-size:.72rem;cursor:pointer;text-align:left;width:100%;padding:8px 12px;
  transition:color .1s;font-family:inherit}
.amcr .dates-btn span{font-size:.65rem;opacity:.6}
.amcr .dates-btn:hover{color:var(--text)}
.amcr .fmt{display:inline-block;font-weight:700;border-radius:4px;letter-spacing:.06em;font-size:.58rem;padding:2px 5px}
.amcr .f-imax{background:#000;color:#fff;font-style:italic;letter-spacing:.12em}
.amcr .f-dolby{background:#1d4ed8;color:#fff;font-style:italic;letter-spacing:.12em}
.amcr .fmt.off{background:#3a3a48;color:#9a9aab}  /* a format the IMAX/DOLBY-only switches aren't showing */
.amcr .f-screenx{background:#1a0550;color:#c8b8ff}
.amcr .f-4dx{background:#c0310a;color:#fff}
.amcr .f-plf{background:#0a3060;color:#afd4ff}
.amcr .f-laser{background:#0a3060;color:#00d4a8}
.amcr .f-prime{background:#1a2a1a;color:#7ec850}
.amcr .f-dinein{background:#2a1a0a;color:#d4a050}
.amcr .f-70mm{background:#2a1a00;color:#fbbf24}
.amcr-overlay{display:none;position:fixed;inset:0;background:rgba(0,0,0,.75);z-index:1000200;
  align-items:center;justify-content:center;padding:20px}
.amcr-overlay.open{display:flex}
.amcr .modal{background:#1e1e32;border:1px solid rgba(255,255,255,.12);border-radius:16px;padding:24px;
  max-width:500px;width:100%;max-height:80vh;overflow-y:auto;position:relative}
.amcr .modal.st-panel{max-width:none;max-height:none;border:none;background:none;padding:0;overflow:visible}
.amcr .modal-close{position:absolute;top:12px;right:14px;background:none;border:none;color:var(--muted);
  font-size:1.4rem;cursor:pointer;padding:4px 8px}
.amcr .modal-close:hover{color:var(--text)}
.amcr .modal-h{font-size:1rem;font-weight:600;margin:0 0 4px;padding-right:28px}
.amcr .modal-meta{font-size:.78rem;color:var(--muted);margin-bottom:16px}
.amcr .section-label{font-size:.7rem;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-bottom:14px}
.amcr .who-too:empty{display:none}
.amcr .list-row{margin:-4px 0 16px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.amcr .who-too{font-size:.8rem;color:var(--new);font-weight:600}
.amcr .goto-btn{background:var(--surface);color:var(--text);border:1px solid rgba(255,255,255,.15);
  border-radius:20px;padding:6px 14px;font-size:.78rem;cursor:pointer;font-family:inherit}
.amcr .goto-btn:hover{border-color:var(--accent)}
.amcr .card-foot{margin-top:auto;position:relative;border-top:1px solid var(--border)}
.amcr .card-foot .dates-btn{margin-top:0;border-top:none;width:100%}
.amcr .list-btn{position:absolute;right:8px;bottom:6px;width:26px;height:26px;border-radius:50%;border:none;
  font-size:1rem;font-weight:700;line-height:1;cursor:pointer;display:flex;align-items:center;
  justify-content:center;font-family:inherit;transition:transform .1s,filter .1s;padding:0}
.amcr .list-btn:hover{filter:brightness(1.15)}
.amcr .list-btn:active{transform:scale(.92)}
.amcr .list-btn.add{background:#16a34a;color:#fff}
.amcr .list-btn.remove{background:#dc2626;color:#fff}
.amcr .list-btn[disabled]{opacity:.5;cursor:default}
.amcr .modal-theatre{margin-bottom:18px}
.amcr .modal-theatre:last-child{margin-bottom:0}
.amcr .modal-theatre-label{font-size:.78rem;font-weight:600;margin-bottom:8px;display:flex;align-items:center;gap:7px}
.amcr .modal-tdot{width:9px;height:9px;border-radius:50%;flex-shrink:0}
.amcr .date-chips{display:flex;flex-wrap:wrap;gap:7px}
.amcr .date-chip{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:5px 10px;
  font-size:.76rem;display:flex;flex-direction:column;gap:3px}
.amcr .date-chip .d{display:flex;align-items:center;gap:6px}
.amcr .date-chip a.dlink{text-decoration:underline;text-decoration-color:rgba(255,255,255,.25);
  text-underline-offset:3px}
.amcr .date-chip a.dlink:hover{color:#fff;text-decoration-color:currentColor}
.amcr .aud{font-size:.86em;color:#b5b5c4;opacity:.85;margin-left:3px;font-weight:500;
  letter-spacing:.02em;white-space:nowrap}
.amcr .date-chip .t{font-size:.66rem;color:var(--muted)}
.amcr .date-chip .t .st{display:none}
.amcr .date-chip .t .st.v{display:inline}
.amcr .date-chip .t .st.v ~ .st.v::before{content:", "}
.amcr .prem-row{display:flex;gap:18px;flex-wrap:wrap;margin:-6px 0 14px}
.amcr .prem-sw{display:inline-flex;align-items:center;gap:8px;cursor:pointer;font-size:.8rem;color:var(--text);
  user-select:none}
.amcr .prem-sw input{position:absolute;opacity:0;width:0;height:0}
.amcr .prem-sw .trk{width:30px;height:16px;border-radius:8px;background:#5a5a6e;position:relative;
  transition:background .15s;flex-shrink:0}
.amcr .prem-sw .trk::after{content:"";position:absolute;top:2px;left:2px;width:12px;height:12px;border-radius:50%;
  background:#fff;transition:left .15s}
.amcr .prem-sw input:checked + .trk{background:#e94560}
.amcr .prem-sw input:checked + .trk::after{left:16px}
.amcr .prem-sw input:focus-visible + .trk{outline:2px solid #e94560;outline-offset:2px}
.amcr .date-chip .t a{text-decoration:underline;text-decoration-color:rgba(255,255,255,.2)}
.amcr .date-chip .t a:hover{color:var(--text)}
.amcr .empty{color:var(--muted);font-size:.9rem;text-align:center;padding:24px;
  border:1px dashed var(--border);border-radius:10px}
@media (max-width:640px){
  .amcr .r-h1{font-size:1.45rem}
  .amcr .stats{gap:8px;margin:16px 0}
  .amcr .stat{padding:10px 8px;min-width:70px}
  .amcr .stat .n{font-size:1.4rem}
  .amcr .grid{grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px}
}
</style>
"""

JS = """
<script>
(function () {
  if (window.__amcrInit) return;
  window.__amcrInit = true;
  function closeAll() {
    document.querySelectorAll('.amcr-overlay.open').forEach(function (m) { m.classList.remove('open'); });
    document.body.style.overflow = '';
  }
  function applyFilter(root) {
    var active = [];
    root.querySelectorAll('.theatre-toggle.active').forEach(function (b) { active.push(b.dataset.amcrTid); });
    root.querySelectorAll('.card').forEach(function (card) {
      var tids = (card.dataset.theatres || '').split(',');
      card.classList.toggle('dimmed', !tids.some(function (t) { return active.indexOf(t) >= 0; }));
    });
  }
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var opener = t.closest('[data-amcr-open]');
    if (opener) {
      var m = document.getElementById(opener.dataset.amcrOpen);
      if (m) { m.classList.add('open'); document.body.style.overflow = 'hidden'; }
      return;
    }
    if (t.closest('[data-amcr-close]') || t.classList.contains('amcr-overlay')) { closeAll(); return; }
    var tog = t.closest('[data-amcr-tid]');
    if (tog) {
      var root = tog.closest('.amcr');
      if (tog.classList.contains('active') && root.querySelectorAll('.theatre-toggle.active').length === 1) return;
      tog.classList.toggle('active');
      applyFilter(root);
      return;
    }
    var reset = t.closest('[data-amcr-reset]');
    if (reset) {
      var r = reset.closest('.amcr');
      r.querySelectorAll('.theatre-toggle').forEach(function (b) { b.classList.add('active'); });
      applyFilter(r);
    }
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeAll(); });
})();
</script>
"""


def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def _badge(fmt):
    return '<span class="fmt f-{}">{}</span>'.format(FMT_CSS.get(fmt, "imax"), _e(FMT_LABEL.get(fmt, fmt)))


PREMIUM = ("IMAX", "Dolby")  # the formats we flag with a badge


def premium_badges(formats) -> str:
    """' IMAX DOLBY' badges for whichever premium formats are in the set ('' if none)."""
    return "".join(" " + _badge(f) for f in PREMIUM if f in formats)


def _fmt_date(d):
    try:
        return to_date(d).strftime("%a %b %-d")
    except Exception:
        return _e(d)


def _list_button(m, interactive):
    """Placeholder for the green + / red - button; the page script sets its state."""
    if not interactive or not m.get("amc_movie_id"):
        return ""
    return '<button class="list-btn add" data-mid="{}" aria-label="Add to list">+</button>'.format(m["amc_movie_id"])


def _modal_list_info(m, interactive):
    """'Kevin added this too!' (filled in by the page script) + 'Open shared list' button."""
    if not interactive:
        return ""
    return ('<div class="list-row"><span class="who-too" data-mid="{}"></span>'
            '<button class="goto-btn" data-amcr-goto="1">&#128203; Open shared list</button></div>'
            ).format(m.get("amc_movie_id") or "")


def poster_thumb(url: str) -> str:
    """AMC posters live on Cloudinary, which can resize on the fly. Ask for a phone-sized
    copy instead of the full-size original (much lighter for iPhones to keep in memory)."""
    t = "w_400,c_limit,q_auto,f_auto"
    if not url or "cloudinary.com" not in url or "/w_" in url:
        return url
    if "/image/upload/" in url:
        return url.replace("/image/upload/", "/image/upload/{}/".format(t), 1)
    # short form: https://amc-theatres-res.cloudinary.com/v123/amc-cdn/... (image/upload implied)
    m = re.match(r"(https?://[^/]*cloudinary\.com)/(.+)$", url)
    if m and not m.group(2).startswith(("image/", "video/", "raw/")):
        return "{}/image/upload/{}/{}".format(m.group(1), t, m.group(2))
    return url


def _prem_of(s):
    return [f for f in PREMIUM if f in (s.get("formats") or [])]


# Runs in the pop-up itself (works in the frame, on phones and in the downloaded file):
# switches the pill, then shows only the times / days / theatres with the chosen format(s).
_PREM_CLICK = (
    "var mo=this.closest('.modal');"
    "var sel=[].map.call(mo.querySelectorAll('.prem-sw input:checked'),function(x){return x.dataset.p});"
    "function ok(el){if(!sel.length)return true;var p=(el.dataset.p||'').split(' ');"
    "return sel.some(function(s){return p.indexOf(s)>=0})}"
    "mo.querySelectorAll('.st').forEach(function(x){x.classList.toggle('v',ok(x))});"
    "mo.querySelectorAll('.date-chip,.modal-theatre').forEach(function(x){x.style.display=ok(x)?'':'none'});"
    "mo.querySelectorAll('.fmt.f-imax,.fmt.f-dolby').forEach(function(x){"
    "var f=x.classList.contains('f-imax')?'IMAX':'Dolby';x.classList.toggle('off',sel.length>0&&sel.indexOf(f)<0)});"
)


def only_formats(theatres, formats):
    """Just the showings in any of these formats (e.g. ['IMAX']); days and theatres left empty drop out."""
    out = {}
    for tid, th in theatres.items():
        dates = {d: kept for d, shows in th["dates"].items()
                 if (kept := [s for s in shows if set(_prem_of(s)) & set(formats)])}
        if dates:
            # remember each day's formats before filtering, so its badges still show (greyed out)
            day_formats = {d: sorted({f for s in th["dates"][d] for f in _prem_of(s)}) for d in dates}
            out[tid] = {**th, "dates": dates, "day_formats": day_formats}
    return out


def _prem_pills(theatres) -> str:
    """'IMAX only' / 'DOLBY only' switches for a movie pop-up — only for formats it actually has."""
    have = {f for th in theatres.values() for shows in (th.get("dates") or {}).values()
            for s in shows for f in _prem_of(s)}
    pills = ['<label class="prem-sw"><input type="checkbox" data-p="{p}" onchange="{js}">'
             '<span class="trk"></span>{l} only</label>'.format(p=f, js=_PREM_CLICK, l=FMT_LABEL.get(f, f).upper())
             for f in PREMIUM if f in have]
    return '<div class="prem-row">{}</div>'.format("".join(pills)) if pills else ""


def _theatre_sections(theatres, theatre_info, show_times, show_aud=False):
    """Per theatre: coloured name, then a chip per date (date links to that day's AMC
    showtimes page; times, when shown, link to tickets). show_aud adds theater numbers
    (T20): once beside the date when every showing that day is in the same one, otherwise
    after each time."""
    sections = []
    for tid, th in sorted(theatres.items(), key=lambda x: x[1]["name"]):
        info = theatre_info.get(tid, {})
        color = info.get("color", "#888")
        miles = info.get("miles")
        dist = " · {:.1f} mi".format(miles) if miles is not None else ""
        chips = []
        for d, shows in sorted(th["dates"].items()):
            day_fmts = premium_badges((th.get("day_formats") or {}).get(d)
                                      or {f for s in shows for f in (s.get("formats") or [])})
            auds = {s.get("aud") for s in shows}
            day_aud = next(iter(auds)) if show_aud and len(auds) == 1 and None not in auds else None
            per_time = show_aud and day_aud is None

            def _one(s):
                t = ('<a href="{}" target="_blank" rel="noopener">{}</a>'.format(_e(s["url"]), _e(s["time"]))
                     if s.get("url") else _e(s["time"]))
                if per_time and s.get("aud") is not None:
                    t += '<span class="aud">T{}</span>'.format(_e(s["aud"]))
                return '<span class="st v" data-p="{}">{}</span>'.format(" ".join(_prem_of(s)), t)
            times = "".join(_one(s) for s in shows)
            label = _fmt_date(d)
            if info.get("url"):
                label = '<a class="dlink" href="{}/showtimes?date={}" target="_blank" rel="noopener">{}</a>'.format(
                    _e(info["url"]), _e(str(d)[:10]), label)
            if day_aud is not None:
                label += '<span class="aud">T{}</span>'.format(_e(day_aud))
            chips.append('<div class="date-chip" data-p="{}"><div class="d">{}{}</div>{}</div>'.format(
                " ".join(f for f in PREMIUM if any(f in _prem_of(s) for s in shows)), label, day_fmts,
                '<div class="t">{}</div>'.format(times) if show_times else ""))
        th_p = " ".join(f for f in PREMIUM if any(f in _prem_of(s) for shows in th["dates"].values()
                                                       for s in shows))
        sections.append(
            '<div class="modal-theatre" data-p="{p}"><div class="modal-theatre-label" style="color:{c}">'
            '<span class="modal-tdot" style="background:{c}"></span>{n}{d}</div>'
            '<div class="date-chips">{chips}</div></div>'.format(p=th_p, c=color, n=_e(th["name"]), d=dist,
                                                                  chips="".join(chips)))

    return sections


def _card_and_modal(prefix, m, theatre_info, is_new, show_times=False, interactive=False):
    sid = "{}-{}".format(prefix, m.get("amc_movie_id") or abs(hash(m["title"])))
    title = _e(m["title"])
    url = m.get("movie_url") or ""
    theatres = m.get("theatres") or {}
    meta_parts = []
    if m.get("runtime"):
        meta_parts.append(length_label(m["runtime"]))
    if m.get("rating"):
        meta_parts.append(_e(m["rating"]))
    if m.get("genre"):
        meta_parts.append(_e(m["genre"]))
    meta = " · ".join(meta_parts)

    lo = '<a href="{}" target="_blank" rel="noopener">'.format(_e(url)) if url else ""
    lc = "</a>" if url else ""
    poster = m.get("poster") or ""
    img = ('<img class="poster" src="{}" data-full="{}" alt="{}" '
           'onerror="if(this.dataset.full&&this.src!==this.dataset.full)this.src=this.dataset.full">'
           .format(_e(poster_thumb(poster)), _e(poster), title)
           if poster else '<div class="no-poster">&#127916;</div>')

    dots = "".join(
        '<span class="tdot" style="background:{}" title="{}"></span>'.format(
            theatre_info.get(tid, {}).get("color", "#888"), _e(th["name"]))
        for tid, th in theatres.items())
    fmts = set(m.get("formats") or []) | ({"IMAX"} if m.get("is_imax") else set())
    imax = '<div class="card-formats">{}</div>'.format(premium_badges(fmts).strip()) if premium_badges(fmts) else ""
    total_dates = len(m.get("dates") or [])
    tc = len(theatres)
    first = to_date(m["dates"][0]).strftime("%Y-%m-%d") if m.get("dates") else ""

    sections = _theatre_sections(theatres, theatre_info, show_times)

    modal = (
        '<div class="amcr-overlay" id="{sid}"><div class="modal">'
        '<button class="modal-close" data-amcr-close="1" aria-label="Close">&times;</button>'
        '<div class="modal-h">{lo}{title}{lc}</div><div class="modal-meta">{meta}</div>{listinfo}'
        '<div class="section-label">{tc} theatre{tpl} &middot; {td} show date{dpl}</div>{pills}{sections}'
        '</div></div>'
    ).format(pills=_prem_pills(theatres), sid=sid, title=title, meta=meta, lo=lo, lc=lc, tc=tc, listinfo=_modal_list_info(m, interactive), tpl="" if tc == 1 else "s",
             td=total_dates, dpl="" if total_dates == 1 else "s", sections="".join(sections))

    card = (
        '<div class="card{cls}" data-theatres="{tids}">{badge}{tags}{lo}{img}{lc}'
        '<div class="theatre-dots">{dots}</div>'
        '<div class="info"><div class="title">{lo}{title}{lc}</div><div class="meta">{meta}</div>'
        '{imax}<div class="first-seen">First showing: {first}</div></div>'
        '<div class="card-foot"><button class="dates-btn" data-amcr-open="{sid}">&#128197; {td} date{dpl} '
        '&middot; {tc} theatre{tpl}<br><span>tap to expand &rsaquo;</span></button>{listbtn}</div></div>'
    ).format(listbtn=_list_button(m, interactive),
             tags='<div class="who-tags" data-mid="{}"></div>'.format(m["amc_movie_id"])
             if interactive and m.get("amc_movie_id") else "",cls=" isnew" if is_new else "", tids=",".join(theatres.keys()),
             badge='<span class="badge">NEW</span>' if is_new else "", lo=lo, lc=lc, img=img,
             dots=dots, title=title, meta=meta, imax=imax, first=first, sid=sid,
             td=total_dates, dpl="" if total_dates == 1 else "s", tc=tc, tpl="" if tc == 1 else "s")
    return card, modal


def render_fragment(user_name, meta, movies, prefix="r", when_text=None, show_times=False,
                    interactive=False) -> str:
    """
    interactive=False: self-contained block with its own script (used for the downloaded file).
    interactive=True: markup + styles only, for the website's report component (ui.REPORT_JS
    drives it, adds the +/- buttons' state and the 'added this too' notes).
    """
    """The report as an embeddable block (CSS + markup + JS)."""
    theatres = meta.get("theatres") or []
    theatre_info = {str(t["id"]): t for t in theatres}
    movies = sorted(movies, key=lambda m: (str(m["dates"][0]) if m.get("dates") else "", m["title"].lower()))
    new_movies = [m for m in movies if m.get("is_new")]

    cards, modals, new_cards = [], [], []
    for m in movies:
        card, modal = _card_and_modal(prefix, m, theatre_info, bool(m.get("is_new")), show_times, interactive)
        cards.append(card)
        modals.append(modal)
        if m.get("is_new"):
            new_cards.append(card)

    days = meta.get("days") or 0
    empty = meta.get("empty_days") or 0
    where = "near {}".format(_e(meta["zip"])) if meta.get("zip") else "(default theatres)"
    if when_text is None:
        try:
            when_text = datetime.fromisoformat(str(meta["run_at"])).strftime("%Y-%m-%d %H:%M")
        except Exception:
            when_text = str(meta.get("run_at", ""))[:16]
    subtitle = "{} theatre{} {} &middot; Scanned {} &middot; {}-day window".format(
        len(theatres), "" if len(theatres) == 1 else "s", where, _e(when_text), days)

    chips = "".join(
        '<button class="theatre-toggle active" data-amcr-tid="{tid}" style="--tc:{c}">'
        '<span class="toggle-dot" style="background:{c}"></span>{n}</button>'.format(
            tid=_e(t["id"]), c=t.get("color", "#888"), n=_e(t["name"]))
        for t in theatres)

    new_section = (
        '<div class="r-section"><div class="r-h2 new">&#10022; New this run ({})</div>'
        '<div class="grid">{}</div></div>'.format(len(new_cards), "".join(new_cards))
        if new_cards else
        '<div class="r-section"><div class="r-h2 new">New this run</div>'
        '<div class="empty">No new movies since your last run.</div></div>')
    all_section = (
        '<div class="r-section"><div class="r-h2 all">All upcoming movies ({})</div>'
        '<div class="grid">{}</div></div>'.format(len(movies), "".join(cards))
        if movies else '<div class="empty">No movies found.</div>')

    body = (
        '<div class="amcr">'
        '<div class="r-h1">&#127916; {user}’s AMC run</div><div class="r-sub">{sub}</div>'
        '<div class="stats">'
        '<div class="stat"><div class="n" style="color:var(--new)">{new}</div><div class="l">New this run</div></div>'
        '<div class="stat"><div class="n">{total}</div><div class="l">Unique movies</div></div>'
        '<div class="stat"><div class="n">{sched}</div><div class="l">Days with showtimes</div></div>'
        '<div class="stat"><div class="n" style="color:var(--muted)">{empty}</div><div class="l">Not yet scheduled</div></div>'
        '</div>'
        '<div class="filter-bar"><span class="filter-label">Filter</span>{chips}'
        '<button class="filter-reset" data-amcr-reset="1">Show all</button></div>'
        '{new_section}{all_section}{modals}</div>'
    ).format(user=_e(user_name), sub=subtitle, new=len(new_movies), total=len(movies),
             sched=max(days - empty, 0), empty=empty, chips=chips, new_section=new_section,
             all_section=all_section, modals="".join(modals))
    if interactive:
        return CSS + body
    return CSS + body + JS


def render_page(user_name, meta, movies, when_text=None, show_times=False) -> str:
    """A standalone .html file, like the Mac script's amc_movies.html."""
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>AMC Tracker — {}</title></head>"
        "<body style='margin:0;background:#0d0d12;padding:28px 20px'>"
        "<div style='max-width:1200px;margin:0 auto'>{}</div></body></html>"
    ).format(_e(user_name), render_fragment(user_name, meta, movies, "p", when_text, show_times))


FRAME_JS = """
<script>
(function () {
  // Talks to the website around this frame: +/- taps and 'Open shared list' go out,
  // who-has-what comes in. Nothing here ever reloads the page or its posters.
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
  window.__amcrApply = function (state) {
    var tracked = (state && state.tracked) || {}, me = state && state.me;
    paintTags(document, tracked, state && state.colors, me);
    document.querySelectorAll('.list-btn[data-mid]').forEach(function (b) {
      var users = tracked[b.dataset.mid] || [];
      var mine = users.indexOf(me) >= 0;
      var others = users.filter(function (u) { return u !== me; });
      b.disabled = false;
      b.classList.toggle('remove', mine);
      b.classList.toggle('add', !mine);
      b.textContent = mine ? '\\u2212' : '+';
      b.title = mine ? 'Remove from the shared list'
                     : 'Add to the shared list' + (others.length ? ' (' + names(others) + ' has it)' : '');
    });
    document.querySelectorAll('.who-too[data-mid]').forEach(function (el) {
      var users = tracked[el.dataset.mid] || [];
      var others = users.filter(function (u) { return u !== me; });
      el.textContent = others.length
        ? '\\uD83D\\uDC65 ' + names(others) + (users.indexOf(me) >= 0 ? ' added this too!' : ' already added this')
        : '';
    });
  };
  function send(name, value) {
    try { window.parent.__amcrSend && window.parent.__amcrSend(name, value); } catch (e) {}
  }
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var lb = t.closest('.list-btn[data-mid]');
    if (lb) {
      if (lb.disabled) return;
      var act = lb.classList.contains('remove') ? 'remove' : 'add';
      document.querySelectorAll('.list-btn[data-mid="' + lb.dataset.mid + '"]').forEach(function (b) {
        b.disabled = true; b.textContent = '\\u2026';
      });
      send('toggle', act + ':' + lb.dataset.mid + ':' + Date.now());
      return;
    }
    if (t.closest('[data-amcr-goto]')) {
      document.querySelectorAll('.amcr-overlay.open').forEach(function (m) { m.classList.remove('open'); });
      document.body.style.overflow = '';
      send('goto', 'tracker:' + Date.now());
    }
  }, true);
  try { window.__amcrApply(window.parent.__amcrState); } catch (e) {}
})();
</script>
"""


def render_frame_page(user_name, meta, movies, when_text=None, show_times=False) -> str:
    """The report as its own page, shown in a frame inside the website (scrolls like the .html file)."""
    frag = render_fragment(user_name, meta, movies, "f", when_text, show_times, interactive=True)
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<base target='_blank'></head>"
        "<body style='margin:0;background:#0d0d12;padding:18px 8px 40px'>"
        "<div>{}</div>{}{}</body></html>"
    ).format(frag, JS, FRAME_JS)


def has_auditoriums(theatres) -> bool:
    return any(s.get("aud") is not None for th in theatres.values()
               for shows in (th.get("dates") or {}).values() for s in shows)


def showtimes_panel(theatres, theatre_info, other_dates=(), show_aud=False, dim=()) -> str:
    """The pop-up content for a movie on the shared list: every theatre, date and time.
    dim: formats whose badges are greyed out (the IMAX/DOLBY-only switches aren't showing them)."""
    secs = _theatre_sections(theatres, theatre_info, show_times=True, show_aud=show_aud)
    for f in dim:
        cls = 'class="fmt f-{}"'.format(FMT_CSS.get(f, ""))
        secs = [x.replace(cls, cls[:-1] + ' off"') for x in secs]
    if other_dates:
        chips = "".join('<div class="date-chip"><div class="d">{}</div></div>'.format(_fmt_date(d))
                        for d in sorted(other_dates))
        secs.append('<div class="modal-theatre"><div class="modal-theatre-label" style="color:var(--muted)">'
                    'Other dates on the list (no saved showtimes)</div><div class="date-chips">{}</div></div>'
                    .format(chips))
    return CSS + ('<div class="amcr"><div class="modal st-panel">{}</div></div>'.format("".join(secs)))
