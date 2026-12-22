"""
Kurulum / denetim isleri: AmberTools, acpype ve AlphaFold3.

Vina-ACO'nun kurulumu (core/vina_aco.py) tek basina duruyor cunku o kendi
kendine yeten bir C++ derlemesi. Buradakiler farkli:

  * AmberTools ve acpype conda-forge'dan geliyor. Derleme yok ama indirme
    birkac GB; o yuzden is kuyruguna atiliyor, GUI'yi kilitlemiyor.
  * AlphaFold3'un KODU klonlanabiliyor, AGIRLIKLARI klonlanamiyor: Google
    bunlari bir basvuru formunun arkasinda tutuyor ve ayri bir kullanim
    sartina bagliyor. Tek tusla tam kurulum bu yuzden mumkun degil;
    kurulum isi agirlik adimina kadar gelip orada aciklamayla duruyor.

Bu dosyadaki her script 'core.jobs' tarafindan sarmalanip calistiriliyor,
yani basarisizlikta is FAILED olarak isaretleniyor ve logu kaliyor.
"""
from __future__ import annotations

import os
import shlex
import shutil
from pathlib import Path

# Her iki panelin de kullandigi tek ortam. Ayri ayri iki ortam kurmak ayni
# AmberTools'u iki kez indirmek demek (acpype zaten ambertools'a bagimli).
ENV_NAME = "molstudio-amber"

AMBER_PACKAGES = ["ambertools"]
ACPYPE_PACKAGES = ["acpype", "openbabel"]

# AutoSite, ADFRsuite'in bir parcasi ve MolStudio ile gelmiyor. Scripps
# kendi kurucusunu kayit arkasinda veriyor; conda'daki HCC kanali ayni
# demeti (bin/autosite dahil) paketliyor. Ayri bir ortam: demet kendi
# python'unu ve kutuphanelerini tasiyor, molstudio-amber'in icine
# karistirmak AmberTools'un bagimliliklarini bozabilir.
# Meeko + RDKit + Open Babel. AmberTools ortamina karistirmiyoruz:
# Meeko guncel RDKit istiyor, AmberTools kendi surumune bagli ve ikisi
# ayni ortamda cakisiyor.
MEEKO_ENV_NAME = "molstudio-prep"
MEEKO_PACKAGES = ["meeko", "rdkit", "openbabel", "numpy", "scipy"]

ADFR_ENV_NAME = "molstudio-adfr"
ADFR_PACKAGES = ["adfr-suite"]
ADFR_CHANNELS = ["HCC", "conda-forge"]

AF3_REPO = "https://github.com/google-deepmind/alphafold3.git"
AF3_WEIGHTS_FORM = (
    "https://forms.gle/svvpY4u2jsHEwWYS6"
)


def conda_launcher() -> str:
    """mamba varsa onu, yoksa conda'yi dondur ('' = ikisi de yok)."""
    for name in ("mamba", "conda"):
        p = shutil.which(name)
        if p:
            return p
    # PATH'te yoksa standart miniforge/miniconda yerlerine bak: GUI bir
    # masaustu kisayolundan baslatildiginda kullanicinin profili
    # yuklenmemis olabiliyor ve PATH cok kisa kaliyor.
    for base in ("miniforge3", "mambaforge", "miniconda3", "anaconda3"):
        for name in ("mamba", "conda"):
            cand = Path.home() / base / "bin" / name
            if cand.is_file() and os.access(cand, os.X_OK):
                return str(cand)
    return ""


