"""
AlphaFold 3 girdisi, kosusu ve sonuc okumasi.

Bu makinedeki AF3 kurulumunun agirliklari var ama `public_databases` bos.
Yani AF3'un kendi veri hatti calistirilirsa is tek-sekans moduna duser ve
sonuc sessizce cope gider (hCA9 + sulfonamid icin pTM 0.46, ligand ipTM 0.06).
Ayni girdi, disaridan verilen bir ColabFold MSA'si ve elle kurulan sablonlarla
pTM 0.96 / ipTM 0.86 veriyor. Bu yuzden panelin varsayilani
"--norun_data_pipeline + ColabFold MSA"; AF3'un kendi hatti ancak veritabani
dizini gercekten doluysa secilebiliyor.

Girdi JSON'unda su dort kural pahaliya mal oluyor, cunku dordu de AF3 model
agirliklarini yukledikten SONRA patliyor:
  1. templates icindeki mmcifPath mutlak olmali (goreli yol JSON'un kendi
     dizinine gore cozulup yolu ikiye katliyor).
  2. a3m NUL byte ile bitiyorsa "Unknown residues in MSA" -- fetch_msa.py
     temizliyor, elle verilen a3m'i de temizliyoruz.
  3. unpairedMsa, pairedMsa ve templates ucu birden set edilmeli. Monomer
     icin pairedMsa "" olmali; sablon istenmiyorsa templates [].
  4. max_templates pipeline.py'de 4'e sabit; 10 sablon istemek sessizce ilk
     4'unu kullanir.
"""
from __future__ import annotations

import json
import re
import shlex
import urllib.request
from pathlib import Path

AA = "ACDEFGHIKLMNPQRSTVWY"
MAX_TEMPLATES = 4          # pipeline.py'de sabit; ustu sessizce yok sayiliyor

RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
UA = "af3-gui-client"      # genel: yerel ya da kisisel bir tanimlayici tasimaz


# ---------------------------------------------------------------- sekans ----

def read_fasta(path: str | Path) -> str:
    txt = Path(path).read_text(errors="ignore")
    return clean_sequence("".join(l for l in txt.splitlines() if not l.startswith(">")))


def clean_sequence(seq: str) -> str:
    """Bosluk/rakam at, buyut, standart disi harfleri X'e katla."""
    s = re.sub(r"[^A-Za-z]", "", seq).upper()
    return "".join(c if c in AA else "X" for c in s)


def sanitise_a3m(src: Path, dst: Path) -> int:
    """
    Elle verilen a3m'i AF3'un kabul edecegi hale getir.

    MMseqs2 ciktilari NUL byte ile bitiyor ve B/J/O/U/Z gibi harfler
    tasiyabiliyor; ikisi de AF3'u agirliklar yuklendikten sonra durduruyor.
    """
    allowed = set(AA) | set(AA.lower()) | {"X", "x", "-"}
    out, n = [], 0
    for line in src.read_text(errors="ignore").replace("\0", "").splitlines():
        if line.startswith(">"):
            out.append(line)
            n += 1
        else:
            out.append("".join(c if c in allowed else ("x" if c.islower() else "X")
                               for c in line))
    dst.write_text("\n".join(out) + "\n")
    return n


# -------------------------------------------------------------- sablonlar ----

def rcsb_sequence_hits(sequence: str, n: int = 10, identity: float = 0.3) -> list[dict]:
    """
    RCSB sekans aramasi -> build_templates.py'nin bekledigi hits.json bicimi.

    Sunucuya yalnizca protein sekansi gidiyor; yerel bir sey gitmiyor.
    """
    query = {
        "query": {
            "type": "terminal",
            "service": "sequence",
            "parameters": {
                "evalue_cutoff": 1.0,
                "identity_cutoff": identity,
                "sequence_type": "protein",
                "value": sequence,
            },
        },
        "request_options": {
            "results_content_type": ["experimental"],
            "paginate": {"start": 0, "rows": max(n * 3, 30)},
            "scoring_strategy": "sequence",
        },
        "return_type": "polymer_instance",
    }
    req = urllib.request.Request(
        RCSB_SEARCH,
        data=json.dumps(query).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())

    hits, seen = [], set()
    for item in data.get("result_set", []):
        inst = item.get("identifier", "")
        if "." not in inst:
            continue
        entry = inst.split(".")[0]
        if entry in seen:          # ayni yapidan tek zincir yeter
            continue
        seen.add(entry)
        hits.append({"instance": inst, "score": item.get("score", 0.0)})
        if len(hits) >= n:
            break
    return hits


# ------------------------------------------------------------------ girdi ----

