import secrets
from datetime import timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.engine import make_url

from app import config
from app.database import SessionLocal
from app.main import app
from app.models import Job, Notification, PrintAgentTask, User, utcnow
from app.security import hash_password
from app.services import new_tracking_code


# Safety checks: refuse to run against production.
db_url = make_url(config.DATABASE_URL)

if db_url.host not in ("localhost", "127.0.0.1") or db_url.database != "queprint_test":
    raise RuntimeError(
        "SAFETY STOP: This test must use the local queprint_test database."
    )

if config.PRINTER_MODE != "windows_agent":
    raise RuntimeError("SAFETY STOP: PRINTER_MODE must be windows_agent.")

if config.SUPABASE_STORAGE_BUCKET != "queprint-document-test":
    raise RuntimeError("SAFETY STOP: The test storage bucket is incorrect.")

if not config.PRINT_AGENT_KEY:
    raise RuntimeError("SAFETY STOP: Print Agent key is not configured.")


AGENT_ID = "queprint-test-agent"
PDF_BYTES = b"%PDF-1.4\n% QuePrint Print Agent test document\n"
HEADERS = {
    "X-Print-Agent-Key": config.PRINT_AGENT_KEY,
    "X-Print-Agent-ID": AGENT_ID,
}

created_job_ids = []
created_user_id = None


def create_test_job(db, user_id, task_status="queued"):
    now = utcnow()

    job = Job(
        tracking_code=new_tracking_code(db),
        customer_id=user_id,
        original_name="print-agent-test.pdf",
        stored_name="print-agent-test-stored.pdf",
        print_name="print-agent-test-print.pdf",
        file_size=len(PDF_BYTES),
        page_count=1,
        paper_size="A4",
        color_mode="bw",
        sides="single",
        copies=1,
        binding="none",
        status="pending",
        confirmed_at=now,
    )

    db.add(job)
    db.flush()

    task = PrintAgentTask(
        job_id=job.id,
        status=task_status,
    )

    db.add(task)
    db.commit()
    db.refresh(job)
    db.refresh(task)

    created_job_ids.append(job.id)
    return job.id, task.id


def check(condition, message):
    if not condition:
        raise AssertionError(message)

    print("[PASS]", message)