def build_conda_env_script(
    *, launcher: str, env_name: str, packages: list[str], check_bins: list[str],
    title: str, channels: list[str] | None = None,
) -> str:
    """conda/mamba ile bir ortam kurup icindeki ikilileri dogrulayan script."""
    q = shlex.quote
    pkgs = " ".join(q(p) for p in packages)
    checks = " ".join(q(b) for b in check_bins)
    lau = q(launcher)
    env = q(env_name)
    chans = " ".join("-c " + q(c) for c in (channels or ["conda-forge"]))
    return f"""
echo "### {title}"
echo "paketler: {' '.join(packages)}"
echo "kanallar: {' '.join(channels or ['conda-forge'])}"
echo "ortam   : {env_name}"
echo

command -v {lau} >/dev/null 2>&1 || [ -x {lau} ] || {{
  echo "HATA: conda/mamba bulunamadi: {launcher}"
  exit 127
}}
{lau} --version 2>&1 | head -2

# Ortam var mi? 'env list' ciktisinda ADI tam eslesmeli: 'grep molstudio-amber'
# baska bir ortamin yoluna da takilabilir.
if {lau} env list | awk '{{print $1}}' | grep -qx {env}; then
  echo "ortam var, paketler guncelleniyor"
  {lau} install -y -n {env} {chans} {pkgs} || {{
    echo "paket kurulumu dustu"; exit 1; }}
else
  echo "ortam kuruluyor (birkac GB indirilebilir)"
  {lau} create -y -n {env} {chans} {pkgs} || {{
    echo "ortam kurulamadi"; exit 1; }}
fi

# Ortamin bin/ dizinini bul. 'conda run' yerine dogrudan yol kullaniyoruz:
# acpype ve antechamber birbirini PATH'ten ariyor, dolayli cagri burada
# gercegi yansitmaz.
ENVDIR=$({lau} env list | awk -v n={env} '$1==n {{print $NF}}' | head -1)
[ -n "$ENVDIR" ] || {{ echo "ortam yolu okunamadi"; exit 1; }}
echo "ortam yolu: $ENVDIR"
echo

MISSING=0
for b in {checks}; do
  if [ -x "$ENVDIR/bin/$b" ]; then
    echo "  OK   $b"
  else
    echo "  YOK  $b"
    MISSING=1
  fi
done

[ "$MISSING" -eq 0 ] || {{ echo; echo "bazi araclar eksik"; exit 1; }}
echo
echo "KURULDU: $ENVDIR"
"""


def build_amber_script(launcher: str) -> str:
    return build_conda_env_script(
        launcher=launcher,
        env_name=ENV_NAME,
        packages=AMBER_PACKAGES,
        # MM-GBSA akisinin gercekten cagirdigi alti arac. Yalnizca
        # 'ambertools' paketinin kurulmus olmasina bakmak yetmiyor:
        # eksik bir MMPBSA.py kendini ancak kosunun sonunda belli eder.
        check_bins=["antechamber", "parmchk2", "tleap", "sander",
                    "ambpdb", "MMPBSA.py"],
        title="AmberTools kurulumu (MM-GBSA)",
    )


def build_meeko_script(launcher: str) -> str:
    """Meeko'yu (ligand/reseptor PDBQT hazirligi) kuran is."""
    return build_conda_env_script(
        launcher=launcher,
        env_name=MEEKO_ENV_NAME,
        packages=MEEKO_PACKAGES,
        # scrub.py meeko paketiyle birlikte geliyor; SMILES girdisi ve
        # protonasyon icin sart, o yuzden onu da siniyoruz.
        check_bins=["mk_prepare_ligand.py", "mk_prepare_receptor.py",
                    "scrub.py", "obabel"],
        title="Meeko kurulumu (SDF/MOL2/PDB → PDBQT)",
    )


def build_autosite_script(launcher: str) -> str:
    """AutoSite'i (ADFRsuite) ayri bir conda ortamina kuran is."""
    return build_conda_env_script(
        launcher=launcher,
        env_name=ADFR_ENV_NAME,
        packages=ADFR_PACKAGES,
        channels=ADFR_CHANNELS,
        # Docking kutusu icin kullandigimiz tek arac autosite; demetin
        # geri kalani (adfr, agfr) kurulsa da aranmiyor.
        check_bins=["autosite"],
        title="AutoSite kurulumu (ADFRsuite, bağlanma cebi bulma)",
    )


def build_acpype_script(launcher: str) -> str:
    return build_conda_env_script(
        launcher=launcher,
        env_name=ENV_NAME,
        packages=ACPYPE_PACKAGES,
        check_bins=["acpype", "antechamber", "obabel"],
        title="acpype kurulumu (MD ligand parametrizasyonu)",
    )


