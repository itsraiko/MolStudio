"""
Docking motorlarinin komut kurulumu.

En onemlisi QuickVina2-GPU'nun --opencl_binary_path bayragi: verilmezse
program SEGFAULT atiyor (olctum: cikis 139, log "GPU Device: ..."
satirinda kesiliyor). Varsayilani '.' oldugu icin kendi dizininden
calistirinca calisiyor, baska yerden cokuyor -- yani bayragi unutmak
testsiz fark edilmez.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core import engines  # noqa: E402


BASE = dict(
    receptor=Path("/tmp/rec.pdbqt"), stage_dir=Path("/tmp/ligs"),
    raw_dir=Path("/tmp/raw"), box_file=Path("/tmp/box.txt"),
    center=(1.0, 2.0, 3.0), size=(20.0, 20.0, 20.0),
)


class QuickVinaTests(unittest.TestCase):
    BIN = "/opt/Vina-GPU-2.1/QuickVina2-GPU-2.1/QuickVina2-GPU-2-1"

    def _cmd(self, **params):
        return engines.build_cmd("quickvina_gpu", bin_path=self.BIN,
                                 params=params, **BASE)

    def test_opencl_binary_path_is_always_passed(self):
        cmd = self._cmd()
        self.assertIn("--opencl_binary_path", cmd)
        idx = cmd.index("--opencl_binary_path")
        self.assertEqual(cmd[idx + 1],
                         "/opt/Vina-GPU-2.1/QuickVina2-GPU-2.1")

    def test_kernel_dir_is_the_binarys_own_folder(self):
        self.assertEqual(engines.quickvina_kernel_dir(self.BIN),
                         "/opt/Vina-GPU-2.1/QuickVina2-GPU-2.1")
        self.assertEqual(engines.quickvina_kernel_dir(""), "")

    def test_uses_directory_mode_not_batch(self):
        cmd = self._cmd()
        self.assertIn("--ligand_directory", cmd)
        self.assertIn("--output_directory", cmd)
        self.assertNotIn("--batch", cmd)     # Vina-ACO'ya ozgu

    def test_box_goes_on_the_command_line(self):
        cmd = self._cmd()
        for flag, val in (("--center_x", "1.0"), ("--size_z", "20.0")):
            self.assertEqual(cmd[cmd.index(flag) + 1], val)

    def test_zero_seed_is_omitted_so_the_engine_randomises(self):
        self.assertNotIn("--seed", self._cmd(seed=0))
        self.assertIn("--seed", self._cmd(seed=7))

    def test_heuristic_depth_is_omitted(self):
        self.assertNotIn("--search_depth", self._cmd(qv_search_depth=0))
        self.assertIn("--search_depth", self._cmd(qv_search_depth=12))

    def test_no_aco_flags_leak_in(self):
        cmd = self._cmd(aco_preset="accurate", scoring="vinardo", cpu=8)
        for flag in ("--aco_preset", "--scoring", "--cpu", "--config"):
            self.assertNotIn(flag, cmd)


class VinaAcoTests(unittest.TestCase):
    BIN = "/opt/Vina-ACO/bin/vina_aco"

    def _cmd(self, **params):
        return engines.build_cmd("vina_aco", bin_path=self.BIN,
                                 params=params, **BASE)

    def test_batch_and_config_are_used(self):
        cmd = self._cmd()
        self.assertIn("--batch", cmd)
        self.assertIn("--config", cmd)
        self.assertNotIn("--ligand_directory", cmd)

    def test_aco_flags_only_in_aco_mode(self):
        self.assertIn("--aco_preset", self._cmd(search="aco"))
        self.assertNotIn("--aco_preset", self._cmd(search="mc"))

    def test_no_gpu_flags_leak_in(self):
        cmd = self._cmd(qv_thread=8000, qv_search_depth=10)
        for flag in ("--thread", "--opencl_binary_path", "--search_depth"):
            self.assertNotIn(flag, cmd)


class ProgressTests(unittest.TestCase):
    def test_each_engine_has_its_own_marker(self):
        # Yanlis isaret: ilerleme cubugu hic kimildamaz ya da bir anda
        # dolar; kosu yine de biter, bu yuzden sessizdir.
        self.assertEqual(engines.progress_markers("vina_aco"),
                         ("Performing docking",))
        self.assertEqual(engines.progress_markers("quickvina_gpu"),
                         ("Refining ligand",))

    def test_unknown_engine_falls_back_to_aco_marker(self):
        self.assertEqual(engines.progress_markers("yok"),
                         ("Performing docking",))


class RegistryTests(unittest.TestCase):
    def test_both_engines_registered(self):
        self.assertEqual(set(engines.ENGINES), {"vina_aco", "quickvina_gpu"})

    def test_quickvina_declares_only_vina_scoring(self):
        self.assertEqual(engines.ENGINES["quickvina_gpu"].scorings, ["vina"])

    def test_build_script_rewrites_hardcoded_workdir(self):
        # Makefile, yazarinin makinesine sabitlenmis bir WORK_DIR ile
        # geliyor; duzeltmezsek lib/ ve OpenCL/ bulunamiyor.
        s = engines.build_vina_gpu_script(Path("/opt/Vina-GPU-2.1"))
        self.assertIn("WORK_DIR=$PWD", s)
        import subprocess
        proc = subprocess.run(["bash", "-n"], input=s, text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
