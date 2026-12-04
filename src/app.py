import logging
import os
import re
import secrets
import sys
import time
import uuid
import hashlib
from contextlib import contextmanager
from functools import wraps

import boto3
import pymysql
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("photo-app")


# ---------- configuration (all from environment variables) ----------
def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        log.error("Missing required environment variable: %s", name)
        sys.exit(1)
    return value


DB_HOST = env("DB_HOST", required=True)
DB_PORT = int(env("DB_PORT", "3306"))
DB_USER = env("DB_USER", required=True)
DB_PASSWORD = env("DB_PASSWORD", required=True)
DB_NAME = env("DB_NAME", "appdb")
S3_BUCKET = env("S3_BUCKET", required=True)
AWS_REGION = env("AWS_REGION", "ap-south-1")

if not re.fullmatch(r"[A-Za-z0-9_]+", DB_NAME):
    log.error("DB_NAME may only contain letters, digits and underscores")
    sys.exit(1)

# Must be identical on every instance behind the load balancer, otherwise
# sessions break when requests hit a different container.
SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    log.warning("SECRET_KEY not set; deriving one from DB_PASSWORD. Set SECRET_KEY in production.")
    SECRET_KEY = hashlib.sha256(("photo-app:" + DB_PASSWORD).encode()).hexdigest()

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_UPLOAD_MB = int(env("MAX_UPLOAD_MB", "5"))

# ---------- Flask ----------
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.config.update(
    SECRET_KEY=SECRET_KEY,
    MAX_CONTENT_LENGTH=MAX_UPLOAD_MB * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=env("COOKIE_SECURE", "false").lower() == "true",
)

# ---------- S3 (credentials come from the EC2 IAM role automatically) ----------
s3 = boto3.client(
    "s3",
    region_name=AWS_REGION,
    config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
)


# ---------- database ----------
def connect(with_db=True):
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME if with_db else None,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=5,
    )


@contextmanager
def db():
    conn = connect()
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def init_db(retries=10, delay=3):
    for attempt in range(1, retries + 1):
        try:
            conn = connect(with_db=False)
            try:
                with conn.cursor() as cur:
                    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` CHARACTER SET utf8mb4")
                    cur.execute(f"USE `{DB_NAME}`")
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS users (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            username VARCHAR(50) NOT NULL UNIQUE,
                            password_hash VARCHAR(255) NOT NULL,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS images (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            user_id INT NOT NULL,
                            s3_key VARCHAR(512) NOT NULL,
                            original_name VARCHAR(255) NOT NULL,
                            content_type VARCHAR(100),
                            size_bytes BIGINT,
                            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            INDEX idx_user (user_id),
                            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                        ) ENGINE=InnoDB
                        """
                    )
            finally:
                conn.close()
            log.info("Database ready (%s/%s)", DB_HOST, DB_NAME)
            return
        except pymysql.MySQLError as exc:
            log.warning("DB not ready (attempt %d/%d): %s", attempt, retries, exc)
            time.sleep(delay)
    log.error("Could not connect to the database. Check DB_* values and security groups.")
    sys.exit(1)


init_db()


# ---------- helpers ----------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Invalid CSRF token")


@app.context_processor
def inject_globals():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return {"csrf_token": session["_csrf"], "max_upload_mb": MAX_UPLOAD_MB}


@app.errorhandler(413)
def too_large(_):
    flash(f"File too large (max {MAX_UPLOAD_MB} MB).", "error")
    return redirect(url_for("dashboard"))


# ---------- routes ----------
@app.get("/health")
def health():
    return "ok", 200


@app.get("/")
def index():
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,50}", username):
            flash("Username must be 3-50 characters: letters, digits, . _ -", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        else:
            try:
                with db() as cur:
                    cur.execute(
                        "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                        (username, generate_password_hash(password)),
                    )
                flash("Account created. Please sign in.", "success")
                return redirect(url_for("login"))
            except pymysql.err.IntegrityError:
                flash("That username is taken.", "error")
            except pymysql.MySQLError:
                log.exception("Registration failed")
                flash("Database error. Please try again.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        try:
            with db() as cur:
                cur.execute("SELECT id, username, password_hash FROM users WHERE username = %s", (username,))
                user = cur.fetchone()
        except pymysql.MySQLError:
            log.exception("Login query failed")
            flash("Database error. Please try again.", "error")
            return render_template("login.html")

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/dashboard")
@login_required
def dashboard():
    with db() as cur:
        cur.execute(
            "SELECT s3_key, original_name, size_bytes, uploaded_at FROM images "
            "WHERE user_id = %s ORDER BY uploaded_at DESC LIMIT 60",
            (session["user_id"],),
        )
        rows = cur.fetchall()
    for row in rows:
        row["url"] = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": S3_BUCKET, "Key": row["s3_key"]},
            ExpiresIn=900,
        )
    return render_template("dashboard.html", images=rows)


@app.post("/upload")
@login_required
def upload():
    file = request.files.get("image")
    if not file or not file.filename:
        flash("Choose an image first.", "error")
        return redirect(url_for("dashboard"))

    name = secure_filename(file.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        flash("Allowed types: " + ", ".join(sorted(ALLOWED_EXTENSIONS)), "error")
        return redirect(url_for("dashboard"))

    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)

    key = f"uploads/{session['user_id']}/{uuid.uuid4().hex}_{name}"
    content_type = file.mimetype or "application/octet-stream"
    try:
        s3.upload_fileobj(
            file.stream,
            S3_BUCKET,
            key,
            ExtraArgs={
                "ContentType": content_type,
                "Metadata": {"uploaded-by": session["username"], "original-name": name},
            },
        )
    except (ClientError, BotoCoreError):
        log.exception("S3 upload failed")
        flash("Upload failed. Check the IAM role and bucket name.", "error")
        return redirect(url_for("dashboard"))

    try:
        with db() as cur:
            cur.execute(
                "INSERT INTO images (user_id, s3_key, original_name, content_type, size_bytes) "
                "VALUES (%s, %s, %s, %s, %s)",
                (session["user_id"], key, name, content_type, size),
            )
    except pymysql.MySQLError:
        log.exception("Saving image metadata failed")
        flash("Image uploaded, but saving its record failed.", "error")
        return redirect(url_for("dashboard"))

    flash("Image uploaded.", "success")
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