# GROMACS'i conda'dan KURMUYORUZ: conda-forge paketi CPU derlemesi ve
# kullanicinin CUDA derlemesinin onune gecerse bunu soylemeden iki mertebe
# yavaslatir. Kaynaktan, CUDA ile, kullanicinin kendi dizinine kuruluyor --
# boylece sudo da gerekmiyor.
GROMACS_FALLBACK_VERSION = "2026.4"
GROMACS_FTP = "https://ftp.gromacs.org/gromacs"


def build_gromacs_script(*, prefix_base: Path, version: str = "",
                         jobs: int = 0) -> str:
    """
    GROMACS'i kaynaktan, CUDA destegiyle derleyip kuran isin govdesi.

    jobs=0 ise paralellik derleme sirasinda BELLEGE gore seciliyor. nproc
    kadar nvcc baslatmak 14 GB'lik bir makinede OOM killer'i cagiriyor ve
    derleme "Killed" diye, sebebi gorunmeden duruyor.
    """
    q = shlex.quote
    base = q(str(prefix_base))
    ver = q(version) if version else '""'
    jq = int(jobs)
    return f"""
echo "### GROMACS kurulumu (kaynaktan, CUDA)"
echo

for t in cmake make git curl tar; do
  command -v "$t" >/dev/null || {{ echo "HATA: $t yok"; exit 127; }}
done
cmake --version | head -1
(c++ --version | head -1) 2>/dev/null

# nvcc olmadan GMX_GPU=CUDA cmake asamasinda duser. Burada durmak, yarim
# saatlik bir derlemenin sonunda durmaktan iyi.
NVCC=$(command -v nvcc || echo /usr/local/cuda/bin/nvcc)
[ -x "$NVCC" ] || {{
  echo "HATA: nvcc yok. CUDA Toolkit kurulu degil."
  echo "      CPU derlemesi istiyorsaniz bu tusu kullanmayin:"
  echo "      GPU'suz bir GROMACS bu is akisinda ise yaramaz."
  exit 1
}}
echo "nvcc: $NVCC ($("$NVCC" --version | tail -2 | head -1))"
echo

VER={ver}
if [ -z "$VER" ]; then
  # Yeni surum ciktiginda sabit bir surumde kalmamak icin dizin okunuyor.
  VER=$(curl -fsSL --max-time 30 {q(GROMACS_FTP)}/ 2>/dev/null \
        | grep -oE 'gromacs-20[0-9]{{2}}([.][0-9]+)?[.]tar[.]gz' \
        | sed 's/gromacs-//; s/[.]tar[.]gz//' | sort -uV | tail -1)
fi
[ -n "$VER" ] || VER={q(GROMACS_FALLBACK_VERSION)}
echo "surum: $VER"

PREFIX={base}/gromacs-$VER
SRCDIR={base}/src/gromacs-$VER
echo "hedef: $PREFIX"
echo

if [ -x "$PREFIX/bin/gmx" ]; then
  echo "bu surum zaten kurulu: $PREFIX/bin/gmx"
  "$PREFIX/bin/gmx" --version | grep -iE "GROMACS version|GPU support"
  exit 0
fi

mkdir -p {base}/src
cd {base}/src
TAR=gromacs-$VER.tar.gz
if [ ! -s "$TAR" ]; then
  echo "indiriliyor: {GROMACS_FTP}/$TAR"
  curl -fL --max-time 1800 -o "$TAR.part" {q(GROMACS_FTP)}/"$TAR" \
    || {{ echo "indirilemedi"; rm -f "$TAR.part"; exit 1; }}
  mv "$TAR.part" "$TAR"
fi
rm -rf "$SRCDIR"
tar xf "$TAR" || {{ echo "arsiv acilamadi"; exit 1; }}

# Paralellik: nvcc is basina ~1-2 GB tutuyor. Bos bellege gore sinirla.
NJ={jq}
if [ "$NJ" -le 0 ]; then
  MEMG=$(awk '/MemAvailable/{{printf "%d", $2/1048576}}' /proc/meminfo)
  NJ=$(nproc)
  [ "$MEMG" -lt "$NJ" ] && NJ=$MEMG
  [ "$NJ" -lt 1 ] && NJ=1
  [ "$NJ" -gt 12 ] && NJ=12
fi
echo "paralel is: $NJ (cekirdek $(nproc), bos bellek $(awk '/MemAvailable/{{printf "%.1f", $2/1048576}}' /proc/meminfo) GB)"
echo

mkdir -p "$SRCDIR/build" && cd "$SRCDIR/build"
# Conda ortami aktifken derlemek conda'nin derleyicisini ve kutuphanelerini
# karistiriyor; Vina-ACO'da da ayni sorun vardi.
env -u CONDA_PREFIX -u LD_LIBRARY_PATH cmake .. \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DGMX_GPU=CUDA \
  -DCUDA_TOOLKIT_ROOT_DIR="$(dirname "$(dirname "$NVCC")")" \
  -DGMX_BUILD_OWN_FFTW=ON \
  || {{ echo "cmake dustu (yukaridaki mesaja bakin)"; exit 1; }}

env -u CONDA_PREFIX -u LD_LIBRARY_PATH make -j"$NJ" \
  || {{ echo "derleme dustu. Bellek yetmediyse daha az paralel is deneyin."; exit 1; }}
make install || {{ echo "kurulum dustu"; exit 1; }}

[ -x "$PREFIX/bin/gmx" ] || {{ echo "gmx uretilmedi"; exit 1; }}

# GPU destegi gercekten girmis mi? cmake CUDA'yi bulamayip sessizce CPU
# derlemesi yapmis olabilir; o ikili bu is akisinda ise yaramaz.
"$PREFIX/bin/gmx" --version | grep -iE "GROMACS version|GPU support|CUDA compiler"
"$PREFIX/bin/gmx" --version | grep -qiE "GPU support: *CUDA" || {{
  echo "HATA: kurulan ikilide CUDA destegi yok"; exit 1; }}

echo
echo "KURULDU: $PREFIX/bin/gmx"
echo "MD sekmesinde 'Ortami denetle' bunu kendisi bulur."
"""


