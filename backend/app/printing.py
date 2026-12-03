"""Printer connectivity using documents from the configured storage backend."""
import subprocess
import tempfile
from pathlib import Path

from fastapi import HTTPException

from . import config
from .files import get_file_bytes

MEDIA = {"A4": "A4", "A3": "A3", "Letter": "Letter", "Legal": "Legal"}


def send_to_printer(job) -> tuple[bool, str]:
    if config.PRINTER_MODE == "windows_agent":
        return False, "This job must be printed by the Windows Print Agent."

    try:
        pdf_data = get_file_bytes(job.print_name)
    except HTTPException:
        return False, "The printable document is missing from secure storage."
    except Exception:
        return False, "Could not retrieve the printable document from secure storage."

    if config.PRINTER_MODE == "simulate":
        return True, "Simulated print (PRINTER_MODE=simulate)."

    if config.PRINTER_MODE != "cups":
        return False, f"Unsupported printer mode: {config.PRINTER_MODE}"

    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "document.pdf"
        path.write_bytes(pdf_data)

        cmd = [
            "lp",
            "-n", str(job.copies),
            "-t", job.tracking_code,
            "-o", f"media={MEDIA.get(job.paper_size, job.paper_size)}",
            "-o", "sides=two-sided-long-edge" if job.sides == "double" else "sides=one-sided",
            "-o", "print-color-mode=color" if job.color_mode == "color" else "print-color-mode=monochrome",
        ]

        if config.PRINTER_NAME:
            cmd += ["-d", config.PRINTER_NAME]

        cmd.append(str(path))

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except FileNotFoundError:
            return False, "Printing service (CUPS 'lp') is not installed on the server."
        except subprocess.TimeoutExpired:
            return False, "The printer did not respond in time."

        if result.returncode != 0:
            return False, (
                result.stderr or result.stdout or "The printer rejected the job."
            ).strip()[:400]

        return True, result.stdout.strip()
