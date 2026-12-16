#!/usr/bin/env python3
"""Khandighost X-like app. Pure Python stdlib - no pip install needed.
Run:  python3 app.py
Then open http://127.0.0.1:8000 in your phone browser.
"""
import sqlite3, hashlib, secrets, html, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

DB = "app.db"
def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, pw TEXT);
    CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, user_id INTEGER, body TEXT, reply_to INTEGER, created DATETIME DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS likes(user_id INTEGER, post_id INTEGER, PRIMARY KEY(user_id,post_id));
    CREATE TABLE IF NOT EXISTS follows(follower INTEGER, following INTEGER, PRIMARY KEY(follower,following));
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER);
    """)
    cols=[r[1] for r in c.execute("PRAGMA table_info(posts)")]
    if "image" not in cols: c.execute("ALTER TABLE posts ADD COLUMN image BLOB")
    if "image_type" not in cols: c.execute("ALTER TABLE posts ADD COLUMN image_type TEXT")
    c.commit(); return c

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 100_000).hex()
    return f"{salt}${h}"

CSS = "body{background:#000;color:#e7e9ea;font-family:sans-serif;max-width:600px;margin:auto;padding:16px}a{color:#1d9bf0;text-decoration:none}input,textarea{width:100%;padding:10px;margin:6px 0;background:#16181c;color:#fff;border:1px solid #333;border-radius:8px;box-sizing:border-box}button{background:#1d9bf0;color:#fff;border:0;padding:9px 18px;border-radius:20px;font-weight:bold}.post{border-bottom:1px solid #2f3336;padding:12px 0}.muted{color:#71767b;font-size:13px}img.postimg{max-width:100%;border-radius:16px;margin:8px 0}form.inline{display:inline}"

def page(title, body):
    return f"<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>{title}</title><style>{CSS}</style><h2>👻 khandighost</h2><form method=get action=/search><input name=q placeholder='Search posts or @username'><button>Search</button></form>{body}".encode()

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def user(self):
        tok = ""
        for part in self.headers.get("Cookie","").split(";"):
            if part.strip().startswith("session="): tok = part.strip()[8:]
        if not tok: return None
        c = db(); r = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (tok,)).fetchone(); c.close()
        return r
    def send_html(self, body, code=200, extra=None):
        self.send_response(code); self.send_header("Content-Type","text/html; charset=utf-8")
        for k,v in (extra or []): self.send_header(k,v)
        self.end_headers(); self.wfile.write(body)
    def redirect(self, to, extra=None):
        self.send_html(b"", 303, [("Location",to)]+(extra or []))
    def form(self):
        n = int(self.headers.get("Content-Length",0))
        raw = self.rfile.read(n) if n else b""
        ctype = self.headers.get("Content-Type","")
        if "multipart/form-data" not in ctype:
            return {k:v[0] for k,v in parse_qs(raw.decode(errors="ignore")).items()}
        m = re.search(r"boundary=(.+)", ctype); fields={}
        if not m: return fields
        boundary = m.group(1).strip().strip('"').encode()
        for part in raw.split(b"--"+boundary):
            if b"\r\n\r\n" not in part: continue
            head, data = part.split(b"\r\n\r\n",1)
            if data.endswith(b"\r\n"): data=data[:-2]
            if data.endswith(b"--"): data=data[:-2].rstrip(b"\r\n")
            nm = re.search(rb'name="([^"]+)"', head)
            if not nm: continue
            name = nm.group(1).decode()
            if b"filename=" in head:
                if data: fields[name+"_data"]=data
            else:
                fields[name]=data.decode(errors="ignore")
        return fields

    def post_html(self, p, me):
        c = db()
        likes = c.execute("SELECT COUNT(*) n FROM likes WHERE post_id=?", (p["id"],)).fetchone()["n"]
        replies = c.execute("SELECT COUNT(*) n FROM posts WHERE reply_to=?", (p["id"],)).fetchone()["n"]
        c.close()
        u = html.escape(p["username"]); b = html.escape(p["body"])
        like = f"<form class=inline method=post action=/like><input type=hidden name=id value={p['id']}><button>♥ {likes}</button></form>" if me else f"♥ {likes}"
        img = f"<img class=postimg src='/image?id={p['id']}'>" if ("image" in p.keys() and p["image"]) else ""
        return f"<div class=post><a href='/profile?u={quote(p['username'])}'><b>@{u}</b></a> <span class=muted>{p['created']}</span><p>{b}</p>{img}{like} <a href='/post?id={p['id']}'>💬 {replies} replies</a></div>"

    def do_GET(self):
        u = urlparse(self.path); q = {k:v[0] for k,v in parse_qs(u.query).items()}; me = self.user(); c = db()
        if u.path in ("/login","/register"):
            action = u.path[1:]
            body = f"<h3>{action.title()}</h3><form method=post action={u.path}><input name=username placeholder=username required><input name=password type=password placeholder=password required><button>{action.title()}</button></form><p><a href='/{'register' if action=='login' else 'login'}'>{'Create account' if action=='login' else 'Login'}</a></p>"
            return self.send_html(page(action, body))
        if u.path == "/logout":
            return self.redirect("/", [("Set-Cookie","session=; Max-Age=0; Path=/")])
        if u.path == "/image":
            r = c.execute("SELECT image,image_type FROM posts WHERE id=?",(q.get("id",""),)).fetchone(); c.close()
            if not r or not r["image"]: return self.send_html(b"not found",404)
            self.send_response(200); self.send_header("Content-Type", r["image_type"] or "image/jpeg"); self.send_header("Content-Length",str(len(r["image"]))); self.end_headers(); self.wfile.write(r["image"]); return
        if u.path == "/search":
            term = q.get("q","").strip().lstrip("@"); like=f"%{term}%"
            users = c.execute("SELECT username FROM users WHERE username LIKE ? ORDER BY username LIMIT 20",(like,)).fetchall() if term else []
            posts = c.execute("SELECT p.*,u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.body LIKE ? OR u.username LIKE ? ORDER BY p.id DESC LIMIT 100",(like,like)).fetchall() if term else []
            c.close()
            body = f"<p><a href=/>← Home</a></p><h3>Search: {html.escape(term)}</h3>"
            body += "".join(f"<p>👤 <a href='/profile?u={quote(x['username'])}'>@{html.escape(x['username'])}</a></p>" for x in users)
            body += "".join(self.post_html(x,me) for x in posts) or "<p>No results.</p>"
            return self.send_html(page("Search", body))
        if u.path == "/profile":
            user = c.execute("SELECT * FROM users WHERE username=?", (q.get("u",""),)).fetchone()
            if not user: return self.send_html(page("404","<p>User not found. <a href=/>Home</a></p>"),404)
            followers = c.execute("SELECT COUNT(*) n FROM follows WHERE following=?",(user["id"],)).fetchone()["n"]
            following = c.execute("SELECT COUNT(*) n FROM follows WHERE follower=?",(user["id"],)).fetchone()["n"]
            posts = c.execute("SELECT p.*,u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.user_id=? AND p.reply_to IS NULL ORDER BY p.id DESC",(user["id"],)).fetchall(); c.close()
            follow = ""
            if me and me["id"] != user["id"]:
                follow = f"<form method=post action=/follow><input type=hidden name=id value={user['id']}><button>Follow / Unfollow</button></form>"
            body = f"<p><a href=/>← Home</a></p><h3>@{html.escape(user['username'])}</h3><p class=muted>{followers} followers · {following} following</p>{follow}" + "".join(self.post_html(p,me) for p in posts)
            return self.send_html(page("Profile", body))
        if u.path == "/post":
            p = c.execute("SELECT p.*,u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.id=?",(q.get("id",""),)).fetchone()
            if not p: return self.send_html(page("404","<p>Post not found.</p>"),404)
            replies = c.execute("SELECT p.*,u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.reply_to=? ORDER BY p.id",(p["id"],)).fetchall(); c.close()
            reply_form = f"<form method=post enctype='multipart/form-data' action=/post><input type=hidden name=reply_to value={p['id']}><textarea name=body maxlength=280 placeholder='Post your reply'></textarea><input type=file name=image accept='image/*'><button>Reply</button></form>" if me else "<p><a href=/login>Login to reply</a></p>"
            body = "<p><a href=/>← Home</a></p>" + self.post_html(p,me) + reply_form + "".join(self.post_html(r,me) for r in replies)
            return self.send_html(page("Post", body))
        # home timeline
        posts = c.execute("SELECT p.*,u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.reply_to IS NULL ORDER BY p.id DESC LIMIT 100").fetchall(); c.close()
        if me:
            top = f"<p>@{html.escape(me['username'])} · <a href='/profile?u={quote(me['username'])}'>Profile</a> · <a href=/logout>Logout</a></p><form method=post enctype='multipart/form-data' action=/post><textarea name=body maxlength=280 placeholder='What is happening?!'></textarea><input type=file name=image accept='image/*'><button>Post</button></form>"
        else:
            top = "<p><a href=/login>Login</a> · <a href=/register>Register</a></p>"
        self.send_html(page("Home", top + "".join(self.post_html(p,me) for p in posts)))

    def do_POST(self):
        u = urlparse(self.path); f = self.form(); me = self.user(); c = db()
        if u.path in ("/register","/login"):
            name, pw = f.get("username","").strip(), f.get("password","")
            if u.path == "/register":
                try:
                    cur = c.execute("INSERT INTO users(username,pw) VALUES(?,?)",(name,hash_pw(pw))); uid = cur.lastrowid
                except sqlite3.IntegrityError:
                    c.close(); return self.send_html(page("Taken","<p>Username taken. <a href=/register>Try again</a></p>"))
            else:
                user = c.execute("SELECT * FROM users WHERE username=?",(name,)).fetchone()
                if not user or hash_pw(pw, user["pw"].split("$")[0]) != user["pw"]:
                    c.close(); return self.send_html(page("Wrong","<p>Wrong username or password. <a href=/login>Try again</a></p>"))
                uid = user["id"]
            tok = secrets.token_hex(24)
            c.execute("INSERT INTO sessions VALUES(?,?)",(tok,uid)); c.commit(); c.close()
            return self.redirect("/", [("Set-Cookie",f"session={tok}; Path=/; HttpOnly")])
        if not me: c.close(); return self.redirect("/login")
        if u.path == "/post" and (f.get("body","").strip() or f.get("image_data")):
            img = f.get("image_data"); itype=None
            if img:
                if len(img) > 5*1024*1024:
                    c.close(); return self.send_html(page("Too big","<p>Image too big. Max 5MB. <a href=/>Home</a></p>"))
                for magic,t in [(b"\xff\xd8\xff","image/jpeg"),(b"\x89PNG","image/png"),(b"GIF8","image/gif")]:
                    if img.startswith(magic): itype=t
                if img[:4]==b"RIFF" and img[8:12]==b"WEBP": itype="image/webp"
                if not itype:
                    c.close(); return self.send_html(page("Bad image","<p>Only JPG, PNG, GIF or WebP images. <a href=/>Home</a></p>"))
            c.execute("INSERT INTO posts(user_id,body,reply_to,image,image_type) VALUES(?,?,?,?,?)",(me["id"],f.get("body","").strip()[:280],f.get("reply_to") or None,img,itype)); c.commit()
            dest = f"/post?id={f['reply_to']}" if f.get("reply_to") else "/"
        elif u.path == "/like":
            pid = f.get("id")
            if c.execute("SELECT 1 FROM likes WHERE user_id=? AND post_id=?",(me["id"],pid)).fetchone():
                c.execute("DELETE FROM likes WHERE user_id=? AND post_id=?",(me["id"],pid))
            else:
                c.execute("INSERT OR IGNORE INTO likes VALUES(?,?)",(me["id"],pid))
            c.commit(); dest = self.headers.get("Referer","/")
        elif u.path == "/follow":
            fid = f.get("id")
            if c.execute("SELECT 1 FROM follows WHERE follower=? AND following=?",(me["id"],fid)).fetchone():
                c.execute("DELETE FROM follows WHERE follower=? AND following=?",(me["id"],fid))
            else:
                c.execute("INSERT OR IGNORE INTO follows VALUES(?,?)",(me["id"],fid))
            c.commit(); dest = self.headers.get("Referer","/")
        else:
            dest = "/"
        c.close(); self.redirect(dest)

if __name__ == "__main__":
    db().close()
    print("Running. Open http://127.0.0.1:8000 in your browser. Ctrl+C to stop.")
    ThreadingHTTPServer(("0.0.0.0", int(__import__("os").environ.get("PORT",8000))), H).serve_forever()