def build_input_json(
    name: str,
    sequence: str,
    *,
    seed: int = 1,
    smiles: str = "",
    ccd_ions: list[str] | None = None,
    msa_path: str = "",
    templates: list[dict] | None = None,
    run_data_pipeline: bool = False,
) -> dict:
    """
    Tek protein zinciri (+ istege bagli ligand ve iyonlar) icin AF3 JSON'u.

    run_data_pipeline True ise MSA/sablon alanlari hic yazilmaz: AF3 kendi
    aramasini yapar. False ise ucu birden yazilir -- bu AF3'un sarti.
    """
    chain: dict = {"id": "A", "sequence": clean_sequence(sequence)}

    if not run_data_pipeline:
        if msa_path:
            chain["unpairedMsaPath"] = str(Path(msa_path).resolve())
        else:
            chain["unpairedMsa"] = ""        # bilerek tek-sekans modu
        chain["pairedMsa"] = ""              # monomer: eslenecek bir sey yok
        tpl = []
        for t in (templates or [])[:MAX_TEMPLATES]:
            tpl.append({
                "mmcifPath": str(Path(t["cif"]).resolve()),   # mutlak olmali
                "queryIndices": t["queryIndices"],
                "templateIndices": t["templateIndices"],
            })
        chain["templates"] = tpl

    sequences: list[dict] = [{"protein": chain}]
    next_id = iter("BCDEFGHIJKLMNOPQRSTUVWXYZ")
    for ion in (ccd_ions or []):
        sequences.append({"ligand": {"id": next(next_id), "ccdCodes": [ion.strip().upper()]}})
    if smiles.strip():
        sequences.append({"ligand": {"id": next(next_id), "smiles": smiles.strip()}})

    return {
        "name": name,
        "modelSeeds": [int(seed)],   # --num_seeds bunu range(seed, seed+N)'e acar
        "sequences": sequences,
        "dialect": "alphafold3",
        "version": 2,
    }


# ----------------------------------------------------------------- kosu -----

