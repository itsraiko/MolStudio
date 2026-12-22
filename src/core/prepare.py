"""
Protein ve ligand hazirligi: SDF/MOL2/MOL/PDB/SMILES -> PDBQT.

Neden ayri bir adim: docking motorlari PDBQT bekliyor ama kristal
yapilari ve cizim programlarindan cikan dosyalar hicbir zaman dogrudan
hazir degil. Meeko bu isin standardi, ancak tek basina kullanildiginda
iki sessiz yanlis cevap uretiyor; ikisini de bu makinede olctum:

1) Ko-kristal ligandi ve sular reseptorde KALIYOR. 6Q4G'yi dogrudan
   mk_prepare_receptor'a verdigimde cikan pdbqt'de HJK ligandinin 20
   atomu ve 642 su atomu duruyordu. Boyle bir reseptore docking yapmak
   anlamsiz: cep zaten dolu. Meeko yalnizca "HJK not in
   residue_templates" diye bir UYARI basip devam ediyor.
2) Glikanlar isi tamamen durduruyor. 3IAI'de NAG/MAN/BMA yuzunden
   "Template generation failed" ile dusuyor.

Bu yuzden meeko'dan ONCE bir temizleme adimi var: yapinin envanteri
cikariliyor, kullanici neyin kalacagini goruyor, ve temizlenmis PDB
meeko'ya oyle gidiyor. Metaller (Zn, Mg, Fe...) bilerek ayri tutuluyor:
hCA IX gibi hedeflerde Zn cebin kendisi, atilirsa docking yanlis olur.
Temizlenmis yapiyla meeko Zn'yi dogru tipliyor (+2.000, tip Zn).
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from core.tools import env_bin, list_conda_envs

LIGAND_INPUTS = (".sdf", ".mol2", ".mol", ".pdb", ".smi", ".smiles", ".txt")
RECEPTOR_INPUTS = (".pdb", ".cif", ".mmcif", ".pdbqt")

CHARGE_MODELS = ["gasteiger", "espaloma", "zero", "nagl"]

# PDB'de siklikla bulunan, protein olmayan ama atilmasi gerekmeyen
# iyonlar. Bunlar cogu zaman cebin parcasi; su ve kriyo-koruyucularla
# ayni kefeye konmamalari lazim.
METAL_IONS = {
    "ZN", "MG", "MN", "FE", "FE2", "CU", "CU1", "CO", "NI", "CA", "CD",
    "NA", "K", "CS", "RB", "SR", "BA", "HG", "PT", "AU", "AG", "MO", "W",
}
# Kristalizasyon/kriyo katkilari: neredeyse her zaman atilir.
CRYO_JUNK = {
    "HOH", "DOD", "WAT", "GOL", "EDO", "PEG", "PG4", "PGE", "1PE", "2PE",
    "MPD", "DMS", "TRS", "MES", "EPE", "ACT", "ACY", "FMT", "SO4", "PO4",
    "CL", "BR", "IOD", "NO3", "AZI", "IMD", "BME", "TLA", "CIT", "FLC",
    "P6G", "TAR", "SCN", "BCT", "OXL", "MLI", "MLA",
}
# Glikanlar: meeko bunlarda "linking fragments" diye tamamen duruyor.
GLYCANS = {
    "NAG", "NDG", "MAN", "BMA", "FUC", "FUL", "GAL", "GLA", "GLC", "BGC",
    "XYS", "XYP", "SIA", "NGA", "A2G", "RAM", "BDP", "GCU",
}


@dataclass
class HetGroup:
    """Yapidaki protein disi bir kalinti turu."""
    resname: str
    atoms: int
    copies: int
    chains: list[str] = field(default_factory=list)
    kind: str = "other"      # water | metal | glycan | junk | ligand | other

    @property
    def label(self) -> str:
        where = ",".join(sorted(set(self.chains))[:4])
        return f"{self.resname} ({self.copies}x, {self.atoms} atom, zincir {where})"


@dataclass
class Survey:
    """Bir PDB'nin envanteri: hazirliktan once ne var."""
    path: str = ""
    protein_atoms: int = 0
    chains: list[str] = field(default_factory=list)
    altloc_residues: list[str] = field(default_factory=list)
    altlocs: list[str] = field(default_factory=list)
    hydrogens: int = 0
    models: int = 0
    het: list[HetGroup] = field(default_factory=list)
    error: str = ""

    def by_kind(self, kind: str) -> list[HetGroup]:
        return [h for h in self.het if h.kind == kind]

    @property
    def waters(self) -> int:
        return sum(h.atoms for h in self.by_kind("water"))


