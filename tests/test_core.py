import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from prompt_toolkit.document import Document

from sgl_remote_pdb import decode_debugger
from sgl_remote_pdb.completion import PdbCompleter
from sgl_remote_pdb.gate import arm, settings
from sgl_remote_pdb.ui import mapped, syntax


class GateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, SGL_PDB_DIR=temp.name, SGL_PDB_PORT="4444")
        env.start()
        self.addCleanup(env.stop)
        self.marker, _ = settings()

    def test_claim_only_matching_tp0_decode(self):
        arm(self.marker, "selected")
        with patch("sgl_remote_pdb.session.OutputPdb") as debugger:
            for rid, rank, health in [
                ("other", 0, False),
                ("selected", 1, False),
                ("selected", 0, True),
                ("", 0, False),
            ]:
                self.assertIsNone(decode_debugger(rid, tp_rank=rank, health_check=health))
            debugger.assert_not_called()
            self.assertIs(
                decode_debugger("selected", tp_rank=0, health_check=False), debugger.return_value
            )
            self.assertIsNone(decode_debugger("selected", tp_rank=0, health_check=False))
            debugger.assert_called_once_with(4444)

    def test_disabled_by_default(self):
        arm(self.marker, "*")
        del os.environ["SGL_PDB_DIR"]
        self.assertIsNone(decode_debugger("req", tp_rank=0, health_check=False))
        self.assertTrue(self.marker.exists())

    def test_no_overwrite(self):
        arm(self.marker, "first")
        with self.assertRaises(FileExistsError):
            arm(self.marker, "second")
        self.assertEqual(self.marker.read_text(), "first")

    def test_refuse_shared_directory(self):
        self.marker.parent.chmod(0o755)
        with self.assertRaises(PermissionError):
            arm(self.marker, "*")

    def test_timeout_preserves_worker(self):
        arm(self.marker, "*")
        with (
            patch("sgl_remote_pdb.session.OutputPdb", side_effect=TimeoutError),
            self.assertLogs("sgl_remote_pdb.gate", level="ERROR"),
        ):
            self.assertIsNone(decode_debugger("r", tp_rank=0, health_check=False))
        self.assertFalse(self.marker.exists())


class DisplayTests(unittest.TestCase):
    def test_color_survives_trailing_blank_lines(self):
        lines = syntax(["x = 1\n", "\n", "\n"])
        self.assertIn("\x1b[", lines[0])
        self.assertEqual(lines[1:], ["", ""])

    @patch.dict(os.environ, SGL_PDB_PATH_MAP="/app=/home/dev/project;/opt/pkg=/mnt/pkg")
    def test_source_maps(self):
        self.assertEqual(mapped("/app/foo.py"), "/home/dev/project/foo.py")
        self.assertEqual(mapped("/home/dev/project/foo.py", reverse=True), "/app/foo.py")
        self.assertEqual(mapped("/apple/foo.py"), "/apple/foo.py")
        self.assertEqual(mapped("/opt/pkg/foo.py"), "/mnt/pkg/foo.py")

    def test_completes_fields_without_calling_property(self):
        accessed = []

        class Request:
            @property
            def secret(self):
                accessed.append(True)
                return 123

        req = Request()
        req.output_ids = []
        fake = SimpleNamespace(
            curframe=SimpleNamespace(f_globals={}), curframe_locals={"batch": [req]}
        )
        completer = PdbCompleter(fake)
        names = [c.text for c in completer.get_completions(Document("p batch[0].out"), None)]
        self.assertEqual(names, ["output_ids"])
        list(completer.get_completions(Document("p batch[0].secret."), None))
        self.assertEqual(accessed, [])


if __name__ == "__main__":
    unittest.main()
