#!/usr/bin/env bash
# MolStudio — sıfır bir makineden tam kuruluma.
#
# Her adım, yapılmışsa atlanır: yarıda kalan bir kurulumu yeniden
# çalıştırmak baştan başlatmaz. Her şey install.log'a yazılır.
#
#   ./install.sh                 her şeyi kur (sorarak)
#   ./install.sh --yes           hiç sormadan
#   ./install.sh --gui-only      yalnızca arayüz (PySide6 venv)
#   ./install.sh --skip-gromacs  GROMACS derlemesini atla (uzun sürüyor)
#   ./install.sh --skip-af3      AlphaFold3'ü atla (birkaç GB)
#   ./install.sh --no-sudo       sudo çağırma, eksik sistem paketlerini yaz
#   ./install.sh --check         hiçbir şey kurma, yalnızca durumu göster
#
# Kuramadığı iki şey var ve ikisini de sonunda açıkça söylüyor:
#   * CUDA Toolkit — sürücü/çekirdek işi, dağıtıma göre değişiyor.
#   * AlphaFold3 model ağırlıkları — indirilebilir bağlantısı yok.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
LOG="$HERE/install.log"
: > "$LOG"

VENV="$HERE/.venv"
TOOLS="$HOME/tools"
CONDA_ENV="molstudio-amber"
MEEKO_ENV="molstudio-prep"
MINIFORGE="$HOME/miniforge3"

DO_GUI=1; DO_SYS=1; DO_CONDA=1; DO_ACO=1; DO_GROMACS=1; DO_AF3=1
ASSUME_YES=0; USE_SUDO=1; CHECK_ONLY=0

for a in "$@"; do
  case "$a" in
    --yes|-y)       ASSUME_YES=1 ;;
    --gui-only)     DO_SYS=1; DO_CONDA=0; DO_ACO=0; DO_GROMACS=0; DO_AF3=0 ;;
    --skip-gromacs) DO_GROMACS=0 ;;
    --skip-af3)     DO_AF3=0 ;;
    --skip-conda)   DO_CONDA=0 ;;
    --no-sudo)      USE_SUDO=0 ;;
    --check)        CHECK_ONLY=1 ;;
    -h|--help)      sed -n '2,25p' "$0"; exit 0 ;;
    *) echo "bilinmeyen seçenek: $a (--help)"; exit 2 ;;
  esac
done

# ---------------------------------------------------------------- yardımcı --

say()  { printf '\n\033[1m== %s\033[0m\n' "$*" | tee -a "$LOG"; }
info() { printf '   %s\n' "$*" | tee -a "$LOG"; }
warn() { printf '\033[33m   ! %s\033[0m\n' "$*" | tee -a "$LOG"; }
die()  { printf '\033[31m   HATA: %s\033[0m\n' "$*" | tee -a "$LOG"; exit 1; }
run()  { "$@" >>"$LOG" 2>&1; }

ask() {
  [ "$ASSUME_YES" -eq 1 ] && return 0
  read -r -p "   $1 [E/h] " r </dev/tty || return 1
  case "${r:-e}" in [Ee]|[Yy]|"") return 0 ;; *) return 1 ;; esac
}

MANUAL=()   # sonunda kullanıcıya kalan işler

# ------------------------------------------------------------ durum tespiti --

