import smtplib
import sys
import tempfile
import threading
import unittest
from pathlib import Path

INFRA_ACCEPTANCE = Path(__file__).resolve().parents[2] / "infra/acceptance"
sys.path.insert(0, str(INFRA_ACCEPTANCE))

from smtp_capture import CaptureSMTPServer


class CaptureSMTPServerTests(unittest.TestCase):
    def test_accepts_message_and_writes_it_to_capture_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            server = CaptureSMTPServer(("127.0.0.1", 0), messages)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                with smtplib.SMTP(host, port, timeout=2) as client:
                    client.sendmail(
                        "sender@example.invalid",
                        ["recipient@example.invalid"],
                        "Subject: acceptance\r\n\r\ncaptured body",
                    )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

            captured = list(messages.glob("*.eml"))
            self.assertEqual(len(captured), 1)
            payload = captured[0].read_text(encoding="utf-8")
            self.assertIn("Subject: acceptance", payload)
            self.assertIn("captured body", payload)


if __name__ == "__main__":
    unittest.main()
