import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import run_observed_build
from warno_ag.runtime import require_warno_stopped


class WarnoProcessGuardTests(unittest.TestCase):
    def test_existing_process_reports_pids_without_terminating_them(self):
        with patch('warno_ag.runtime.warno_pids', return_value={13568, 42}):
            with self.assertRaisesRegex(RuntimeError, r'PID\(s\): 42, 13568'):
                require_warno_stopped()

    def test_generator_preflight_runs_before_output_or_child(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'report'
            argv = ['run_observed_build.py', '--cwd', directory, '--output', str(output),
                    '--', 'WARNO.exe', '-headless']
            with patch.object(sys, 'argv', argv), \
                    patch.object(run_observed_build, 'os', SimpleNamespace(name='nt')), \
                    patch.object(run_observed_build, 'require_warno_stopped',
                                 side_effect=RuntimeError('WARNO.exe is already running (PID(s): 13568)')), \
                    patch.object(run_observed_build.subprocess, 'Popen') as start:
                with self.assertRaisesRegex(RuntimeError, 'PID\\(s\\): 13568'):
                    run_observed_build.main()
                start.assert_not_called()
            self.assertFalse(output.exists())

if __name__ == '__main__':
    unittest.main()
