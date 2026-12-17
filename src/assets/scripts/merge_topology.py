#!/usr/bin/env python3
"""
acpype'in ligand topolojisini pdb2gmx'in protein topolojisine sok.

Bunu elle yapmak kolay gorunur ama bir yeri yanlis olursa grompp ya anlasilmaz
bir hata verir ya da -- daha kotusu -- calisir ve yanlis bir sistem kurar:

  * acpype tek bir .itp icine [ atomtypes ] ve [ moleculetype ] bloklarini
    birlikte yaziyor. GROMACS ise butun [ atomtypes ] tanimlarinin ilk
    [ moleculetype ]'tan ONCE gelmesini sart kosuyor. Dosyayi oldugu gibi
    #include etmek "Atomtype ... not found" ya da "Invalid order for
    directive atomtypes" ile duser. Bu yuzden dosyayi ikiye boluyoruz.
  * Her iki #include da kuvvet alani #include'undan SONRA, ilk
    [ moleculetype ]'tan once gelmeli.
  * [ molecules ] bolumundeki sira koordinat dosyasindaki sirayla birebir
    ayni olmali. Ligandin koordinatlari protein .gro'sunun SONUNA ekleniyor,
    dolayisiyla 'LIG' satiri da pdb2gmx'in yazdigi butun molekullerden SONRA
    gelmeli -- ilk satirin arkasina degil. Protein tek zincirse ikisi ayni
    sey olur; ama bir metal iyonu ya da ikinci bir zincir varsa pdb2gmx
    birden cok satir yazar ve 'LIG'i basa sokmak sirayi bozar. Sonuc:
    "atom name N in topol.top and solv.gro does not match (C - ZN)". Bu bir
    uyari, hata degil: -maxwarn yeterince yuksekse grompp devam eder ve
    tamamen yanlis bir sistem kurar.
  * Ligandin konum kisiti ayri bir define ile gelir (-DPOSRES_LIG): protein
    POSRES'i ligandi kapsamaz, kapsamadigi da hicbir yerde soylenmez.

Kullanim:
    merge_topology.py <topol.top> <LIG_GMX.itp> [--resname LIG]
"""

import re
import shutil
import sys
from pathlib import Path


# GAFF/GAFF2 atom tipi adlarindan elementin atom numarasi. Uzun on ekler
# once denenmeli: 'cl' ve 'br', 'c' ile baslayan tiplerden ayrilsin diye.
_ATNUM = [
    ("cl", 17), ("br", 35),
    ("c", 6), ("n", 7), ("o", 8), ("s", 16), ("h", 1),
    ("f", 9), ("p", 15), ("i", 53),
]


def _atomic_number(type_name: str) -> int:
    name = type_name.strip().lower()
    for prefix, num in _ATNUM:
        if name.startswith(prefix):
            return num
    return 0        # bilinmiyor: GROMACS'in kendi davranisina birak


def _add_atomic_numbers(atomtypes: list[str]) -> tuple[list[str], int]:
    """
    acpype'in [ atomtypes ] satirlarina atom numarasi sutununu ekle.

    acpype bu sutunu yazmiyor:
        name bond_type mass charge ptype sigma epsilon
    GROMACS bunu kabul ediyor, sistem de dogru kuruluyor -- ama elementi
    bilemediginden tpr'de atom numarasi kalmiyor. Element bazli calisan
    araclar bu yuzden ligandi gormuyor: 'gmx hbond' (2026) ligandin N/O
    atomlarini bulamayip "Selection 'LIG' has no donors AND no acceptors"
    diyor. Yani kosu basariyla biter ve ligand-protein H-bag analizi
    sessizce bos doner.

    Sutunu bond_type'tan sonra ekliyoruz; bu, GROMACS'in tanidigi
    'name bond_type at.num mass charge ptype sigma epsilon' bicimi.
    """
    out: list[str] = []
    n = 0
    for line in atomtypes:
        s = line.strip()
        if not s or s.startswith(";") or s.startswith("["):
            out.append(line)
            continue
        # Yorumu ayir: acpype satir sonuna "; 1.91 0.1078" gibi not yaziyor.
        body, sep, comment = line.partition(";")
        parts = body.split()
        # Beklenen: name bond_type mass charge ptype sigma epsilon (7 alan).
        # Zaten 8 alan varsa at.num eklenmis demektir, dokunma.
        if len(parts) != 7:
            out.append(line)
            continue
        at = _atomic_number(parts[0])
        if at == 0:
            out.append(line)
            continue
        parts.insert(2, str(at))
        out.append(" " + "  ".join(parts) + ((" ;" + comment) if sep else "") + "\n")
        n += 1
    return out, n


