"""QuePrint Windows Print Agent.

Polls the backend for claimed jobs, downloads their validated print PDF, submits
it to SumatraPDF, and reports the result. A task is never automatically
reprinted after printing has started because the physical outcome may be
ambiguous after a network or process failure.
"""
import logging
import subprocess
import tempfile
import time
from pathlib import Path

import requests

import config


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("queprint-agent")

ALLOWED_PAPER_SIZES = {"A4", "A3", "Letter", "Legal"}
ALLOWED_COLOR_MODES = {"bw", "color"}
ALLOWED_SIDES = {"single", "double"}
MAX_COPIES = 500
CHUNK_SIZE = 1024 * 1024


def headers(claim_token=None):
    result = {
        "X-Print-Agent-Key": config.AGENT_KEY,
        "X-Print-Agent-ID": config.AGENT_ID,
    }
    if claim_token:
        result["X-Print-Claim-Token"] = claim_token
    return result


def check_configuration():
    config.validate_transport()

    if not config.AGENT_KEY:
        raise RuntimeError(
            "Missing QUEPRINT_PRINT_AGENT_KEY environment variable."
        )

    if not config.AGENT_ID or len(config.AGENT_ID) > 100:
        raise RuntimeError("QUEPRINT_AGENT_ID must contain 1 to 100 characters.")

    if not config.SUMATRA_PATH.is_file():
        raise RuntimeError(f"SumatraPDF not found: {config.SUMATRA_PATH}")

    resolve_printer()


def resolve_printer():
    """Use the configured printer, or the Windows default; fail early if it is unknown."""
    try:
        import win32print
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is not installed. Run: pip install -r requirements.txt"
        ) from exc

    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    names = [p[2] for p in win32print.EnumPrinters(flags)]

    if not config.PRINTER_NAME:
        config.PRINTER_NAME = win32print.GetDefaultPrinter()
        log.info("QUEPRINT_PRINTER_NAME not set; using Windows default printer.")

    if config.PRINTER_NAME not in names:
        raise RuntimeError(
            f"Printer '{config.PRINTER_NAME}' was not found. "
            f"Installed printers: {names}. Set QUEPRINT_PRINTER_NAME to one of them exactly."
        )


