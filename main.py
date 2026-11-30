import os, sqlite3, hashlib, hmac, base64, json, time, uuid
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "database.db"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-before-deployment")
ALLOWED_IMAGE = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_VIDEO = {".mp4", ".webm", ".mov"}

app = FastAPI(title="Facebook Clone API")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            content TEXT DEFAULT '',
            media_path TEXT,
            media_type TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS likes (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            PRIMARY KEY(user_id, post_id)
        );
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            text TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS shares (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, post_id)
        );
        """)
init_db()

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 180000)
    return base64.b64encode(salt + digest).decode()

def verify_password(password: str, stored: str) -> bool:
    try:
        raw = base64.b64decode(stored.encode())
        salt, expected = raw[:16], raw[16:]
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 180000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False

def make_token(user_id: int) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"uid": user_id, "exp": int(time.time()) + 7*24*3600}).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + sig

def current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "لومړی حساب ته ننوځئ")
    token = authorization[7:]
    try:
        payload, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError()
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if data["exp"] < int(time.time()):
            raise ValueError()
        with db() as con:
            user = con.execute("SELECT id, username, email FROM users WHERE id=?", (data["uid"],)).fetchone()
        if not user:
            raise ValueError()
        return dict(user)
    except Exception:
        raise HTTPException(401, "د ننوتلو موده ختمه شوې؛ بیا Login وکړئ")

class RegisterData(BaseModel):
    username: str
    email: str
    password: str

class LoginData(BaseModel):
    email: str
    password: str

class CommentData(BaseModel):
    text: str

@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/api/register")
def register(data: RegisterData):
    username, email, password = data.username.strip(), data.email.strip().lower(), data.password
    if len(username) < 3 or len(password) < 6:
        raise HTTPException(400, "نوم لږ تر لږه ۳ او پاسورډ ۶ توري ولري")
    try:
        with db() as con:
            cur = con.execute("INSERT INTO users(username,email,password_hash) VALUES(?,?,?)",
                              (username, email, hash_password(password)))
            uid = cur.lastrowid
        return {"token": make_token(uid), "user": {"id": uid, "username": username, "email": email}}
    except sqlite3.IntegrityError:
        raise HTTPException(400, "دا نوم یا ایمیل مخکې ثبت شوی دی")

@app.post("/api/login")
def login(data: LoginData):
    with db() as con:
        user = con.execute("SELECT * FROM users WHERE email=?", (data.email.strip().lower(),)).fetchone()
    if not user or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(401, "ایمیل یا پاسورډ ناسم دی")
    return {"token": make_token(user["id"]), "user": {"id": user["id"], "username": user["username"], "email": user["email"]}}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.get("/api/posts")
def get_posts(user=Depends(current_user)):
    with db() as con:
        rows = con.execute("""
        SELECT p.*, u.username,
        (SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS like_count,
        (SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) AS comment_count,
        (SELECT COUNT(*) FROM shares s WHERE s.post_id=p.id) AS share_count,
        EXISTS(SELECT 1 FROM likes l WHERE l.post_id=p.id AND l.user_id=?) AS liked
        FROM posts p JOIN users u ON u.id=p.user_id
        ORDER BY p.id DESC
        """, (user["id"],)).fetchall()
        result = []
        for p in rows:
            item = dict(p)
            item["comments"] = [dict(c) for c in con.execute(
                "SELECT c.id,c.text,c.created_at,u.username FROM comments c JOIN users u ON u.id=c.user_id WHERE c.post_id=? ORDER BY c.id",
                (p["id"],)).fetchall()]
            result.append(item)
    return result

@app.post("/api/posts")
async def create_post(content: str = Form(""), media: Optional[UploadFile] = File(None), user=Depends(current_user)):
    content = content.strip()
    media_path = media_type = None
    if media and media.filename:
        ext = Path(media.filename).suffix.lower()
        if ext not in ALLOWED_IMAGE | ALLOWED_VIDEO:
            raise HTTPException(400, "یوازې عکس یا ویډیو پورته کولی شئ")
        data = await media.read()
        max_size = 50 * 1024 * 1024
        if len(data) > max_size:
            raise HTTPException(400, "فایل باید له ۵۰MB څخه کوچنی وي")
        if not data:
            raise HTTPException(400, "فایل تش دی")
        filename = f"{uuid.uuid4().hex}{ext}"
        (UPLOAD_DIR / filename).write_bytes(data)
        media_path = f"/static/uploads/{filename}"
        media_type = "image" if ext in ALLOWED_IMAGE else "video"
    if not content and not media_path:
        raise HTTPException(400, "د پوسټ لپاره متن یا عکس/ویډیو اضافه کړئ")
    with db() as con:
        cur = con.execute("INSERT INTO posts(user_id,content,media_path,media_type) VALUES(?,?,?,?)",
                          (user["id"], content, media_path, media_type))
        post_id = cur.lastrowid
    return {"message": "پوسټ خپور شو", "post_id": post_id}

@app.post("/api/posts/{post_id}/like")
def toggle_like(post_id: int, user=Depends(current_user)):
    with db() as con:
        if not con.execute("SELECT id FROM posts WHERE id=?", (post_id,)).fetchone():
            raise HTTPException(404, "پوسټ پیدا نه شو")
        exists = con.execute("SELECT 1 FROM likes WHERE user_id=? AND post_id=?", (user["id"], post_id)).fetchone()
        if exists:
            con.execute("DELETE FROM likes WHERE user_id=? AND post_id=?", (user["id"], post_id))
            liked = False
        else:
            con.execute("INSERT INTO likes(user_id,post_id) VALUES(?,?)", (user["id"], post_id))
            liked = True
        count = con.execute("SELECT COUNT(*) FROM likes WHERE post_id=?", (post_id,)).fetchone()[0]
    return {"liked": liked, "like_count": count}

@app.post("/api/posts/{post_id}/comments")
def add_comment(post_id: int, data: CommentData, user=Depends(current_user)):
    text = data.text.strip()
    if not text:
        raise HTTPException(400, "کمنټ تش نه شي پاتې کېدای")
    with db() as con:
        if not con.execute("SELECT id FROM posts WHERE id=?", (post_id,)).fetchone():
            raise HTTPException(404, "پوسټ پیدا نه شو")
        con.execute("INSERT INTO comments(user_id,post_id,text) VALUES(?,?,?)", (user["id"], post_id, text))
    return {"message": "کمنټ اضافه شو"}

@app.post("/api/posts/{post_id}/share")
def share_post(post_id: int, user=Depends(current_user)):
    with db() as con:
        if not con.execute("SELECT id FROM posts WHERE id=?", (post_id,)).fetchone():
            raise HTTPException(404, "پوسټ پیدا نه شو")
        con.execute("INSERT OR IGNORE INTO shares(user_id,post_id) VALUES(?,?)", (user["id"], post_id))
        count = con.execute("SELECT COUNT(*) FROM shares WHERE post_id=?", (post_id,)).fetchone()[0]
    return {"message": "پوسټ شریک شو", "share_count": count}

@app.delete("/api/posts/{post_id}")
def delete_post(post_id: int, user=Depends(current_user)):
    with db() as con:
        post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "پوسټ پیدا نه شو")
        if post["user_id"] != user["id"]:
            raise HTTPException(403, "یوازې خپل پوسټ حذف کولی شئ")
        if post["media_path"]:
            path = BASE_DIR / post["media_path"].lstrip("/")
            if path.exists():
                path.unlink()
        con.execute("DELETE FROM posts WHERE id=?", (post_id,))
    return {"message": "پوسټ حذف شو"}
