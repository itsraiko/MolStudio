#!/bin/bash
# MM-GBSA rescoring, tek ligand icin.  Kullanim:
#     WD=<is dizini> LIGDIR=<mol2 dizini> REC=<receptor.pdb> \
#         ./mmgbsa_workflow.bash <ligand.mol2>
#     ls poses | xargs -P 8 -n 1 ./mmgbsa_workflow.bash
#
# GUI bu script'i oldugu gibi cagirir; butun yollar disaridan verilir.
# Tek ligandin tek pozu uzerinde calisir: docking pozu -> antechamber(gaff2)
# -> tleap(ff14SB + gaff2, mbondi3) -> sander belly-minimizasyon -> MMPBSA.py
# tek frame. Ciktisi RESULTS dosyasina "<ligand> <dG>" satiri.

set -uo pipefail

# Nereden cagrilirsa cagrilsin scriptin kendi dizinini kullan (cwd'ye bagimli degil)
wd=${WD:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}

SET=${SET:-run}                                     # kosu etiketi (dosya adlarinda)
LIGDIR=${LIGDIR:-${wd}/poses}                       # girdi .mol2 dosyalari
POSEDIR=${POSEDIR:-${wd}/min-poses}                 # minimize edilmis pozlar
RESULTS=${RESULTS:-${wd}/GBSA_${SET}.dat}           # <ligand> <dG> satirlari
FAILED=${FAILED:-${wd}/GBSA_${SET}.failed}          # basarisiz ligandlar
REC=${REC:-${wd}/receptor_amber.pdb}                # reseptor (hidrojenli, tleap'e hazir)
# prep_receptor_amber.py'nin urettigi disulfid 'bond' satirlari. Bunlar
# tleap.in'e konmazsa, residu adlari CYX olsa bile tleap kopruyu KURMAZ:
# iki kukurtu bagsiz birakir ve komplekse yanlis bir protein girer.
BONDS=${BONDS:-${REC%.pdb}.bonds}
KEEP=${KEEP:-0}                                     # 1 -> ara dosyalari sakla

# MMPBSA.py acilista AMBERHOME'u zorunlu kilar; tanimli degilse
# MMPBSA.py'nin konumundan turet (conda ortami icin dogru sonucu verir).
if [[ -z ${AMBERHOME:-} ]] && command -v MMPBSA.py >/dev/null; then
    _ah=$(dirname "$(dirname "$(command -v MMPBSA.py)")")
    [[ -d ${_ah}/dat/mmpbsa ]] && export AMBERHOME="${_ah}"
fi

# Gerekli araclar kurulu mu (sifir makinede net hata versin)
for _t in antechamber parmchk2 tleap sander ambpdb MMPBSA.py; do
    command -v "${_t}" >/dev/null || {
        echo "HATA: '${_t}' bulunamadi. AmberTools kurulu degil ya da conda ortami aktif degil." >&2
        echo "      Cozum: AmberTools iceren conda ortamini GUI'nin Ayarlar bolumunde secin." >&2
        exit 127; }
done

ligand=${1:?kullanim: $0 (ligand.mol2)}
ligand=$(basename "${ligand}")
base=$(basename "${ligand}" .mol2)

fail() { echo "[${base}] HATA: $*" >&2; echo "${base} $*" >> "${FAILED}"; exit 1; }

[[ -f ${LIGDIR}/${ligand} ]] || fail "ligand bulunamadi: ${LIGDIR}/${ligand}"
[[ -f ${REC}              ]] || fail "reseptor bulunamadi: ${REC}"

mkdir -p "${POSEDIR}" "${wd}/${base}"

# zaten hesaplanmissa tekrar etme (yarida kalan kosuyu devam ettirmek icin)
if grep -qx -- "${base} .*" "${RESULTS}" 2>/dev/null; then
    echo "[${base}] zaten hesaplanmis, atlaniyor"; exit 0
fi

cd "${wd}/${base}" || fail "calisma dizinine girilemedi"