def build_script(
    *,
    af3_dir: str,
    job_dir: Path,
    name: str,
    sequence: str,
    smiles: str = "",
    ccd_ions: list[str] | None = None,
    msa_mode: str = "colabfold",      # colabfold | file | af3_pipeline | none
    msa_file: str = "",
    n_templates: int = 4,
    seeds_total: int = 5,
    batch: int = 5,
    start_seed: int = 1,
) -> str:
    """
    Isin run.sh govdesini uret.

    Tohumlar partilere bolunuyor, cunku AF3 bir kosudaki butun tohumlari
    bellekte tutup hicbir sey yazmadan sona kadar gidiyor: 50 tohumluk bir
    kosu 49'uncuda oldurulurse elde hicbir sey kalmaz. Her parti diske
    inince bir sonraki basliyor ve ranking_scores.csv'si olan parti
    atlaniyor -- yani bu script'i yeniden kosmak kaldigi yerden devam eder.
    """
    af3 = Path(af3_dir)
    py = af3 / "venv" / "bin" / "python"
    jobs_helpers = af3 / "jobs"
    q = shlex.quote

    fasta = job_dir / "query.fasta"
    a3m = job_dir / "query.a3m"
    tpl_dir = job_dir / "templates"
    out_root = job_dir / "results"

    lines: list[str] = []
    add = lines.append

    add(f'AF3={q(str(af3))}')
    add(f'PY={q(str(py))}')
    add(f'JOBDIR={q(str(job_dir))}')
    add('mkdir -p "$JOBDIR/results"')
    add("")

    add("### 1) sorgu sekansi")
    add(f"cat > {q(str(fasta))} <<'FASTA'")
    add(f">{name}")
    for i in range(0, len(clean_sequence(sequence)), 60):
        add(clean_sequence(sequence)[i:i + 60])
    add("FASTA")
    add("")

    run_pipeline = msa_mode == "af3_pipeline"

    if msa_mode == "colabfold":
        add("### 2) ColabFold MMseqs2 MSA (sunucuya yalnizca sekans gider)")
        add(f'if [ -s {q(str(a3m))} ]; then')
        add('  echo "MSA zaten var, atlaniyor"')
        add("else")
        add(f'  "$PY" {q(str(jobs_helpers / "fetch_msa.py"))} {q(str(fasta))} {q(str(a3m))} '
            f'|| {{ echo "MSA alinamadi"; exit 1; }}')
        add("fi")
        add(f'grep -c "^>" {q(str(a3m))} | sed "s/^/MSA dizi sayisi: /"')
    elif msa_mode == "file":
        # a3m'i is kuruldugunda sanitise_a3m() temizleyip query.a3m'e yazdi;
        # burada yalnizca yerinde durdugunu dogruluyoruz.
        add("### 2) elle verilen MSA (is kurulurken temizlendi)")
        add(f'[ -s {q(str(a3m))} ] || {{ echo "HATA: temizlenmis MSA yok: {a3m}"; exit 1; }}')
        add(f'grep -c "^>" {q(str(a3m))} | sed "s/^/MSA dizi sayisi: /"')
    elif run_pipeline:
        add("### 2) MSA: AF3 kendi veri hattini kosacak")
        add(f'if [ ! -d "$AF3/public_databases" ] || [ -z "$(ls -A "$AF3/public_databases" 2>/dev/null)" ]; then')
        add('  echo "HATA: public_databases bos. AF3 veri hatti tek-sekans moduna duser;"')
        add('  echo "      sonuc kullanilamaz. ColabFold MSA secenegini kullanin."; exit 1')
        add("fi")
    else:
        add("### 2) MSA yok -- tek-sekans modu (sonuc genelde kullanilamaz)")
    add("")

    use_templates = (not run_pipeline) and n_templates > 0
    if use_templates:
        add(f"### 3) PDB sablonlari (en fazla {MAX_TEMPLATES} tanesi kullanilir)")
        add(f'if [ -s {q(str(tpl_dir / "templates.json"))} ]; then')
        add('  echo "sablonlar zaten hazir, atlaniyor"')
        add("else")
        add(f'  "$PY" {q(str(jobs_helpers / "build_templates.py"))} {q(str(fasta))} '
            f'{q(str(job_dir / "hits.json"))} {q(str(tpl_dir))} {int(n_templates)} '
            f'|| echo "UYARI: sablonlar kurulamadi, sablonsuz devam ediliyor"')
        add("fi")
        add("")

    add("### 4) girdi JSON'lari")
    add(f'"$PY" {q(str(job_dir / "make_input.py"))} || {{ echo "girdi uretilemedi"; exit 1; }}')
    add("")

    add("### 5) AF3 partileri")
    add('fail=0; ok=0')
    starts = list(range(start_seed, start_seed + seeds_total, batch))
    for s in starts:
        n = min(batch, start_seed + seeds_total - s)
        out = out_root / f"s{s}"
        add(f'# --- tohum {s}..{s + n - 1} ---')
        add(f'if [ -f {q(str(out / name / f"{name}_ranking_scores.csv"))} ]; then')
        add(f'  echo "parti s{s}: zaten bitmis, atlaniyor"; ok=$((ok+1))')
        add("else")
        add(f'  echo "[$(date +%T)] parti s{s} ({n} tohum) basliyor"')
        add(f'  rm -rf {q(str(out))}; mkdir -p {q(str(out))}')
        pipeline_flag = "" if run_pipeline else " --norun_data_pipeline"
        add(f'  "$AF3/run_af3.sh" --json_path={q(str(job_dir / f"input_s{s}.json"))} '
            f'--output_dir={q(str(out))}{pipeline_flag} --num_seeds={n} '
            f'>> "$JOBDIR/af3_s{s}.log" 2>&1')
        add(f'  if [ -f {q(str(out / name / f"{name}_ranking_scores.csv"))} ]; then')
        add(f'    echo "[$(date +%T)] parti s{s} BITTI"; ok=$((ok+1))')
        add("  else")
        add(f'    echo "[$(date +%T)] parti s{s} BASARISIZ -- af3_s{s}.log"; fail=$((fail+1))')
        add("  fi")
        add("fi")
    add("")

    add("### 6) butun ornekleri topla")
    collect = jobs_helpers / "collect_cifs.py"
    add(f'if [ -f {q(str(collect))} ]; then')
    add(f'  "$PY" {q(str(collect))} {q(str(out_root))} {q(str(out_root / "all_cifs"))} || true')
    add("fi")
    add(f'ncif=$(find {q(str(out_root))} -name "*_model.cif" 2>/dev/null | grep -c . || true)')
    add('echo "ozet: $ok parti basarili, $fail basarisiz, $ncif yapi"')
    add('[ "$ok" -gt 0 ] || exit 1')

    return "\n".join(lines)


