import csv
import io
import os
import re
import smtplib
import socket
import ssl
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from ipaddress import ip_address
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from werkzeug.utils import secure_filename

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "instance" / "goofymail.db"
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
MAX_RECIPIENTS = 50
jobs = {}
jobs_lock = threading.Lock()

@contextmanager
def db():
    import sqlite3
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                status TEXT NOT NULL,
                error TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_created ON email_logs(created_at DESC)")
        conn.execute("""CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")

def local_client_only():
    raw_ip = request.remote_addr or ""
    try:
        address = ip_address(raw_ip)
    except ValueError:
        return False
    return address.is_private or address.is_loopback

@app.before_request
def protect_local_network():
    if not local_client_only():
        return jsonify(error="GoofyMail is restricted to private/local network clients."), 403
    origin = request.headers.get("Origin")
    if origin:
        from urllib.parse import urlparse
        parsed = urlparse(origin)
        if parsed.netloc.lower() != request.host.lower():
            return jsonify(error="Cross-origin requests are not allowed."), 403

def get_sender_name():
    with db() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = 'sender_name'").fetchone()
    return (row["value"] if row else os.getenv("SENDER_NAME", "GoofyMail")).strip() or "GoofyMail"

def smtp_settings():
    return {
        "email": os.getenv("GMAIL_ADDRESS", "").strip(),
        "app_password": os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip(),
        "sender_name": get_sender_name(),
    }

def validate_email(value):
    value = str(value or "").strip()
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return None
    return value

def smtp_connect(settings):
    if not settings["email"] or not settings["app_password"]:
        raise RuntimeError("GMAIL_ADDRESS এবং GMAIL_APP_PASSWORD .env ফাইলে সেট করো।")
    context = ssl.create_default_context()
    server = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=20)
    server.login(settings["email"], settings["app_password"])
    return server

@app.get("/")
def index():
    return render_template("index.html", max_recipients=MAX_RECIPIENTS)

@app.get("/api/config")
def config():
    settings = smtp_settings()
    return jsonify(ready=bool(settings["email"] and settings["app_password"]),
                   sender=settings["email"], sender_name=settings["sender_name"],
                   max_recipients=MAX_RECIPIENTS)

@app.post("/api/settings/sender")
def save_sender_name():
    data = request.get_json(silent=True) or {}
    name = str(data.get("sender_name", "")).strip()
    if not name or len(name) > 100 or any(ord(ch) < 32 for ch in name):
        return jsonify(error="Sender Name ১–১০০ অক্ষরের মধ্যে দিতে হবে।"), 400
    with db() as conn:
        conn.execute(
            "INSERT INTO app_settings(key,value) VALUES('sender_name',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (name,)
        )
    return jsonify(ok=True, sender_name=name, message="Sender Name saved successfully.")

@app.post("/api/test-smtp")
def test_smtp():
    try:
        with smtp_connect(smtp_settings()) as server:
            server.noop()
        return jsonify(ok=True, message="Gmail SMTP connection successful.")
    except Exception as exc:
        return jsonify(ok=False, message=str(exc)), 400

def send_campaign(campaign_id, recipients, subject, html, sender_name, sender_email):
    sent = 0
    failed = 0
    with jobs_lock:
        jobs[campaign_id]["state"] = "sending"
    try:
        with smtp_connect(smtp_settings()) as server:
            for index, recipient in enumerate(recipients):
                status, error = "sent", None
                try:
                    msg = EmailMessage()
                    msg["Subject"] = subject
                    msg["From"] = formataddr((sender_name, sender_email))
                    msg["To"] = recipient
                    msg.set_content("এই ইমেইলটি HTML সমর্থনকারী মেইল অ্যাপে দেখুন।")
                    msg.add_alternative(html, subtype="html")
                    server.send_message(msg)
                    sent += 1
                except Exception as exc:
                    status, error = "failed", str(exc)[:500]
                    failed += 1
                with db() as conn:
                    conn.execute(
                        "INSERT INTO email_logs(campaign_id,recipient,subject,status,error,created_at) VALUES(?,?,?,?,?,?)",
                        (campaign_id, recipient, subject, status, error,
                         datetime.now(timezone.utc).isoformat())
                    )
                with jobs_lock:
                    jobs[campaign_id].update(done=index + 1, sent=sent, failed=failed,
                                             current=recipient)
                if index < len(recipients) - 1:
                    time.sleep(2)
        state = "completed"
    except Exception as exc:
        state = "error"
        with jobs_lock:
            jobs[campaign_id]["error"] = str(exc)
    with jobs_lock:
        jobs[campaign_id].update(state=state, done=len(recipients), sent=sent, failed=failed)

@app.post("/api/send")
def send():
    data = request.get_json(silent=True) or {}
    if data.get("consent_confirmed") is not True:
        return jsonify(error="শুধু সম্মতিপ্রাপ্ত প্রাপকদের পাঠানোর নিশ্চয়তা দিতে হবে।"), 400
    subject = str(data.get("subject", "")).strip()
    html = str(data.get("html", "")).strip()
    sender_name = str(data.get("sender_name", "")).strip()[:100]
    recipients_raw = data.get("recipients", [])
    if not subject or len(subject) > 200:
        return jsonify(error="Subject দিতে হবে (সর্বোচ্চ ২০০ অক্ষর)।"), 400
    if not html or len(html) > 500_000:
        return jsonify(error="HTML content দিতে হবে (সর্বোচ্চ ৫০০ KB)।"), 400
    if not isinstance(recipients_raw, list):
        return jsonify(error="Recipient list সঠিক নয়।"), 400
    recipients = []
    seen = set()
    for item in recipients_raw:
        address = validate_email(item)
        if address and address.lower() not in seen:
            recipients.append(address)
            seen.add(address.lower())
    if not recipients:
        return jsonify(error="কমপক্ষে একটি সঠিক email address দিতে হবে।"), 400
    if len(recipients) > MAX_RECIPIENTS:
        return jsonify(error=f"একটি campaign-এ সর্বোচ্চ {MAX_RECIPIENTS} জন recipient দেওয়া যাবে।"), 400
    settings = smtp_settings()
    if not settings["email"] or not settings["app_password"]:
        return jsonify(error=".env ফাইলে Gmail address এবং App Password সেট করা নেই।"), 400
    campaign_id = uuid.uuid4().hex[:12]
    with jobs_lock:
        jobs[campaign_id] = {"state":"queued", "total":len(recipients), "done":0,
                             "sent":0, "failed":0, "current":"", "error":None}
    thread = threading.Thread(target=send_campaign,
        args=(campaign_id, recipients, subject, html, sender_name or settings["sender_name"], settings["email"]),
        daemon=True)
    thread.start()
    return jsonify(campaign_id=campaign_id, total=len(recipients))

@app.get("/api/jobs/<campaign_id>")
def job_status(campaign_id):
    with jobs_lock:
        item = jobs.get(campaign_id)
        if not item:
            return jsonify(error="Campaign পাওয়া যায়নি।"), 404
        return jsonify(item)

@app.get("/api/history")
def history():
    with db() as conn:
        rows = conn.execute(
            "SELECT campaign_id, recipient, subject, status, error, created_at FROM email_logs ORDER BY id DESC LIMIT 200"
        ).fetchall()
    return jsonify(items=[dict(row) for row in rows])

if __name__ == "__main__":
    init_db()
    print("\nGoofyMail running on http://127.0.0.1:9001")
    print("LAN access: http://YOUR-DEVICE-IP:9001\n")
    app.run(host="0.0.0.0", port=9001, debug=False, threaded=True)
