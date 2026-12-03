import logging
import tempfile
import time
from pathlib import Path
import subprocess

import requests

import config


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("queprint-agent")


def headers(claim_token=None):
    result = {
        "X-Print-Agent-Key": config.AGENT_KEY,
        "X-Print-Agent-ID": config.AGENT_ID,
    }
    if claim_token:
        result["X-Print-Claim-Token"] = claim_token
    return result


def check_configuration():
    if not config.AGENT_KEY:
        raise RuntimeError(
            "Missing QUEPRINT_PRINT_AGENT_KEY environment variable."
        )

    if not config.SUMATRA_PATH.is_file():
        raise RuntimeError(
            f"SumatraPDF not found: {config.SUMATRA_PATH}"
        )

    if not config.PRINTER_NAME.strip():
        raise RuntimeError("Printer name is not configured.")


def claim_task(session):
    response = session.post(
        f"{config.BACKEND_URL}/api/print-agent/claim",
        headers=headers(),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json().get("task")


def download_pdf(session, task):
    response = session.get(
        f"{config.BACKEND_URL}/api/print-agent/"
        f"{task['task_id']}/download",
        headers=headers(task["claim_token"]),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()

    if not response.content.startswith(b"%PDF-"):
        raise RuntimeError("Downloaded document is not a valid PDF.")

    with tempfile.NamedTemporaryFile(
        suffix=".pdf", delete=False
    ) as temporary:
        temporary.write(response.content)
        return Path(temporary.name)


def start_task(session, task):
    response = session.post(
        f"{config.BACKEND_URL}/api/print-agent/"
        f"{task['task_id']}/start",
        headers=headers(task["claim_token"]),
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()


def print_pdf(pdf_path, task):
    settings = [
        f"copies={int(task['copies'])}",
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

    log.info("SumatraPDF completed submission for %s", task["tracking_code"])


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
    pdf_path = None
    printing_started = False

    log.info(
        "Claimed task %s for job %s (%s)",
        task["task_id"],
        task["job_id"],
        task["tracking_code"],
    )

    try:
        pdf_path = download_pdf(session, task)

        # Only start printing after the PDF has downloaded successfully.
        start_task(session, task)
        printing_started = True

        print_pdf(pdf_path, task)

        result = report_result(session, task, True)
        log.info("Print result: %s", result)

    except Exception as exc:
        log.exception("Task %s failed", task["task_id"])

        if printing_started:
            try:
                result = report_result(
                    session, task, False, str(exc)
                )
                log.info("Failure reported: %s", result)
            except Exception:
                # Do not retry physical printing. It may already
                # have reached the printer.
                log.exception(
                    "Could not report result. Manual inspection required."
                )
        else:
            # The task remains claimed and will become reclaimable
            # when its claim lease expires.
            log.error(
                "Printing never started. Claim will expire for task %s.",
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

    log.info("QuePrint Windows Print Agent starting")
    log.info("Backend: %s", config.BACKEND_URL)
    log.info("Agent ID: %s", config.AGENT_ID)
    log.info("Printer: %s", config.PRINTER_NAME)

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


if __name__ == "__main__":
    main()
