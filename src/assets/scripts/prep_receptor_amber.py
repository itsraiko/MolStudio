#!/usr/bin/env python3
"""
Bir reseptor PDB'sini tleap'in gercekten kabul edecegi hale getir.

tleap bir PDB'den cikarim yapmaz. Dosyada ne yaziyorsa onu kurar:

  * Disulfid koprusu: iki CYS birbirine 2.1 A'da bile olsa, residu adi CYS
    kaldigi surece tleap her ikisine de bir HG hidrojeni takar ve bagi hic
    kurmaz. Adlarin CYX olmasi ve bir 'bond' satirinin verilmesi gerekir.
  * Metal koordine eden histidin: CYS/HIS protonasyonu HIS olarak birakilirsa
    tleap HIE (ya da HISE varsayilani) kurar ve NE2 uzerine hidrojen koyar.
    Metal o azota baglanmissa hidrojen ile metal ust uste biner: minimizasyon
    ya patlar ya da metali disari atar. Metale bakan azot protonsuz kalmali,
    yani NE2 koordine ediyorsa HID, ND1 koordine ediyorsa HIE.

Bu script ikisini de dosyaya yazar ve ne yaptigini satir satir soyler --
sessizce "duzeltmez". Cikti:

    <out>.pdb         yeniden adlandirilmis yapi
    <out>.bonds       tleap'e verilecek 'bond' satirlari (disulfidler)
    stdout            yapilan her degisiklik

Kullanim:
    prep_receptor_amber.py <in.pdb> <out_prefix> [--metals ZN,CU,MG,FE,MN,CA,NI,CO]
"""

import math
import sys
from collections import defaultdict

DEFAULT_METALS = ["ZN", "CU", "MG", "FE", "MN", "NI", "CO"]

SS_CUT = 2.5        # S-S; gercek koprude 2.03-2.08 A, 2.5 rahat bir ust sinir
METAL_CUT = 2.8     # metal-N/O koordinasyonu; otesi bag degildir


class Atom:
    __slots__ = ("line", "name", "resname", "chain", "resseq", "icode", "x", "y", "z", "element", "idx")

    def __init__(self, line, idx):
        self.line = line.rstrip("\n")
        self.idx = idx
        self.name = line[12:16].strip()
        self.resname = line[17:20].strip()
        self.chain = line[21]
        self.resseq = line[22:26].strip()
        self.icode = line[26]
        self.x = float(line[30:38])
        self.y = float(line[38:46])
        self.z = float(line[46:54])
        el = line[76:78].strip().upper()
        self.element = el or self.name[0]

    @property
    def key(self):
        return (self.chain, self.resseq, self.icode)


