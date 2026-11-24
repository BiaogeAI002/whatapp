import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

INFRA_ACCEPTANCE = Path(__file__).resolve().parents[2] / "infra/acceptance"
sys.path.insert(0, str(INFRA_ACCEPTANCE))

import smtp_capture
from smtp_capture import CaptureSMTPHandler, CaptureSMTPServer


class CaptureSMTPServerTests(unittest.TestCase):
    def _handler_for(self, messages: Path, payload: bytes) -> CaptureSMTPHandler:
        handler = object.__new__(CaptureSMTPHandler)
        handler.server = SimpleNamespace(message_dir=messages)
        handler.rfile = io.BytesIO(payload)
        handler.wfile = io.BytesIO()
        return handler

    def test_accepts_message_and_writes_it_to_capture_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(
                messages,
                b"Subject: acceptance\r\n\r\ncaptured body\r\n.\r\n",
            )

            handler._handle_data()

            captured = list(messages.glob("*.eml"))
            self.assertEqual(len(captured), 1)
            payload = captured[0].read_text(encoding="utf-8")
            self.assertIn("Subject: acceptance", payload)
            self.assertIn("captured body", payload)
            self.assertIn(b"250 Message accepted\r\n", handler.wfile.getvalue())

    def test_existing_owned_capture_directory_is_restricted_to_owner(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp) / "capture"
            messages.mkdir(mode=0o777)
            messages.chmod(0o777)

            with mock.patch.object(
                smtp_capture.socketserver.ThreadingTCPServer,
                "__init__",
                return_value=None,
            ):
                CaptureSMTPServer(("127.0.0.1", 0), messages)

            self.assertEqual(stat.S_IMODE(messages.stat().st_mode), 0o700)

    def test_rejects_capture_directory_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "target"
            target.mkdir(mode=0o700)
            messages = Path(temp) / "capture"
            messages.symlink_to(target, target_is_directory=True)

            with mock.patch.object(
                smtp_capture.socketserver.ThreadingTCPServer,
                "__init__",
                return_value=None,
            ):
                with self.assertRaises(OSError):
                    CaptureSMTPServer(("127.0.0.1", 0), messages)

            self.assertTrue(messages.is_symlink())

    def test_rejects_capture_directory_owned_by_another_user(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp) / "capture"
            messages.mkdir(mode=0o700)

            with mock.patch.object(
                smtp_capture.socketserver.ThreadingTCPServer,
                "__init__",
                return_value=None,
            ):
                with mock.patch.object(
                    os,
                    "geteuid",
                    return_value=messages.stat().st_uid + 1,
                ):
                    with self.assertRaises(PermissionError):
                        CaptureSMTPServer(("127.0.0.1", 0), messages)

    def test_message_is_private_before_its_first_write_with_permissive_umask(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(messages, b"Subject: private\r\n\r\nbody\r\n.\r\n")
            modes_at_write: list[int] = []
            real_write = os.write

            def record_mode(file_descriptor: int, payload: bytes) -> int:
                modes_at_write.append(stat.S_IMODE(os.fstat(file_descriptor).st_mode))
                return real_write(file_descriptor, payload)

            previous_umask = os.umask(0)
            try:
                with mock.patch.object(smtp_capture.os, "write", side_effect=record_mode):
                    handler._handle_data()
            finally:
                os.umask(previous_umask)

            self.assertEqual(modes_at_write, [0o600])
            captured = list(messages.glob("*.eml"))
            self.assertEqual(len(captured), 1)
            self.assertEqual(stat.S_IMODE(captured[0].stat().st_mode), 0o600)

    def test_existing_destination_symlink_is_not_followed_or_removed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp) / "capture"
            messages.mkdir(mode=0o700)
            outside = Path(temp) / "outside.eml"
            outside.write_bytes(b"keep me")
            destination = messages / f"123-{'a' * 32}.eml"
            destination.symlink_to(outside)
            handler = self._handler_for(messages, b"Subject: private\r\n\r\nbody\r\n.\r\n")

            with mock.patch.object(smtp_capture.time, "time_ns", return_value=123):
                with mock.patch.object(
                    smtp_capture.uuid,
                    "uuid4",
                    return_value=SimpleNamespace(hex="a" * 32),
                ):
                    with self.assertRaises(FileExistsError):
                        handler._handle_data()

            self.assertTrue(destination.is_symlink())
            self.assertEqual(outside.read_bytes(), b"keep me")

    def test_partial_write_failure_removes_incomplete_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(messages, b"Subject: private\r\n\r\nbody\r\n.\r\n")
            real_write = os.write
            write_count = 0

            def fail_after_partial_write(file_descriptor: int, payload: bytes) -> int:
                nonlocal write_count
                write_count += 1
                if write_count == 1:
                    return real_write(file_descriptor, payload[:3])
                raise OSError("simulated disk failure")

            with mock.patch.object(
                smtp_capture.os,
                "write",
                side_effect=fail_after_partial_write,
            ):
                with self.assertRaisesRegex(OSError, "simulated disk failure"):
                    handler._handle_data()

            self.assertEqual(list(messages.glob("*.eml")), [])

    def test_zero_progress_write_removes_incomplete_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(messages, b"private body\r\n.\r\n")

            with mock.patch.object(smtp_capture.os, "write", return_value=0):
                with self.assertRaises(OSError):
                    handler._handle_data()

            self.assertEqual(list(messages.iterdir()), [])
            self.assertNotIn(b"250 Message accepted", handler.wfile.getvalue())

    def test_close_failure_removes_incomplete_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(messages, b"private body\r\n.\r\n")
            real_close = os.close

            def fail_close(file_descriptor: int) -> None:
                real_close(file_descriptor)
                raise OSError("simulated close failure")

            with mock.patch.object(smtp_capture.os, "close", side_effect=fail_close):
                with self.assertRaisesRegex(OSError, "simulated close failure"):
                    handler._handle_data()

            self.assertEqual(list(messages.iterdir()), [])
            self.assertNotIn(b"250 Message accepted", handler.wfile.getvalue())

    def test_partial_write_then_close_failure_removes_incomplete_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(messages, b"private body\r\n.\r\n")
            real_write = os.write
            real_close = os.close

            def fail_write(file_descriptor: int, payload: bytes) -> int:
                real_write(file_descriptor, payload[:3])
                raise OSError("simulated write failure")

            def fail_close(file_descriptor: int) -> None:
                real_close(file_descriptor)
                raise OSError("simulated close failure")

            with (
                mock.patch.object(smtp_capture.os, "write", side_effect=fail_write),
                mock.patch.object(smtp_capture.os, "close", side_effect=fail_close),
            ):
                with self.assertRaises(OSError):
                    handler._handle_data()

            self.assertEqual(list(messages.iterdir()), [])

    def test_short_writes_preserve_the_complete_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            payload = b"Subject: private\r\n\r\nbody\r\n"
            handler = self._handler_for(messages, payload + b".\r\n")
            real_write = os.write

            def short_write(file_descriptor: int, remaining: bytes) -> int:
                return real_write(file_descriptor, remaining[:3])

            with mock.patch.object(smtp_capture.os, "write", side_effect=short_write):
                handler._handle_data()

            self.assertEqual(next(messages.glob("*.eml")).read_bytes(), payload)

    def test_smtp_command_session_preserves_responses_and_dot_unstuffing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(
                messages,
                b"EHLO test\r\nHELO test\r\nMAIL FROM:<sender@example.invalid>\r\n"
                b"RCPT TO:<recipient@example.invalid>\r\nRSET\r\nNOOP\r\n"
                b"VRFY nobody\r\nUNSUPPORTED\r\nDATA\r\n..body\r\n.\r\nQUIT\r\n",
            )

            handler.handle()

            self.assertEqual(next(messages.glob("*.eml")).read_bytes(), b".body\r\n")
            self.assertEqual(
                handler.wfile.getvalue(),
                b"220 wa-acceptance-smtp ready\r\n"
                b"250-wa-acceptance-smtp\r\n250 HELP\r\n"
                b"250 wa-acceptance-smtp\r\n"
                + b"250 OK\r\n" * 4
                + b"252 Cannot verify\r\n502 Command not implemented\r\n"
                b"354 End data with <CR><LF>.<CR><LF>\r\n"
                b"250 Message accepted\r\n221 Bye\r\n",
            )

    def test_new_capture_directory_is_private_under_permissive_umask(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp) / "capture"
            previous_umask = os.umask(0)
            try:
                with mock.patch.object(
                    smtp_capture.socketserver.ThreadingTCPServer,
                    "__init__",
                    return_value=None,
                ):
                    CaptureSMTPServer(("127.0.0.1", 0), messages)
            finally:
                os.umask(previous_umask)

            self.assertEqual(stat.S_IMODE(messages.stat().st_mode), 0o700)

    def test_directory_chmod_failure_prevents_server_start(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            messages.chmod(0o755)
            with (
                mock.patch.object(
                    smtp_capture.socketserver.ThreadingTCPServer,
                    "__init__",
                    return_value=None,
                ) as initialize_socket,
                mock.patch.object(os, "fchmod", side_effect=PermissionError("denied")),
            ):
                with self.assertRaises(PermissionError):
                    CaptureSMTPServer(("127.0.0.1", 0), messages)

            initialize_socket.assert_not_called()

    def test_oversized_message_returns_552_without_creating_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            messages = Path(temp)
            handler = self._handler_for(
                messages,
                b"x" * (smtp_capture.MAX_MESSAGE_BYTES + 1) + b"\r\n.\r\n",
            )

            handler._handle_data()

            self.assertIn(b"552 Message size exceeded\r\n", handler.wfile.getvalue())
            self.assertEqual(list(messages.glob("*.eml")), [])


if __name__ == "__main__":
    unittest.main()
