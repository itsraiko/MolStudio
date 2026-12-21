#!/usr/bin/env python3
"""
MD icin 'Solute' ve 'Solvent' index gruplarini kur.

Neden gerekli: sicakligi tek banyoda baglamak protein-ligand sistemlerinde
cozucu ile cozunenin ayri sicakliklara ayrismasina yol aciyor (klasik
"hot solute / cold solvent"). Bunun icin iki grup lazim ve grup adlarinin
mdp'deki tc-grps ile birebir ayni olmasi gerekiyor.

Neden elle: 'gmx make_ndx' gruplari numarayla adresliyor ve numaralar
sistemde ne oldugu ile degisiyor (metal iyonu varsa bir "Other", yoksa
yok). Numarayi sabit yazan bir script baska bir sistemde sessizce yanlis
grubu secer. Bu yuzden once make_ndx'in listesini okuyup numaralari
oradan ogreniyoruz.

Solute  = Protein + Other (ligand, metal iyonlari)
Solvent = geri kalan (su + Na/Cl)

Ayrica, ligandin kendi RMSD'si ve H-baglari icin ligand residu adindan
bir grup daha aciyoruz (varsayilan LIG).

Kullanim:
    make_index.py <gmx> <conf.gro> <out.ndx> [LIG]
"""

import re
import subprocess
import sys
from pathlib import Path


def group_numbers(stdout: str) -> dict[str, int]:
    """make_ndx'in bastigi '  12 Protein  : 1234 atoms' satirlarini oku."""
    out: dict[str, int] = {}
    for m in re.finditer(r"^\s*(\d+)\s+(\S+)\s*:", stdout, re.M):
        # Ayni ad birden fazla kez gecerse ilki gecerli (make_ndx boyle secer)
        out.setdefault(m.group(2), int(m.group(1)))
    return out


def run_make_ndx(gmx: str, conf: str, out: str, commands: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [gmx, "make_ndx", "-f", conf, "-o", out],
        input="\n".join(commands + ["q"]) + "\n",
        text=True,
        capture_output=True,
    )


def main() -> None:
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    gmx, conf, out = sys.argv[1], sys.argv[2], sys.argv[3]
    resname = sys.argv[4] if len(sys.argv) > 4 else "LIG"

    log = Path("make_ndx.log")

    # 1) Once mevcut gruplari ogren (hicbir sey degistirmeden)
    probe = run_make_ndx(gmx, conf, "probe.ndx", [])
    groups = group_numbers(probe.stdout)
    log.write_text("=== probe ===\n" + probe.stdout + probe.stderr)

    if "Protein" not in groups:
        sys.exit("make_ndx: 'Protein' grubu yok -- girdi bir protein yapisi mi?")

    n_existing = max(groups.values()) + 1 if groups else 0

    cmds: list[str] = []
    created = 0

    # 2) Solute: Protein (+ Other varsa: ligand ve metal iyonlari oradadir)
    if "Other" in groups:
        cmds.append('"Protein" | "Other"')
    else:
        cmds.append('"Protein"')
    solute_idx = n_existing + created
    cmds.append(f"name {solute_idx} Solute")
    created += 1

    # 3) Solvent: Solute'un tumleyeni
    cmds.append('! "Solute"')
    solvent_idx = n_existing + created
    cmds.append(f"name {solvent_idx} Solvent")
    created += 1

    # 4) Ligandin kendisi (ligand RMSD'si ve H-baglari icin).
    #    make_ndx residu adindan zaten bir grup acmis olabilir; o zaman
    #    ikincisini kurmak listeye ayni adli iki grup koyuyor. Adla secim
    #    ilkini aliyor, yani zararsiz ama kafa karistirici: varsa dokunmuyoruz.
    if resname in groups:
        print(f"ligand grubu '{resname}' zaten var, yeniden kurulmadi")
    else:
        cmds.append(f'r {resname}')
        cmds.append(f"name {n_existing + created} {resname}")
        created += 1

    res = run_make_ndx(gmx, conf, out, cmds)
    with log.open("a") as fh:
        fh.write("\n=== build ===\nkomutlar:\n" + "\n".join(cmds) + "\n\n")
        fh.write(res.stdout + res.stderr)

    text = Path(out).read_text() if Path(out).exists() else ""
    missing = [g for g in ("Solute", "Solvent") if f"[ {g} ]" not in text]
    if missing:
        sys.exit(f"index dosyasinda eksik grup: {', '.join(missing)} -- bkz. make_ndx.log")

    has_lig = f"[ {resname} ]" in text
    print(f"{out}: Solute + Solvent hazir" + (f" + {resname}" if has_lig else
                                              f" (ligand grubu '{resname}' kurulamadi, analizde atlanacak)"))
    try:
        Path("probe.ndx").unlink()
    except OSError:
        pass


if __name__ == "__main__":
    main()
