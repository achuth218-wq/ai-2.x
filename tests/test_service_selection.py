import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from folders import select_service


class ServiceSelectionTests(unittest.TestCase):
    def test_rejects_folder_from_different_family(self):
        with self.assertRaisesRegex(ValueError, "belongs to MCP, not LLM"):
            select_service("llm", "tools")


if __name__ == "__main__":
    unittest.main()