def write_input_builder(job_dir: Path, inputs: list[tuple[str, dict]]) -> None:
    """
    Girdi JSON'larini is dizinine, bir Python script'i araciligiyla yaz.

    Dogrudan JSON yazmak yerine script uretmek iki ise yariyor: sablon yolu
    gibi kosu aninda belli olan alanlar doldurulabiliyor, ve kullanici
    girdinin nasil kuruldugunu okuyabiliyor.
    """
    payload = {fname: obj for fname, obj in inputs}
    (job_dir / "input_templates.json").write_text(json.dumps(payload, indent=1))
    (job_dir / "make_input.py").write_text(
        '#!/usr/bin/env python3\n'
        '"""GUI tarafindan uretildi: sablon yollarini ekleyip girdi JSON\'larini yazar."""\n'
        "import json, pathlib\n"
        f"JOB = pathlib.Path({str(job_dir)!r})\n"
        "spec = json.loads((JOB / 'input_templates.json').read_text())\n"
        "tpl_file = JOB / 'templates' / 'templates.json'\n"
        "tpls = []\n"
        "if tpl_file.exists():\n"
        "    for t in json.loads(tpl_file.read_text()):\n"
        "        cif = pathlib.Path(t['cif'])\n"
        "        if not cif.is_absolute():\n"
        "            cif = (tpl_file.parent / cif).resolve()\n"
        "        tpls.append({'mmcifPath': str(cif),\n"
        "                     'queryIndices': t['queryIndices'],\n"
        "                     'templateIndices': t['templateIndices']})\n"
        f"tpls = tpls[:{MAX_TEMPLATES}]\n"
        "for fname, obj in spec.items():\n"
        "    for entry in obj['sequences']:\n"
        "        if 'protein' in entry and 'templates' in entry['protein']:\n"
        "            entry['protein']['templates'] = tpls\n"
        "    (JOB / fname).write_text(json.dumps(obj, indent=1))\n"
        "    print(f'{fname}: {len(tpls)} sablon')\n"
    )


# ---------------------------------------------------------------- sonuc -----

def parse_results(results_dir: str | Path) -> list[dict]:
    """
    Kosunun butun orneklerini guven skorlariyla listele.

    AF3 her tohum/ornek icin ayri bir alt dizin yaziyor; isim yalnizca isi
    aniyor, ornegi degil. Skorlar da ayri bir JSON'da. Ikisini birlestirip
    tek bir tabloya ceviriyoruz.
    """
    root = Path(results_dir)
    rows: list[dict] = []
    if not root.is_dir():
        return rows

    for cif in sorted(root.rglob("*_model.cif")):
        d = cif.parent
        conf = next(iter(d.glob("*summary_confidences.json")), None)
        info: dict = {}
        if conf:
            try:
                info = json.loads(conf.read_text())
            except Exception:
                info = {}
        # seed-1_sample-2 gibi dizin adlarindan tohum/ornek
        m = re.search(r"seed-(\d+)_sample-(\d+)", d.name)
        pair = info.get("chain_pair_iptm") or []
        # protein (0) - ligand (son) ciftinin ipTM'i: ligandin yerlesimi
        # hakkinda tek anlamli sayi budur.
        lig_iptm = None
        try:
            if pair and len(pair) > 1:
                lig_iptm = pair[0][-1]
        except Exception:
            lig_iptm = None
        rows.append({
            "path": str(cif),
            "dir": str(d),
            "seed": int(m.group(1)) if m else None,
            "sample": int(m.group(2)) if m else None,
            "ranking_score": info.get("ranking_score"),
            "ptm": info.get("ptm"),
            "iptm": info.get("iptm"),
            "ligand_iptm": lig_iptm,
            "has_clash": bool(info.get("has_clash")),
        })

    rows.sort(key=lambda r: (r["ranking_score"] is None, -(r["ranking_score"] or 0)))
    return rows


def mean_plddt(cif_path: str | Path) -> float | None:
    """
    mmCIF'in B-factor sutunundan ortalama pLDDT.

    AF3 pLDDT'yi B-factor alanina yaziyor. gemmi varsa onu kullaniyoruz;
    yoksa _atom_site tablosunu elle okuyoruz ki GUI gemmi'siz de calissin.
    """
    p = Path(cif_path)
    try:
        import gemmi

        st = gemmi.read_structure(str(p))
        vals = [at.b_iso for ch in st[0] for res in ch for at in res]
        return sum(vals) / len(vals) if vals else None
    except Exception:
        pass
    try:
        vals: list[float] = []
        in_loop = False
        cols: list[str] = []
        for line in p.read_text(errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("_atom_site."):
                in_loop = True
                cols.append(s.split(".", 1)[1])
                continue
            if in_loop:
                if s.startswith("_") or s.startswith("#") or not s:
                    if cols and vals:
                        break
                    continue
                parts = s.split()
                if len(parts) < len(cols):
                    continue
                try:
                    vals.append(float(parts[cols.index("B_iso_or_equiv")]))
                except (ValueError, IndexError):
                    continue
        return sum(vals) / len(vals) if vals else None
    except Exception:
        return None
