#!/usr/bin/env python3
"""
Bir mol2 dosyasindaki residu adini degistir.

Neden gerekli: obabel bir SDF/PDBQT'yi mol2'ye cevirirken residu adini
cogu zaman 'UNL' birakiyor. acpype'in -b bayragi dosya adlarini ve
[ moleculetype ] adini belirliyor, ama residu adini DEGISTIRMIYOR. Sonuc:
topoloji 'LIG' adini tasirken koordinatlardaki residu 'UNL' oluyor.

Bu, grompp'u durdurmuyor -- sistem dogru kuruluyor. Sessizce kaybolan sey
analiz: 'gmx make_ndx' icinde "r LIG" hicbir atom secmiyor, dolayisiyla
ligand RMSD'si ve ligand-protein H-baglari uretilemiyor. Yani koşu biter,
sonuclar eksik olur ve hicbir yerde hata gorunmez.

Kullanim:
    set_mol2_resname.py <dosya.mol2> <YENI_AD>
"""

import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path = Path(sys.argv[1])
    new = sys.argv[2].strip()[:3].upper()

    lines = path.read_text(errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    section = ""
    n_atoms = 0
    n_subst = 0

    for line in lines:
        s = line.strip()
        if s.startswith("@<TRIPOS>"):
            section = s[len("@<TRIPOS>"):].upper()
            out.append(line)
            continue

        if section == "ATOM" and s and not s.startswith("#"):
            # mol2 ATOM satiri: id name x y z type subst_id subst_name [charge]
            parts = line.split()
            if len(parts) >= 8:
                # 8. alani (subst_name) yerinde degistir; sutun hizasini
                # bozmamak icin satiri parcalayip yeniden kurmuyoruz,
                # yalnizca o kelimeyi ayni uzunlukta degistiriyoruz.
                idx = 0
                count = 0
                for token in parts[:7]:
                    idx = line.index(token, idx) + len(token)
                start = line.index(parts[7], idx)
                line = line[:start] + new + line[start + len(parts[7]):]
                n_atoms += 1
                del count
            out.append(line)
            continue

        if section == "SUBSTRUCTURE" and s and not s.startswith("#"):
            parts = line.split()
            if len(parts) >= 2:
                start = line.index(parts[1], line.index(parts[0]) + len(parts[0]))
                line = line[:start] + new + line[start + len(parts[1]):]
                n_subst += 1
            out.append(line)
            continue

        out.append(line)

    path.write_text("".join(out))
    print(f"{path.name}: residu adi -> {new} ({n_atoms} atom, {n_subst} altyapi)")


if __name__ == "__main__":
    main()