def split_itp(src: Path, out_dir: Path, resname: str) -> tuple[Path, Path]:
    """acpype itp'sini [atomtypes] ve geri kalan diye ikiye bol."""
    text = src.read_text()
    lines = text.splitlines(keepends=True)

    atomtypes: list[str] = []
    rest: list[str] = []
    target = rest
    for line in lines:
        m = re.match(r"\s*\[\s*(\w+)\s*\]", line)
        if m:
            target = atomtypes if m.group(1) == "atomtypes" else rest
        target.append(line)

    atomtypes, n_at = _add_atomic_numbers(atomtypes)

    at_path = out_dir / f"{resname}_atomtypes.itp"
    itp_path = out_dir / f"{resname}.itp"
    at_path.write_text(
        "; acpype'in [ atomtypes ] blogu, ilk [ moleculetype ]'tan once\n"
        "; dahil edilmek uzere ayrildi (GROMACS bunu sart kosuyor).\n"
        "; at.num sutunu burada eklendi: acpype yazmiyor ve onsuz element\n"
        "; bazli araclar (ornegin gmx hbond) ligandi hic gormuyor.\n"
        + "".join(atomtypes)
    )
    if n_at:
        print(f"  {n_at} atom tipine atom numarasi eklendi")
    itp_path.write_text("".join(rest))
    return at_path, itp_path


def write_posre(itp_path: Path, out_dir: Path, resname: str, fc: int = 1000) -> Path:
    """
    Ligandin agir atomlari icin konum kisiti.

    Protein posre.itp'si ligandi icermez; dengeleme boyunca ligandin
    cozucuyle birlikte surukleniyor olmasi istenmez.
    """
    in_atoms = False
    idx: list[int] = []
    for line in itp_path.read_text().splitlines():
        s = line.strip()
        if s.startswith("["):
            in_atoms = re.match(r"\[\s*atoms\s*\]", s) is not None
            continue
        if not in_atoms or not s or s.startswith(";"):
            continue
        parts = s.split()
        if len(parts) < 5:
            continue
        try:
            nr = int(parts[0])
        except ValueError:
            continue
        atom_name = parts[4]
        if atom_name.upper().startswith("H"):
            continue        # yalnizca agir atomlar
        idx.append(nr)

    p = out_dir / f"posre_{resname}.itp"
    body = ["; ligand agir atomlari, %d kJ/mol/nm^2" % fc, "[ position_restraints ]",
            ";  i funct       fcx        fcy        fcz"]
    for i in idx:
        body.append(f"{i:6d}     1  {fc}  {fc}  {fc}")
    p.write_text("\n".join(body) + "\n")
    return p


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    top = Path(sys.argv[1])
    lig_itp = Path(sys.argv[2])
    resname = "LIG"
    for a in sys.argv[3:]:
        if a.startswith("--resname"):
            resname = a.split("=", 1)[-1]

    if not top.is_file():
        sys.exit(f"HATA: {top} yok")
    if not lig_itp.is_file():
        sys.exit(f"HATA: {lig_itp} yok")

    out_dir = top.parent
    shutil.copy2(top, top.with_suffix(".top.orig"))

    at_path, itp_path = split_itp(lig_itp, out_dir, resname)
    posre = write_posre(itp_path, out_dir, resname)

    text = top.read_text()
    if f'#include "{itp_path.name}"' in text:
        print("topoloji zaten birlestirilmis, dokunulmadi")
        return

    lines = text.splitlines(keepends=True)

    # Kuvvet alani #include'unun hemen ardi: atomtypes buraya girmeli.
    ff_idx = None
    for i, line in enumerate(lines):
        if line.strip().startswith("#include") and ".ff/forcefield.itp" in line:
            ff_idx = i
            break
    if ff_idx is None:
        sys.exit("HATA: topol.top icinde forcefield.itp #include'u bulunamadi")

    block = [
        "\n; ─── ligand parametreleri (acpype / GAFF2) ───────────────────────\n",
        f'#include "{at_path.name}"\n',
        f'#include "{itp_path.name}"\n',
        "#ifdef POSRES_LIG\n",
        f'#include "{posre.name}"\n',
        "#endif\n",
    ]
    lines[ff_idx + 1:ff_idx + 1] = block

    # [ molecules ] bolumunun SONUNA ekle: bu script solvate'ten once
    # kosuyor, yani oradaki her satir pdb2gmx'ten geliyor ve ligandin
    # koordinatlari hepsinin arkasinda.
    out: list[str] = []
    in_molecules = False
    inserted = False
    for line in lines:
        if re.match(r"\s*\[\s*molecules\s*\]", line):
            in_molecules = True
            out.append(line)
            continue
        if in_molecules and re.match(r"\s*\[", line):
            # Baska bir direktif basladi: molekul listesi bitti.
            if not inserted:
                out.append(f"{resname}{' ' * max(1, 18 - len(resname))}1\n")
                inserted = True
            in_molecules = False
        out.append(line)

    if not inserted:
        out.append(f"{resname}{' ' * max(1, 18 - len(resname))}1\n")

    top.write_text("".join(out))
    print(f"birlestirildi: {at_path.name}, {itp_path.name}, {posre.name} -> {top.name}")
    print(f"  [ molecules ] bolumunun sonuna '{resname} 1' eklendi")


if __name__ == "__main__":
    main()
