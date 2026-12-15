# AMC Movie Tracker — shared website

A shared website version of the Mac script `amc_tracker.py`, for JD, Meagan and Kevin.
It works on phones and computers, and each person has their own address:

```
https://YOUR-APP.streamlit.app/jd
https://YOUR-APP.streamlit.app/meagan
https://YOUR-APP.streamlit.app/kevin
```

The bare address shows a "Who's this?" page that links to each person. There are no
passwords, so anyone with a link can open that page. The original Mac script
(`amc_tracker.py` + `run.command`) is separate and unchanged.

---

## Using it

### Home
- **First visit:** a welcome screen with your ZIP, theater count and days, plus a big
  **Run Using My Defaults** button.
- **After a run, and every time you come back:** your latest run for your saved setting,
  with one slim line above it: **Hi, JD · [place ▾] · 36 days · ▶️ Run again · ⬇️ Download**.
- **Run again** searches the place you're looking at, using your *saved* days and theater count.
- **Download** gives the run as an HTML report, Excel, CSV or screenshot (PNG).

### The run report
The same report as the Mac script's HTML file: poster cards, **NEW** badges, colored theater
dots, a theater filter, and a date pop-up for each movie.

- **Pop-up:** dates link to that theater's AMC page for the day. Showtimes (when turned on in
  Settings) link to tickets. **📋 Open shared list** jumps to the Tracker.
- **Green + / red −** on each card adds you to the shared list, or takes you off it.
- **Colored letters** on a poster show who else has added it (your own letter is hidden).
  "👥 JD added this too!" appears in the pop-up.
- **Computers** show the report in its own scrolling window, which fixed a Chrome flicker.
  **Phones** show it as part of the page.

### Places (default theaters vs. ZIP codes)
Each place you search is its own track: **Default theaters** (River East 21, Roosevelt
Collection 16, NewCity 14) or any ZIP code. Village Crossing 18 was dropped from the
defaults in December 2026 (`update_9.sql` removed it from saved default runs).

- **NEW badges** only compare against earlier runs of the same place.
- **History** keeps the **last 5 runs per place**.
- Switch places with the dropdown on Home or History.

### Tracker (the shared list)
Columns: **DATE · MOVIE · LENGTH · THEATER · SHOWTIME · USER · A-List AVAIL · NEEDS ALT ·
NEEDS REFUND · + · NOTES**, grouped by month, with **Archived** at the bottom.

- **DATE:** click it to see every theater, date and showtime in a pop-up. Times link to tickets.
- **MOVIE:** links to the movie on AMC. **LENGTH** shows as `1:52`.
- **USER:** everyone who added it. Adding a movie that's already listed adds your name and
  merges the dates; checkboxes and notes are kept.
- **A-List Available:** YES / NO / blank. **Jonathan Purchased:** NEEDS Purchase / x / blank.
- **NEEDS REFUND / NEEDS ALTERNATIVE:** checkboxes. **NOTES:** free text.
- **Automatic notes:** `IMAX`, `ONLY NewCity` (the one theater showing it), or both.
- **Dates update themselves:** every run adds newly found show dates to movies already on
  the list. Nothing is removed automatically.
- **＋ (extra showings):** click **＋** to add another row for the same movie, for a second
  theater/showtime. It copies everything except THEATER and SHOWTIME, opens the theater
  picker, and sits right under the movie. Extra rows show **－**; clicking it removes just
  that row (Undo is in **🗑️ Remove a movie**). Extras share the movie's dates, and removing
  the movie removes its extras too.
- **Archived:** the day after a movie's last date, it moves to the Archived section.
- **Table** view is the default; **Cards** is easier to tap on a phone. Edits save automatically.
- **✏️ Edit a movie's dates:** type dates like `Nov 16-19, 26-30, Dec 1-3`.
- **🗑️ Remove a movie:** asks first if someone else added it, and has **↩️ Undo**.
- **⬇️ Export:** Excel or CSV, with the same month and Archived sections.