def build_af3_check_script(af3_dir: Path) -> str:
    """
    Var olan bir AF3 kurulumunu denetle.

    Denetlenen seyler, hepsi daha once sessizce yanlis sonuc uretmis
    olanlar: run_af3.sh icindeki AF3= yolunun gercekten bu dizini
    gostermesi, venv'in calismasi, 'import alphafold3'un o venv icinde
    basarili olmasi, agirlik dosyasinin varligi ve veri tabani dizininin
    bos olup olmadigi (bos ise --norun_data_pipeline zorunlu).
    """
    q = shlex.quote
    d = q(str(af3_dir))
    return f"""
echo "### AlphaFold3 kurulum denetimi"
echo "dizin: {af3_dir}"
echo

FAIL=0
note() {{ echo "  $1"; }}

[ -d {d} ] || {{ echo "HATA: dizin yok"; exit 1; }}

# 1) sarmalayici ve icindeki sabit yol
if [ -f {d}/run_af3.sh ]; then
  note "OK   run_af3.sh var"
  WRAP=$(grep -m1 '^AF3=' {d}/run_af3.sh | cut -d= -f2-)
  if [ "$WRAP" = {d} ]; then
    note "OK   run_af3.sh icindeki AF3= yolu dizinle ayni"
  else
    note "HATA run_af3.sh icinde AF3=$WRAP yaziyor, dizin ise {af3_dir}"
    note "     kurulum baska bir yerden kopyalanmis; bu satiri duzeltin"
    FAIL=1
  fi
else
  note "YOK  run_af3.sh"
  FAIL=1
fi

if [ -f {d}/af3_local_driver.sh ]; then
  DRV=$(grep -m1 '^AF3=' {d}/af3_local_driver.sh | cut -d= -f2-)
  [ "$DRV" = {d} ] && note "OK   af3_local_driver.sh yolu dogru" \\
    || {{ note "HATA af3_local_driver.sh icinde AF3=$DRV"; FAIL=1; }}
fi

# 2) venv ve paketin kendisi
PY={d}/venv/bin/python
if [ -x "$PY" ]; then
  note "OK   venv python: $("$PY" -V 2>&1)"
  # LD_LIBRARY_PATH temizlenmeli: sistem CUDA'si JAX'in kendi
  # kutuphanelerini golgeleyip JAX'i sessizce CPU'ya dusuruyor.
  if env -u LD_LIBRARY_PATH "$PY" -c 'import alphafold3' 2>/dev/null; then
    note "OK   'import alphafold3' calisiyor"
  else
    note "HATA venv icinde alphafold3 import edilemiyor"
    note "     kurulum tasinmissa: cd {af3_dir}/src && ../venv/bin/pip install -e ."
    note "     (editable kurulum yuzlerce MUTLAK yol gomuyor, sed yetmez)"
    FAIL=1
  fi
  GPU=$(env -u LD_LIBRARY_PATH "$PY" -c \\
    'import jax;print(",".join(d.device_kind for d in jax.devices()))' 2>/dev/null)
  [ -n "$GPU" ] && note "     jax cihazlari: $GPU" \\
    || note "     UYARI jax cihazlari okunamadi"
else
  note "YOK  venv/bin/python"
  FAIL=1
fi

# 3) agirliklar
# 'ls a* b*' kaliplardan biri eslesmese bile hata donduruyor; iki kalipli
# tek bir ls, var olan agirligi YOK diye raporluyordu. find ile ariyoruz.
WFILE=$(find {d}/models -maxdepth 1 \\( -name '*.bin' -o -name '*.bin.zst' \\) \
        -size +1M 2>/dev/null | head -1)
if [ -n "$WFILE" ]; then
  note "OK   model agirligi: $(du -h "$WFILE" | cut -f1)  $(basename "$WFILE")"
else
  note "YOK  {af3_dir}/models icinde agirlik yok"
  note "     Agirliklar indirilemiyor: Google basvuru formuyla veriyor."
  note "     {AF3_WEIGHTS_FORM}"
  FAIL=1
fi

# 4) hmmer (yalnizca yerel veri hatti icin gerekli)
[ -x {d}/hmmer/bin/jackhmmer ] && note "OK   jackhmmer var" \\
  || note "     not: jackhmmer yok -- yalnizca hazir MSA ile kosulabilir"

# 5) veri tabanlari
NDB=$(ls -1 {d}/public_databases 2>/dev/null | wc -l)
if [ "$NDB" -gt 0 ]; then
  note "OK   public_databases: $NDB girdi"
else
  note "     not: public_databases bos -- kosularda --norun_data_pipeline"
  note "     sart ve MSA'yi disaridan (ColabFold) vermeniz gerekiyor."
fi

echo
[ "$FAIL" -eq 0 ] && echo "DENETIM TEMIZ" || {{ echo "DENETIM: duzeltilmesi gereken sey var"; exit 1; }}
"""


