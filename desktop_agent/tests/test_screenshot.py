"""Exercise local PNG output with synthetic pixels and no desktop access."""
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from desktop_agent import screenshot


class ScreenshotTests(unittest.TestCase):
    def test_primary_monitor_writes_local_png(self):
        with TemporaryDirectory() as directory, patch.object(screenshot, "SCREENSHOT_DIR", directory):
            with patch.object(screenshot, "MSS", autospec=True) as factory:
                capture = factory.return_value.__enter__.return_value
                capture.grab.return_value = SimpleNamespace(rgb=bytes(range(18)), size=(3, 2))
                result = screenshot.take_screenshot()
                capture.grab.assert_called_once_with(capture.primary_monitor)
            self.assertEqual(result["status"], "success")
            path = Path(result["file_path"])
            self.assertEqual(path.parent, Path(directory))
            self.assertRegex(path.name, r"^screenshot_\d{4}(?:_\d{2}){5}\.png$")
            png = path.read_bytes()
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", png[16:24]), (3, 2))

    def test_unavailable_display_returns_safe_error(self):
        with TemporaryDirectory() as directory, patch.object(screenshot, "SCREENSHOT_DIR", directory):
            with patch.object(screenshot, "MSS", side_effect=OSError("display unavailable")):
                with self.assertLogs(screenshot.logger, level="ERROR"):
                    result = screenshot.take_screenshot()
            self.assertEqual(result, {"status": "error", "message": "Failed to take screenshot"})
            self.assertEqual(list(Path(directory).iterdir()), [])
