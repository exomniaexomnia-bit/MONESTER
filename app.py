"""
FreeReel - ad-supported LEGAL streaming MVP (Flask, single file)
Run:  pip install flask  &&  python app.py   ->  http://127.0.0.1:5000
Only host content you own, or that is public domain / CC licensed, or
uploaded by creators who gave you permission.
"""
import sqlite3
from flask import Flask, render_template_string, request, redirect, abort, g

app = Flask(__name__)
DB = "freereel.db"
ADMIN_KEY = "change-me"  # change this before deploying

# ---- Seed catalog: Blender Foundation open movies (CC-BY) ----
SEED = [
    ("Big Buck Bunny", "Animation", "2008", "aqz-KE-bpKQ", "Blender Foundation (CC-BY)"),
    ("Sintel", "Animation", "2010", "eRsGyueVLvQ", "Blender Foundation (CC-BY)"),
    ("Tears of Steel", "Sci-Fi", "2012", "R6MlUcmOul8", "Blender Foundation (CC-BY)"),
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
        id INTEGER PRIMARY KEY, title TEXT, genre TEXT, year TEXT,
        yt TEXT, credit TEXT, approved INTEGER DEFAULT 0, views INTEGER DEFAULT 0)""")
    if c.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0:
        c.executemany("INSERT INTO videos(title,genre,year,yt,credit,approved) VALUES(?,?,?,?,?,1)", SEED)
    c.commit()
    c.close()

BASE = """
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>FreeReel</title>
<style>
:root{--bg:#fff;--fg:#14141a;--card:#f2f2f6;--ac:#e5484d}
@media(prefers-color-scheme:dark){:root{--bg:#0e0e12;--fg:#eee;--card:#1a1a22}}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--fg)}
header{display:flex;gap:16px;align-items:center;padding:14px 20px;border-bottom:1px solid var(--card)}
header a{color:var(--fg);text-decoration:none}.logo{font-weight:800;font-size:20px;color:var(--ac)}
main{max-width:1000px;margin:auto;padding:20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px}
.card{background:var(--card);border-radius:12px;overflow:hidden}
.card img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block}
.card div{padding:10px 12px}.card small{opacity:.7}
input,select,button{padding:10px;border-radius:8px;border:1px solid #8884;background:var(--card);color:var(--fg);width:100%;margin:6px 0}
button{background:var(--ac);color:#fff;border:0;cursor:pointer;font-weight:600}
.ad{background:var(--card);border:1px dashed #8886;text-align:center;padding:18px;margin:16px 0;border-radius:8px;font-size:13px;opacity:.85}
.player{position:relative;aspect-ratio:16/9;background:#000;border-radius:12px;overflow:hidden}
.player iframe,.preroll{position:absolute;inset:0;width:100%;height:100%;border:0}
.preroll{display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff;background:#111;gap:12px}
.preroll button{width:auto;padding:8px 18px}
</style></head><body>
<header><a class="logo" href="/">FreeReel</a><a href="/">Browse</a><a href="/submit">Creators: Upload</a></header>
<main>{{ body|safe }}</main></body></html>
"""

def page(body):
    return render_template_string(BASE, body=body)

AD_BANNER = """<div class="ad">Ad space - paste your AdSense / ad-network banner code here</div>"""

@app.route("/")
def home():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "")
    sql, args = "SELECT * FROM videos WHERE approved=1", []
    if q:
        sql += " AND title LIKE ?"; args.append(f"%{q}%")
    if genre:
        sql += " AND genre=?"; args.append(genre)
    rows = db().execute(sql + " ORDER BY views DESC, id DESC", args).fetchall()
    genres = [r[0] for r in db().execute("SELECT DISTINCT genre FROM videos WHERE approved=1")]
    opts = "".join(f'<option {"selected" if g_==genre else ""}>{g_}</option>' for g_ in genres)
    cards = "".join(
        f'<a href="/watch/{r["id"]}" style="text-decoration:none;color:inherit"><div class="card">'
        f'<img src="https://img.youtube.com/vi/{r["yt"]}/hqdefault.jpg" alt="">'
        f'<div><b>{r["title"]}</b><br><small>{r["genre"]} - {r["year"]} - {r["views"]} views</small></div></div></a>'
        for r in rows) or "<p>Kichu pawa jayni.</p>"
    body = f"""<form style="display:flex;gap:8px"><input name="q" placeholder="Search..." value="{q}">
    <select name="genre" style="width:160px"><option value="">All</option>{opts}</select>
    <button style="width:100px">Go</button></form>{AD_BANNER}<div class="grid">{cards}</div>{AD_BANNER}"""
    return page(body)

@app.route("/watch/<int:vid>")
def watch(vid):
    r = db().execute("SELECT * FROM videos WHERE id=? AND approved=1", (vid,)).fetchone()
    if not r:
        abort(404)
    db().execute("UPDATE videos SET views=views+1 WHERE id=?", (vid,)); db().commit()
    body = f"""
    <div class="player" id="pl">
      <div class="preroll" id="pre">
        <div>Ad - your video starts soon</div>
        <div id="cd">Skip in 5</div>
        <button id="skip" disabled>Skip ad</button>
      </div>
    </div>
    <h2>{r["title"]}</h2><p>{r["genre"]} - {r["year"]} - Credit: {r["credit"]}</p>{AD_BANNER}
    <script>
    let t=5;const cd=document.getElementById('cd'),sk=document.getElementById('skip');
    function start(){{document.getElementById('pl').innerHTML=
      '<iframe src="https://www.youtube.com/embed/{r["yt"]}?autoplay=1" allow="autoplay; fullscreen" allowfullscreen></iframe>';}}
    const iv=setInterval(()=>{{t--;if(t<=0){{clearInterval(iv);cd.textContent='';sk.disabled=false;}}else cd.textContent='Skip in '+t;}},1000);
    sk.onclick=start;
    </script>"""
    return page(body)

@app.route("/submit", methods=["GET", "POST"])
def submit():
    if request.method == "POST":
        f = request.form
        if not f.get("rights"):
            return page("<p>Rights confirm korte hobe.</p>")
        yt = f["yt"].strip().split("v=")[-1].split("/")[-1].split("&")[0]
        db().execute("INSERT INTO videos(title,genre,year,yt,credit,approved) VALUES(?,?,?,?,?,0)",
                     (f["title"], f["genre"], f["year"], yt, f["credit"]))
        db().commit()
        return page("<h3>Submitted! Review-er por publish hobe.</h3><a href='/'>Home</a>")
    return page("""<h2>Creator submission</h2>
    <p>Shudhu nijer banano ba permission-wala video submit koro (YouTube link, unlisted/public embed-allowed).</p>
    <form method="post">
    <input name="title" placeholder="Title" required>
    <input name="genre" placeholder="Genre (Short Film, Web Series...)" required>
    <input name="year" placeholder="Year" required>
    <input name="yt" placeholder="YouTube link" required>
    <input name="credit" placeholder="Creator name / license" required>
    <label><input type="checkbox" name="rights" style="width:auto"> Ami confirm korchi ei video-r rights amar ache</label>
    <button>Submit</button></form>""")

@app.route("/admin")
def admin():
    if request.args.get("key") != ADMIN_KEY:
        abort(403)
    rows = db().execute("SELECT * FROM videos WHERE approved=0").fetchall()
    items = "".join(f'<p><b>{r["title"]}</b> ({r["credit"]}) - '
                    f'<a href="/admin/ok/{r["id"]}?key={ADMIN_KEY}">Approve</a> | '
                    f'<a href="/admin/no/{r["id"]}?key={ADMIN_KEY}">Reject</a></p>' for r in rows)
    return page("<h2>Pending</h2>" + (items or "Kichu nei"))

@app.route("/admin/<act>/<int:vid>")
def admin_act(act, vid):
    if request.args.get("key") != ADMIN_KEY:
        abort(403)
    if act == "ok":
        db().execute("UPDATE videos SET approved=1 WHERE id=?", (vid,))
    else:
        db().execute("DELETE FROM videos WHERE id=?", (vid,))
    db().commit()
    return redirect(f"/admin?key={ADMIN_KEY}")

if __name__ == "__main__":
    init()
    app.run(debug=True)