def classify_het(resname: str) -> str:
    r = resname.strip().upper()
    if r in {"HOH", "DOD", "WAT"}:
        return "water"
    if r in METAL_IONS:
        return "metal"
    if r in GLYCANS:
        return "glycan"
    if r in CRYO_JUNK:
        return "junk"
    return "ligand"


# Standart amino asitler + yaygin varyantlari. MSE (selenometiyonin)
# protein zincirinin parcasi ama PDB'de HETATM olarak yazilir; het
# envanterinde ligand gibi gorunmemeli.
AA3 = {
    "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
    "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
    "SEC", "PYL", "ASX", "GLX", "UNK",
    "HID", "HIE", "HIP", "CYX", "CYM", "ASH", "GLH", "LYN", "MSE",
}
NUC = {"A", "C", "G", "U", "T", "DA", "DC", "DG", "DT", "DU", "I", "DI"}


def survey_pdb(path: str | Path) -> Survey:
    """
    Bir PDB/mmCIF'i okuyup envanterini cikarir. Dosyayi degistirmez.

    mmCIF icin yalnizca kaba bir sayim yapiyoruz; gercek is temizleme
    adiminda zaten PDB'ye cevrildikten sonra yapiliyor.
    """
    p = Path(path)
    s = Survey(path=str(p))
    if not p.is_file():
        s.error = f"dosya yok: {p}"
        return s

    groups: dict[str, HetGroup] = {}
    seen_res: set[tuple[str, str, str]] = set()
    alt_res: set[str] = set()
    alts: set[str] = set()
    chains: set[str] = set()
    try:
        with p.open("r", errors="replace") as fh:
            for line in fh:
                if line.startswith("MODEL"):
                    s.models += 1
                    continue
                if not line.startswith(("ATOM", "HETATM")):
                    continue
                resname = line[17:20].strip().upper()
                chain = line[21:22].strip() or "_"
                resseq = line[22:27].strip()
                altloc = line[16:17].strip()
                element = line[76:78].strip().upper()
                if altloc:
                    alts.add(altloc)
                    alt_res.add(f"{chain}:{resseq}")
                if element == "H" or (not element and line[12:16].strip()[:1] == "H"):
                    s.hydrogens += 1

                is_poly = resname in AA3 or resname in NUC
                if line.startswith("ATOM") and is_poly:
                    s.protein_atoms += 1
                    chains.add(chain)
                    continue
                if is_poly and resname == "MSE":
                    # MSE HETATM olarak yazilir ama zincire aittir.
                    s.protein_atoms += 1
                    chains.add(chain)
                    continue
                if is_poly:
                    # HETATM ama standart kalinti: yine de zincirin parcasi.
                    s.protein_atoms += 1
                    chains.add(chain)
                    continue

                g = groups.get(resname)
                if g is None:
                    g = HetGroup(resname=resname, atoms=0, copies=0,
                                 kind=classify_het(resname))
                    groups[resname] = g
                g.atoms += 1
                key = (resname, chain, resseq)
                if key not in seen_res:
                    seen_res.add(key)
                    g.copies += 1
                    g.chains.append(chain)
    except OSError as exc:
        s.error = str(exc)
        return s

    s.chains = sorted(chains)
    s.altlocs = sorted(alts)
    s.altloc_residues = sorted(alt_res)
    # Once gercek ligand adaylari, sonra metaller, sonra gerisi.
    order = {"ligand": 0, "metal": 1, "glycan": 2, "junk": 3, "water": 4}
    s.het = sorted(groups.values(),
                   key=lambda h: (order.get(h.kind, 5), -h.atoms))
    return s


def suggested_keep(s: Survey) -> set[str]:
    """
    Varsayilan olarak KALACAK het kalintilari.

    Metaller kalir (cogu zaman cebin kendisi), gerisi gider. Ligand
    adaylari da gider: reseptor hazirlarken ko-kristal ligandi tutmak
    cebi kapatir. Kullanici bunu tek tek degistirebiliyor.
    """
    return {h.resname for h in s.het if h.kind == "metal"}


# --------------------------------------------------------------- temizlik --