# --- yuk: mol2 ATOM blogundaki kismi yuklerin toplami, en yakin tam sayiya ---
charge=$(awk 'BEGIN{sum=0;in_atom=0}
              /^@<TRIPOS>ATOM/{in_atom=1;next}
              /^@<TRIPOS>/{in_atom=0}
              in_atom&&NF>=9{sum+=$NF}
              END{r=int(sum+0.5); if(sum<0 && sum!=int(sum)) r=int(sum-0.5); print r}' \
              "${LIGDIR}/${ligand}")
[[ -n ${charge} ]] || fail "yuk hesaplanamadi"
echo "[${base}] net yuk = ${charge}"

antechamber -i "${LIGDIR}/${ligand}" -fi mol2 -o LIG.mol2 -fo mol2 \
            -c gas -nc "${charge}" -rn LIG -at gaff2 -j 5 -dr no \
            > antechamber.log 2>&1

# Yedek yol: -c gas bazi ligandlarda "No Gasteiger parameter ... Type: DU"
# ile patliyor (hipervalent S, zor aromatik perception). Bu durumda mol2'de
# zaten bulunan yukleri (ADT/meeko Gasteiger) oldugu gibi kullan.
if [[ ! -s LIG.mol2 ]]; then
    echo "[${base}] -c gas basarisiz, mevcut mol2 yukleriyle tekrar deneniyor"
    antechamber -i "${LIGDIR}/${ligand}" -fi mol2 -o LIG.mol2 -fo mol2 \
                -rn LIG -at gaff2 > antechamber_fallback.log 2>&1
    [[ -s LIG.mol2 ]] && echo "${base}" >> "${wd}/GBSA_${SET}.fallback"
fi
[[ -s LIG.mol2 ]] || fail "antechamber basarisiz (bkz. ${base}/antechamber.log)"

parmchk2 -i LIG.mol2 -f mol2 -o LIG.frcmod -s gaff2
[[ -s LIG.frcmod ]] || fail "parmchk2 basarisiz"

{
cat <<TLEAP
source leaprc.protein.ff14SB
source leaprc.gaff2
source leaprc.water.tip3p
set default PBradii mbondi3
PROT=loadpdb ${REC}
TLEAP
# disulfid koprulerini ligand yuklenmeden ONCE kur: 'bond' satirlari
# PROT birimini adresliyor, combine'dan sonra o ad artik gecerli degil.
[[ -s ${BONDS} ]] && cat "${BONDS}"
cat <<TLEAP
LIG=loadmol2 LIG.mol2
loadamberparams LIG.frcmod
complex = combine {PROT LIG}
saveamberparm complex complex.prmtop complex.inpcrd
saveamberparm PROT receptor.prmtop receptor.inpcrd
saveamberparm LIG ligand.prmtop ligand.inpcrd
quit
TLEAP
} > tleap.in

tleap -f tleap.in > tleap.log 2>&1
# tleap eksik parametreyi ve kurulamayan bagi uyari olarak gecip cikis
# kodu 0 donuyor; prmtop uretilmis olsa bile bunlari gormek gerekiyor.
grep -iE "could not|missing|unknown residue|FATAL" tleap.log | head -20
for p in complex.prmtop receptor.prmtop ligand.prmtop complex.inpcrd; do
    [[ -s ${p} ]] || fail "tleap ${p} uretemedi (bkz. ${base}/tleap.log)"
done

cat > min.in <<MIN
Initial minimisation of rec-lig complex
&cntrl
imin=1,
maxcyc=2500, ncyc=100,
cut=16, ntb=0, igb=0,
ntpr=100,
ntwx=100,
ntwr=100
drms=0.01
ibelly=1,
bellymask=':LIG <@5'
&end
/
MIN

echo "[${base}] minimizasyon..."
sander -O -i min.in \
          -p complex.prmtop \
          -c complex.inpcrd \
          -r min.rst \
          -ref complex.inpcrd \
          -o minim.out
[[ -s min.rst ]] || fail "sander min.rst uretemedi (bkz. ${base}/minim.out)"

ambpdb -p complex.prmtop -c min.rst > "${POSEDIR}/${base}.pdb" 2> ambpdb.log

cat > gbsa.in <<GBSA
mmgbsa  analysis
&general
startframe=1, interval=1, endframe=9999,
verbose=2, keep_files=0, netcdf=1,
strip_mask = ":WAT,Cl-,Na+,K+",
/
&gb
igb=2,
saltcon=0.150,
/
GBSA

echo "[${base}] mmgbsa..."
MMPBSA.py -O -i gbsa.in -o FINAL_RESULTS_GBSA.dat -eo en_pre-frames.dat \
          -cp complex.prmtop -rp receptor.prmtop -lp ligand.prmtop \
          -y min.rst > mmpbsa.log 2>&1
[[ -s en_pre-frames.dat ]] || fail "MMPBSA.py basarisiz (bkz. ${base}/mmpbsa.log)"

GB=$(sed -e '1,/DELTA TOTAL/d' en_pre-frames.dat | awk -F ',' '{print $NF}' | head -n 1)
[[ -n ${GB} ]] || fail "DELTA TOTAL okunamadi"

# paralel kosuda satirlarin birbirine karismamasi icin kilitli yazma
flock "${RESULTS}.lock" -c "echo '${base} ${GB}' >> '${RESULTS}'"
echo "[${base}] dG = ${GB} kcal/mol"

cd "${wd}"
[[ ${KEEP} -eq 1 ]] || rm -rf "${base}"