def build_af3_install_script(target_dir: Path) -> str:
    """
    AF3'un kod tarafini kuran is.

    Agirliklara dokunmuyor ve dokunamaz: parametreler Google'in basvuru
    formuyla, ayri bir kullanim sartiyla veriliyor. Is, agirlik adimina
    kadar her seyi yapip ne yapilacagini yazarak bitiyor.
    """
    q = shlex.quote
    d = q(str(target_dir))
    return f"""
echo "### AlphaFold3 kurulumu (kod + venv)"
echo "hedef: {target_dir}"
echo "NOT: model agirliklari bu isin kapsaminda DEGIL -- sonda aciklaniyor."
echo

for t in git cmake g++; do
  command -v "$t" >/dev/null || {{ echo "HATA: $t yok"; exit 127; }}
done

# AF3 python 3.11+ istiyor. Sistem python'u eskiyse venv'i kurmanin
# anlami yok: hata ancak pip install sirasinda, yarim saat sonra cikar.
PYBIN=""
for c in python3.12 python3.11 python3; do
  command -v "$c" >/dev/null || continue
  "$c" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,11) else 1)' \\
    && {{ PYBIN=$(command -v "$c"); break; }}
done
[ -n "$PYBIN" ] || {{ echo "HATA: python 3.11+ yok"; exit 1; }}
echo "python: $PYBIN ($("$PYBIN" -V 2>&1))"

mkdir -p {d}
if [ -d {d}/src/.git ]; then
  echo "depo var, guncelleniyor"
  git -C {d}/src pull --ff-only || echo "UYARI: guncellenemedi"
else
  git clone {q(AF3_REPO)} {d}/src || {{ echo "klonlanamadi"; exit 1; }}
fi

if [ ! -x {d}/venv/bin/python ]; then
  "$PYBIN" -m venv {d}/venv || {{ echo "venv kurulamadi"; exit 1; }}
fi
PY={d}/venv/bin/python

# Sistem CUDA'si JAX'in getirdigi kutuphaneleri golgeliyor; kurulum ve
# kosu boyunca LD_LIBRARY_PATH temiz tutulmali.
export -n LD_LIBRARY_PATH 2>/dev/null || true
unset LD_LIBRARY_PATH

"$PY" -m pip install -q --upgrade pip wheel || exit 1
echo "jax (cuda12) kuruluyor -- birkac GB"
"$PY" -m pip install -q "jax[cuda12]" || {{ echo "jax kurulamadi"; exit 1; }}

echo "alphafold3 derleniyor (uzun surebilir)"
( cd {d}/src && "$PY" -m pip install -e . ) || {{
  echo "alphafold3 kurulamadi"; exit 1; }}

env -u LD_LIBRARY_PATH "$PY" -c 'import alphafold3; print("alphafold3 import OK")' \\
  || {{ echo "import dustu"; exit 1; }}

mkdir -p {d}/models {d}/public_databases {d}/jax_cache

# Sarmalayici. AF3= satiri MUTLAK: kurulum baska bir yere tasinirsa
# burasi ve editable kurulum yeniden yazilmali.
cat > {d}/run_af3.sh <<EOF
#!/usr/bin/env bash
set -euo pipefail
AF3={target_dir}
unset LD_LIBRARY_PATH
export PATH="\\$AF3/hmmer/bin:\\$AF3/venv/bin:\\$PATH"
export XLA_FLAGS="--xla_gpu_enable_triton_gemm=false"
export XLA_PYTHON_CLIENT_PREALLOCATE=false
export TF_FORCE_UNIFIED_MEMORY=true
export XLA_CLIENT_MEM_FRACTION=1.5
mkdir -p "\\$AF3/jax_cache"
exec python "\\$AF3/src/run_alphafold.py" \\\\
  --model_dir="\\$AF3/models" \\\\
  --db_dir="\\$AF3/public_databases" \\\\
  --jax_compilation_cache_dir="\\$AF3/jax_cache" \\\\
  "\\$@"
EOF
chmod +x {d}/run_af3.sh

echo
echo "KOD KURULDU: {target_dir}"
echo
echo "Kalan tek adim, otomatiklestirilemeyen adim: MODEL AGIRLIKLARI."
echo "  AF3 parametreleri indirilemiyor; Google bir basvuru formuyla ve"
echo "  ayri bir kullanim sartiyla veriyor (akademik/ticari olmayan kullanim)."
echo "  Form: {AF3_WEIGHTS_FORM}"
echo "  Gelen af3.bin.zst dosyasini su dizine koyun:"
echo "    {target_dir}/models/"
echo
echo "Veri tabanlari (~630 GB) icin: {target_dir}/src/fetch_databases.sh"
echo "  Indirmezseniz MSA'yi disaridan verip --norun_data_pipeline ile"
echo "  kosmaniz gerekir; AlphaFold3 sekmesi zaten bunu yapiyor."
"""