detect() {
  OS="$(uname -s)"
  DISTRO=""; PKG=""
  if [ -r /etc/os-release ]; then . /etc/os-release; DISTRO="${ID:-}"; fi
  for c in apt-get dnf pacman zypper; do
    command -v "$c" >/dev/null 2>&1 && { PKG="$c"; break; }
  done
  # venv kurabilen bir python ariyoruz. Debian/Ubuntu'da /usr/bin/python3
  # ensurepip'i ayri pakete (python3-venv) koyuyor; o paket yokken
  # 'python3 -m venv' kuruluyor gibi gorunup pip'siz, bos bir ortam
  # birakiyor. Bu yuzden surum degil, YETENEK sinaniyor.
  PY=""; PY_ANY=""
  CANDS=(python3.13 python3.12 python3.11 python3.10 python3)
  for b in miniforge3 mambaforge miniconda3 anaconda3; do
    [ -x "$HOME/$b/bin/python3" ] && CANDS+=("$HOME/$b/bin/python3")
  done
  for c in "${CANDS[@]}"; do
    command -v "$c" >/dev/null 2>&1 || [ -x "$c" ] || continue
    P="$(command -v "$c" 2>/dev/null || echo "$c")"
    "$P" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)' \
      2>/dev/null || continue
    [ -z "$PY_ANY" ] && PY_ANY="$P"
    "$P" -c 'import venv, ensurepip' 2>/dev/null && { PY="$P"; break; }
  done
  PY_NO_VENV=0
  if [ -z "$PY" ] && [ -n "$PY_ANY" ]; then PY="$PY_ANY"; PY_NO_VENV=1; fi
  CONDA=""
  for c in mamba conda; do
    command -v "$c" >/dev/null 2>&1 && { CONDA="$(command -v "$c")"; break; }
  done
  if [ -z "$CONDA" ]; then
    for b in miniforge3 mambaforge miniconda3 anaconda3; do
      for c in mamba conda; do
        [ -x "$HOME/$b/bin/$c" ] && { CONDA="$HOME/$b/bin/$c"; break 2; }
      done
    done
  fi
  NVCC=""
  command -v nvcc >/dev/null 2>&1 && NVCC="$(command -v nvcc)"
  [ -z "$NVCC" ] && [ -x /usr/local/cuda/bin/nvcc ] && NVCC=/usr/local/cuda/bin/nvcc
  GPU=""
  command -v nvidia-smi >/dev/null 2>&1 && \
    GPU="$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)"
}

detect

say "MolStudio kurulumu"
info "dizin     : $HERE"
info "işletim   : ${DISTRO:-$OS}  (paket yöneticisi: ${PKG:-yok})"
if [ -n "$PY" ] && [ "$PY_NO_VENV" -eq 1 ]; then
  info "python    : $PY  (venv kuramıyor — python3-venv eksik)"
else
  info "python    : ${PY:-YOK}"
fi
info "conda     : ${CONDA:-yok (kurulacak)}"
info "GPU       : ${GPU:-görünmüyor}"
info "nvcc      : ${NVCC:-yok}"
info "günlük    : $LOG"

if [ "$CHECK_ONLY" -eq 1 ]; then
  if [ -x "$VENV/bin/python" ]; then
    "$VENV/bin/python" src/main.py --check
    exit $?
  fi
  warn "arayüz henüz kurulmamış (.venv yok)"
  exit 1
fi

[ -n "$PY" ] || die "python 3.10+ bulunamadı. Önce python3 kurun."

# --------------------------------------------------------------- 1) sistem --

SYS_PKGS_APT=(
  build-essential cmake git curl ca-certificates
  python3-venv python3-pip python3-dev
  libboost-all-dev                     # Vina-ACO
  libgl1 libegl1 libdbus-1-3           # Qt
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1
  libxcb-shape0 libxcb-xinerama0 libxcb-randr0 libxcb-render-util0
  libnss3 libxcomposite1 libxdamage1 libxrandr2   # QtWebEngine (3D panel)
)

if [ "$DO_SYS" -eq 1 ]; then
  say "1/7  Sistem paketleri"
  case "$PKG" in
    apt-get)
      MISS=()
      for p in "${SYS_PKGS_APT[@]}"; do
        dpkg -s "$p" >/dev/null 2>&1 || MISS+=("$p")
      done
      if [ ${#MISS[@]} -eq 0 ]; then
        info "hepsi kurulu"
      elif [ "$USE_SUDO" -eq 0 ]; then
        warn "eksik (--no-sudo verildiği için kurulmuyor): ${MISS[*]}"
        MANUAL+=("sudo apt-get install -y ${MISS[*]}")
      else
        info "eksik: ${MISS[*]}"
        if ask "sudo ile kurulsun mu?"; then
          run sudo apt-get update
          sudo apt-get install -y "${MISS[@]}" >>"$LOG" 2>&1 \
            && info "kuruldu" \
            || { warn "apt başarısız, günlüğe bakın"; MANUAL+=("sudo apt-get install -y ${MISS[*]}"); }
        else
          MANUAL+=("sudo apt-get install -y ${MISS[*]}")
        fi
      fi
      ;;
    "")
      warn "paket yöneticisi tanınmadı; sistem paketlerini elle kurun"
      MANUAL+=("derleyici + cmake + git + curl + Boost geliştirme paketleri + Qt çalışma kütüphaneleri")
      ;;
    *)
      # apt dışındaki dağıtımlarda paket adları farklı; tahmin etmek
      # yanlış paket kurdurmaktan iyi değil.
      warn "$PKG kullanıyorsunuz; paket adları dağıtıma göre değişiyor."
      MANUAL+=("şu karşılıkları kurun: gcc/g++, make, cmake, git, curl, python3-devel, boost-devel, Qt için libGL/libEGL/libxkbcommon-x11/xcb kütüphaneleri")
      ;;
  esac
