import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == 'nt', 'Linux process safety check')
class ObservedBuildPlatformTests(unittest.TestCase):
    def test_linux_rejects_before_spawning_child(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'child-started.txt'
            output = root / 'report'
            result = subprocess.run([
                sys.executable, '-B', str(ROOT / 'scripts/run_observed_build.py'),
                '--cwd', str(root), '--output', str(output), '--', sys.executable,
                '-c', 'from pathlib import Path; import sys; Path(sys.argv[1]).write_text("started")',
                str(marker),
            ], cwd=ROOT, capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('require Windows dialog capture', result.stderr)
            self.assertFalse(marker.exists())
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
