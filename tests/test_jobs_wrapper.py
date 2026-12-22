"""
Is sarmalayicisinin durum bildirimi.

Iki hata buradan cikti, ikisi de "is basariyla bitti ama arayuz
BASARISIZ gosteriyor" seklinde:

1) status ve ended goreli yazildigi icin, govde kendi calisma dizinine
   gecince (MD, MM-GBSA, hazirlik) dosyalar oraya dusuyordu.
2) Govde kendi EXIT trap'ini kurunca (gecici dizin silmek icin)
   bash'teki tek EXIT trap'i kurali yuzunden durum bildirimi tamamen
   kayboluyordu.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core.jobs import _wrap_script  # noqa: E402


def _run(body: str):
    """Sarmalanmis scripti gercekten kostur ve is dizinini don."""
    d = Path(tempfile.mkdtemp())
    script = d / "run.sh"
    script.write_text(_wrap_script(body, d))
    proc = subprocess.run(["bash", str(script)], capture_output=True,
                          text=True, cwd=str(d), timeout=60)
    status = (d / "status").read_text().strip() if (d / "status").is_file() else ""
    return d, proc.returncode, status


class WrapperTests(unittest.TestCase):
    def test_plain_success(self):
        d, rc, status = _run('echo merhaba\nexit 0')
        self.assertEqual(rc, 0)
        self.assertEqual(status, "DONE")
        self.assertTrue((d / "ended").is_file())

    def test_failure_records_exit_code(self):
        d, rc, status = _run('exit 7')
        self.assertEqual(rc, 7)
        self.assertTrue(status.startswith("FAILED"))
        self.assertIn("7", status)

    def test_status_lands_in_job_dir_even_when_body_cds(self):
        other = Path(tempfile.mkdtemp())
        d, rc, status = _run(f'cd {other}\necho "baska dizindeyim"\nexit 0')
        self.assertEqual(status, "DONE")
        self.assertFalse((other / "status").exists())
        self.assertFalse((other / "ended").exists())

    def test_body_exit_trap_does_not_swallow_the_status(self):
        body = ('w=$(mktemp -d)\n'
                'trap \'rm -rf "$w"\' EXIT\n'
                'echo "kendi trap\'imi kurdum"\n'
                'exit 0')
        d, rc, status = _run(body)
        self.assertEqual(status, "DONE")
        self.assertTrue((d / "ended").is_file())

    def test_body_exit_trap_still_runs_its_own_cleanup(self):
        marker = Path(tempfile.mkdtemp()) / "temizlendi"
        body = (f'trap \'touch {marker}\' EXIT\n'
                'echo calisiyorum\n'
                'exit 0')
        d, rc, status = _run(body)
        self.assertEqual(status, "DONE")
        self.assertTrue(marker.is_file(), "govdenin kendi trap'i kosmadi")


if __name__ == "__main__":
    unittest.main()