fi

# ----------------------------------------------------------------- 2) venv --

if [ "$DO_GUI" -eq 1 ]; then
  say "2/7  Arayüz (PySide6) sanal ortamı"
  if [ ! -x "$VENV/bin/python" ]; then
    "$PY" -m venv "$VENV" >>"$LOG" 2>&1 \
      || die "venv kurulamadı (python3-venv eksik olabilir) — bkz. $LOG"
    info "venv kuruldu: $VENV"
  else
    info "venv zaten var: $VENV"
  fi
  run "$VENV/bin/python" -m pip install --upgrade pip wheel
  info "bağımlılıklar kuruluyor (PySide6 ~200 MB)…"
  "$VENV/bin/python" -m pip install -r requirements.txt >>"$LOG" 2>&1 \
    || die "pip başarısız — bkz. $LOG"
  "$VENV/bin/python" -c 'import PySide6; print("PySide6", PySide6.__version__)' \
    >>"$LOG" 2>&1 && info "PySide6 çalışıyor" || die "PySide6 import edilemiyor"
  if "$VENV/bin/python" -c 'import PySide6.QtWebEngineWidgets' >>"$LOG" 2>&1; then
    info "QtWebEngine var — 3D görüntüleyici açık"
  else
    warn "QtWebEngine yok; arayüz açılır, yalnızca 3D panel kapalı kalır"
  fi
fi

# ---------------------------------------------------- 3) conda + AmberTools --

