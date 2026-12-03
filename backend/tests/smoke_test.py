"""Isolated end-to-end smoke test.

Run from backend/:  python -m tests.smoke_test

This test deliberately overrides production configuration BEFORE importing
the application. It uses only the dedicated local queprint_smoke_test database
and a separate local document directory.
"""
import getpass
import io
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

import psycopg2

from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from pypdf import PdfWriter


# Never allow this test to inherit the production .env database or storage.
db_password = getpass.getpass(
    "Password for local PostgreSQL role 'queprint_smoke': "
)
if not db_password:
    raise RuntimeError("A local smoke-test database password is required.")

# Give every run its own PostgreSQL schema so previous test data cannot
# affect queue positions or dispatch assertions.
run_id = uuid.uuid4().hex
schema_name = f"smoke_{run_id}"

connection = psycopg2.connect(
    dbname="queprint_smoke_test",
    user="queprint_smoke",
    password=db_password,
    host="localhost",
    port=5432,
)
try:
    with connection.cursor() as cursor:
        cursor.execute(f'CREATE SCHEMA "{schema_name}"')
    connection.commit()
finally:
    connection.close()

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg2://queprint_smoke:"
    f"{quote_plus(db_password)}@localhost:5432/queprint_smoke_test"
    f"?options={quote_plus('-csearch_path=' + schema_name)}"
)
os.environ["STORAGE_BACKEND"] = "local"
os.environ["UPLOAD_DIR"] = str(
    Path(__file__).resolve().parents[1] / "storage-smoke-test" / run_id
)
os.environ["PRINTER_MODE"] = "simulate"
os.environ["SECRET_KEY"] = "local-smoke-test-secret-do-not-use-in-production"
os.environ["ADMIN_EMAIL"] = "admin@queprint.app"
os.environ["ADMIN_PASSWORD"] = "ChangeMe123!"
os.environ["ADMIN_NAME"] = "QuePrint Smoke Test Admin"

# Import the application only after all isolation overrides are in place.
from app import config
from app.main import app
from app.routers import auth as auth_router

test_db_url = make_url(config.DATABASE_URL)
if (
    test_db_url.host not in ("localhost", "127.0.0.1")
    or test_db_url.database != "queprint_smoke_test"
    or config.STORAGE_BACKEND != "local"
    or config.PRINTER_MODE != "simulate"
):
    raise RuntimeError("SAFETY STOP: Smoke test isolation failed.")

test_email_code = {}
test_password_reset_code = {}

def capture_verification_email(email, code):
    test_email_code["email"] = email
    test_email_code["code"] = code

def capture_password_reset_email(email, code):
    test_password_reset_code["email"] = email
    test_password_reset_code["code"] = code

auth_router.send_verification_email = capture_verification_email
auth_router.send_password_reset_email = capture_password_reset_email


def pdf_bytes(pages=3):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(612, 792)
    b = io.BytesIO(); w.write(b); return b.getvalue()


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


