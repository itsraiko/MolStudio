"""
Protein-ligand MD kurulumu ve kosusu (GROMACS + acpype).

Akis: ligand pozu -> acpype (GAFF2/AM1-BCC) -> pdb2gmx (protein) ->
topoloji birlestirme -> kutu/cozucu/iyon -> EM -> NVT -> NPT -> uretim ->
analiz (RMSD, RMSF, Rg, H-bag, ligand RMSD, son kare).

Burada dikkat edilen uc sey:

  * Kompleks koordinati, protein .gro'sunun sonuna ligandin satirlarini
    ekleyerek kuruluyor. Sira onemli: [ molecules ] bolumundeki sira ile
    koordinat dosyasindaki sira birebir ayni olmali, yoksa grompp sistemi
    sessizce yanlis kurar.
  * Sicaklik banyolari icin 'Solute' (protein + ligand + varsa metaller) ve
    'Solvent' gruplari bir index dosyasiyla uretiliyor. Tek banyoda
    cozucu ile cozuneni birlikte baglamak kucuk cozunenlerde sicak-soguk
    ayrisma uretir.
  * Metal iyonlari: pdb2gmx bunlari bagsiz iyon olarak kurar. Acik cozucu
    MD'de bu dogru davranir (Zn-ligand mesafesi 100 ns boyunca ~2 A'da
    kalir); asil risk kisitsiz minimizasyonda mesafenin kapanmasidir, o
    yuzden dengelemede metaller de POSRES grubuna giriyor.
"""
from __future__ import annotations

import shlex
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
MDP_DIR = ASSETS / "mdp"
SCRIPTS = ASSETS / "scripts"
MERGE_TOPOLOGY = SCRIPTS / "merge_topology.py"
MAKE_INDEX = SCRIPTS / "make_index.py"
SET_RESNAME = SCRIPTS / "set_mol2_resname.py"
PREP_RECEPTOR = SCRIPTS / "prep_receptor_amber.py"

# Kuvvet alani listesi artik sabit degil: kurulu GROMACS'in top/ dizini
# okunuyor (asagida force_fields()). Bu liste yalnizca dizin okunamazsa
# kullanilan yedek. GROMACS 2026 ff19SB'yi amber19sb.ff adiyla ve OPC /
# OPC3 su modelleriyle birlikte getiriyor.
FALLBACK_FORCE_FIELDS = [
    "amber19sb",
    "amber14sb",
    "amber99sb-ildn",
    "amber99sb",
    "amber03",
    "charmm27",
]

FALLBACK_WATER_MODELS = ["tip3p", "spce", "tip4p"]

# Varsayilan: ff19SB + OPC. ff19SB'nin torsiyonlari OPC cozucusu icinde
# turetildi ve GROMACS'in kendi forcefield.doc'u ikisini birlikte
# "recommended" diye isaretliyor; baska bir su modeliyle kullanmak
# parametrizasyonun disina cikmak demek.
DEFAULT_FORCE_FIELD = "amber19sb"
DEFAULT_WATER = "opc"

# Kuvvet alaninin OLCULDUGU su modeli. Panel bundan sapmada uyari veriyor.
FF_NATIVE_WATER = {
    "amber19sb": "opc",
    "amber14sb": "tip3p",
    "amber99sb-ildn": "tip3p",
    "amber99sb": "tip3p",
    "amber03": "tip3p",
    "charmm27": "tip3p",
}

# 'gmx solvate -cs' icin onceden dengelenmis kutu. Secim su modelinin
# SITE SAYISINA gore yapilmali: 4 bolgeli bir modeli 3 bolgeli spc216 ile
# cozmek her molekulde bir atom eksik birakir ve grompp "atom name ...
# does not match" diye duser. Sanal bolgenin (MW) baslangic konumu onemli
# degil, mdrun her adimda yeniden hesapliyor; OW-HW mesafesindeki kucuk
# fark ise ilk SETTLE uygulamasinda kapaniyor.
SOLVENT_BOX = {
    "tip3p": "spc216.gro",
    "spc": "spc216.gro",
    "spce": "spc216.gro",
    "opc3": "spc216.gro",
    "tip4p": "tip4p.gro",
    "tip4pew": "tip4p.gro",
    "opc": "tip4p.gro",
    "tip5p": "tip5p.gro",
}


