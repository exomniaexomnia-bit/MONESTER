"""
FreeReel v3 - backend only. The frontend lives in templates/ (HTML) and static/ (CSS, JS).
Run:  pip install -r requirements.txt  &&  python app.py   ->  http://127.0.0.1:5000
Only host content you own, or that is public domain / CC licensed, or
uploaded by creators who gave you permission.
"""
import os, re, sqlite3
from flask import Flask, render_template, request, redirect, url_for, abort, g

app = Flask(__name__)
DB = "freereel.db"
ADMIN_KEY = os.environ.get("ADMIN_KEY", "change-me")  # set ADMIN_KEY env var when deploying
YT_ID = re.compile(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{11})")
YT_OK = re.compile(r"[A-Za-z0-9_-]{11}")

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

@app.route("/")
def home():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()
    if q or genre:
        sql, args = "SELECT * FROM videos WHERE approved=1", []
        if q:
            sql += " AND title LIKE ?"; args.append(f"%{q}%")
        if genre:
            sql += " AND genre=?"; args.append(genre)
        rows = db().execute(sql + " ORDER BY views DESC", args).fetchall()
        return render_template("home.html", q=q, results=rows)
    rows = db().execute("SELECT * FROM videos WHERE approved=1 ORDER BY views DESC, id DESC").fetchall()
    genres = sorted({r["genre"] for r in rows})
    return render_template("home.html", q=q, results=None, rows=rows, genres=genres)

@app.route("/watch/<int:vid>")
def watch(vid):
    v = db().execute("SELECT * FROM videos WHERE id=? AND approved=1", (vid,)).fetchone()
    if not v or not YT_OK.fullmatch(v["yt"]):
        abort(404)
    db().execute("UPDATE videos SET views=views+1 WHERE id=?", (vid,))
    db().commit()
    more = db().execute("SELECT * FROM videos WHERE approved=1 AND id!=? ORDER BY views DESC LIMIT 8", (vid,)).fetchall()
    return render_template("watch.html", v=v, more=more)

@app.route("/submit", methods=["GET", "POST"])
def submit():
    if request.method == "POST":
        f = request.form
        m = YT_ID.search(f.get("yt", ""))
        if not f.get("rights") or not m:
            return render_template("message.html", text="Valid YouTube link dao ar rights confirm koro.",
                                   back="submit", label="Back")
        db().execute("INSERT INTO videos(title,genre,year,yt,credit,approved) VALUES(?,?,?,?,?,0)",
                     (f["title"][:120], f["genre"][:40], f["year"][:4], m.group(1), f["credit"][:120]))
        db().commit()
        return render_template("message.html", text="Submitted! Review-er por publish hobe.")
    return render_template("submit.html")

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
