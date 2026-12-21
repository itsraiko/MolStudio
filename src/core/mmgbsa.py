"""
MM-GBSA yeniden skorlama: docking pozu -> dG.

Hat, bu makinede calistigi dogrulanmis olan mmgbsa_workflow.bash'i oldugu
gibi kullaniyor (antechamber/gaff2 -> tleap/ff14SB -> sander belly-min ->
MMPBSA.py igb=2, 0.15 M, tek frame). Buradaki is o script'i cagirmak degil,
cagirmadan once onun varsaydigi iki seyi gercekten hazirlamak:

  1. Ligand .mol2 olmali. Docking pozu .pdbqt; OpenBabel ile ceviriyoruz.
     mol2'deki kismi yukler oldugu gibi tasiniyor, cunku script net yuku
     o sutunun toplamindan okuyor -- yuk yanlissa antechamber sessizce
     baska bir molekulu parametrize eder.
  2. Reseptor tleap'e hazir olmali: disulfidler CYX, metal koordine eden
     histidinler HID/HIE. tleap bunlari PDB'den cikaramaz; bkz.
     assets/scripts/prep_receptor_amber.py.

Paralellik: her ligand kendi alt dizinine cd ediyor. Bu sart, cunku
antechamber scratch dosyalarini (ANTECHAMBER_*.AC, ATOMTYPE.INF) calisma
dizinine sabit adlarla yaziyor; ayni dizinden paralel kosan iki ligand
birbirinin yuklerini aliyor ve bu hicbir yerde hata vermiyor.
"""
from __future__ import annotations

import shlex
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "scripts"
WORKFLOW = ASSETS / "mmgbsa_workflow.bash"
PREP_RECEPTOR = ASSETS / "prep_receptor_amber.py"


def build_script(
    *,
    job_dir: Path,
    amber_env: str,
    obabel: str,
    receptor_pdb: str,
    poses: list[tuple[str, str]],      # (etiket, poz .pdbqt yolu)
    parallel: int = 4,
    keep_intermediates: bool = False,
    metals: str = "ZN,CU,MG,FE,MN,NI,CO",
) -> str:
    """
    Secilen pozlar icin MM-GBSA isinin run.sh govdesi.

    poses: GUI'deki sonuc tablosundan secilen pozlar. Etiket dosya adi
    olacagi icin burada sadeleseniyor; ayni etiketten iki tane olursa
    ikincisi numaralanıyor, yoksa biri otekinin sonucunu ezerdi.
    """
    q = shlex.quote
    lig_dir = job_dir / "poses"
    results = job_dir / "GBSA.dat"
    rec_amber = job_dir / "receptor_amber"

    lines: list[str] = []
    add = lines.append

    add(f'JOBDIR={q(str(job_dir))}')
    add(f'mkdir -p {q(str(lig_dir))} {q(str(job_dir / "min-poses"))}')
    add("")

    add("### 0) AmberTools ortami")
    env_dir = Path(amber_env) if amber_env else None
    if env_dir and (env_dir / "bin").is_dir():
        add(f'export PATH={q(str(env_dir / "bin"))}:"$PATH"')
        # MMPBSA.py acilista AMBERHOME istiyor; conda ortaminda dogru kok budur.
        add(f'export AMBERHOME={q(str(env_dir))}')
    add('for t in antechamber parmchk2 tleap sander ambpdb MMPBSA.py; do')
    add('  command -v "$t" >/dev/null || { echo "HATA: $t bulunamadi (AmberTools ortami)"; exit 127; }')
    add('done')
    add('echo "AmberTools: $(command -v tleap)"')
    add("")

    add("### 1) reseptoru tleap'e hazirla (CYX / HID / HIE)")
    add(f'python3 {q(str(PREP_RECEPTOR))} {q(str(Path(receptor_pdb).expanduser()))} '
        f'{q(str(rec_amber))} --metals={q(metals)} || {{ echo "reseptor hazirlanamadi"; exit 1; }}')
    add(f'[ -s {q(str(rec_amber) + ".pdb")} ] || {{ echo "reseptor PDB uretilmedi"; exit 1; }}')
    add("")

    add("### 2) pozlari mol2'ye cevir")
    seen: dict[str, int] = {}
    for label, pose_path in poses:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label) or "lig"
        n = seen.get(safe, 0)
        seen[safe] = n + 1
        if n:
            safe = f"{safe}_{n+1}"
        dst = lig_dir / f"{safe}.mol2"
        add(f'if [ -s {q(str(dst))} ]; then echo "{safe}: mol2 var, atlaniyor"; else')
        add(f'  {q(obabel or "obabel")} -ipdbqt {q(str(Path(pose_path).expanduser()))} '
            f'-omol2 -O {q(str(dst))} >> "$JOBDIR/obabel.log" 2>&1 \\')
        add(f'    || echo "UYARI: {safe} cevrilemedi"')
        add("fi")
    add(f'nlig=$(ls -1 {q(str(lig_dir))}/*.mol2 2>/dev/null | wc -l)')
    add('echo "mol2 sayisi: $nlig"')
    add('[ "$nlig" -gt 0 ] || { echo "HATA: hicbir poz cevrilemedi"; exit 1; }')
    add("")

    add(f"### 3) MM-GBSA ({parallel} paralel)")
    add(f'export WD={q(str(job_dir))}')
    add(f'export LIGDIR={q(str(lig_dir))}')
    add(f'export POSEDIR={q(str(job_dir / "min-poses"))}')
    add(f'export RESULTS={q(str(results))}')
    add(f'export FAILED={q(str(job_dir / "GBSA.failed"))}')
    add(f'export REC={q(str(rec_amber) + ".pdb")}')
    add(f'export KEEP={1 if keep_intermediates else 0}')
    add(f'ls -1 {q(str(lig_dir))} | grep "\\.mol2$" | \\')
    add(f'  xargs -P {int(parallel)} -n 1 {q(str(WORKFLOW))}')
    add("")

    add("### 4) ozet")
    add(f'if [ -s {q(str(results))} ]; then')
    add(f'  nok=$(wc -l < {q(str(results))})')
    add('  echo "--- en iyi 20 (dG, kcal/mol) ---"')
    add(f'  sort -k2 -g {q(str(results))} | head -20')
    add('  echo "basarili: $nok / $nlig"')
    add("else")
    add('  echo "HATA: hicbir ligand icin dG uretilmedi"; exit 1')
    add("fi")
    add(f'[ -s {q(str(job_dir / "GBSA.failed"))} ] && '
        f'{{ echo "--- basarisizlar ---"; cat {q(str(job_dir / "GBSA.failed"))}; }}')
    add("exit 0")

    return "\n".join(lines)


def parse_results(dat_path: str | Path) -> list[tuple[str, float]]:
    """GBSA.dat -> [(ligand, dG)], en negatiften baslayarak."""
    rows: list[tuple[str, float]] = []
    p = Path(dat_path)
    if not p.is_file():
        return rows
    for line in p.read_text(errors="ignore").splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            rows.append((parts[0], float(parts[1])))
        except ValueError:
            continue
    rows.sort(key=lambda r: r[1])
    return rows
