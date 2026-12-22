"""
Hazirlik modulunun testleri.

Hepsi bu makinede gercek yapilarda gorulmus, sessizce yanlis cevap
ureten durumlari kilitliyor: ko-kristal ligandin ve sularin reseptorde
kalmasi, glikanlarin meeko'yu durdurmasi, metalin yanlislikla atilmasi,
ve ayni molekul adini tasiyan iki girdinin birbirini ezmesi.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core import prepare as prep  # noqa: E402


def _atom(serial, name, resname, chain, resseq, element, het=False,
          altloc=" ", x=0.0, y=0.0, z=0.0):
    rec = "HETATM" if het else "ATOM  "
    return (f"{rec}{serial:5d} {name:<4}{altloc}{resname:>3} {chain}"
            f"{resseq:4d}    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00"
            f"          {element:>2}\n")


SAMPLE = "".join([
    _atom(1, " N  ", "MET", "A", 1, "N"),
    _atom(2, " CA ", "MET", "A", 1, "C"),
    _atom(3, " CA ", "SER", "A", 2, "C", altloc="A"),
    _atom(4, " CA ", "SER", "A", 2, "C", altloc="B"),
    _atom(5, " CB ", "HIS", "B", 3, "C"),
    _atom(6, "ZN  ", " ZN", "A", 201, "ZN", het=True),
    _atom(7, " C1 ", "AZM", "A", 301, "C", het=True),
    _atom(8, " C2 ", "AZM", "A", 301, "C", het=True),
    _atom(9, " C1 ", "NAG", "C", 401, "C", het=True),
    _atom(10, " O  ", "HOH", "A", 501, "O", het=True),
    _atom(11, " O  ", "HOH", "A", 502, "O", het=True),
    _atom(12, " C1 ", "GOL", "A", 601, "C", het=True),
    "END\n",
])


class SurveyTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.pdb = self.dir / "sample.pdb"
        self.pdb.write_text(SAMPLE)
        self.s = prep.survey_pdb(self.pdb)

    def test_counts_protein_and_chains(self):
        # 5 polimer atomu (MET x2, SER x2 altloc, HIS x1)
        self.assertEqual(self.s.protein_atoms, 5)
        self.assertEqual(self.s.chains, ["A", "B"])

    def test_altloc_is_reported(self):
        self.assertEqual(self.s.altlocs, ["A", "B"])
        self.assertEqual(self.s.altloc_residues, ["A:2"])

    def test_het_groups_are_classified(self):
        kinds = {h.resname: h.kind for h in self.s.het}
        self.assertEqual(kinds["ZN"], "metal")
        self.assertEqual(kinds["AZM"], "ligand")
        self.assertEqual(kinds["NAG"], "glycan")
        self.assertEqual(kinds["HOH"], "water")
        self.assertEqual(kinds["GOL"], "junk")

    def test_copies_counted_per_residue_not_per_atom(self):
        azm = next(h for h in self.s.het if h.resname == "AZM")
        self.assertEqual(azm.atoms, 2)
        self.assertEqual(azm.copies, 1)      # tek kalinti, iki atom
        hoh = next(h for h in self.s.het if h.resname == "HOH")
        self.assertEqual(hoh.copies, 2)      # iki ayri su

    def test_metal_kept_ligand_and_water_dropped_by_default(self):
        # Asil mesele bu: meeko ko-kristal ligandi ve sulari kendiliginden
        # birakiyor, metali ise atmak felaket oluyor.
        keep = prep.suggested_keep(self.s)
        self.assertEqual(keep, {"ZN"})

    def test_missing_file_reports_error_without_raising(self):
        s = prep.survey_pdb(self.dir / "yok.pdb")
        self.assertTrue(s.error)
        self.assertEqual(s.protein_atoms, 0)


class CleanTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.pdb = self.dir / "sample.pdb"
        self.pdb.write_text(SAMPLE)

    def _clean(self, **kw):
        out = self.dir / "clean.pdb"
        res = prep.clean_pdb(self.pdb, out, **kw)
        lines = [l for l in out.read_text().splitlines()
                 if l.startswith(("ATOM", "HETATM"))]
        return res, lines

    def test_keeps_metal_drops_everything_else_het(self):
        res, lines = self._clean(keep_het={"ZN"})
        names = sorted({l[17:20].strip() for l in lines})
        self.assertIn("ZN", names)
        for gone in ("AZM", "NAG", "HOH", "GOL"):
            self.assertNotIn(gone, names)
        self.assertEqual(res["dropped"]["AZM"], 2)
        self.assertEqual(res["dropped"]["HOH"], 2)

    def test_altloc_filter_keeps_one_and_blanks_the_letter(self):
        # Harfi silmezsek meeko yine "residues with alternate location"
        # deyip duruyor.
        res, lines = self._clean(keep_het=set(), altloc="A")
        ser = [l for l in lines if l[17:20].strip() == "SER"]
        self.assertEqual(len(ser), 1)
        self.assertEqual(ser[0][16], " ")
        self.assertEqual(res["dropped"]["altloc B"], 1)

    def test_chain_filter(self):
        res, lines = self._clean(keep_het={"ZN"}, keep_chains={"A"})
        chains = {l[21] for l in lines}
        self.assertEqual(chains, {"A"})
        self.assertEqual(res["dropped"]["zincir B"], 1)

    def test_kept_atom_count_matches_written_lines(self):
        res, lines = self._clean(keep_het={"ZN"})
        self.assertEqual(res["kept_atoms"], len(lines))


class ScriptTests(unittest.TestCase):
    """Uretilen kabuk scriptlerinin sozdizimi ve kritik bayraklari."""

    def _bash_ok(self, script: str) -> None:
        import subprocess
        proc = subprocess.run(["bash", "-n"], input=script, text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_ligand_script_parses_and_has_no_exit_trap(self):
        # Govdede EXIT trap'i kurmak, isi saran kabugun durum bildirimini
        # eziyor: is bitiyor ama 'status' RUNNING kaliyor.
        s = prep.build_ligand_script(
            inputs=[Path("/tmp/a.sdf"), Path("/tmp/b.mol2"),
                    Path("/tmp/c.smi")],
            out_dir=Path("/tmp/out"), mk_bin="/bin/true",
            scrub_bin="/bin/true", obabel_bin="/bin/true")
        self._bash_ok(s)
        self.assertNotIn("trap", s)
        self.assertIn("flatten", s)       # ad cakismasi korunuyor

    def test_ligand_script_skips_smiles_without_scrub(self):
        s = prep.build_ligand_script(
            inputs=[Path("/tmp/c.smi")], out_dir=Path("/tmp/out"),
            mk_bin="/bin/true", scrub_bin="")
        self._bash_ok(s)
        self.assertIn("ATLANDI", s)

    def test_ligand_script_skips_mol2_without_obabel(self):
        s = prep.build_ligand_script(
            inputs=[Path("/tmp/b.mol2")], out_dir=Path("/tmp/out"),
            mk_bin="/bin/true", scrub_bin="/bin/true", obabel_bin="")
        self._bash_ok(s)
        self.assertIn("ATLANDI", s)

    def test_receptor_script_passes_box_when_given(self):
        s = prep.build_receptor_script(
            clean_pdb_path=Path("/tmp/c.pdb"), out_dir=Path("/tmp/o"),
            mk_bin="/bin/true", box_center=(1.0, 2.0, 3.0),
            box_size=(20.0, 20.0, 20.0), write_gpf=True)
        self._bash_ok(s)
        self.assertIn("--box_center", s)
        self.assertIn("--box_size", s)

    def test_receptor_script_prefers_reference_ligand(self):
        s = prep.build_receptor_script(
            clean_pdb_path=Path("/tmp/c.pdb"), out_dir=Path("/tmp/o"),
            mk_bin="/bin/true", box_enveloping="/tmp/ref.pdb", padding=4.0,
            box_center=(1.0, 2.0, 3.0), box_size=(20.0, 20.0, 20.0))
        self._bash_ok(s)
        self.assertIn("--box_enveloping", s)
        self.assertNotIn("--box_center", s)


if __name__ == "__main__":
    unittest.main()
