import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from scanner.vault import Vault


class VaultAppendStressTests(unittest.TestCase):
    def test_append_large_text_and_empty_input(self):
        with tempfile.TemporaryDirectory() as root:
            vault = Vault(root)
            self.assertTrue(vault.append("logs/run.md", ""))
            payload = "entry " + "x" * 1_000_000
            path = vault.append("logs/run.md", payload)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertIn(payload, text)
            self.assertTrue(text.endswith("\n"))

    def test_path_traversal_and_repeated_append(self):
        with tempfile.TemporaryDirectory() as root:
            vault = Vault(root)
            for rel in ("../outside.md", os.path.abspath(root + "-outside.md")):
                with self.assertRaises(ValueError):
                    vault.append(rel, "blocked")
            path = vault.append("notes/repeat.md", "same")
            for _ in range(100):
                vault.append("notes/repeat.md", "same")
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read().count("same\n"), 101)

    def test_concurrent_append_preserves_all_records(self):
        with tempfile.TemporaryDirectory() as root:
            vault = Vault(root)
            count = 160
            def write(i):
                vault.append("concurrent.md", "record-%03d" % i)
            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(write, range(count)))
            with open(os.path.join(root, "concurrent.md"), encoding="utf-8") as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), count)
            self.assertEqual(set(lines), {"record-%03d" % i for i in range(count)})


if __name__ == "__main__":
    unittest.main()
