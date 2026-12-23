"""docs/speaker-test.md has the kit's silent.conf in it, for a Mac without the kit."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SilentConf(unittest.TestCase):
    def test_document_has_the_same(self):
        text = (ROOT / 'docs/speaker-test.md').read_text()
        document = re.search(r"99-aurora-silent\.conf <<'END'\n(.*?)^END$", text, re.S | re.M)[1]
        kit = re.sub(r'^#.*\n', '', (ROOT / 'kit/silent.conf').read_text(), flags=re.M)
        self.assertEqual(document.split(), kit.split())


if __name__ == '__main__':
    unittest.main()
