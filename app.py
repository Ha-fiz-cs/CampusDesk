from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from errno import EROFS
from functools import wraps
from io import BytesIO
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import gettempdir

from flask import (
    Flask, abort, current_app, flash, g, redirect, render_template,
    request, send_file, session, url_for,
)
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from certificate import make_certificate


COLLEGE_TIME = timezone(timedelta(hours=5, minutes=30), name="IST")
FILE_LIMIT = 8 * 1024 * 1024
CERTIFICATE_TYPES = {"course": "Course certificate", "bona_fide": "Bonafide certificate"}
STATUS = {
    "awaiting_review": ("Awaiting principal review", "Principal · Review the request"),
    "meeting_requested": ("Meeting requested", "Student · Attend the meeting"),
    "approved": ("Approved", "Principal · Generate the sample certificate"),
    "certificate_ready": ("Certificate ready", "Student · Download the certificate"),
    "declined": ("Declined", "Request closed · See the principal’s reason"),
}
DEMO_USERS = (
    ("student1", "ananya", "Ananya Demo", "Computer Applications", "student"),
    ("student2", "milan", "Milan Demo", "Commerce", "student"),
    ("principal", "principal", "Demo Principal", None, "principal"),
)
DEMO_PASSWORD = "1234"
INBOX_FILTERS = {
    "all": "All requests",
    "action": "Needs your action",
    "meeting": "Meetings requested",
}
IMAGE_TYPES = {
    ".jpg": ("JPEG", "image/jpeg"), ".jpeg": ("JPEG", "image/jpeg"),
    ".png": ("PNG", "image/png"), ".webp": ("WEBP", "image/webp"),
}
REQUEST_DETAILS = """
    SELECT r.*, u.name AS student_name, u.department,
        a.filename AS attachment_name, a.media_type AS attachment_type, c.issued_at
    FROM requests r
    JOIN users u ON u.id = r.student_id
    LEFT JOIN attachments a ON a.request_id = r.id
    LEFT JOIN certificates c ON c.request_id = r.id
    WHERE r.id = ?
"""