def clean_pdb(src: str | Path, dst: str | Path, *, keep_het: set[str],
              keep_chains: set[str] | None = None, altloc: str = "A",
              first_model_only: bool = True,
              drop_hydrogens: bool = False) -> dict:
    """
    Yapidan istenmeyenleri cikarip temiz bir PDB yazar.

    keep_het: KALACAK het kalinti adlari (buyuk harf). Listede olmayan
    her HETATM atiliyor. Protein/nukleik zincirler her zaman kaliyor.

    altloc: tutulacak alternatif konum harfi. Bos birakilirsa altloc'lu
    atomlarin hepsi kaliyor -- meeko bunu reddeder, o yuzden varsayilan
    'A'. Dondurulen sozlukte ne atildigi yaziyor; arayuz bunu gosteriyor
    ki "temizledim" demek yerine neyin gittigi gorulsun.
    """
    src_p, dst_p = Path(src), Path(dst)
    keep_het = {r.upper() for r in keep_het}
    dropped: dict[str, int] = {}
    kept_atoms = 0
    model = 0
    dst_p.parent.mkdir(parents=True, exist_ok=True)

    with src_p.open("r", errors="replace") as fh, dst_p.open("w") as out:
        for line in fh:
            if line.startswith("MODEL"):
                model += 1
                continue
            if line.startswith("ENDMDL"):
                continue
            if line.startswith(("ATOM", "HETATM")):
                if first_model_only and model > 1:
                    continue
                resname = line[17:20].strip().upper()
                chain = line[21:22].strip() or "_"
                altl = line[16:17].strip()
                element = line[76:78].strip().upper()
                is_poly = resname in AA3 or resname in NUC

                if altloc and altl and altl.upper() != altloc.upper():
                    dropped["altloc " + altl] = dropped.get("altloc " + altl, 0) + 1
                    continue
                if keep_chains and chain not in keep_chains:
                    dropped["zincir " + chain] = dropped.get("zincir " + chain, 0) + 1
                    continue
                if not is_poly and resname not in keep_het:
                    dropped[resname] = dropped.get(resname, 0) + 1
                    continue
                if drop_hydrogens and (element == "H" or element == "D"):
                    dropped["H"] = dropped.get("H", 0) + 1
                    continue
                if altl:
                    # Tutulan altloc'un harfini siliyoruz; birakirsak
                    # meeko yine "residues with alternate location" diyor.
                    line = line[:16] + " " + line[17:]
                kept_atoms += 1
                out.write(line)
                continue
            if line.startswith(("TER", "SSBOND", "LINK", "CRYST1")):
                out.write(line)
        out.write("END\n")

    return {"out": str(dst_p), "kept_atoms": kept_atoms, "dropped": dropped}


# ----------------------------------------------------------------- meeko --

MEEKO_ENVS = ("molstudio-prep", "molenv", "molstudio-amber")


def _find_in_envs(tool: str, preferred: str = "") -> str:
    """Bir meeko aracini once acik yolda, sonra PATH ve conda ortamlarinda arar."""
    import shutil
    if preferred:
        p = Path(preferred).expanduser()
        if p.is_file():
            return str(p)
        if p.is_dir() and (p / "bin" / tool).is_file():
            return str(p / "bin" / tool)
    found = shutil.which(tool)
    if found:
        return found
    seen = list(MEEKO_ENVS) + [e for e in list_conda_envs()
                               if e not in MEEKO_ENVS]
    for env in seen:
        path = env_bin(env, tool)
        if path:
            return path
    return ""


def find_mk_ligand(preferred: str = "") -> str:
    return _find_in_envs("mk_prepare_ligand.py", preferred)


def find_mk_receptor(preferred: str = "") -> str:
    return _find_in_envs("mk_prepare_receptor.py", preferred)


def find_scrub(preferred: str = "") -> str:
    return _find_in_envs("scrub.py", preferred)


def meeko_version(mk_bin: str) -> str:
    """mk_prepare_ligand.py'nin yaninda duran python'dan meeko surumu."""
    if not mk_bin:
        return ""
    from core.tools import _run_capture
    py = Path(mk_bin).with_name("python")
    if not py.is_file():
        py = Path(mk_bin).with_name("python3")
    if not py.is_file():
        return ""
    out = _run_capture([str(py), "-c",
                        "import meeko;print(meeko.__version__)"])
    return out.strip().splitlines()[0] if out.strip() else ""