def gromacs_top_dir(gmx: str) -> Path | None:
    """Kurulu GROMACS'in top/ dizini ('gmx --version' icindeki Data prefix)."""
    import subprocess
    try:
        out = subprocess.run([gmx, "--version"], capture_output=True, text=True,
                             timeout=30).stdout
    except Exception:
        return None
    for line in out.splitlines():
        if line.lower().startswith("data prefix:"):
            top = Path(line.split(":", 1)[1].strip()) / "share" / "gromacs" / "top"
            return top if top.is_dir() else None
    return None


def force_fields(gmx: str) -> list[str]:
    """Kurulu GROMACS'in tanidigi kuvvet alanlari (dizin adlari, .ff'siz)."""
    top = gromacs_top_dir(gmx)
    if top is None:
        return list(FALLBACK_FORCE_FIELDS)
    found = sorted(d.name[:-3] for d in top.glob("*.ff") if d.is_dir())
    if not found:
        return list(FALLBACK_FORCE_FIELDS)
    # Amber protein alanlarini one al, gerisini alfabetik birak.
    pref = [f for f in FALLBACK_FORCE_FIELDS if f in found]
    return pref + [f for f in found if f not in pref]


def water_models(gmx: str, force_field: str) -> list[str]:
    """
    Secili kuvvet alaninin watermodels.dat'inda yazan su modelleri.

    Liste kuvvet alanina gore degisiyor: amber19sb.ff opc/opc3/tip4pew
    tasiyor, amber99sb-ildn.ff tasimiyor. Sabit bir liste gostermek
    pdb2gmx'i "Water model ... not found" ile dusuren bir secim sunar.
    """
    top = gromacs_top_dir(gmx)
    if top is not None:
        dat = top / f"{force_field}.ff" / "watermodels.dat"
        if dat.is_file():
            out = []
            for line in dat.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith(";"):
                    out.append(line.split()[0])
            if out:
                return out
    return list(FALLBACK_WATER_MODELS)


# Geriye donuk adlar (eski cagrilar kirilmasin diye).
FORCE_FIELDS = FALLBACK_FORCE_FIELDS
WATER_MODELS = FALLBACK_WATER_MODELS


def render_mdp(
    *,
    out_dir: Path,
    temp: float = 300.0,
    dt: float = 0.002,
    nvt_ps: float = 200.0,
    npt_ps: float = 500.0,
    md_ns: float = 20.0,
    xtc_ps: float = 10.0,
    tc_grps: str = "Solute Solvent",
    xtc_grps: str = "System",
) -> None:
    """
    xtc_grps neden 'System': yalnizca cozuneni yazmak diski tasarruf
    ettiriyor ama sonraki butun analizleri kiriyor. GROMACS araclari
    trajektoriyi .tpr ile atom SAYISINA gore esliyor; cozunen-alti bir
    xtc ile 'trjconv -center' "Select group for centering" diye durup
    hicbir sey uretmiyor. Butun sistemi yazip analiz icin cozuneni
    trjconv ile ayirmak, standart ve kirilmayan yol.
    """
    """Sablonlari somut adim sayilarina cevirip is dizinine yaz."""
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = lambda ps: int(round(ps / dt))     # noqa: E731
    subs = {
        "{{DT}}": f"{dt}",
        "{{TEMP}}": f"{temp:g}",
        "{{NVT_STEPS}}": str(steps(nvt_ps)),
        "{{NPT_STEPS}}": str(steps(npt_ps)),
        "{{MD_STEPS}}": str(steps(md_ns * 1000.0)),
        "{{MD_NS}}": f"{md_ns:g}",
        "{{NSTXOUT}}": str(max(1, steps(xtc_ps))),
        "{{TC_GRPS}}": tc_grps,
        "{{XTC_GRPS}}": xtc_grps,
    }
    for src in sorted(MDP_DIR.glob("*.mdp")):
        text = src.read_text()
        for k, v in subs.items():
            text = text.replace(k, v)
        (out_dir / src.name).write_text(text)