if [ "$DO_CONDA" -eq 1 ]; then
  say "3/7  conda ortamları: AmberTools + acpype, ve Meeko"
  if [ -z "$CONDA" ]; then
    info "conda yok, Miniforge kuruluyor -> $MINIFORGE"
    if ask "Miniforge indirilsin mi (~100 MB)?"; then
      ARCH="$(uname -m)"
      URL="https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-$(uname)-${ARCH}.sh"
      curl -fL --max-time 900 -o /tmp/miniforge.sh "$URL" >>"$LOG" 2>&1 \
        && bash /tmp/miniforge.sh -b -p "$MINIFORGE" >>"$LOG" 2>&1 \
        && CONDA="$MINIFORGE/bin/mamba" \
        && info "Miniforge kuruldu" \
        || warn "Miniforge kurulamadı — bkz. $LOG"
      rm -f /tmp/miniforge.sh
    else
      MANUAL+=("Miniforge kurun: https://conda-forge.org/download/")
    fi
  else
    info "conda: $CONDA"
  fi

  if [ -n "$CONDA" ] && [ -x "$CONDA" ]; then
    # Ortam adı tam eşleşmeli: 'grep molstudio-amber' başka bir ortamın
    # yoluna da takılabiliyor.
    if "$CONDA" env list 2>/dev/null | awk '{print $1}' | grep -qx "$CONDA_ENV"; then
      info "'$CONDA_ENV' ortamı var, paketler güncelleniyor"
      "$CONDA" install -y -n "$CONDA_ENV" -c conda-forge ambertools acpype openbabel \
        >>"$LOG" 2>&1 || warn "paket kurulumu düştü — bkz. $LOG"
    else
      info "'$CONDA_ENV' kuruluyor (birkaç GB, uzun sürer)…"
      "$CONDA" create -y -n "$CONDA_ENV" -c conda-forge ambertools acpype openbabel \
        >>"$LOG" 2>&1 || warn "ortam kurulamadı — bkz. $LOG"
    fi
    ENVDIR="$("$CONDA" env list 2>/dev/null | awk -v n="$CONDA_ENV" '$1==n {print $NF}' | head -1)"
    if [ -n "$ENVDIR" ]; then
      OKC=0; MISSC=()
      for b in antechamber parmchk2 tleap sander ambpdb MMPBSA.py acpype obabel; do
        if [ -x "$ENVDIR/bin/$b" ]; then OKC=$((OKC+1)); else MISSC+=("$b"); fi
      done
      info "$OKC/8 araç yerinde: $ENVDIR/bin"
      [ ${#MISSC[@]} -gt 0 ] && warn "eksik: ${MISSC[*]}"
    fi

    # Meeko AYRI bir ortama: güncel RDKit istiyor, AmberTools kendi
    # sürümüne bağlı ve ikisi aynı ortamda çakışıyor.
    if "$CONDA" env list 2>/dev/null | awk '{print $1}' | grep -qx "$MEEKO_ENV"; then
      info "'$MEEKO_ENV' ortamı var, paketler güncelleniyor"
      "$CONDA" install -y -n "$MEEKO_ENV" -c conda-forge meeko rdkit openbabel numpy scipy \
        >>"$LOG" 2>&1 || warn "Meeko kurulumu düştü — bkz. $LOG"
    else
      info "'$MEEKO_ENV' kuruluyor (hazırlık: SDF/MOL2/PDB -> PDBQT)…"
      "$CONDA" create -y -n "$MEEKO_ENV" -c conda-forge meeko rdkit openbabel numpy scipy \
        >>"$LOG" 2>&1 || warn "Meeko ortamı kurulamadı — bkz. $LOG"
    fi
    MKDIR_="$("$CONDA" env list 2>/dev/null | awk -v n="$MEEKO_ENV" '$1==n {print $NF}' | head -1)"
    if [ -n "$MKDIR_" ]; then
      OKM=0; MISSM=()
      for b in mk_prepare_ligand.py mk_prepare_receptor.py scrub.py obabel; do
        if [ -x "$MKDIR_/bin/$b" ]; then OKM=$((OKM+1)); else MISSM+=("$b"); fi
      done
      info "$OKM/4 Meeko aracı yerinde: $MKDIR_/bin"
      [ ${#MISSM[@]} -gt 0 ] && warn "eksik: ${MISSM[*]}"
    fi
  fi
fi

# -------------------------------------------------------------- 4) Vina-ACO --

if [ "$DO_ACO" -eq 1 ]; then
  say "4/7  Vina-ACO (docking motoru)"
  ACO="$TOOLS/Vina-ACO"
  if [ -x "$ACO/bin/vina_aco" ]; then
    info "zaten derlenmiş: $ACO/bin/vina_aco"
  else
    mkdir -p "$TOOLS"
    if [ -d "$ACO/.git" ]; then
      run git -C "$ACO" pull --ff-only
    else
      run git clone https://github.com/CinarogluLab/Vina-ACO.git "$ACO" \
        || warn "klonlanamadı"
    fi
    if [ -d "$ACO" ]; then
      info "derleniyor…"
      # build.sh, BOOST_ROOT yoksa CONDA_PREFIX'e bakıyor; conda ortamı
      # etkinse Boost'u orada arayıp düşüyor.
      ( cd "$ACO" && env -u CONDA_PREFIX -u BOOST_ROOT bash build.sh ) >>"$LOG" 2>&1 \
        && info "derlendi: $ACO/bin/vina_aco" \
        || { warn "derleme düştü — bkz. $LOG"; MANUAL+=("Vina-ACO'yu elle derleyin: cd $ACO && bash build.sh"); }
    fi
  fi
fi

# --------------------------------------------------------------- 5) GROMACS --

if [ "$DO_GROMACS" -eq 1 ]; then
  say "5/7  GROMACS (MD motoru)"
  EXIST=""
  for g in "$(command -v gmx 2>/dev/null)" /usr/local/gromacs*/bin/gmx "$TOOLS"/gromacs-*/bin/gmx; do
    [ -n "$g" ] && [ -x "$g" ] && { EXIST="$g"; break; }
  done
  if [ -n "$EXIST" ]; then
    info "zaten kurulu: $EXIST"
    "$EXIST" --version 2>/dev/null | grep -iE "GROMACS version|GPU support" | sed 's/^/   /' | tee -a "$LOG"
  elif [ -z "$NVCC" ]; then
    # CPU derlemesi bu iş akışında işe yaramaz; sessizce kurup kullanıcıyı
    # yavaş bir MD'ye mahkûm etmektense atlıyoruz.
    warn "nvcc yok — CUDA'sız bir GROMACS bu iş akışında işe yaramaz, atlanıyor"
    MANUAL+=("CUDA Toolkit kurun, sonra: ./install.sh  (ya da arayüzde MD → GROMACS kur)")
  else
    info "kaynaktan, CUDA ile derlenecek. 20–60 dakika sürebilir."
    if ask "şimdi derlensin mi?"; then
      VER="$(curl -fsSL --max-time 30 https://ftp.gromacs.org/gromacs/ 2>/dev/null \
            | grep -oE 'gromacs-20[0-9]{2}(\.[0-9]+)?\.tar\.gz' \
            | sed 's/gromacs-//; s/\.tar\.gz//' | sort -uV | tail -1)"
      [ -n "$VER" ] || VER=2026.4
      PREFIX="$TOOLS/gromacs-$VER"
      SRC="$TOOLS/src/gromacs-$VER"
      info "sürüm $VER -> $PREFIX"
      mkdir -p "$TOOLS/src" && cd "$TOOLS/src"
      [ -s "gromacs-$VER.tar.gz" ] || \
        curl -fL --max-time 1800 -o "gromacs-$VER.tar.gz" \
          "https://ftp.gromacs.org/gromacs/gromacs-$VER.tar.gz" >>"$LOG" 2>&1
      rm -rf "$SRC" && tar xf "gromacs-$VER.tar.gz" >>"$LOG" 2>&1
      # nvcc iş başına ~1-2 GB tutuyor; nproc kadar paralel iş 14 GB'lik
      # bir makinede OOM killer'a yakalanıp "Killed" diye düşüyor.
      MEMG="$(awk '/MemAvailable/{printf "%d", $2/1048576}' /proc/meminfo)"
      NJ="$(nproc)"; [ "$MEMG" -lt "$NJ" ] && NJ="$MEMG"
      [ "$NJ" -lt 1 ] && NJ=1; [ "$NJ" -gt 12 ] && NJ=12
      info "paralel iş: $NJ (çekirdek $(nproc), boş bellek ${MEMG} GB)"
      mkdir -p "$SRC/build" && cd "$SRC/build"
      env -u CONDA_PREFIX -u LD_LIBRARY_PATH cmake .. \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DGMX_GPU=CUDA -DCUDA_TOOLKIT_ROOT_DIR="$(dirname "$(dirname "$NVCC")")" \
        -DGMX_BUILD_OWN_FFTW=ON >>"$LOG" 2>&1 \
        && env -u CONDA_PREFIX -u LD_LIBRARY_PATH make -j"$NJ" >>"$LOG" 2>&1 \
        && make install >>"$LOG" 2>&1 \
        && info "kuruldu: $PREFIX/bin/gmx" \
        || { warn "derleme düştü — bkz. $LOG"; MANUAL+=("GROMACS'i elle derleyin ya da arayüzde MD → GROMACS kur"); }
      # cmake CUDA'yı bulamayıp sessizce CPU derlemesi yapmış olabilir.
      if [ -x "$PREFIX/bin/gmx" ]; then
        "$PREFIX/bin/gmx" --version 2>/dev/null | grep -qiE "GPU support: *CUDA" \
          && info "CUDA desteği doğrulandı" \
          || warn "kurulan ikilide CUDA desteği YOK"
      fi
      cd "$HERE"
    else
      MANUAL+=("GROMACS: arayüzde MD → GROMACS kur")
    fi
  fi
fi

# ------------------------------------------------------------- 6) AlphaFold3 --

if [ "$DO_AF3" -eq 1 ]; then
  say "6/7  AlphaFold3 (kod)"
  AF3DIR="$HOME/alphafold3"
  if [ -x "$AF3DIR/venv/bin/python" ] && [ -f "$AF3DIR/run_af3.sh" ]; then
    info "zaten kurulu: $AF3DIR"
  elif [ -z "$NVCC" ]; then
    warn "nvcc yok — AF3 GPU'suz pratikte koşmaz, atlanıyor"
    MANUAL+=("CUDA Toolkit kurduktan sonra arayüzde AlphaFold3 → AF3 kur")
  else
    info "depo + venv + jax[cuda12] + alphafold3. Birkaç GB, uzun sürer."
    if ask "şimdi kurulsun mu?"; then
      mkdir -p "$AF3DIR"
      [ -d "$AF3DIR/src/.git" ] \
        || run git clone https://github.com/google-deepmind/alphafold3.git "$AF3DIR/src"
      [ -x "$AF3DIR/venv/bin/python" ] || run "$PY" -m venv "$AF3DIR/venv"
      AP="$AF3DIR/venv/bin/python"
      # Sistem CUDA'sı JAX'in getirdiği kütüphaneleri gölgeliyor.
      unset LD_LIBRARY_PATH
      run "$AP" -m pip install --upgrade pip wheel
      info "jax[cuda12] kuruluyor…"
      "$AP" -m pip install "jax[cuda12]" >>"$LOG" 2>&1 || warn "jax kurulamadı"
      info "alphafold3 derleniyor…"
      ( cd "$AF3DIR/src" && "$AP" -m pip install -e . ) >>"$LOG" 2>&1 \
        && info "alphafold3 kuruldu" || warn "alphafold3 kurulamadı — bkz. $LOG"
      mkdir -p "$AF3DIR/models" "$AF3DIR/public_databases" "$AF3DIR/jax_cache"
      cat > "$AF3DIR/run_af3.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
AF3=$AF3DIR
unset LD_LIBRARY_PATH
export PATH="\$AF3/hmmer/bin:\$AF3/venv/bin:\$PATH"
export XLA_FLAGS="--xla_gpu_enable_triton_gemm=false"
export XLA_PYTHON_CLIENT_PREALLOCATE=false
export TF_FORCE_UNIFIED_MEMORY=true
export XLA_CLIENT_MEM_FRACTION=1.5
mkdir -p "\$AF3/jax_cache"
exec python "\$AF3/src/run_alphafold.py" \\
  --model_dir="\$AF3/models" \\
  --db_dir="\$AF3/public_databases" \\
  --jax_compilation_cache_dir="\$AF3/jax_cache" \\
  "\$@"
EOF
      chmod +x "$AF3DIR/run_af3.sh"
      info "run_af3.sh yazıldı"
    fi
  fi
  # Ağırlıklar her durumda kullanıcıya kalıyor.
  if ! ls "$AF3DIR"/models/*.bin "$AF3DIR"/models/*.bin.zst >/dev/null 2>&1; then
    MANUAL+=("AF3 model ağırlıkları: indirilebilir bağlantısı yok. Google'ın başvuru formuyla isteyin (https://forms.gle/svvpY4u2jsHEwWYS6), gelen af3.bin.zst dosyasını $AF3DIR/models/ içine koyun.")
  fi
fi

# ------------------------------------------------------------ 7) başlatıcı --

say "7/7  Başlatıcı"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
cat > "$HOME/.local/bin/molstudio" <<EOF
#!/usr/bin/env bash
exec "$VENV/bin/python" "$HERE/src/main.py" "\$@"
EOF
chmod +x "$HOME/.local/bin/molstudio"
info "komut: ~/.local/bin/molstudio"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) warn "~/.local/bin PATH'te değil"
     MANUAL+=('PATH için: echo '"'"'export PATH="$HOME/.local/bin:$PATH"'"'"' >> ~/.bashrc') ;;
esac

cat > "$HOME/.local/share/applications/molstudio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=MolStudio
Comment=Integrated Molecular Modeling Suite
Exec=$HOME/.local/bin/molstudio
Terminal=false
Categories=Science;Education;
EOF
info "masaüstü girdisi yazıldı"

# ------------------------------------------------------------------- özet --

say "Ortam denetimi"
if [ -x "$VENV/bin/python" ]; then
  "$VENV/bin/python" src/main.py --check 2>&1 | tee -a "$LOG"
  RC=${PIPESTATUS[0]}
else
  warn "arayüz kurulmadı, denetim yapılamıyor"; RC=1
fi

say "Bitti"
info "başlatmak için:  molstudio      (ya da $VENV/bin/python src/main.py)"
info "günlük        :  $LOG"
if [ ${#MANUAL[@]} -gt 0 ]; then
  printf '\n\033[33m   Size kalanlar:\033[0m\n' | tee -a "$LOG"
  for m in "${MANUAL[@]}"; do printf '     - %s\n' "$m" | tee -a "$LOG"; done
fi
exit "${RC:-0}"