### Settings
- **ZIP code:** blank (or **Remove ZIP**) means the default theaters.
- **Number of theaters** (only used with a ZIP) and **Days to search**.
- **Save My Defaults** / **Restore My Defaults**.
- **Run with these settings (don't save)** does a one-off search.
- **Show showtimes in the date pop-up:** on or off, for each person.
- Red **Reset** wipes that person's runs, NEW-movie memory and settings. The shared list
  isn't touched.

---

## Setting it up from scratch (about 20 minutes)

You only need this for a brand-new copy. The live site is already set up.

### 1. Supabase (the shared database)
1. At https://supabase.com, create a project (the free plan is fine). When asked, turn on
   **Data API**, **Automatically expose new tables** and **Automatic RLS**.
2. **SQL Editor → New query:** paste all of `supabase/schema.sql` and click **Run**.
   It creates every table and the three users, and it's safe to run again.
3. **Project Settings → API Keys:** copy the **Project URL** and a **secret key** (`sb_secret_…`).
   Keep the secret key private.

### 2. GitHub
Create a **private** repo and upload everything in this folder. macOS hides the
`.streamlit` folder (press **⌘ Shift .** in Finder to see it). If GitHub's drag-and-drop
skips it, create `.streamlit/config.toml` by hand with **Add file → Create new file**.

### 3. Streamlit Community Cloud
1. At https://share.streamlit.io, click **Create app**, pick the repo, and set the main
   file to `streamlit_app.py`.
2. **Advanced settings → Secrets:**
   ```toml
   AMC_VENDOR_KEY = "your AMC vendor key"
   SUPABASE_URL   = "https://xxxx.supabase.co"
   SUPABASE_KEY   = "sb_secret_..."
   ```
3. Click **Deploy**. If the app is private, set **Settings → Sharing** so anyone with the
   link can view it.

---

## Everyday maintenance

- **Updating code:** upload the changed files to GitHub and commit. If something new
  doesn't show up, **share.streamlit.io → ⋮ → Reboot**, then refresh with **⌘ Shift R**.
- **Database updates:** the `supabase/update_N.sql` files are changes made since the first
  version. The live database already has them through `update_9.sql`. A new copy doesn't
  need them, because `schema.sql` includes them all.
- **Adding a person:** in the SQL Editor, run
  ```sql
  insert into users (slug, display_name) values ('sam', 'Sam');
  ```
  Their page `…/sam` works within a minute. Slugs can only use lowercase letters, numbers,
  `-` and `_`. Poster letter colors follow the order people were added.
- **Changing the default theaters:** add `DEFAULT_THEATRE_SLUGS = "slug1,slug2,…"` to
  Secrets.

## Good to know
- **Search time:** a search checks every theater on every day. 90 days × 3 theaters is
  270 lookups, roughly 1–3 minutes. Keep the page open until it finishes.
- **Free hosting sleeps:** after a while with no visitors, the first visit takes a moment
  to wake the site up.
- **AMC app links:** links go to amctheatres.com. On iPhone they open in the AMC app only
  if AMC has set its app up to claim those links. Otherwise they open in Safari.
- **Trying it locally:** `pip3 install -r requirements.txt`, then
  `streamlit run streamlit_app.py`, then open http://localhost:8501/jd. Without Supabase
  keys it saves to a `local_data/` folder; without an AMC key it uses sample movies.

## Files
```
streamlit_app.py          builds one page per person from the database
amcweb/ui.py              Home, Tracker, Settings and History screens
amcweb/report.py          the run report (cards, pop-ups, filters) and the showtimes pop-up
amcweb/amc.py             AMC search: theaters, showtimes, default theaters, ZIP lookup
amcweb/store.py           database layer (Supabase, plus a local-file version for testing)
amcweb/datefmt.py         "1-5, 7-9, 11, 12" dates and "1:52" lengths
amcweb/snapshot.py        draws each run's screenshot PNG
amcweb/exports.py         Excel and CSV downloads, month and Archived grouping
amcweb/config.py          reads the Secrets
supabase/schema.sql       complete database setup (includes every update)
supabase/update_2-7.sql   step-by-step changes since the first version
tests/test_core.py        run with: python3 -m pytest tests
```
