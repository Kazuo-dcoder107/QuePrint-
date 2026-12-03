
from datetime import timedelta

import hmac
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..files import get_file_bytes
from ..models import Job, PrintAgentTask, utcnow
from ..security import require_print_agent
from ..services import change_status


router = APIRouter(prefix="/api/print-agent", tags=["print-agent"])


@router.post("/claim")
def claim_job(
    agent_id: str = Header(..., alias="X-Print-Agent-ID"),
    _: bool = Depends(require_print_agent),
    db: Session = Depends(get_db),
):
    """Claim the oldest queued or expired claimed task."""

    agent_id = agent_id.strip()

    if not agent_id or len(agent_id) > 100:
        raise HTTPException(422, "Invalid Print Agent ID.")

    now = utcnow()

    task = db.scalar(
        select(PrintAgentTask)
        .where(
            or_(
                PrintAgentTask.status == "queued",
                and_(
                    PrintAgentTask.status == "claimed",
                    PrintAgentTask.lease_expires_at.is_not(None),
                    PrintAgentTask.lease_expires_at <= now,
                ),
            )
        )
        .order_by(PrintAgentTask.created_at, PrintAgentTask.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )

    if task is None:
        return {"task": None}

    job = db.get(Job, task.job_id)

    if job is None or job.status != "pending":
        task.status = "failed"
        task.error_message = "The associated print job is no longer available."
        task.finished_at = utcnow()
        task.lease_expires_at = None
        db.commit()
        return {"task": None}

    claim_token = secrets.token_urlsafe(32)

    task.status = "claimed"
    task.agent_id = agent_id
    task.claim_token = claim_token
    task.attempt_count += 1
    task.claimed_at = now
    task.lease_expires_at = now + timedelta(minutes=2)
    task.error_message = None

    db.commit()

    return {
        "task": {
            "task_id": task.id,
            "job_id": job.id,
            "tracking_code": job.tracking_code,
            "claim_token": claim_token,
            "page_count": job.page_count,
            "copies": job.copies,
            "paper_size": job.paper_size,
            "color_mode": job.color_mode,
            "sides": job.sides,
            "binding": job.binding,
        }
    }


@router.get("/{task_id}/download")
def download_job(
    task_id: int,
    agent_id: str = Header(..., alias="X-Print-Agent-ID"),
    claim_token: str = Header(..., alias="X-Print-Claim-Token"),
    _: bool = Depends(require_print_agent),
    db: Session = Depends(get_db),
):
    """Download the PDF assigned to an authenticated Print Agent."""

    task = db.get(PrintAgentTask, task_id)

    if not task:
        raise HTTPException(404, "Print task not found.")

    if (
        task.status != "claimed"
        or task.agent_id != agent_id.strip()
        or not task.claim_token
        or not hmac.compare_digest(task.claim_token, claim_token)
    ):
        raise HTTPException(403, "This print task is not assigned to this agent.")

    now = utcnow()

    if task.lease_expires_at is None or task.lease_expires_at <= now:
        raise HTTPException(409, "The print task claim has expired.")

    job = db.get(Job, task.job_id)

    if not job or job.status != "pending":
        raise HTTPException(409, "This print job is no longer available.")

    pdf_bytes = get_file_bytes(job.print_name)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="queprint-job-{job.id}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{task_id}/start")
def start_printing(
    task_id: int,
    agent_id: str = Header(..., alias="X-Print-Agent-ID"),
    claim_token: str = Header(..., alias="X-Print-Claim-Token"),
    _: bool = Depends(require_print_agent),
    db: Session = Depends(get_db),
):
    """Mark a claimed print task as actively printing."""

    task = db.get(PrintAgentTask, task_id)

    if not task:
        raise HTTPException(404, "Print task not found.")

    if (
        task.status != "claimed"
        or task.agent_id != agent_id.strip()
        or not task.claim_token
        or not hmac.compare_digest(task.claim_token, claim_token)
    ):
        raise HTTPException(403, "This print task is not assigned to this agent.")

    now = utcnow()

    if task.lease_expires_at is None or task.lease_expires_at <= now:
        raise HTTPException(409, "The print task claim has expired.")

    job = db.get(Job, task.job_id)

    if not job or job.status != "pending":
        raise HTTPException(409, "This print job is no longer available.")

    # Update the task before change_status() commits the transaction.
    task.status = "printing"
    task.started_at = now
    task.lease_expires_at = now + timedelta(minutes=10)

    change_status(db, job, "processing")

    return {
        "ok": True,
        "task_id": task.id,
        "job_id": job.id,
        "status": "printing",
    }


@router.post("/{task_id}/result")
def report_result(
    task_id: int,
    success: bool,
    error_message: str | None = None,
    agent_id: str = Header(..., alias="X-Print-Agent-ID"),
    claim_token: str = Header(..., alias="X-Print-Claim-Token"),
    _: bool = Depends(require_print_agent),
    db: Session = Depends(get_db),
):
    """Report the final result of a Windows print operation."""

    task = db.get(PrintAgentTask, task_id)

    if not task:
        raise HTTPException(404, "Print task not found.")

    if (
        task.status != "printing"
        or task.agent_id != agent_id.strip()
        or not task.claim_token
        or not hmac.compare_digest(task.claim_token, claim_token)
    ):
        raise HTTPException(403, "This print task is not assigned to this agent.")

    job = db.get(Job, task.job_id)

    if not job or job.status != "processing":
        raise HTTPException(409, "This print job is no longer processing.")

    task.finished_at = utcnow()
    task.lease_expires_at = None

    if success:
        task.status = "completed"
        task.error_message = None
        change_status(db, job, "ready")
    else:
        message = (
            error_message
            or "The Windows Print Agent could not print this document."
        )[:1000]

        task.status = "failed"
        task.error_message = message
        change_status(db, job, "failed", error=message)

    return {
        "ok": True,
        "task_id": task.id,
        "job_id": job.id,
        "status": task.status,
        "job_status": job.status,
    }
