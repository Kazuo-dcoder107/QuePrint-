"""Offline unit tests for the Windows Print Agent; never contacts a printer."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import ANY, Mock, patch

import agent


VALID_TASK = {
    "task_id": 12,
    "job_id": 34,
    "tracking_code": "QP-ABC234",
    "claim_token": "test-claim-token",
    "page_count": 2,
    "copies": 2,
    "paper_size": "A4",
    "color_mode": "bw",
    "sides": "single",
    "binding": "none",
}


class PrintAgentUnitTests(unittest.TestCase):
    def test_valid_task_is_accepted(self):
        self.assertEqual(agent.validate_task(VALID_TASK), VALID_TASK)

    def test_invalid_copy_count_is_rejected(self):
        task = {**VALID_TASK, "copies": 501}
        with self.assertRaisesRegex(RuntimeError, "copy count"):
            agent.validate_task(task)

    def test_unsupported_paper_size_is_rejected(self):
        task = {**VALID_TASK, "paper_size": "A0"}
        with self.assertRaisesRegex(RuntimeError, "paper size"):
            agent.validate_task(task)

    def test_invalid_page_count_is_rejected(self):
        task = {**VALID_TASK, "page_count": 0}
        with self.assertRaisesRegex(RuntimeError, "page count"):
            agent.validate_task(task)

    def test_invalid_job_id_is_rejected(self):
        task = {**VALID_TASK, "job_id": 0}
        with self.assertRaisesRegex(RuntimeError, "job ID"):
            agent.validate_task(task)

    def test_remote_http_backend_is_rejected(self):
        with patch.object(agent.config, "BACKEND_URL", "http://queprint.example.com"):
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                agent.config.validate_transport()

    def test_local_http_backend_is_allowed(self):
        with patch.object(agent.config, "BACKEND_URL", "http://127.0.0.1:8000"):
            agent.config.validate_transport()

    def test_download_streams_and_checks_pdf_signature(self):
        response = Mock()
        response.headers = {"Content-Type": "application/pdf", "Content-Length": "12"}
        response.iter_content.return_value = [b"%PDF-1.4\n", b"test"]
        session = Mock()
        session.get.return_value = response

        with patch.object(agent.config, "MAX_DOWNLOAD_MB", 1):
            path = agent.download_pdf(session, VALID_TASK)

        try:
            self.assertEqual(path.read_bytes(), b"%PDF-1.4\ntest")
            response.raise_for_status.assert_called_once()
            response.close.assert_called_once()
        finally:
            path.unlink(missing_ok=True)

    def test_download_rejects_non_pdf_and_cleans_temp_file(self):
        response = Mock()
        response.headers = {"Content-Type": "application/pdf"}
        response.iter_content.return_value = [b"not a pdf"]
        session = Mock()
        session.get.return_value = response

        with self.assertRaisesRegex(RuntimeError, "valid PDF"):
            agent.download_pdf(session, VALID_TASK)

        response.close.assert_called_once()

    def test_download_closes_response_when_content_type_is_wrong(self):
        response = Mock()
        response.headers = {"Content-Type": "text/html"}
        session = Mock()
        session.get.return_value = response

        with self.assertRaisesRegex(RuntimeError, "did not return a PDF"):
            agent.download_pdf(session, VALID_TASK)

        response.close.assert_called_once()

    def test_download_closes_response_when_declared_size_is_too_large(self):
        response = Mock()
        response.headers = {
            "Content-Type": "application/pdf",
            "Content-Length": str(2 * 1024 * 1024),
        }
        session = Mock()
        session.get.return_value = response

        with patch.object(agent.config, "MAX_DOWNLOAD_MB", 1):
            with self.assertRaisesRegex(RuntimeError, "size limit"):
                agent.download_pdf(session, VALID_TASK)

        response.close.assert_called_once()

    def test_download_closes_response_when_http_status_fails(self):
        response = Mock()
        response.headers = {}
        response.raise_for_status.side_effect = RuntimeError("HTTP failure")
        session = Mock()
        session.get.return_value = response

        with self.assertRaisesRegex(RuntimeError, "HTTP failure"):
            agent.download_pdf(session, VALID_TASK)

        response.close.assert_called_once()

    def test_print_command_uses_argument_list_and_expected_options(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "test.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            spool_job = {"JobId": 101, "Status": 0, "pDocument": "test.pdf"}
            with patch.object(agent.config, "SUMATRA_PATH", Path("C:/SumatraPDF.exe")), \
                 patch.object(agent.config, "PRINTER_NAME", "HP Smart Tank"), \
                 patch.object(agent.subprocess, "run", return_value=completed) as run, \
                 patch.object(agent, "get_printer_jobs", side_effect=[[], [spool_job], []]), \
                 patch.object(agent.time, "sleep"):
                agent.print_pdf(pdf, VALID_TASK)

        command = run.call_args.args[0]
        self.assertIn("-print-to", command)
        self.assertIn("HP Smart Tank", command)
        self.assertIn("copies=2,monochrome,simplex,paper=A4", command)
        self.assertNotIn("shell", run.call_args.kwargs)


    def test_print_waits_until_spooler_job_is_removed(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        spool_job = {"JobId": 99, "Status": 0, "pDocument": "task.pdf"}
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "task.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            with patch.object(agent.config, "SUMATRA_PATH", Path("C:/SumatraPDF.exe")), \
                 patch.object(agent.config, "PRINTER_NAME", "HP Smart Tank"), \
                 patch.object(agent.subprocess, "run", return_value=completed), \
                 patch.object(agent, "get_printer_jobs", side_effect=[[], [spool_job], []]) as queue, \
                 patch.object(agent.time, "sleep"):
                agent.print_pdf(pdf, VALID_TASK)

        self.assertEqual(queue.call_count, 3)

    def test_print_does_not_claim_success_when_queue_never_exposes_job(self):
        completed = Mock(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "task.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            with patch.object(agent.config, "SUMATRA_PATH", Path("C:/SumatraPDF.exe")), \
                 patch.object(agent.config, "PRINTER_NAME", "HP Smart Tank"), \
                 patch.object(agent.subprocess, "run", return_value=completed), \
                 patch.object(agent, "get_printer_jobs", return_value=[]), \
                 patch.object(agent.time, "monotonic", side_effect=[0, 0, 1, 61]), \
                 patch.object(agent.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "did not expose this submission"):
                    agent.print_pdf(pdf, VALID_TASK)

    def test_process_task_reports_failure_after_printing_starts(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "task.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            with patch.object(agent, "download_pdf", return_value=pdf), \
                 patch.object(agent, "start_task") as start, \
                 patch.object(agent, "print_pdf", side_effect=RuntimeError("printer error")), \
                 patch.object(agent, "report_result") as report:
                agent.process_task(Mock(), VALID_TASK)

        start.assert_called_once()
        report.assert_called_once()
        self.assertFalse(report.call_args.args[2])
        self.assertIn("printer error", report.call_args.args[3])
        self.assertFalse(pdf.exists())


    def test_success_report_failure_does_not_send_contradictory_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "task.pdf"
            pdf.write_bytes(b"%PDF-1.4")

            with patch.object(agent, "download_pdf", return_value=pdf), \
                 patch.object(agent, "start_task") as start, \
                 patch.object(agent, "print_pdf") as print_job, \
                 patch.object(agent, "report_result", side_effect=RuntimeError("network timeout")) as report:
                agent.process_task(Mock(), VALID_TASK)

        start.assert_called_once()
        print_job.assert_called_once()
        report.assert_called_once_with(ANY, VALID_TASK, True)
        self.assertFalse(pdf.exists())

    def test_process_task_does_not_report_or_print_before_start(self):
        with patch.object(agent, "download_pdf", side_effect=RuntimeError("download failed")), \
             patch.object(agent, "start_task") as start, \
             patch.object(agent, "print_pdf") as print_job, \
             patch.object(agent, "report_result") as report:
            agent.process_task(Mock(), VALID_TASK)

        start.assert_not_called()
        print_job.assert_not_called()
        report.assert_not_called()


if __name__ == "__main__":
    unittest.main()
