"""
FreeReel v4 - backend. Frontend lives in templates/ (HTML) and static/ (CSS, JS).
Run:  pip install -r requirements.txt  &&  python app.py   ->  http://127.0.0.1:5000
Only host/play content you own, that is public domain / CC licensed, uploaded by creators
with permission, or published free by its OFFICIAL rights-holder channel (OFFICIAL_CHANNELS).
"""
import json, os, re, sqlite3, time
from html import unescape
from urllib.parse import urlencode
from urllib.request import urlopen
from flask import Flask, render_template, request, redirect, url_for, abort, g

app = Flask(__name__)
DB = "freereel.db"
ADMIN_KEY = os.environ.get("ADMIN_KEY", "change-me")   # set ADMIN_KEY env var when deploying
YT_API_KEY = os.environ.get("YT_API_KEY", "")          # YouTube Data API v3 key (env var)
YT_ID = re.compile(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{11})")
YT_OK = re.compile(r"[A-Za-z0-9_-]{11}")
AR_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")   # Internet Archive identifiers
LANG_CODES = {"Bengali": "ben", "Hindi": "hin"}
WATCHMODE_KEY = os.environ.get("WATCHMODE_KEY", "")              # optional: "free on other platforms" (links only)
WATCHMODE_REGION = os.environ.get("WATCHMODE_REGION", "IN")

# Free platforms we only LINK to (their videos play on their own site/app, never on FreeReel).
# Check each link once; free catalogues change over time.
PLATFORMS = [
    ("Amazon MX Player", "https://www.mxplayer.in", "Free with ads. Hindi, Bengali and dubbed South Indian movies, web series."),
    ("YouTube (official movie channels)", "https://www.youtube.com", "Free with ads. Full movies on the official channels of producers and distributors."),
    ("WAVES (Prasar Bharati)", "https://wavespb.com", "Most content is free. Old films, Doordarshan shows, regional content."),
    ("ZEE5", "https://www.zee5.com", "Some movies are free with ads. Bengali, Hindi and other languages."),
    ("ShemarooMe", "https://www.shemaroome.com", "Some classic Bollywood and regional movies are free."),
    ("Sony LIV", "https://www.sonyliv.com", "A limited set of free shows and movies."),
    ("aha", "https://www.aha.video", "Some Telugu and Tamil movies are free."),
    ("Internet Archive", "https://archive.org", "Free public-domain and Creative Commons films (also searchable on FreeReel)."),
]
LANGS = ["Bengali", "Hindi", "English", "Other"]

# Search and /play work ONLY for videos from these channels. Add a channel ID (starts with UC...)
# only after you verified that it is the OFFICIAL channel of the film's producer/distributor and
# that it publishes full movies for free. Never add re-upload channels.
OFFICIAL_CHANNELS = {
    "Bengali": [],   # e.g. ["UCxxxxxxxxxxxxxxxxxxxxxx"]
    "Hindi": [],
}

SEED = [
    ("Big Buck Bunny", "Animation", "2008", "aqz-KE-bpKQ", "Blender Foundation (CC-BY)", "English"),
    ("Sintel", "Animation", "2010", "eRsGyueVLvQ", "Blender Foundation (CC-BY)", "English"),
    ("Tears of Steel", "Sci-Fi", "2012", "R6MlUcmOul8", "Blender Foundation (CC-BY)", "English"),
]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d:
        d.close()