with TestClient(app) as c:
    H = lambda t: {"Authorization": f"Bearer {t}"}
    email = f"stu{int(time.time())}@school.edu"
    registration = ok(
        c.post(
            "/api/auth/register",
            json={
                "email": email,
                "full_name": "Test Student",
                "password": "password123",
            },
        ),
        201,
    )

    assert registration["email"] == email
    assert test_email_code["email"] == email

    cust = ok(
        c.post(
            "/api/auth/verify",
            json={
                "email": email,
                "code": test_email_code["code"],
            },
        )
    )["token"]
    admin = ok(c.post("/api/auth/login", json={"email": "admin@queprint.app", "password": "ChangeMe123!"}))["token"]
    # portal separation: each account only signs in on its own portal
    assert c.post("/api/auth/login", json={"email": email, "password": "password123", "portal": "staff"}).status_code == 403
    assert c.post("/api/auth/login", json={"email": "admin@queprint.app", "password": "ChangeMe123!", "portal": "customer"}).status_code == 403
    ok(c.post("/api/auth/login", json={"email": email, "password": "password123", "portal": "customer"}))
    ok(c.post("/api/auth/login", json={"email": "admin@queprint.app", "password": "ChangeMe123!", "portal": "staff"}))
    cfg = ok(c.get("/api/config")); assert cfg["pricing"]["per_page"]["bw"] == 2.0
    print("estimate:", ok(c.post("/api/estimate", json={"pages": 10, "copies": 2, "sides": "double", "binding": "spiral"}))["total"])

    # validation
    assert c.post("/api/jobs", files={"file": ("x.exe", b"MZ....", "application/octet-stream")}, headers=H(cust)).status_code == 422
    assert c.post("/api/jobs", files={"file": ("evil.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")}, headers=H(cust)).status_code == 422
    assert c.post("/api/jobs", files={"file": ("a.pdf", pdf_bytes(2) + b"/JavaScript", "application/pdf")}, headers=H(cust)).status_code == 422
    assert c.post("/api/jobs", files={"file": ("a.pdf", pdf_bytes(2), "application/pdf")}).status_code == 401
    print("validation ok")

    # PDF job
    job = ok(c.post("/api/jobs", files={"file": ("thesis.pdf", pdf_bytes(3), "application/pdf")}, headers=H(cust)), 201)
    assert job["page_count"] == 3 and job["status"] == "draft"
    soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    assert c.post(f"/api/jobs/{job['id']}/confirm", json={"pickup_at": soon}, headers=H(cust)).status_code == 422
    later = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    done = ok(c.post(f"/api/jobs/{job['id']}/confirm", json={"pickup_at": later, "copies": 2, "color_mode": "color", "sides": "double", "binding": "staple"}, headers=H(cust)))
    assert done["status"] == "pending" and done["queue_position"] == 1 and done["total_cost"] == 43.2 + 6, done
    print("confirmed", done["tracking_code"], done["total_cost"])
    assert ok(c.get(f"/api/track/{done['tracking_code']}"))["status"] in ("pending", "processing", "ready")
    assert ok(c.get("/api/board"))["jobs"]

    # RBAC (FR2)
    assert c.get("/api/staff/jobs", headers=H(cust)).status_code == 403
    assert c.put("/api/admin/pricing", json={}, headers=H(cust)).status_code == 403
    assert ok(c.get("/api/staff/jobs", headers=H(admin)))

    # auto dispatch (FR15) -> processing, then staff flow
    time.sleep(7)
    st = ok(c.get(f"/api/staff/jobs/{job['id']}", headers=H(admin)))["status"]; print("after dispatcher:", st); assert st == "processing"
    # customer password reset: code is emailed, one-time, and old password stops working
    reset_request = ok(c.post("/api/auth/password-reset/request", json={"email": email}))
    assert "If an active QuePrint account exists" in reset_request["message"]
    assert test_password_reset_code["email"] == email
    ok(c.post("/api/auth/password-reset/confirm", json={
        "email": email,
        "code": test_password_reset_code["code"],
        "new_password": "NewCustomerPass456!",
    }))
    assert c.post("/api/auth/password-reset/confirm", json={
        "email": email,
        "code": test_password_reset_code["code"],
        "new_password": "AnotherPassword789!",
    }).status_code == 400
    assert c.post("/api/auth/login", json={"email": email, "password": "password123", "portal": "customer"}).status_code == 401
    ok(c.post("/api/auth/login", json={"email": email, "password": "NewCustomerPass456!", "portal": "customer"}))

    # admin password reset: verified email code works from the staff portal too
    admin_email = "admin@queprint.app"
    admin_reset_request = ok(c.post(
        "/api/auth/password-reset/request", json={"email": admin_email}
    ))
    assert "If an active QuePrint account exists" in admin_reset_request["message"]
    assert test_password_reset_code["email"] == admin_email
    ok(c.post("/api/auth/password-reset/confirm", json={
        "email": admin_email,
        "code": test_password_reset_code["code"],
        "new_password": "NewAdminPass456!",
    }))
    admin = ok(c.post("/api/auth/login", json={
        "email": admin_email,
        "password": "NewAdminPass456!",
        "portal": "staff",
    }))['token']
    assert c.post("/api/auth/login", json={
        "email": admin_email,
        "password": "ChangeMe123!",
        "portal": "staff",
    }).status_code == 401

    assert c.get(f"/api/staff/jobs/{job['id']}/file", headers=H(admin)).headers["content-type"] == "application/pdf"
    assert c.patch(f"/api/staff/jobs/{job['id']}/status", json={"status": "completed"}, headers=H(admin)).status_code == 409
    ok(c.patch(f"/api/staff/jobs/{job['id']}/status", json={"status": "ready"}, headers=H(admin)))
    ok(c.patch(f"/api/staff/jobs/{job['id']}/status", json={"status": "completed"}, headers=H(admin)))
    notes = ok(c.get("/api/notifications", headers=H(cust))); print("notifications:", [n["message"] for n in notes][:3]); assert len(notes) >= 3

    # cancel + FIFO
    ok(c.put("/api/admin/auto-dispatch", json={"enabled": False}, headers=H(admin)))
    ids = []
    for i in range(2):
        j = ok(c.post("/api/jobs", files={"file": (f"d{i}.pdf", pdf_bytes(1), "application/pdf")}, headers=H(cust)), 201)
        ids.append(ok(c.post(f"/api/jobs/{j['id']}/confirm", json={"pickup_at": later}, headers=H(cust)))["id"])
    pos = [ok(c.get(f"/api/jobs/{i}", headers=H(cust)))["queue_position"] for i in ids]; print("positions", pos); assert pos[1] == pos[0] + 1
    ok(c.post(f"/api/jobs/{ids[0]}/cancel", headers=H(cust)))
    assert ok(c.get(f"/api/jobs/{ids[1]}", headers=H(cust)))["queue_position"] == 1
    ok(c.put("/api/admin/auto-dispatch", json={"enabled": True}, headers=H(admin)))

    # DOCX via LibreOffice
    import shutil, subprocess, tempfile, pathlib
    soffice = (
        shutil.which("soffice")
        or shutil.which("libreoffice")
        or (
            r"C:\\Program Files\\LibreOffice\\program\\soffice.com"
            if pathlib.Path(r"C:\\Program Files\\LibreOffice\\program\\soffice.com").exists()
            else None
        )
    )
    assert soffice, "LibreOffice is required for the DOCX smoke test."
    d = tempfile.mkdtemp(); pathlib.Path(d, "n.txt").write_text("Hello QuePrint\\n" * 5)
    subprocess.run([soffice, "--headless", "--convert-to", "docx", "--outdir", d, f"{d}/n.txt"], capture_output=True, timeout=120, check=True)
    docx = pathlib.Path(d, "n.docx").read_bytes()
    dj = ok(c.post("/api/jobs", files={"file": ("n.docx", docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=H(cust)), 201)
    print("docx pages:", dj["page_count"]); assert dj["page_count"] >= 1
    ok(c.post(f"/api/jobs/{dj['id']}/cancel", headers=H(cust)))  # delete draft
    ok(c.post("/api/admin/users", json={"email": f"op{int(time.time())}@shop.ph", "full_name": "Operator", "password": "operator123"}, headers=H(admin)), 201)
print("ALL OK")
