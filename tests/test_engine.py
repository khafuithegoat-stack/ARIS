"""The bundled engine must be the program itself, not one of the files beside it."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hive


class Engine(unittest.TestCase):
    def test_picks_the_program_not_the_dll(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "tools" / "llama"
            folder.mkdir(parents=True)
            for name in ("llama-server-impl.dll", "llama-server.exe"):
                (folder / name).write_bytes(b"")
            with mock.patch.object(hive, "ROOT", Path(d)):
                self.assertEqual(Path(hive.ModelManager().exe()).name, "llama-server.exe")


if __name__ == "__main__":
    unittest.main()