def dist(a, b):
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, out_prefix = sys.argv[1], sys.argv[2]
    metals = DEFAULT_METALS
    for arg in sys.argv[3:]:
        if arg.startswith("--metals"):
            metals = [m.strip().upper() for m in arg.split("=", 1)[-1].split(",") if m.strip()]
    metals = set(metals)

    lines = open(src, errors="ignore").read().splitlines(keepends=True)

    atoms = []
    for i, line in enumerate(lines):
        if line.startswith(("ATOM", "HETATM")) and len(line) >= 54:
            try:
                atoms.append(Atom(line, i))
            except ValueError:
                pass

    residues = defaultdict(list)
    for a in atoms:
        residues[a.key].append(a)

    rename = {}       # residu anahtari -> yeni ad
    notes = []

    # ---- 1) disulfidler -------------------------------------------------
    sg = [a for a in atoms if a.name == "SG" and a.resname in ("CYS", "CYX", "CYM")]
    bonds = []
    used = set()
    for i, a in enumerate(sg):
        for b in sg[i + 1:]:
            if a.key in used or b.key in used:
                continue
            d = dist(a, b)
            if d <= SS_CUT:
                used.add(a.key)
                used.add(b.key)
                rename[a.key] = "CYX"
                rename[b.key] = "CYX"
                bonds.append((a, b, d))
                notes.append(f"disulfid: {a.chain}{a.resseq} - {b.chain}{b.resseq}  ({d:.2f} A) -> CYX")

    # ---- 2) metal koordine eden histidinler -----------------------------
    metal_atoms = [a for a in atoms if a.element in metals or a.resname in metals]
    for m in metal_atoms:
        for a in atoms:
            if a.resname not in ("HIS", "HIE", "HID", "HIP"):
                continue
            if a.name not in ("ND1", "NE2"):
                continue
            d = dist(m, a)
            if d > METAL_CUT:
                continue
            # Metale bakan azot protonsuz olmali: NE2 koordine ediyorsa
            # proton ND1'de kalir (HID); ND1 koordine ediyorsa NE2'de (HIE).
            want = "HID" if a.name == "NE2" else "HIE"
            prev = rename.get(a.key)
            if prev and prev != want:
                notes.append(
                    f"UYARI: {a.chain}{a.resseq} histidini iki azottan da metale "
                    f"bakiyor ({prev} ve {want} isteniyor). Bu bir bis-koordinasyon; "
                    f"{prev} birakildi, elle kontrol edin."
                )
                continue
            rename[a.key] = want
            notes.append(
                f"metal-His: {m.resname}{m.resseq} - {a.chain}{a.resseq}.{a.name} "
                f"({d:.2f} A) -> {want}"
            )
        # Metalin kendisi: tleap serbest iyon olarak kurar (bagsiz model).
    if metal_atoms:
        names = ", ".join(sorted({f"{m.resname}{m.resseq}" for m in metal_atoms}))
        notes.append(
            f"metal iyon(lar)i: {names} -- tleap bunlari bagsiz (nonbonded) kurar. "
            "Acik cozucu MD'de bu dogru davranir; yalniz minimizasyonda metal-ligand "
            "mesafesi kisalabilir, mesafeyi kosu sonunda denetleyin."
        )

    # ---- 3) yaz ---------------------------------------------------------
    out_lines = []
    n_renamed = 0
    for line in lines:
        if line.startswith(("ATOM", "HETATM")) and len(line) >= 54:
            key = (line[21], line[22:26].strip(), line[26])
            new = rename.get(key)
            if new:
                old = line[17:20].strip()
                if old != new:
                    line = line[:17] + f"{new:<3}" + line[20:]
                    n_renamed += 1
            # CYX'te HG kalirsa tleap bagi kurmaz: disulfid hidrojenini at
            if rename.get(key) == "CYX" and line[12:16].strip() in ("HG", "HG1"):
                continue
        if line.startswith(("CONECT", "MASTER")):
            continue      # tleap bunlari kullanmaz, yanlis eslesme uretebilir
        out_lines.append(line)

    out_pdb = out_prefix + ".pdb"
    with open(out_pdb, "w") as fh:
        fh.writelines(out_lines)

    # tleap'e verilecek bond satirlari. Residu numaralari tleap'in kendi
    # numaralandirmasi: PDB'deki numara degil, dosyadaki sira. Bu yuzden
    # sirayi burada sayip veriyoruz.
    order = []
    seen = set()
    for line in out_lines:
        if line.startswith("ATOM") or line.startswith("HETATM"):
            key = (line[21], line[22:26].strip(), line[26])
            if key not in seen:
                seen.add(key)
                order.append(key)
    pos = {k: i + 1 for i, k in enumerate(order)}

    bond_lines = []
    for a, b, d in bonds:
        ia, ib = pos.get(a.key), pos.get(b.key)
        if ia and ib:
            bond_lines.append(f"bond PROT.{ia}.SG PROT.{ib}.SG   # {a.chain}{a.resseq}-{b.chain}{b.resseq} {d:.2f} A")
    with open(out_prefix + ".bonds", "w") as fh:
        fh.write("\n".join(bond_lines) + ("\n" if bond_lines else ""))

    for n in notes:
        print(n)
    print(f"ozet: {len(bonds)} disulfid, {n_renamed} residu yeniden adlandirildi -> {out_pdb}")
    if not notes:
        print("not: disulfid ya da metal-histidin bulunmadi; dosya oldugu gibi kopyalandi.")


if __name__ == "__main__":
    main()