def build_script(
    *,
    job_dir: Path,
    gmx: str,
    acpype: str,
    receptor_pdb: str,
    ligand_pose: str,
    obabel: str = "obabel",
    ligand_charge: int | None = None,
    resname: str = "LIG",
    force_field: str = DEFAULT_FORCE_FIELD,
    water: str = DEFAULT_WATER,
    box_dist: float = 1.0,
    box_type: str = "dodecahedron",
    salt_conc: float = 0.15,
    md_ns: float = 20.0,
    nvt_ps: float = 200.0,
    npt_ps: float = 500.0,
    temp: float = 300.0,
    ntomp: int = 8,
    gpu: bool = True,
    gpu_id: int = 0,
    metals: str = "ZN,CU,MG,FE,MN,NI,CO",
    prep_only: bool = False,
) -> str:
    """MD isinin run.sh govdesi."""
    q = shlex.quote
    gmx_q = q(gmx)
    lig_src = Path(ligand_pose).expanduser()

    lines: list[str] = []
    add = lines.append

    add(f'JOBDIR={q(str(job_dir))}')
    add('cd "$JOBDIR"')
    add('export GMX_MAXBACKUP=-1')
    add(f'export CUDA_VISIBLE_DEVICES={int(gpu_id)}')
    if gpu:
        # -update gpu yalnizca uretimde: kisitli (POSRES) asamalarda
        # desteklenmiyor ve mdrun orada sessizce CPU'ya duser.
        add(f'GPUFLAGS="-nb gpu -pme gpu -bonded gpu -ntmpi 1 -ntomp {int(ntomp)}"')
    else:
        add(f'GPUFLAGS="-ntmpi 1 -ntomp {int(ntomp)}"')
    add(f'{gmx_q} --version | grep -i "GROMACS version" || true')
    # acpype'i mutlak yolla cagirmak yetmiyor: kendisi antechamber, sqm ve
    # obabel'i PATH'ten ariyor. Mutlak yolla cagrilan bir conda ikilisinin
    # kendi ortaminin bin/'i PATH'te olmadigi icin "Missing OBABEL" ile
    # duser -- hem de ligand mol2 olsa bile. O yuzden ikisinin de dizinini
    # one aliyoruz.
    acp_bin = str(Path(acpype).expanduser().parent)
    add(f'export PATH={q(acp_bin)}:"$PATH"')
    if obabel and Path(obabel).expanduser().parent != Path(acp_bin):
        add(f'export PATH={q(str(Path(obabel).expanduser().parent))}:"$PATH"')
    add('for t in antechamber obabel; do')
    add('  command -v "$t" >/dev/null || echo "UYARI: $t PATH\'te yok; acpype duşebilir"')
    add('done')
    add("")

    add("### 1) ligand: poz -> mol2 -> GAFF2 topolojisi")
    add('mkdir -p lig')
    # acpype'a her zaman mol2 veriyoruz. SDF/PDB/PDBQT'yi acpype'in kendisi de
    # cevirebilir ama bunu obabel'e devrederek yapiyor ve hata mesaji
    # ("Missing OBABEL") cevrimden degil parametrizasyondan geliyormus gibi
    # gorunuyor. Cevrimi burada yapmak hatayi da dogru yere koyuyor.
    if lig_src.suffix.lower() == ".mol2":
        add(f'cp -f {q(str(lig_src))} lig/{resname}.mol2')
    else:
        fmt = {".pdbqt": "pdbqt", ".pdb": "pdb", ".sdf": "sdf",
               ".mol": "mol", ".mdl": "mdl"}.get(lig_src.suffix.lower(), "")
        in_flag = f"-i{fmt} " if fmt else ""
        add(f'if [ ! -s lig/{resname}.mol2 ]; then')
        add(f'  {q(obabel)} {in_flag}{q(str(lig_src))} -omol2 -O lig/{resname}.mol2 '
            f'>> obabel.log 2>&1 || {{ echo "ligand mol2\'ye cevrilemedi -- bkz. obabel.log"; exit 1; }}')
        add("fi")
    add(f'[ -s lig/{resname}.mol2 ] || {{ echo "ligand mol2 uretilemedi"; exit 1; }}')
    # Residu adini simdi sabitle: acpype'in -b bayragi dosya ve
    # [ moleculetype ] adini belirliyor ama residu adini birakiyor (obabel
    # cogu zaman UNL yaziyor). Uyusmazlik grompp'u durdurmuyor; sessizce
    # kaybolan sey ligand RMSD'si ve H-bag analizi oluyor.
    add(f'python3 {q(str(SET_RESNAME))} lig/{resname}.mol2 {resname}')
    lig_mol2 = f"lig/{resname}.mol2"

    if ligand_charge is None:
        # mol2'deki kismi yuklerin toplamini en yakin tam sayiya yuvarla.
        # Yuk yanlissa antechamber/sqm baska bir molekulu parametrize eder
        # ve bunu hicbir yerde soylemez.
        add("CHG=$(awk 'BEGIN{sum=0;a=0}"
            " /^@<TRIPOS>ATOM/{a=1;next}"
            " /^@<TRIPOS>/{a=0}"
            " a&&NF>=9{sum+=$NF}"
            " END{r=int(sum+0.5); if(sum<0 && sum!=int(sum)) r=int(sum-0.5); print r}'"
            f" {lig_mol2})")
    else:
        add(f'CHG={int(ligand_charge)}')
    add('echo "ligand net yuku: $CHG"')
    add(f'if [ ! -s lig/{resname}.acpype/{resname}_GMX.itp ]; then')
    add(f'  (cd lig && {q(acpype)} -i {q(Path(lig_mol2).name)} -b {resname} -n "$CHG" '
        f'-a gaff2 -c bcc >> ../acpype.log 2>&1) \\')
    add('    || { echo "acpype basarisiz -- bkz. acpype.log"; exit 1; }')
    add("fi")
    add(f'[ -s lig/{resname}.acpype/{resname}_GMX.itp ] || '
        f'{{ echo "acpype itp uretmedi"; exit 1; }}')
    add(f'cp -f lig/{resname}.acpype/{resname}_GMX.itp .')
    add(f'cp -f lig/{resname}.acpype/{resname}_GMX.gro lig_only.gro')
    add("")

    add("### 2) protein: tleap/pdb2gmx oncesi temizlik + pdb2gmx")
    add(f'python3 {q(str(PREP_RECEPTOR))} {q(str(Path(receptor_pdb).expanduser()))} '
        f'receptor_clean --metals={q(metals)} || true')
    add('REC=receptor_clean.pdb; [ -s "$REC" ] || REC=' + q(str(Path(receptor_pdb).expanduser())))
    add(f'if [ ! -s protein.gro ]; then')
    add(f'  {gmx_q} pdb2gmx -f "$REC" -o protein.gro -p topol.top -i posre.itp \\')
    add(f'    -ff {q(force_field)} -water {q(water)} -ignh >> pdb2gmx.log 2>&1 \\')
    add('    || { echo "pdb2gmx basarisiz -- bkz. pdb2gmx.log (cogu zaman tanimsiz'
        ' residu ya da eksik atom)"; exit 1; }')
    add("fi")
    add("")

    add("### 3) kompleks koordinati: protein + ligand")
    # .gro bicimi sutun sabitli: satir sayisi 2. satirda, kutu vektoru son
    # satirda. Ikisini elle birlestirmek obabel/editconf'tan daha guvenli,
    # cunku atom sirasini degistirmiyor.
    add('python3 - <<\'PYEOF\'')
    add('import pathlib')
    add('prot = pathlib.Path("protein.gro").read_text().splitlines()')
    add('lig  = pathlib.Path("lig_only.gro").read_text().splitlines()')
    add('np_, nl = int(prot[1]), int(lig[1])')
    add('body = prot[2:2+np_] + lig[2:2+nl]')
    add('out = [prot[0].strip() + " + ligand", f"{np_+nl:5d}"] + body + [prot[2+np_]]')
    add('pathlib.Path("complex.gro").write_text("\\n".join(out) + "\\n")')
    add('print(f"kompleks: {np_} protein + {nl} ligand = {np_+nl} atom")')
    add('PYEOF')
    add('[ -s complex.gro ] || { echo "kompleks kurulamadi"; exit 1; }')
    add("")

    add("### 4) topolojiyi birlestir")
    add(f'python3 {q(str(MERGE_TOPOLOGY))} topol.top {resname}_GMX.itp --resname={resname} '
        f'|| {{ echo "topoloji birlestirilemedi"; exit 1; }}')
    # Cozuculemeden ONCEKI topolojiyi sakla. 'gmx solvate' ve 'genion'
    # topol.top'a satir EKLIYOR; script yeniden kosarsa ikinci kez cozucu
    # eklenir ve topoloji koordinat dosyasinin iki katina cikar
    # ("number of coordinates ... does not match topology"). Bu yuzden
    # cozucu adimi her zaman bu temiz kopyadan baslar.
    add('[ -s topol.merged.top ] || cp -f topol.top topol.merged.top')
    add("")

    # -maxwarn 1: tek bir uyari (coğu zaman "System has non-zero total
    # charge", genion'dan once beklenen) gecsin, fazlasi gecmesin. Daha
    # yuksek bir deger atom adi uyusmazliklarini da yutuyor ve grompp
    # tamamen yanlis bir sistemi kurup kosuyor.
    add("### 5) kutu, cozucu, iyonlar")
    add('if [ -s solv_ions.gro ]; then')
    add('  echo "cozucu/iyon adimi zaten bitmis, atlaniyor"')
    add("else")
    add('cp -f topol.merged.top topol.top')
    add(f'{gmx_q} editconf -f complex.gro -o boxed.gro -c -d {box_dist} -bt {q(box_type)} '
        '>> setup.log 2>&1')
    # Bilinmeyen bir su modeli icin spc216'ya dusmek 4 bolgeli bir modelde
    # sessizce yanlis sistem kurar; o yuzden duruyoruz.
    if water not in SOLVENT_BOX:
        raise ValueError(
            f"'{water}' icin onceden dengelenmis kutu bilinmiyor. "
            f"Bilinenler: {', '.join(sorted(SOLVENT_BOX))}"
        )
    water_box = SOLVENT_BOX[water]
    add(f'{gmx_q} solvate -cp boxed.gro -cs {water_box} -o solv.gro -p topol.top >> setup.log 2>&1')
    add(f'{gmx_q} grompp -f ions.mdp -c solv.gro -p topol.top -o ions.tpr -maxwarn 1 '
        '>> setup.log 2>&1')
    add(f'echo SOL | {gmx_q} genion -s ions.tpr -o solv_ions.gro -p topol.top '
        f'-pname NA -nname CL -neutral -conc {salt_conc} >> setup.log 2>&1')
    add("fi")
    add('[ -s solv_ions.gro ] || { echo "cozucu/iyon adimi dustu -- bkz. setup.log"; exit 1; }')
    add("")

    add("### 6) sicaklik banyolari icin index (Solute / Solvent)")
    add(f'python3 {q(str(MAKE_INDEX))} {gmx_q} solv_ions.gro index.ndx {resname} '
        f'|| {{ echo "index kurulamadi -- bkz. make_ndx.log"; exit 1; }}')
    add("")

    if prep_only:
        add("### yalnizca hazirlik istendi: burada duruluyor")
        add('echo "sistem hazir: solv_ions.gro + topol.top + index.ndx"')
        add("exit 0")
        return "\n".join(lines)

    add("### 7) enerji minimizasyonu")
    add(f'if [ ! -s em.gro ]; then')
    add(f'  {gmx_q} grompp -f em.mdp -c solv_ions.gro -r solv_ions.gro -p topol.top '
        '-n index.ndx -o em.tpr -maxwarn 1 >> grompp.log 2>&1 \\')
    add('    || { echo "grompp em dustu -- bkz. grompp.log"; exit 1; }')
    add(f'  {gmx_q} mdrun -deffnm em -ntmpi 1 -ntomp {int(ntomp)}'
        + (' -nb gpu' if gpu else '') + ' >> md.log 2>&1')
    add("fi")
    add('[ -s em.gro ] || { echo "EM dustu -- bkz. em.log"; exit 1; }')
    add(f'echo Potential | {gmx_q} energy -f em.edr -o em_potential.xvg >> analysis.log 2>&1 || true')
    add("")

    add("### 8) NVT (cozunen kisitli)")
    add('if [ ! -s nvt.gro ]; then')
    add(f'  {gmx_q} grompp -f nvt.mdp -c em.gro -r em.gro -p topol.top -n index.ndx '
        '-o nvt.tpr -maxwarn 1 >> grompp.log 2>&1 || exit 1')
    add(f'  {gmx_q} mdrun -deffnm nvt $GPUFLAGS >> md.log 2>&1')
    add("fi")
    add('[ -s nvt.gro ] || { echo "NVT dustu -- bkz. nvt.log"; exit 1; }')
    add("")

    add("### 9) NPT (cozunen kisitli, yogunluk oturur)")
    add('if [ ! -s npt.gro ]; then')
    add(f'  {gmx_q} grompp -f npt.mdp -c nvt.gro -r nvt.gro -t nvt.cpt -p topol.top '
        '-n index.ndx -o npt.tpr -maxwarn 1 >> grompp.log 2>&1 || exit 1')
    add(f'  {gmx_q} mdrun -deffnm npt $GPUFLAGS >> md.log 2>&1')
    add("fi")
    add('[ -s npt.gro ] || { echo "NPT dustu -- bkz. npt.log"; exit 1; }')
    add("")

    add(f"### 10) uretim ({md_ns:g} ns)")
    # -cpi: yarida kalan kosu kaldigi yerden devam etsin. Bu script'i
    # yeniden calistirmak uretimi bastan baslatmaz.
    add('if [ ! -s md.gro ]; then')
    add(f'  [ -s md.tpr ] || {gmx_q} grompp -f md.mdp -c npt.gro -t npt.cpt -p topol.top '
        '-n index.ndx -o md.tpr -maxwarn 1 >> grompp.log 2>&1 || exit 1')
    add(f'  {gmx_q} mdrun -deffnm md $GPUFLAGS'
        + (' -update gpu' if gpu else '') + ' -cpi md.cpt -noappend >> md.log 2>&1 \\')
    add(f'    || {gmx_q} mdrun -deffnm md $GPUFLAGS -cpi md.cpt -noappend >> md.log 2>&1')
    add("fi")
    add('ls md*.xtc >/dev/null 2>&1 || [ -s md.xtc ] || '
        '{ echo "uretim dustu -- bkz. md.log"; exit 1; }')
    add("")

    add("### 11) analiz")
    # -noappend parca parca xtc birakir; once birlestiriyoruz.
    add('if ls md.part*.xtc >/dev/null 2>&1; then')
    add(f'  {gmx_q} trjcat -f md.part*.xtc -o md_all.xtc -cat >> analysis.log 2>&1 || true')
    add('else cp -f md.xtc md_all.xtc 2>/dev/null || true; fi')
    add('[ -s md_all.xtc ] || { echo "trajektori yok, analiz atlandi"; exit 0; }')
    add(f'printf "Solute\\nSystem\\n" | {gmx_q} trjconv -s md.tpr -f md_all.xtc -n index.ndx '
        '-o md_nojump.xtc -pbc nojump -center >> analysis.log 2>&1 || true')
    add(f'printf "Backbone\\nBackbone\\n" | {gmx_q} rms -s md.tpr -f md_nojump.xtc '
        '-o rmsd.xvg -tu ns >> analysis.log 2>&1 || true')
    add(f'printf "C-alpha\\n" | {gmx_q} rmsf -s md.tpr -f md_nojump.xtc -o rmsf.xvg -res '
        '>> analysis.log 2>&1 || true')
    add(f'printf "Protein\\n" | {gmx_q} gyrate -s md.tpr -f md_nojump.xtc -o gyrate.xvg '
        '>> analysis.log 2>&1 || true')
    # Ligandin kendi RMSD'si: komplekse hizalayip ligandi olcmek, pozun
    # yerinde durup durmadigini soyleyen tek sayi.
    add(f'printf "Backbone\\n{resname}\\n" | {gmx_q} rms -s md.tpr -f md_nojump.xtc '
        f'-n index.ndx -o rmsd_ligand.xvg -tu ns >> analysis.log 2>&1 || true')
    # gmx hbond 2026 artik secimleri etkilesimli grup yerine -r/-t ile
    # aliyor; eski surumler ise etkilesimli soruyor. Once yeni sozdizimini
    # deniyoruz, olmazsa hbond-legacy'ye duşuyoruz.
    add(f'{gmx_q} hbond -s md.tpr -f md_nojump.xtc -n index.ndx '
        f'-r \'group "Protein"\' -t \'group "{resname}"\' '
        f'-num hbond_lig.xvg -o hbond_lig.ndx >> analysis.log 2>&1 \\')
    add(f'  || printf "Protein\\n{resname}\\n" | {gmx_q} hbond-legacy -s md.tpr '
        '-f md_nojump.xtc -n index.ndx -num hbond_lig.xvg >> analysis.log 2>&1 || true')
    # -dump trajektorinin bitis zamanini (ps) ister; asilirsa GROMACS'in
    # ne yapacagi surume gore degisiyor. Gercek bitis zamanini veriyoruz.
    add(f'printf "Solute\\nSystem\\n" | {gmx_q} trjconv -s md.tpr -f md_nojump.xtc '
        f'-n index.ndx -o md_final.pdb -dump {md_ns * 1000.0:g} >> analysis.log 2>&1 || true')
    add("")
    # Analiz adimlari '|| true' ile korunuyor: biri dusse bile geri kalani
    # ve asil trajektori elde kalsin. Ama hicbiri uretilmediyse bunu
    # soylemek gerekiyor -- yoksa kosu "bitti" gorunup eli bos birakir.
    add('echo "--- uretilen analizler ---"')
    add('nout=0')
    add('for f in rmsd.xvg rmsf.xvg gyrate.xvg rmsd_ligand.xvg hbond_lig.xvg md_final.pdb; do')
    add('  if [ -s "$f" ]; then echo "  $f"; nout=$((nout+1)); fi')
    add('done')
    add('if [ "$nout" -eq 0 ]; then')
    add('  echo "UYARI: hicbir analiz dosyasi uretilemedi -- bkz. analysis.log."')
    add('  echo "       Trajektori (md_all.xtc) ve son durum dosyalari yerinde duruyor."')
    add("fi")
    add('echo "MD bitti."')

    return "\n".join(lines)


def read_xvg(path: str | Path) -> tuple[list[float], list[float]]:
    """Bir .xvg'den (x, y) oku; yorum satirlarini atla."""
    xs: list[float] = []
    ys: list[float] = []
    p = Path(path)
    if not p.is_file():
        return xs, ys
    for line in p.read_text(errors="ignore").splitlines():
        s = line.strip()
        if not s or s[0] in "#@&":
            continue
        parts = s.split()
        if len(parts) < 2:
            continue
        try:
            xs.append(float(parts[0]))
            ys.append(float(parts[1]))
        except ValueError:
            continue
    return xs, ys
