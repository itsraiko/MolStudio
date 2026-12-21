import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
import zipfile

from ui.project_archive import _move_into_place, pack, restore


class ProjectArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "çalışma"
        self.root.mkdir()
        self.zip = self.base / "test.zip"

    def test_round_trip(self):
        (self.root / "boş").mkdir()
        (self.root / ".gizli").write_bytes(b"abc")
        (self.root / "ölçüm").write_bytes(b"123")
        pack(self.root, self.zip, "İş notları")
        result = restore(self.zip, self.base)
        folder = Path(result["folder"])
        self.assertNotEqual(folder, self.root)
        self.assertEqual(result["notes"], "İş notları")
        self.assertTrue((folder / "boş").is_dir())
        self.assertEqual((folder / ".gizli").read_bytes(), b"abc")
        self.assertEqual((folder / "ölçüm").read_bytes(), b"123")
        with self.assertRaises(FileExistsError):
            pack(self.root, self.zip, "")

    def test_destination_inside_project_is_rejected(self):
        with self.assertRaises(ValueError):
            pack(self.root, self.root / "archive.zip", "")

    def test_link_to_folder_is_skipped_and_archive_is_still_written(self):
        # Eskiden burada ValueError bekleniyordu. Kasten degisti: dizine
        # giden bag butun arsivi dusurmek yerine atlanip rapor ediliyor,
        # yoksa docking ciktisi olan hicbir klasor arsivlenemiyordu.
        (self.root / "link").symlink_to(self.base)
        result = pack(self.root, self.zip, "")
        self.assertTrue(self.zip.exists())
        self.assertEqual(len(result["skipped"]), 1)
        with zipfile.ZipFile(self.zip) as archive:
            self.assertNotIn("files/link", archive.namelist())

    def test_traversal(self):
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("molstudio.json", json.dumps(dict(version=1, notes="")))
            archive.writestr("files/../outside", b"x")
        with self.assertRaises(ValueError):
            restore(self.zip, self.base)
        self.assertEqual(set(self.base.iterdir()), {self.zip, self.root})


class SymlinkTests(unittest.TestCase):
    """
    Docking ciktisi ligandlari _batch_ligands/ altina sembolik bagla
    diziyor (core/runner.py). pack() bunlara hata veriyordu, yani
    programin kendi ciktisi arsivlenemiyordu.
    """

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "proje"
        (self.root / "_batch_ligands").mkdir(parents=True)
        self.library = self.base / "kutuphane"
        self.library.mkdir()
        (self.library / "lig1.pdbqt").write_text("LIGAND ICERIGI")
        (self.root / "cikti.txt").write_text("sonuc")

    def test_link_to_file_is_archived_with_its_content(self):
        os.symlink(self.library / "lig1.pdbqt",
                   self.root / "_batch_ligands" / "lig1.pdbqt")
        target = self.base / "a.zip"
        result = pack(self.root, target, "")
        self.assertNotIn("skipped", result)
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(
                archive.read("files/_batch_ligands/lig1.pdbqt"),
                b"LIGAND ICERIGI")

    def test_link_to_folder_is_skipped_not_fatal(self):
        os.symlink(self.library, self.root / "kisayol")
        result = pack(self.root, self.base / "b.zip", "")
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("link to folder", result["skipped"][0])

    def test_broken_link_is_skipped_not_fatal(self):
        os.symlink(self.base / "yok", self.root / "kirik")
        result = pack(self.root, self.base / "c.zip", "")
        self.assertIn("broken link", result["skipped"][0])

    def test_round_trip_through_a_symlinked_project(self):
        os.symlink(self.library / "lig1.pdbqt",
                   self.root / "_batch_ligands" / "lig1.pdbqt")
        target = self.base / "d.zip"
        pack(self.root, target, "notlar")
        out = restore(target, self.base)
        back = Path(out["folder"])
        # Geri yuklenen kopya gercek dosya olmali, bag degil.
        lig = back / "_batch_ligands" / "lig1.pdbqt"
        self.assertFalse(lig.is_symlink())
        self.assertEqual(lig.read_text(), "LIGAND ICERIGI")
        self.assertEqual(out["notes"], "notlar")


class MoveIntoPlaceTests(unittest.TestCase):
    """
    Sabit bag her dosya sisteminde yok (FAT/exFAT bellek, bazi ag
    paylasimlari). Orada os.link OSError veriyordu ve arsivleme
    'basarisiz' diye bitiyordu.
    """

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "proje"
        self.root.mkdir()
        (self.root / "a.txt").write_text("veri")

    def test_falls_back_to_replace_when_hard_links_are_unsupported(self):
        target = self.base / "a.zip"
        with mock.patch("ui.project_archive.os.link",
                        side_effect=OSError(1, "Operation not permitted")):
            pack(self.root, target, "")
        self.assertTrue(target.exists())
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read("files/a.txt"), b"veri")

    def test_fallback_does_not_overwrite_a_file_that_appeared_meanwhile(self):
        # pack() basta da bakiyor, ama paketleme sirasinda hedef
        # olusabilir. os.link bunu kendisi reddediyordu; os.replace
        # sessizce ustune yazar, o yuzden guard _move_into_place'te.
        staging = self.base / "staging.zip"
        staging.write_text("yeni")
        target = self.base / "a.zip"
        target.write_text("onceden var")
        with mock.patch("ui.project_archive.os.link",
                        side_effect=OSError(1, "Operation not permitted")):
            with self.assertRaises(FileExistsError):
                _move_into_place(staging, target)
        self.assertEqual(target.read_text(), "onceden var")

    def test_fallback_reports_a_real_file_exists_error_from_link(self):
        staging = self.base / "staging.zip"
        staging.write_text("yeni")
        target = self.base / "a.zip"
        target.write_text("onceden var")
        with self.assertRaises(FileExistsError):
            _move_into_place(staging, target)
        self.assertEqual(target.read_text(), "onceden var")