def build_ligand_script(*, inputs: list[Path], out_dir: Path,
                        mk_bin: str, scrub_bin: str = "",
                        protonate: bool = True, ph: float = 7.4,
                        charge_model: str = "gasteiger",
                        rigid_macrocycles: bool = False,
                        add_hydrate: bool = False,
                        obabel_bin: str = "") -> str:
    """
    Ligandlari PDBQT'ye ceviren is scripti.

    SMILES ve 2B girdiler once scrub.py'den geciyor: meeko 3B koordinat
    ve dogru protonasyon bekliyor, kendisi uretmiyor. 2B bir SDF'i
    dogrudan meeko'ya vermek "calisti" der ama butun atomlari duzlemde
    olan, docking'de anlamsiz bir pdbqt cikarir -- bu yuzden scrub
    atlanabilir degil, acikca kapatilabilir.

    Her girdi KENDI alt dizinine yaziliyor, sonra duz ligand dizinine
    tasiniyor. Dogrudan tek dizine yazdirmak sessiz veri kaybi
    uretiyordu: meeko cikti adini molekulun ADINDAN turetiyor, iki
    girdide ayni ad gecince ikincisi birincisini eziyor ve script
    "dusen girdi: 0" diyerek basariyla bitiyordu. Olctum: 3 girdiden
    2 dosya cikti ve hicbir uyari yoktu. Artik cakisma ad sonuna girdi
    adi eklenerek cozuluyor ve raporlaniyor.
    """
    q = shlex.quote
    lines = [
        "set -u",
        f'echo "### Ligand hazırlığı ({len(inputs)} girdi)"',
        f"mkdir -p {q(str(out_dir))}",
        f"cd {q(str(out_dir))}",
        "",
        f"MK={q(mk_bin)}",
        f"SCRUB={q(scrub_bin)}" if scrub_bin else "SCRUB=",
        f"OBABEL={q(obabel_bin)}" if obabel_bin else "OBABEL=",
        "fail=0; written=0; clashes=0",
        "work=$(mktemp -d ./_prep_XXXXXX) || exit 1",
        # EXIT trap'i KURMUYORUZ: isi saran kabuk durumu bir EXIT trap'i
        # ile bildiriyor ve bash'te tek bir EXIT trap'i olabiliyor.
        # Burada kurmak onunkini eziyordu; is bitiyor ama 'status'
        # RUNNING kaliyor ve surec kaybolunca BASARISIZ gorunuyordu.
        # Olctum: 5 pdbqt yazildi, log tamam, status RUNNING.
        "",
        "# Bir girdinin ciktilarini duz dizine tasir; ad cakisirsa",
        "# ezmek yerine girdi adini ekler ve soyler.",
        "flatten() {",
        '  local sub="$1" tag="$2" f base',
        '  for f in "$sub"/*.pdbqt; do',
        '    [ -e "$f" ] || continue',
        '    base=$(basename "$f")',
        '    if [ -e "./$base" ]; then',
        '      base="${base%.pdbqt}__${tag}.pdbqt"',
        '      clashes=$((clashes+1))',
        '      echo "AD ÇAKIŞMASI: $(basename "$f") zaten var -> $base"',
        '    fi',
        '    mv "$f" "./$base" && written=$((written+1))',
        '  done',
        "}",
        "",
    ]

    for idx, src in enumerate(inputs):
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", src.stem) or f"in{idx}"
        tag = f"{stem}"
        sub = f"$work/{idx}"
        prepared = f"$work/{idx}_scrubbed.sdf"
        conv = f"$work/{idx}_conv.sdf"
        ext = src.suffix.lower()
        lines += [f'echo; echo "--- {src.name} ---"', f'mkdir -p {sub}']

        if ext in (".smi", ".smiles", ".txt"):
            if not scrub_bin:
                lines += [
                    'echo "ATLANDI: SMILES girdisi için scrub.py gerekiyor '
                    '(3B koordinat ve protonasyon üretir)."',
                    "fail=$((fail+1))",
                ]
                continue
            lines += [
                f'if ! "$SCRUB" {q(str(src))} -o {prepared} --ph {ph}; then',
                '  echo "scrub düştü"; fail=$((fail+1));',
                "else",
            ]
            feed, indent = prepared, "  "
        elif ext == ".mol2":
            # Meeko mol2'yi RDKit uzerinden okuyamiyor; once sdf'e.
            if not obabel_bin:
                lines += [
                    'echo "ATLANDI: .mol2 için Open Babel gerekiyor."',
                    "fail=$((fail+1))",
                ]
                continue
            lines += [
                f'if ! "$OBABEL" -imol2 {q(str(src))} -osdf -O {conv}; then',
                '  echo "obabel düştü"; fail=$((fail+1));',
                "else",
            ]
            feed, indent = conv, "  "
            if protonate and scrub_bin:
                lines += [
                    f'  if ! "$SCRUB" {feed} -o {prepared} --ph {ph}; then',
                    '    echo "scrub düştü"; fail=$((fail+1));',
                    "  else",
                ]
                feed, indent = prepared, "    "
        else:
            if protonate and scrub_bin:
                lines += [
                    f'if ! "$SCRUB" {q(str(src))} -o {prepared} --ph {ph}; then',
                    '  echo "scrub düştü"; fail=$((fail+1));',
                    "else",
                ]
                feed, indent = prepared, "  "
            else:
                lines += ["if true; then"]
                feed, indent = q(str(src)), "  "

        mk = ['"$MK"', "-i", feed, "--multimol_outdir", sub]
        if charge_model and charge_model != "gasteiger":
            mk += ["--charge_model", q(charge_model)]
        if rigid_macrocycles:
            mk += ["--rigid_macrocycles"]
        if add_hydrate:
            mk += ["-w"]
        lines += [
            indent + "if ! " + " ".join(mk) + "; then",
            indent + '  echo "meeko düştü"; fail=$((fail+1));',
            indent + "else",
            indent + f'  flatten {sub} {q(tag)}',
            indent + "fi",
        ]
        # acilan her 'if' icin bir 'fi'
        lines += [" " * (len(indent) - 2) + "fi" for _ in range(len(indent) // 2)]

    lines += [
        "",
        'echo; echo "========================================"',
        'echo "PDBQT yazılan : $written"',
        'echo "düşen girdi   : $fail"',
        '[ "$clashes" -eq 0 ] || echo "ad çakışması  : $clashes '
        '(girdi adı eklenerek korundu)"',
        'rm -rf "$work"',
        '[ "$written" -gt 0 ] || { echo "HİÇBİR ligand hazırlanamadı."; exit 1; }',
        'exit 0',
    ]
    return "\n".join(lines)


def build_receptor_script(*, clean_pdb_path: Path, out_dir: Path,
                          mk_bin: str, basename: str = "receptor",
                          default_altloc: str = "A",
                          box_enveloping: str = "", padding: float = 5.0,
                          box_center: tuple[float, float, float] | None = None,
                          box_size: tuple[float, float, float] | None = None,
                          allow_bad_res: bool = False,
                          delete_residues: str = "",
                          flexres: str = "",
                          write_gpf: bool = False) -> str:
    """
    Temizlenmis PDB'den reseptor PDBQT'si ureten is scripti.

    Kutu her zaman veriliyor: meeko kutu olmadan gpf yazamiyor ve
    --box_enveloping ile referans liganddan kutu cikarmak, kullanicinin
    merkezi elle girmesinden daha dogru oluyor.
    """
    q = shlex.quote
    cmd = [q(mk_bin), "--read_pdb", q(str(clean_pdb_path)),
           "-o", q(basename), "-p", "-j"]
    if default_altloc:
        cmd += ["--default_altloc", q(default_altloc)]
    if box_enveloping:
        cmd += ["--box_enveloping", q(box_enveloping),
                "--padding", str(padding)]
    elif box_center and box_size:
        cmd += ["--box_center", *(str(c) for c in box_center),
                "--box_size", *(str(s) for s in box_size)]
    if allow_bad_res:
        cmd += ["-a"]
    if delete_residues:
        cmd += ["-d", q(delete_residues)]
    if flexres:
        cmd += ["-f", q(flexres)]
    if write_gpf:
        cmd += ["-g"]

    return "\n".join([
        "set -u",
        'echo "### Reseptör hazırlığı"',
        f"mkdir -p {q(str(out_dir))}",
        f"cd {q(str(out_dir))}",
        "",
        " ".join(cmd),
        'rc=$?',
        ('[ $rc -eq 0 ] || { echo; echo "meeko düştü (çıkış $rc). '
         'Yukarıdaki teşhisi okuyun: eksik atom, şablon dışı kalıntı ya '
         'da altloc sorunu olabilir."; exit $rc; }'),
        "",
        f'out={q(basename + ".pdbqt")}',
        '[ -f "$out" ] || out=$(ls -1 *_rigid.pdbqt 2>/dev/null | head -1)',
        '[ -n "${out:-}" ] && [ -f "$out" ] || { echo "PDBQT yazılmadı."; exit 1; }',
        'echo; echo "========================================"',
        'echo "reseptör : $out"',
        'echo "atom     : $(grep -c \'^ATOM\\|^HETATM\' "$out")"',
        '# Doğrulama: cebi kapatacak bir şey kaldı mı?',
        'junk=$(grep \'^ATOM\\|^HETATM\' "$out" | cut -c18-20 | sort -u '
        '| grep -E \'^(HOH|DOD|WAT)$\' | tr -d " " | tr "\\n" " ")',
        '[ -z "$junk" ] || echo "UYARI: pdbqt içinde hâlâ su var: $junk"',
        'exit 0',
    ])