def validate_task(task):
    """Reject malformed job data before invoking the local print program."""
    if not isinstance(task, dict):
        raise RuntimeError("The backend returned an invalid print task.")

    try:
        task_id = int(task["task_id"])
        job_id = int(task["job_id"])
        page_count = int(task["page_count"])
        copies = int(task["copies"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(
            "The print task is missing valid identifiers, page count, or copy count."
        )

    if task_id <= 0 or job_id <= 0:
        raise RuntimeError("The print task contains an invalid task or job ID.")

    if page_count < 1 or page_count > 500:
        raise RuntimeError("The print task contains an invalid page count.")

    if copies < 1 or copies > MAX_COPIES:
        raise RuntimeError("The print task contains an invalid copy count.")

    if task.get("paper_size") not in ALLOWED_PAPER_SIZES:
        raise RuntimeError("The print task contains an unsupported paper size.")

    if task.get("color_mode") not in ALLOWED_COLOR_MODES:
        raise RuntimeError("The print task contains an unsupported color mode.")

    if task.get("sides") not in ALLOWED_SIDES:
        raise RuntimeError("The print task contains an unsupported page-side setting.")

    if not isinstance(task.get("claim_token"), str) or not task["claim_token"]:
        raise RuntimeError("The print task is missing its claim token.")

    if not isinstance(task.get("tracking_code"), str) or not task["tracking_code"]:
        raise RuntimeError("The print task is missing its tracking code.")

    return task


def claim_task(session):
    response = session.post(
        f"{config.BACKEND_URL}/api/print-agent/claim",
        headers=headers(),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("The backend returned an invalid claim response.")

    task = payload.get("task")
    return validate_task(task) if task is not None else None


def download_pdf(session, task):
    url = (
        f"{config.BACKEND_URL}/api/print-agent/"
        f"{task['task_id']}/download"
    )
    response = session.get(
        url,
        headers=headers(task["claim_token"]),
        timeout=config.DOWNLOAD_TIMEOUT,
        stream=True,
    )

    temporary_path = None
    try:
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type and content_type != "application/pdf":
            raise RuntimeError("The backend did not return a PDF document.")

        max_bytes = config.MAX_DOWNLOAD_MB * 1024 * 1024
        declared_size = response.headers.get("Content-Length")
        if declared_size:
            try:
                if int(declared_size) > max_bytes:
                    raise RuntimeError("The downloaded document exceeds the configured size limit.")
            except ValueError:
                raise RuntimeError("The backend returned an invalid document size.")

        total = 0
        prefix = bytearray()

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as temporary:
            temporary_path = Path(temporary.name)
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise RuntimeError("The downloaded document exceeds the configured size limit.")
                if len(prefix) < 5:
                    prefix.extend(chunk[: 5 - len(prefix)])
                temporary.write(chunk)

        if bytes(prefix) != b"%PDF-":
            raise RuntimeError("Downloaded document is not a valid PDF.")

        if total == 0:
            raise RuntimeError("The backend returned an empty document.")

        return temporary_path

    except Exception:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)
        raise
    finally:
        response.close()


def start_task(session, task):
    response = session.post(
        f"{config.BACKEND_URL}/api/print-agent/"
        f"{task['task_id']}/start",
        headers=headers(task["claim_token"]),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()


def get_printer_jobs():
    """Return the current Windows spooler jobs for the configured printer."""
    try:
        import win32print
    except ImportError as exc:
        raise RuntimeError(
            "Windows printer monitoring is unavailable. Install the agent requirements."
        ) from exc

    handle = win32print.OpenPrinter(config.PRINTER_NAME)
    try:
        return win32print.EnumJobs(handle, 0, -1, 1)
    finally:
        win32print.ClosePrinter(handle)


def wait_for_print_completion(previous_job_ids, pdf_path, timeout=1800):
    """Wait until this submission is observed in, then leaves, the Windows queue.

    A successful SumatraPDF exit only means that Windows accepted the submission.
    QuePrint must not mark the order ready until the spooler reports completion.
    If the job cannot be identified or the queue cannot confirm completion, fail
    conservatively instead of reporting a premature success.
    """
    deadline = time.monotonic() + timeout
    observed_ids = set()
    last_jobs = []
    discovery_deadline = min(deadline, time.monotonic() + 60)
    filename = Path(pdf_path).name.lower()

    while time.monotonic() < deadline:
        jobs = get_printer_jobs()
        current_by_id = {int(job["JobId"]): job for job in jobs}
        new_jobs = [
            job for job_id, job in current_by_id.items()
            if job_id not in previous_job_ids
        ]

        # Prefer the job whose spooler document title matches the temporary PDF.
        matching = [
            job for job in new_jobs
            if filename in str(job.get("pDocument", "")).lower()
        ]
        candidates = matching or new_jobs
        observed_ids.update(int(job["JobId"]) for job in candidates)
        last_jobs = jobs

        for job in candidates:
            status = int(job.get("Status", 0) or 0)
            if status & (0x00000002 | 0x00000020 | 0x00000040 | 0x00000200 | 0x00000400):
                raise RuntimeError(
                    "Windows reported a printer error for this job. Check the printer "
                    "queue, paper, and connection before retrying."
                )
            if status & 0x00000100:  # JOB_STATUS_COMPLETE
                log.info("Windows spooler marked print job %s complete", job["JobId"])
                return

        if observed_ids:
            # Windows normally removes completed jobs from the active queue.
            remaining = observed_ids.intersection(current_by_id)
            if not remaining:
                log.info("Print job left the Windows queue after completion")
                return
        elif time.monotonic() >= discovery_deadline:
            raise RuntimeError(
                "The Windows print queue did not expose this submission. The document "
                "may have been accepted, but completion could not be verified. "
                "Check the printer queue before retrying."
            )

        time.sleep(1)

    raise RuntimeError(
        "Timed out waiting for the Windows printer queue to finish. Check the queue "
        "and printer before retrying; QuePrint will not mark this order ready yet."
    )


def print_pdf(pdf_path, task):
    validate_task(task)
    # Snapshot existing jobs so unrelated queued documents are not mistaken for
    # this QuePrint submission.
    previous_jobs = get_printer_jobs()
    previous_job_ids = {int(job["JobId"]) for job in previous_jobs}
    settings = [
        f"{int(task['copies'])}x",
        "monochrome" if task["color_mode"] == "bw" else "color",
        "duplex" if task["sides"] == "double" else "simplex",
        f"paper={task['paper_size']}",
    ]

    command = [
        str(config.SUMATRA_PATH),
        "-print-to",
        config.PRINTER_NAME,
        "-print-settings",
        ",".join(settings),
        "-silent",
        "-exit-when-done",
        str(pdf_path),
    ]

    log.info(
        "Submitting job %s to printer %s",
        task["tracking_code"],
        config.PRINTER_NAME,
    )

    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=config.PRINT_TIMEOUT,
        check=False,
    )

    if completed.returncode != 0:
        raise RuntimeError(
            completed.stderr.strip()
            or completed.stdout.strip()
            or f"SumatraPDF exited with code {completed.returncode}."
        )

    log.info(
        "SumatraPDF submitted %s; waiting for Windows printer queue completion",
        task["tracking_code"],
    )
    wait_for_print_completion(previous_job_ids, pdf_path)
    log.info("Printer queue confirmed completion for %s", task["tracking_code"])


def report_result(session, task, success, error=None):
    response = session.post(
        f"{config.BACKEND_URL}/api/print-agent/"
        f"{task['task_id']}/result",
        params={
            "success": str(success).lower(),
            "error_message": (error or "")[:1000],
        },
        headers=headers(task["claim_token"]),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def process_task(session, task):
    validate_task(task)
    pdf_path = None
    printing_started = False
    print_command_completed = False

    log.info(
        "Claimed task %s for job %s (%s)",
        task["task_id"],
        task["job_id"],
        task["tracking_code"],
    )

    try:
        pdf_path = download_pdf(session, task)

        # Only start printing after the PDF has downloaded and passed validation.
        start_task(session, task)
        printing_started = True

        print_pdf(pdf_path, task)
        print_command_completed = True

        result = report_result(session, task, True)
        log.info("Print result: %s", result)

    except Exception as exc:
        log.exception("Task %s failed", task["task_id"])

        if printing_started and not print_command_completed:
            try:
                result = report_result(session, task, False, str(exc))
                log.info("Failure reported: %s", result)
            except Exception:
                # Never automatically retry physical printing after start; the
                # page may already have reached the printer despite the error.
                log.exception(
                    "Could not report result. Manual inspection is required before retrying."
                )
        elif print_command_completed:
            # The printer command completed successfully. If the success report
            # failed, do not send a contradictory failure report: the backend
            # may already have accepted the success response. Reconcile manually.
            log.error(
                "Print command completed, but its success report was not confirmed. "
                "Manual status reconciliation is required; do not reprint automatically."
            )
        else:
            # The backend can safely reclaim this task after its claim lease expires.
            log.error(
                "Printing did not start. Claim will expire for task %s.",
                task["task_id"],
            )

    finally:
        if pdf_path:
            try:
                pdf_path.unlink(missing_ok=True)
            except OSError:
                log.warning("Could not remove temporary PDF: %s", pdf_path)


def main():
    check_configuration()

    session = requests.Session()
    session.headers.update({"User-Agent": "QuePrint-Windows-Agent/1.0"})

    log.info("QuePrint Windows Print Agent starting")
    log.info("Backend: %s", config.BACKEND_URL)
    log.info("Agent ID: %s", config.AGENT_ID)
    log.info("Printer: %s", config.PRINTER_NAME)

    try:
        while True:
            try:
                task = claim_task(session)

                if task:
                    process_task(session, task)
                else:
                    time.sleep(config.POLL_INTERVAL)

            except requests.RequestException:
                log.exception("Backend connection error")
                time.sleep(config.POLL_INTERVAL)

            except KeyboardInterrupt:
                log.info("Print Agent stopped.")
                break

            except Exception:
                log.exception("Unexpected agent error")
                time.sleep(config.POLL_INTERVAL)
    finally:
        session.close()


if __name__ == "__main__":
    main()