def init():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS videos(
        id INTEGER PRIMARY KEY, title TEXT, genre TEXT, year TEXT, yt TEXT, credit TEXT,
        approved INTEGER DEFAULT 0, views INTEGER DEFAULT 0, lang TEXT DEFAULT 'English')""")
    if "lang" not in [r[1] for r in c.execute("PRAGMA table_info(videos)")]:
        c.execute("ALTER TABLE videos ADD COLUMN lang TEXT DEFAULT 'English'")  # old local DBs
    if c.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0:
        c.executemany("INSERT INTO videos(title,genre,year,yt,credit,lang,approved) VALUES(?,?,?,?,?,?,1)", SEED)
    c.commit()
    c.close()

# ---- YouTube Data API (cached for 1 hour to save the free daily quota) ----
_cache = {}

def fetch_json(url):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    with urlopen(url, timeout=8) as r:
        data = json.load(r)
    if len(_cache) > 500:
        _cache.clear()
    _cache[url] = (time.time(), data)
    return data

def yt_api(path, **params):
    params["key"] = YT_API_KEY
    return fetch_json(f"https://www.googleapis.com/youtube/v3/{path}?{urlencode(params)}")

# ---- Internet Archive: only items whose uploader marked a Creative Commons / public-domain license ----
def first(x):
    return x[0] if isinstance(x, list) and x else x

def license_ok(url):
    """CC or public domain, and NOT a non-commercial license (this site shows ads)."""
    return isinstance(url, str) and "creativecommons.org" in url and "-nc" not in url

def license_label(url):
    m = re.search(r"/licenses/([a-z-]+)/([0-9.]+)", url)
    return f"CC {m.group(1).upper()} {m.group(2)}" if m else "Public domain"

def archive_search(q, lang):
    q = re.sub(r'[+\-&|!(){}\[\]^"~*?:\\/]', " ", q).strip()   # strip search-syntax characters
    if not q:
        return []
    query = f"title:({q}) AND mediatype:movies AND licenseurl:(*creativecommons.org*)"
    if lang in LANG_CODES:
        query += f" AND language:({lang} OR {LANG_CODES[lang]})"
    url = "https://archive.org/advancedsearch.php?" + urlencode([
        ("q", query), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "licenseurl"),
        ("rows", "24"), ("output", "json"), ("sort[]", "downloads desc")])
    try:
        docs = fetch_json(url)["response"]["docs"]
    except Exception:
        return []
    out = []
    for d in docs:
        lic, ident = first(d.get("licenseurl")), d.get("identifier", "")
        if license_ok(lic) and AR_OK.fullmatch(ident):
            out.append({"id": ident, "title": str(first(d.get("title")) or ident),
                        "credit": "Internet Archive - " + license_label(lic)})
    return out[:12]

def allowed_channels(lang=""):
    return [c for l, ids in OFFICIAL_CHANNELS.items() if not lang or l == lang for c in ids]

def official_search(q, lang):
    """Long, embeddable videos from the official channels only."""
    if not (YT_API_KEY and q):
        return []
    out = []
    for cid in allowed_channels(lang)[:5]:   # cap channels per search to protect the quota
        try:
            data = yt_api("search", part="snippet", channelId=cid, q=q, type="video",
                          videoEmbeddable="true", videoDuration="long", maxResults=6)
        except Exception:
            continue
        for it in data.get("items", []):
            vid = it["id"]["videoId"]
            if YT_OK.fullmatch(vid):
                out.append({"yt": vid, "title": unescape(it["snippet"]["title"]),
                            "credit": unescape(it["snippet"]["channelTitle"])})
    return out

def wm(path, **params):
    params["apiKey"] = WATCHMODE_KEY
    return fetch_json(f"https://api.watchmode.com/v1/{path}?{urlencode(params)}")

def free_sources(q):
    """Titles that have a FREE (ad-supported) option on other platforms. We only link out, never play them."""
    if not (WATCHMODE_KEY and q):
        return []
    try:
        titles = wm("search/", search_field="name", search_value=q).get("title_results", [])[:5]
    except Exception:
        return []
    out = []
    for t in titles:
        try:
            srcs = wm(f"title/{t['id']}/sources/", regions=WATCHMODE_REGION)
        except Exception:
            continue
        if not isinstance(srcs, list):
            continue
        seen, free = set(), []
        for s in srcs:
            if s.get("type") == "free" and s.get("name") and s["name"] not in seen:
                seen.add(s["name"])
                url = s.get("web_url") or ""
                free.append({"name": s["name"], "url": url if url.startswith(("https://", "http://")) else ""})
        if free:
            out.append({"title": t.get("name", ""), "year": t.get("year") or "", "sources": free})
    return out

@app.route("/")
def home():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()
    lang = request.args.get("lang", "").strip()
    if q or genre or lang:
        sql, args = "SELECT * FROM videos WHERE approved=1", []
        if q:
            sql += " AND title LIKE ?"; args.append(f"%{q}%")
        if genre:
            sql += " AND genre=?"; args.append(genre)
        if lang:
            sql += " AND lang=?"; args.append(lang)
        rows = db().execute(sql + " ORDER BY views DESC", args).fetchall()
        external = official_search(q, lang) if q else []
        archive_items = archive_search(q, lang) if q else []
        where = free_sources(q) if q else []
        return render_template("home.html", q=q, results=rows, external=external,
                               archive=archive_items, where=where, langs=LANGS)
    rows = db().execute("SELECT * FROM videos WHERE approved=1 ORDER BY views DESC, id DESC").fetchall()
    genres = sorted({r["genre"] for r in rows})
    return render_template("home.html", q=q, results=None, rows=rows, genres=genres, langs=LANGS)

def more_videos(exclude=0):
    return db().execute("SELECT * FROM videos WHERE approved=1 AND id!=? ORDER BY views DESC LIMIT 8",
                        (exclude,)).fetchall()

@app.route("/watch/<int:vid>")
def watch(vid):
    v = db().execute("SELECT * FROM videos WHERE id=? AND approved=1", (vid,)).fetchone()
    if not v or not YT_OK.fullmatch(v["yt"]):
        abort(404)
    db().execute("UPDATE videos SET views=views+1 WHERE id=?", (vid,))
    db().commit()
    return render_template("watch.html", v=v, more=more_videos(vid))

@app.route("/play/<yt>")
def play(yt):
    """Plays a video found via official-channel search. Anything outside OFFICIAL_CHANNELS is refused."""
    if not YT_API_KEY or not YT_OK.fullmatch(yt):
        abort(404)
    try:
        items = yt_api("videos", part="snippet,status", id=yt).get("items", [])
    except Exception:
        abort(404)
    if not items or items[0]["snippet"]["channelId"] not in allowed_channels() \
            or not items[0]["status"].get("embeddable"):
        abort(404)
    sn = items[0]["snippet"]
    v = {"title": unescape(sn["title"]), "genre": "Official channel", "year": sn["publishedAt"][:4],
         "credit": unescape(sn["channelTitle"]), "yt": yt}
    return render_template("watch.html", v=v, more=more_videos())

@app.route("/archive/<ident>")
def archive(ident):
    """Plays an Internet Archive item, only if its license is CC / public domain (re-checked here)."""
    if not AR_OK.fullmatch(ident):
        abort(404)
    try:
        data = fetch_json(f"https://archive.org/metadata/{ident}/metadata")
    except Exception:
        abort(404)
    meta = data.get("result") or data.get("metadata") or {}
    lic = first(meta.get("licenseurl"))
    if meta.get("mediatype") != "movies" or not license_ok(lic):
        abort(404)
    year = str(first(meta.get("year")) or first(meta.get("date")) or "")[:4]
    v = {"title": str(first(meta.get("title")) or ident), "genre": "Public domain / CC", "year": year,
         "credit": "Internet Archive - " + license_label(lic),
         "src": f"https://archive.org/embed/{ident}", "page": f"https://archive.org/details/{ident}"}
    return render_template("watch.html", v=v, more=more_videos())

@app.route("/platforms")
def platforms():
    return render_template("platforms.html", platforms=PLATFORMS)

@app.route("/submit", methods=["GET", "POST"])
def submit():
    if request.method == "POST":
        f = request.form
        m = YT_ID.search(f.get("yt", ""))
        if not f.get("rights") or not m:
            return render_template("message.html", text="Valid YouTube link dao ar rights confirm koro.",
                                   back="submit", label="Back")
        lang = f.get("lang", "").strip().title()
        if lang not in LANGS:
            lang = "Other"
        db().execute("INSERT INTO videos(title,genre,year,yt,credit,lang,approved) VALUES(?,?,?,?,?,?,0)",
                     (f["title"][:120], f["genre"][:40], f["year"][:4], m.group(1), f["credit"][:120], lang))
        db().commit()
        return render_template("message.html", text="Submitted! Review-er por publish hobe.")
    return render_template("submit.html", langs=LANGS)

@app.route("/admin")
def admin():
    if request.args.get("key") != ADMIN_KEY:
        abort(403)
    rows = db().execute("SELECT * FROM videos WHERE approved=0").fetchall()
    return render_template("admin.html", rows=rows, key=ADMIN_KEY)

@app.route("/admin/<act>/<int:vid>")
def admin_act(act, vid):
    if request.args.get("key") != ADMIN_KEY:
        abort(403)
    if act == "ok":
        db().execute("UPDATE videos SET approved=1 WHERE id=?", (vid,))
    else:
        db().execute("DELETE FROM videos WHERE id=?", (vid,))
    db().commit()
    return redirect(url_for("admin", key=ADMIN_KEY))

init()  # create the DB on first import, so it also works under gunicorn

if __name__ == "__main__":
    app.run(debug=True)