try:
    with TestClient(app) as client:
        # Create an isolated customer for this test run.
        with SessionLocal() as db:
            user = User(
                email=f"print-agent-test-{secrets.token_hex(6)}@example.test",
                full_name="Print Agent Test Customer",
                password_hash=hash_password(secrets.token_urlsafe(24)),
                role="customer",
                is_active=True,
            )

            db.add(user)
            db.commit()
            db.refresh(user)

            created_user_id = user.id

        # 1. Authentication must reject a missing key.
        response = client.post(
            "/api/print-agent/claim",
            headers={"X-Print-Agent-ID": AGENT_ID},
        )
        check(response.status_code == 401, "Missing agent key is rejected.")

        # 2. Authentication must reject an incorrect key.
        response = client.post(
            "/api/print-agent/claim",
            headers={
                "X-Print-Agent-Key": "incorrect-test-key",
                "X-Print-Agent-ID": AGENT_ID,
            },
        )
        check(response.status_code == 401, "Incorrect agent key is rejected.")

        # 3. An empty queue must return no task.
        response = client.post("/api/print-agent/claim", headers=HEADERS)
        check(
            response.status_code == 200 and response.json()["task"] is None,
            "Empty queue returns no task.",
        )

        # 4. Create a job and claim it.
        with SessionLocal() as db:
            job_id, task_id = create_test_job(db, created_user_id)

        response = client.post("/api/print-agent/claim", headers=HEADERS)
        check(response.status_code == 200, "Claim request succeeds.")

        claimed = response.json()["task"]
        check(claimed is not None, "Queued task is claimed.")
        check(claimed["task_id"] == task_id, "Correct task is claimed.")

        claim_token = claimed["claim_token"]
        task_headers = {
            **HEADERS,
            "X-Print-Claim-Token": claim_token,
        }

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, task_id)
            check(
                task.status == "claimed" and task.attempt_count == 1,
                "Claim status and attempt count are updated.",
            )

        # 5. Download must reject an incorrect claim token.
        bad_headers = {
            **HEADERS,
            "X-Print-Claim-Token": "incorrect-token",
        }

        response = client.get(
            f"/api/print-agent/{task_id}/download",
            headers=bad_headers,
        )
        check(response.status_code == 403, "Incorrect claim token is rejected.")

        # 6. Download the PDF using mocked storage.
        with patch(
            "app.routers.print_agent.get_file_bytes",
            return_value=PDF_BYTES,
        ):
            response = client.get(
                f"/api/print-agent/{task_id}/download",
                headers=task_headers,
            )

        check(response.status_code == 200, "PDF download succeeds.")
        check(response.content == PDF_BYTES, "Downloaded PDF content is correct.")
        check(
            response.headers["content-type"].startswith("application/pdf"),
            "Download has the PDF content type.",
        )

        # 7. Start printing.
        response = client.post(
            f"/api/print-agent/{task_id}/start",
            headers=task_headers,
        )

        check(response.status_code == 200, "Start-printing request succeeds.")

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, task_id)
            job = db.get(Job, job_id)

            check(task.status == "printing", "Task status becomes printing.")
            check(job.status == "processing", "Job status becomes processing.")

        # 8. Report successful printing.
        response = client.post(
            f"/api/print-agent/{task_id}/result",
            params={"success": "true"},
            headers=task_headers,
        )

        check(response.status_code == 200, "Successful print result is accepted.")

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, task_id)
            job = db.get(Job, job_id)

            check(task.status == "completed", "Successful task becomes completed.")
            check(job.status == "ready", "Successful job becomes ready for pickup.")

        # 9. Test a failed print result.
        with SessionLocal() as db:
            failed_job_id, failed_task_id = create_test_job(
                db, created_user_id
            )

        response = client.post("/api/print-agent/claim", headers=HEADERS)
        failed_claim = response.json()["task"]

        check(
            failed_claim is not None
            and failed_claim["task_id"] == failed_task_id,
            "Second queued task is claimed.",
        )

        failed_headers = {
            **HEADERS,
            "X-Print-Claim-Token": failed_claim["claim_token"],
        }

        response = client.post(
            f"/api/print-agent/{failed_task_id}/start",
            headers=failed_headers,
        )
        check(response.status_code == 200, "Second task starts printing.")

        response = client.post(
            f"/api/print-agent/{failed_task_id}/result",
            params={
                "success": "false",
                "error_message": "Test printer error",
            },
            headers=failed_headers,
        )

        check(response.status_code == 200, "Failed print result is accepted.")

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, failed_task_id)
            job = db.get(Job, failed_job_id)

            check(task.status == "failed", "Failed task becomes failed.")
            check(
                task.error_message == "Test printer error",
                "Task stores the printer error.",
            )
            check(job.status == "failed", "Failed job becomes failed.")

        # 10. Test recovery of an expired claim.
        with SessionLocal() as db:
            expired_job_id, expired_task_id = create_test_job(
                db, created_user_id
            )

            task = db.get(PrintAgentTask, expired_task_id)
            task.status = "claimed"
            task.agent_id = "previous-test-agent"
            task.claim_token = "previous-expired-token"
            task.attempt_count = 1
            task.claimed_at = utcnow() - timedelta(minutes=3)
            task.lease_expires_at = utcnow() - timedelta(minutes=1)
            db.commit()

        response = client.post("/api/print-agent/claim", headers=HEADERS)
        recovered = response.json()["task"]

        check(
            recovered is not None and recovered["task_id"] == expired_task_id,
            "Expired claimed task can be reclaimed.",
        )
        check(
            recovered["claim_token"] != "previous-expired-token",
            "Reclaimed task receives a new claim token.",
        )

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, expired_task_id)
            check(
                task.status == "claimed" and task.attempt_count == 2,
                "Reclaimed task increments its attempt count.",
            )

        # 11. A task already printing must not be automatically reclaimed.
        with SessionLocal() as db:
            printing_job_id, printing_task_id = create_test_job(
                db, created_user_id
            )

            task = db.get(PrintAgentTask, printing_task_id)
            task.status = "printing"
            task.agent_id = AGENT_ID
            task.claim_token = "already-printing-token"
            task.lease_expires_at = utcnow() - timedelta(minutes=1)
            db.commit()

        response = client.post("/api/print-agent/claim", headers=HEADERS)

        check(
            response.status_code == 200 and response.json()["task"] is None,
            "Expired printing task is not automatically retried.",
        )

        with SessionLocal() as db:
            task = db.get(PrintAgentTask, printing_task_id)
            check(
                task.status == "printing",
                "Printing task remains unchanged to prevent duplicate printing.",
            )

    print("\nALL PRINT AGENT TESTS PASSED.")

finally:
    # Remove only records created by this test run.
    with SessionLocal() as db:
        if created_job_ids:
            db.execute(
                delete(Notification).where(
                    Notification.job_id.in_(created_job_ids)
                )
            )
            db.execute(
                delete(PrintAgentTask).where(
                    PrintAgentTask.job_id.in_(created_job_ids)
                )
            )
            db.execute(
                delete(Job).where(Job.id.in_(created_job_ids))
            )

        if created_user_id is not None:
            db.execute(
                delete(Notification).where(
                    Notification.user_id == created_user_id
                )
            )
            db.execute(
                delete(User).where(User.id == created_user_id)
            )

        db.commit()

    print("Test records cleaned up.")