def connect(database):
    db = sqlite3.connect(database, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def initialize_database(database):
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with closing(connect(database)) as db, db:
        db.executescript(schema)
        db.execute("BEGIN IMMEDIATE")
        seed_demo_users(db)
        db.execute(
            "INSERT OR IGNORE INTO app_settings (key, value) VALUES ('secret_key', ?)",
            (secrets.token_hex(32),),
        )
        return db.execute(
            "SELECT value FROM app_settings WHERE key = 'secret_key'"
        ).fetchone()["value"]


def seed_demo_users(db):
    migration_key = "demo_credentials_v2"
    migrated = db.execute("SELECT 1 FROM app_settings WHERE key = ?", (migration_key,)).fetchone()
    existing = {row["username"]: row for row in db.execute("SELECT id, username, role FROM users")}
    for username, previous_username, name, department, role in DEMO_USERS:
        if not migrated:
            account = existing.get(previous_username) or existing.get(username)
            if account and account["role"] == role:
                db.execute(
                    "UPDATE users SET username = ?, password_hash = ? WHERE id = ?",
                    (username, generate_password_hash(DEMO_PASSWORD), account["id"]),
                )
                continue
        if username not in existing:
            db.execute(
                """INSERT INTO users (username, name, department, role, password_hash)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, name, department, role, generate_password_hash(DEMO_PASSWORD)),
            )
    db.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, 'applied')", (migration_key,))


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def reference(request_id):
    return f"CD-{request_id:05d}"


def format_date(value):
    return date.fromisoformat(value).strftime("%d %b %Y")


def format_time(value):
    return time.fromisoformat(value).strftime("%I:%M %p").lstrip("0")


def local_datetime(value):
    return datetime.fromisoformat(value).astimezone(COLLEGE_TIME)


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def require_role(*roles):
    def decorate(view):
        @wraps(view)
        def checked(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return checked
    return decorate


def get_request(request_id):
    if not 0 < request_id <= 2**63 - 1:
        abort(404)
    entry = get_db().execute(REQUEST_DETAILS, (request_id,)).fetchone()
    if entry is None or (g.user["role"] == "student" and entry["student_id"] != g.user["id"]):
        abort(404)
    return entry


def add_event(db, request_id, title, created_at, message=""):
    db.execute(
        """INSERT INTO request_events (request_id, actor_id, title, created_at, message)
           VALUES (?, ?, ?, ?, ?)""",
        (request_id, g.user["id"], title, created_at, message),
    )


def get_attachment(upload):
    extension = Path(upload.filename).suffix.lower()
    if extension not in {*IMAGE_TYPES, ".pdf"}:
        raise ValueError("Choose a JPG, PNG, WebP or PDF file.")
    content = upload.stream.read(FILE_LIMIT + 1)
    if len(content) > FILE_LIMIT:
        raise ValueError("The letter file must be 8 MB or smaller.")
    try:
        if extension == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted or not reader.pages:
                raise ValueError
            media_type = "application/pdf"
        else:
            image_format, media_type = IMAGE_TYPES[extension]
            with Image.open(BytesIO(content), formats=[image_format]) as image:
                if image.width * image.height > 30_000_000 or getattr(image, "is_animated", False):
                    raise ValueError
                image.verify()
            with Image.open(BytesIO(content), formats=[image_format]) as image:
                image.load()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError, PyPdfError,
            RecursionError, TypeError, KeyError, IndexError):
        raise ValueError("Choose a readable photo, scan or unlocked PDF.") from None
    name = secure_filename(Path(upload.filename).stem)[:120] or "letter"
    return name + extension, media_type, content


def show_detail(entry, error=None, active_action=None, status_code=200):
    events = get_db().execute(
        """SELECT e.*, u.role AS actor_role
           FROM request_events e JOIN users u ON u.id = e.actor_id
           WHERE e.request_id = ? ORDER BY e.id DESC""",
        (entry["id"],),
    ).fetchall()
    return render_template(
        "request_detail.html", entry=entry, events=events, error=error,
        active_action=active_action,
    ), status_code


def action_details(action):
    if action == "invite":
        purpose = required_text("meeting_purpose", "meeting purpose", 500)
        location = required_text("meeting_location", "meeting location", 150)
        meeting_date = request.form.get("meeting_date", "")
        meeting_time = request.form.get("meeting_time", "")
        try:
            if date.fromisoformat(meeting_date).isoformat() != meeting_date:
                raise ValueError
            if time.fromisoformat(meeting_time).strftime("%H:%M") != meeting_time:
                raise ValueError
        except ValueError:
            raise ValueError("Enter a valid meeting date and time.") from None
        message = f"{purpose}\n{format_date(meeting_date)}, {format_time(meeting_time)} IST\n{location}"
        return message, (purpose, meeting_date, meeting_time, location)
    if action == "decline":
        return required_text("reason", "reason for declining", 1000), None
    if action == "outcome":
        return required_text("outcome", "meeting outcome", 1000), None
    return "", None


def required_text(field, label, maximum):
    value = request.form.get(field, "").strip()
    if not value:
        raise ValueError(f"Enter the {label}.")
    if len(value) > maximum:
        raise ValueError(f"Keep the {label} within {maximum:,} characters.")
    return value


def create_app():
    app = Flask(__name__)
    configured_dir = os.environ.get("CAMPUS_DESK_DATA_DIR")
    on_vercel = os.environ.get("VERCEL") == "1"
    if configured_dir is not None:
        data_dir = Path(configured_dir)
    elif on_vercel:
        data_dir = Path(gettempdir()) / "campus-desk"
    else:
        data_dir = Path(app.instance_path)
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        if error.errno != EROFS or configured_dir is not None or on_vercel:
            raise
        # Vercel projects can disable exposure of the VERCEL system variable.
        data_dir = Path(gettempdir()) / "campus-desk"
        data_dir.mkdir(parents=True, exist_ok=True)
    app.config.update(
        APP_NAME=os.environ.get("CAMPUS_DESK_NAME", "Campus Desk"),
        COLLEGE_NAME="MES College Marampally (Autonomous)",
        DATABASE=data_dir / "campus.sqlite3",
        MAX_CONTENT_LENGTH=FILE_LIMIT + 128 * 1024,
        MAX_FORM_PARTS=20,
        SESSION_COOKIE_NAME="campus_desk_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.secret_key = initialize_database(app.config["DATABASE"])

    @app.teardown_appcontext
    def close_db(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.before_request
    def load_user_and_check_form():
        if request.endpoint == "static":
            return
        user_id = session.get("user_id")
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone() if user_id else None
        if request.method == "POST":
            expected = session.get("_csrf", "").encode("utf-8")
            actual = request.form.get("_csrf", "").encode("utf-8")
            if not expected or not secrets.compare_digest(expected, actual):
                abort(400)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.context_processor
    def template_helpers():
        return {
            "csrf_token": csrf_token, "certificate_types": CERTIFICATE_TYPES,
            "statuses": STATUS, "reference": reference, "format_date": format_date,
            "format_time": format_time,
            "submitted_date": lambda value: format_date(local_datetime(value).date().isoformat()),
            "event_time": lambda value: (
                local_datetime(value).strftime("%d %b %Y · %I:%M %p IST").replace("· 0", "· ")
            ),
        }

    @app.route("/")
    def home():
        if g.user is None:
            return redirect(url_for("login"))
        endpoint = "student_dashboard" if g.user["role"] == "student" else "principal_inbox"
        return redirect(url_for(endpoint))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(url_for("home"))
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip().lower()
            password = request.form.get("password", "")
            user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if user and len(password) <= 128 and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("home"), code=303)
            error = "The username or password was incorrect."
        return render_template("login.html", error=error), 400 if error else 200

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"), code=303)

    @app.get("/my-requests")
    @require_role("student")
    def student_dashboard():
        entries = get_db().execute(
            "SELECT * FROM requests WHERE student_id = ? ORDER BY id DESC",
            (g.user["id"],),
        ).fetchall()
        return render_template("student_dashboard.html", entries=entries)

    @app.get("/inbox")
    @require_role("principal")
    def principal_inbox():
        selected = request.args.get("view", "all")
        if selected not in INBOX_FILTERS:
            selected = "all"
        entries = get_db().execute(
            """SELECT r.*, u.name AS student_name, u.department
               FROM requests r JOIN users u ON u.id = r.student_id
               WHERE :view = 'all'
                  OR (:view = 'action' AND r.status IN ('awaiting_review', 'approved'))
                  OR (:view = 'meeting' AND r.status = 'meeting_requested')
               ORDER BY CASE r.status
                   WHEN 'awaiting_review' THEN 0 WHEN 'approved' THEN 0
                   WHEN 'meeting_requested' THEN 1 ELSE 2 END, r.id DESC""",
            {"view": selected},
        ).fetchall()
        return render_template(
            "principal_inbox.html", entries=entries, filters=INBOX_FILTERS, selected=selected,
        )

    @app.route("/my-requests/new", methods=["GET", "POST"])
    @require_role("student")
    def new_request():
        error = None
        if request.method == "POST":
            cert_type = request.form.get("certificate_type")
            letter = request.form.get("letter", "").strip()
            upload = request.files.get("attachment")
            try:
                if cert_type not in CERTIFICATE_TYPES:
                    raise ValueError("Choose a certificate type.")
                purpose = required_text("purpose", "purpose of the request", 500)
                if len(letter) > 8000:
                    raise ValueError("Keep the typed letter within 8,000 characters.")
                attachment = get_attachment(upload) if upload and upload.filename else None
                if not letter and not attachment:
                    raise ValueError("Type your letter or upload a photo, scan or PDF.")
            except ValueError as exc:
                error = str(exc)
            else:
                now = timestamp()
                db = get_db()
                with db:
                    request_id = db.execute(
                        """INSERT INTO requests (student_id, certificate_type, purpose, letter, submitted_at)
                           VALUES (?, ?, ?, ?, ?)""",
                        (g.user["id"], cert_type, purpose, letter, now),
                    ).lastrowid
                    if attachment:
                        db.execute(
                            """INSERT INTO attachments (request_id, filename, media_type, content)
                               VALUES (?, ?, ?, ?)""",
                            (request_id, *attachment),
                        )
                    add_event(db, request_id, "Request submitted", now)
                flash(f"Request {reference(request_id)} sent to the principal.")
                return redirect(url_for("request_detail", request_id=request_id), code=303)
        return render_template("new_request.html", error=error), 422 if error else 200

    @app.get("/requests/<int:request_id>")
    @require_role("student", "principal")
    def request_detail(request_id):
        return show_detail(get_request(request_id))

    @app.get("/requests/<int:request_id>/attachment")
    @require_role("student", "principal")
    def attachment_file(request_id):
        get_request(request_id)
        attachment = get_db().execute(
            "SELECT * FROM attachments WHERE request_id = ?", (request_id,)
        ).fetchone()
        if attachment is None:
            abort(404)
        return send_file(
            BytesIO(attachment["content"]), mimetype=attachment["media_type"],
            download_name=attachment["filename"],
            as_attachment=attachment["media_type"] == "application/pdf",
        )

    @app.get("/requests/<int:request_id>/certificate")
    @require_role("student", "principal")
    def certificate_file(request_id):
        entry = get_request(request_id)
        if entry["status"] != "certificate_ready":
            abort(404)
        certificate = get_db().execute(
            "SELECT content FROM certificates WHERE request_id = ?", (request_id,)
        ).fetchone()
        if certificate is None:
            abort(404)
        return send_file(
            BytesIO(certificate["content"]), mimetype="application/pdf", as_attachment=True,
            download_name=f"{reference(request_id)}-sample-certificate.pdf",
        )

    @app.post("/requests/<int:request_id>/review")
    @require_role("principal")
    def review(request_id):
        action = request.form.get("action")
        transitions = {
            "approve": ("awaiting_review", "approved", "Request approved"),
            "decline": ("awaiting_review", "declined", "Request declined"),
            "invite": ("awaiting_review", "meeting_requested", "Meeting requested"),
            "outcome": ("meeting_requested", "awaiting_review", "Meeting outcome recorded"),
            "generate": ("approved", "certificate_ready", "Sample certificate issued"),
        }
        if action not in transitions:
            abort(400)
        source, target, title = transitions[action]
        db = get_db()
        detail_url = url_for("request_detail", request_id=request_id)
        with db:
            db.execute("BEGIN IMMEDIATE")
            entry = get_request(request_id)
            if action == "generate" and entry["status"] == "certificate_ready":
                return redirect(url_for("certificate_file", request_id=request_id), code=303)
            if entry["status"] != source:
                return show_detail(entry, "That action is unavailable for the current status.", status_code=409)
            try:
                message, meeting = action_details(action)
            except ValueError as exc:
                return show_detail(entry, str(exc), action, status_code=422)
            now = timestamp()
            if meeting:
                db.execute(
                    """UPDATE requests SET meeting_purpose = ?, meeting_date = ?, meeting_time = ?,
                           meeting_location = ? WHERE id = ?""",
                    (*meeting, request_id),
                )
            if action == "generate":
                pdf = make_certificate(
                    config=app.config, student=entry["student_name"], department=entry["department"],
                    certificate_type=CERTIFICATE_TYPES[entry["certificate_type"]],
                    issued_on=format_date(local_datetime(now).date().isoformat()), ref=reference(request_id),
                )
                db.execute(
                    "INSERT INTO certificates (request_id, issued_at, content) VALUES (?, ?, ?)",
                    (request_id, now, pdf),
                )
            db.execute("UPDATE requests SET status = ? WHERE id = ?", (target, request_id))
            add_event(db, request_id, title, now, message)
        return redirect(detail_url, code=303)

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def http_error(error):
        messages = {
            400: ("This form could not be submitted", "Open the page again and retry."),
            403: ("Access restricted", "This action is unavailable to your account."),
            404: ("Page unavailable", "The page or file could not be found."),
            413: ("The upload is too large", "Return to the form and choose a letter file of 8 MB or less."),
        }
        title, message = messages[error.code]
        return render_template("error.html", title=title, message=message), error.code

    return app


app = create_app()
