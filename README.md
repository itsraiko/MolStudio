# MolStudio

*Integrated Molecular Modeling Suite*

Docking, yapı tahmini, yeniden skorlama ve moleküler dinamiği tek arayüzde
toplayan bir PySide6 uygulaması.

**© 2026 Alican** · [Kullanım koşulları ve atıf](#lisans)

```
Hazırlık  →  Docking  →  MM-GBSA  →  MD
                ↑
            AlphaFold3
```

| Sekme | Ne yapar | Hangi araçla |
|---|---|---|
| **Hazırlık** | SDF/MOL2/MOL/PDB/SMILES → PDBQT; kristal yapı temizleme | [Meeko](https://github.com/forlilab/Meeko) + `scrub.py` + Open Babel |
| **Docking** | Kütüphane taraması, poz üretimi, 3D/2D görüntüleme | [Vina-ACO](https://github.com/CinarogluLab/Vina-ACO) · [QuickVina2-GPU](https://github.com/DeltaGroupNJUPT/Vina-GPU-2.1) |
| **AlphaFold3** | Sekanstan yapı, protein–ligand ko-katlama, güven skorları | yerel AF3 kurulumu + ColabFold MMseqs2 MSA |
| **MM-GBSA** | Docking pozlarını yeniden sıralama | AmberTools: antechamber → tleap → sander → MMPBSA.py |
| **MD** | Protein–ligand kompleksinin açık çözücüde dinamiği | GROMACS + acpype (GAFF2/AM1-BCC) |
| **İşler** | Kalıcı iş kuyruğu, canlı log, iptal | — |

## Kurulum

Sıfır bir makinede tek komut:

```bash
git clone <depo> MolStudio && cd MolStudio
./install.sh
```

`install.sh` sırayla şunları yapar, her adımı yapılmışsa atlar ve hepsini
`install.log`'a yazar:

1. **Sistem paketleri** — derleyici, CMake, Boost ve Qt'nin çalışma
   kütüphaneleri. Eksik olanları listeleyip sudo ile kurmak için izin ister.
   Taze bir Ubuntu'da bu adım atlanırsa PySide6 kurulur ama pencere açılmaz;
   `libxcb-cursor0` gibi kütüphaneler wheel'in içinde gelmiyor.
2. **Arayüz** — `.venv` sanal ortamı + `requirements.txt`. QtWebEngine da
   kurulur, yani 3D görüntüleyici açık gelir.
3. **conda ortamı** `molstudio-amber` — AmberTools (MMPBSA.py dahil), acpype,
   Open Babel. conda yoksa önce Miniforge kurar.
4. **Vina-ACO** — klonlar ve derler.
5. **GROMACS** — kaynaktan, CUDA ile, `~/tools/gromacs-<sürüm>` altına.
6. **AlphaFold3** — depo, venv, jax[cuda12], alphafold3, `run_af3.sh`.
7. **Başlatıcı** — `~/.local/bin/molstudio` ve masaüstü girdisi.

Sonunda ortamı denetler ve **size kalan işleri** tek tek yazar. Seçenekler:

```bash
./install.sh --yes            # hiç sormadan
./install.sh --gui-only       # yalnızca arayüz
./install.sh --skip-gromacs   # GROMACS derlemesini atla (20–60 dk)
./install.sh --skip-af3       # AlphaFold3'ü atla (birkaç GB)
./install.sh --no-sudo        # sudo çağırma, eksikleri yalnızca yaz
./install.sh --check          # hiçbir şey kurma, durumu göster
```

Kuramadığı iki şey var, ikisi de betiğin sonunda açıkça yazılı:

- **CUDA Toolkit** — sürücü ve çekirdek işi, dağıtıma göre değişiyor. Yoksa
  GROMACS ve AF3 adımları atlanır (CUDA'sız ikililer bu iş akışında işe
  yaramaz), kalanı kurulur.
- **AF3 model ağırlıkları** — indirilebilir bağlantısı yok.

### Çalıştırma

```bash
molstudio                  # install.sh bunu ~/.local/bin altına yazar
./run.sh                   # ya da depodan
.venv/bin/python src/main.py --check    # arayüzü açmadan ortam raporu
```

### Program açılırken her şeyi denetler

Arayüz açılışta bütün dış araçları denetler. Denetim bir alt süreç
çalıştırdığı için ~3 saniye sürüyor; bu yüzden ayrı bir iş parçacığında koşar,
pencere beklemez. Bitince:

- Her şey yerindeyse durum çubuğunda "Ortam tamam (6 araç)" yazar ve kaybolur.
- Eksik varsa sekmelerin üstünde bir şerit belirir: hangi araç eksik ve
  **bunun yüzünden hangi sekmelerin çalışmayacağı**. Şeritte doğrudan kurulum
  penceresini açan bir düğme var.
- GROMACS GPU'suz derlenmişse bu da şeritte yazar — koşu düşmez, sadece
  mertebe kadar yavaşlar, ve bunu başka hiçbir yer söylemiyor.

Şerit gizlenebilir ama "bir daha gösterme" yok: eksik araç duruyorsa sonraki
açılışta yine çıkar. Elle yeniden denetlemek için `Araçlar → Ortamı yeniden
denetle`.

Arayüz, hiçbir harici araç kurulu olmasa da açılır; eksik bir araç yalnızca
kendi sekmesini etkiler.

### Kurulum düğmeleri

**Hepsi tek yerde: `Araçlar → Kurulum ve ortam…` (Ctrl+K).** O pencere her dış
aracı, bulunup bulunmadığını ve kendi kurulum düğmesini bir arada gösterir.
Aynı düğmeler ilgili sekmelerin altında da duruyor.

| Araç | Nerede | Ne yapar | Sınırı |
|---|---|---|---|
| **Vina-ACO** | Docking | Depoyu klonlar, `build.sh` ile derler | — |
| **QuickVina2-GPU** | Kurulum penceresi | Vina-GPU-2.1'i klonlar, `make source` ile derler | OpenCL başlıkları + `libOpenCL` gerekir |
| **Meeko** | Hazırlık | conda-forge → `molstudio-prep` ortamı (meeko, rdkit, openbabel) | — |
| **AmberTools** | MM-GBSA | conda-forge → `molstudio-amber` ortamı | birkaç GB indirme |
| **acpype** | MD | Aynı ortama `acpype` + `openbabel` | — |
| **GROMACS** | MD | Kaynaktan, CUDA ile, `~/tools/gromacs-<sürüm>` altına | 20–60 dk derleme |
| **AlphaFold3** | AlphaFold3 | Depo + venv + `jax[cuda12]` + `alphafold3`, `run_af3.sh` | **ağırlıkları kuramaz** |
| **Kurulumu denetle** | AlphaFold3 | Var olan kurulumu baştan sona sınar | hiçbir şeyi değiştirmez |

Hepsi iş kuyruğuna düşer: arayüzü kapatsanız da sürer, logu kalır.

Sık sorulan üç şeyin cevabı:

- **"MMPBSA kur" yok**, çünkü `MMPBSA.py` AmberTools paketinin içinde geliyor.
  **AmberTools kur** altı aracın (antechamber, parmchk2, tleap, sander,
  ambpdb, MMPBSA.py) hepsini tek tek sınar.
- **"Kuvvet alanı kur" yok**, çünkü ff19SB dahil bütün kuvvet alanları
  GROMACS'in kendisiyle geliyor (bkz. aşağıdaki MD bölümü).
- **GROMACS conda'dan kurulmuyor.** conda-forge'daki paket CPU derlemesi;
  kendi CUDA derlemenizin önüne geçerse MD'yi iki kat değil, iki mertebe
  yavaşlatır ve bunu hiçbir yerde söylemez. Bu yüzden kaynaktan, `GMX_GPU=CUDA`
  ile derleniyor ve kurulan ikilide CUDA desteği gerçekten var mı diye
  sınanıyor. Ev dizinine kurulduğu için `sudo` gerekmiyor. Derleme paralelliği
  **boş belleğe göre** sınırlanır: bu makinede `nproc` 32 ama `make -j32` nvcc
  ile belleği taşırıp "Killed" diye, sebebi görünmeden düşüyor.

**AF3 ağırlıkları kurulamıyor.** İndirilebilir bir bağlantısı yok: Google
parametreleri bir başvuru formuyla ve koddan ayrı bir kullanım şartıyla
veriyor. Kurulum işi o adıma kadar her şeyi yapar, sonra ne yapılacağını yazıp
durur.

`AF3 kur` yolun her yerinde mutlak yol kullanır. Kurulumu başka bir makineye
kopyalarsanız `run_af3.sh` içindeki `AF3=` satırını düzeltmek **yetmez**:
editable kurulum yüzlerce mutlak yolu `.pth`/`.py` dosyalarına gömüyor,
`venv/bin/pip install -e .` yeniden çalıştırılmalı. **Kurulumu denetle** bunu
da sınar.

### Hazırlık (Meeko)

Docking motorları PDBQT bekler; kristal yapılardan ve çizim programlarından
çıkan dosyalar hiçbir zaman doğrudan hazır değildir. Bu sekme ikisini de
çeviriyor.

**Ligand tarafı.** `.sdf`, `.mol2`, `.mol`, `.pdb` ve SMILES (`.smi`) girdi
olarak kabul ediliyor. Akış: `scrub.py` (3B koordinat + protonasyon) →
`mk_prepare_ligand.py` → PDBQT. `.mol2` önce Open Babel ile SDF'e çevriliyor
(Meeko mol2'yi RDKit üzerinden okuyamıyor).

> **`scrub.py` kapatılabilir ama sessiz değil.** Meeko 3B koordinat ve doğru
> protonasyon *bekler*, kendisi üretmez. 2B bir SDF'i doğrudan Meeko'ya vermek
> "çalıştı" der ve bütün atomları düzlemde olan bir PDBQT yazar; docking de
> çöker değil, anlamsız sonuç verir. Kutucuğun yanındaki not bunu söylüyor.

> **Ad çakışması.** Meeko çıktı adını molekülün **adından** türetiyor. İki
> girdide aynı ad geçerse ikincisi birincisini ezer. Ölçtüm: 3 girdiden
> (2 + 2 + 1 molekül) tek dizine yazdırınca 5 yerine 2 dosya çıkıyordu ve
> hiçbir uyarı yoktu. Artık her girdi kendi alt dizinine yazıyor, sonra düz
> dizine taşınıyor; çakışanlara girdi adı ekleniyor (`AZM__pair3d.pdbqt`) ve
> işin sonunda kaç tane olduğu raporlanıyor.

**Reseptör tarafı.** Araya bir **envanter** adımı girdi: yapı taranıyor,
protein dışı her kalıntı türü (ko-kristal ligand / metal / glikan / kriyo
katkısı / su) tabloda listeleniyor, kullanıcı neyin kalacağını işaretliyor, ve
*temizlenmiş* PDB Meeko'ya öyle gidiyor. Bu adım iki gerçek hatanın önüne
geçmek için var:

- **Ko-kristal ligand ve sular reseptörde kalıyor.** 6Q4G'yi doğrudan
  `mk_prepare_receptor.py`'a verdiğimde çıkan PDBQT'de HJK ligandının 40 atomu
  ve 642 su atomu duruyordu — cebi dolu bir reseptöre docking. Meeko yalnızca
  `HJK not in residue_templates` diye bir `RuntimeWarning` basıp devam ediyor.
- **Glikanlar işi tamamen durduruyor.** 3IAI'de NAG/MAN/BMA yüzünden
  `Template generation failed … linking fragments` ile düşüyor.

**Metaller varsayılan olarak KALIYOR**, ko-kristal ligand varsayılan olarak
**çıkıyor**. hCA IX gibi hedeflerde Zn cebin kendisi; temizlenmiş yapıyla Meeko
onu doğru tipliyor (`+2.000`, tip `Zn`). Alternatif konumlar da tek bir harfe
indiriliyor ve harf siliniyor — bırakılırsa Meeko yine
`residues with alternate location` deyip duruyor.

Kutu, tercihen bir **referans ligand PDB**'sinden çıkarılıyor
(`--box_enveloping` + dolgu); yoksa Docking sekmesindeki kutu kullanılıyor.
`.gpf` (AutoGrid girdisi) istenmişse kutu **zorunlu**: Meeko kutusuz
`missing box center to write .gpf file for autogrid4` deyip çıkış 2 ile düşüyor.

İş bittiğinde hazırlanan reseptör ve ligand dizini Docking sekmesine
kendiliğinden yazılıyor.

### Docking motorları

İki motor var; Docking sekmesinin başındaki açılır listeden seçiliyor. İkisi de
aynı PDBQT'yi okuyup `<ad>_out.pdbqt` yazar, yani sonuç tablosu, poz ayırma,
MM-GBSA ve MD akışı ikisinde de aynı çalışır. Fark **aramada**:

| | Vina-ACO | QuickVina2-GPU |
|---|---|---|
| Donanım | CPU (`--cpu` ile ölçeklenir) | GPU, OpenCL |
| Arama | karınca kolonisi (ya da stok Vina MC) | Monte Carlo, binlerce paralel hat |
| Skorlama | vina, vinardo, ad4 | yalnızca vina |
| Güçlü yanı | poz tahmini | kütüphane taraması |
| Bu makinede (RTX 5060, tek ligand) | `fast` ön ayarı ~1 s | 2.4 s (ilk koşuda ızgara kurulumu dahil) |

Motorun yolu motora göre **ayrı** saklanıyor: listeden geçiş yapınca alan
kendiliğinden o motorun ikilisine dönüyor. Tek bir alanda tutmak, bir motorun
ikilisini diğerine vermek demek olurdu.

#### QuickVina2-GPU

```bash
git clone https://github.com/DeltaGroupNJUPT/Vina-GPU-2.1.git ~/tools/Vina-GPU-2.1
cd ~/tools/Vina-GPU-2.1/QuickVina2-GPU-2.1
sed -i "s|^WORK_DIR=.*|WORK_DIR=$PWD|" Makefile    # depoda yazarın yolu gömülü
make source                                        # -> QuickVina2-GPU-2-1
```

Üç tuzağı var, üçü de "koşu başarıyla biter" ya da "sebebi görünmeden çöker"
cinsinden:

- **`--opencl_binary_path` verilmezse program segfault atar.** Ölçtüm: çıkış
  139, log `GPU Device: …` satırında kesiliyor. Varsayılanı `.` olduğu için
  kendi dizininden çalıştırınca sorunsuz, başka yerden çalıştırınca çöküyor.
  MolStudio bayrağı **her** çağrıda veriyor.
- **Depodaki hazır `Vina-GPU` ikilisi bu makinede çalışmıyor**:
  `libboost_program_options.so.1.77.0` arıyor ve sistemde 1.83 var. Arayüz
  önce `Makefile`'ın ürettiği `QuickVina2-GPU-2-1` adına bakar.
- **`Kernel1_Opt.bin` / `Kernel2_Opt.bin` ikilinin yanında olmalı.** Yoksa ilk
  koşu onları derler (dakikalar). Kurulum işi derleme biter bitmez bir kez
  çalıştırıp bu gecikmeyi öne alıyor; **Doğrula** düğmesi de eksikse söylüyor.

`--thread` paralel arama hattı sayısıdır (varsayılan 8000). Büyük kutuda GPU
belleğini doldurabilir.

#### Vina-ACO

Hazır ikili dağıtılmıyor, derlemek gerekiyor (C++14, CMake ≥ 3.16, Boost):

```bash
git clone https://github.com/CinarogluLab/Vina-ACO.git ~/tools/Vina-ACO
cd ~/tools/Vina-ACO && bash build.sh      # -> bin/vina_aco
```

Arayüz `~/tools/Vina-ACO/bin/vina_aco`, `~/Vina-ACO/bin/vina_aco`, depo
içindeki `bin/` ve `PATH` sırasıyla ikiliyi kendisi arar.

`build.sh`, `BOOST_ROOT` yoksa `CONDA_PREFIX`e bakıyor. Bir conda ortamı
etkinken derlerseniz Boost'u o ortamda arar ve çoğu zaman düşer; sistem
Boost'uyla derlemek için:

```bash
env -u CONDA_PREFIX -u BOOST_ROOT bash build.sh
```

**Arama ayarları.** `--search aco` karınca kolonisini, `--search mc` stok Vina
Monte Carlo'sunu kullanır (aynı derleyici ve tohumla stok Vina ile birebir aynı
pozları verir). Ön ayarlar, deponun kendi karşılaştırmasında (PoseBusters +
Astex Diverse, 501 kompleks, üç tohum, tek çekirdek):

| ön ayar | top-1 (RMSD ≤ 2 Å) | süre/ligand |
|---|---:|---:|
| `fast` | %36.7 | 0.63 s |
| `balanced` (varsayılan) | %41.7 | 0.83 s |
| `accurate` | %47.0 | 2.19 s |
| Vina MC exh 8 (karşılaştırma) | %50.4 | 37.9 s |

Bu sayılar tek bir makinede ölçülmüş; sizde farklı çıkar. Önemli olan denge:
`accurate`, Vina exh 8'e yakın doğruluğu ~17 kat daha ucuza veriyor. MM-GBSA ve
MD'ye giden pozlar için `accurate` kullanın — her ikisi de tek bir pozdan
başlıyor ve yanlış bir poz sessizce makul görünen bir sayı üretiyor.

ACO'da `--exhaustiveness` bağımsız **koloni** sayısıdır, Vina MC'deki anlamı
değil. Arayüzde 0 bırakılırsa `vina_aco` kendi varsayılanını kullanır.

### AlphaFold3

`run_af3.sh` içeren bir AF3 kurulumu gerekiyor. Arayüz `~/alphafold3`,
`~/alphafold3_run3` ve `~/af3` dizinlerine bakar; kurulumu başka bir yere
taşıdıysanız `run_af3.sh` içindeki mutlak `AF3=` yolunun da güncellenmesi
gerektiğini söyler.

**MSA kaynağı önemlidir.** AF3'ün kendi veri hattı ~630 GB veritabanı istiyor.
`public_databases` boşsa AF3 sessizce tek-sekans moduna düşer ve sonuç
kullanılamaz hale gelir (aynı girdide pTM 0.46 / ligand ipTM 0.06; ColabFold
MSA'sı ve şablonlarla pTM 0.96 / ipTM 0.86). Bu yüzden varsayılan kaynak
ColabFold MMseqs2'dir ve veritabanı boşken AF3 hattı seçilirse iş başlatılmaz.

Arayüzün bildiği ve elinizden aldığı tuzaklar:

- Şablon `mmcifPath`'i mutlak yazılır (göreli yol JSON'un kendi dizinine göre
  çözülüp `jobs/jobs/...` gibi ikiye katlanıyor).
- Elle verilen a3m temizlenir: MMseqs2 çıktıları NUL byte ile bitiyor ve
  B/J/O/U/Z harfleri taşıyabiliyor; ikisi de AF3'u **ağırlıklar yüklendikten
  sonra** durduruyor.
- `unpairedMsa`, `pairedMsa` ve `templates` üçü birden yazılır (AF3'un şartı);
  monomerde `pairedMsa: ""`.
- Şablon sayısı 4'ü geçmez: `max_templates` pipeline.py'de sabit, fazlası
  sessizce yok sayılıyor.
- Tohumlar partilere bölünür. AF3 bir koşudaki bütün tohumları bellekte tutup
  sona kadar hiçbir şey yazmıyor; 50 tohumluk bir koşu 49'uncuda ölürse elde
  hiçbir şey kalmaz. Partiler diske inerek ilerler ve iş yeniden başlatılırsa
  biten partiler atlanır.

**Stereokimya uyarısı:** AF3 SMILES'taki stereo etiketlerini yok sayıyor. Kiral
bir merkez varsa elini rastgele seçiyor ve merkezi düzleştirebiliyor; pLDDT,
ipTM ve ranking skoru bundan etkilenmediği için normal kontroller sorunu
göstermiyor. Çıkan yapının stereokimyasını ayrıca denetleyin.

Katalitik bir metal varsa CCD kodunu (örn. `ZN`) mutlaka ekleyin: metalsiz
katlanan bir aktif bölge gerçeğe uymaz.

### MM-GBSA

AmberTools gerekiyor: `antechamber`, `parmchk2`, `tleap`, `sander`, `ambpdb`,
`MMPBSA.py`. Arayüz conda ortamlarını tarar (`amber`, `ambertools`, `mdprep`…)
ve hangisinde ne eksik olduğunu söyler. Pozları `.mol2`'ye çevirmek için
`obabel` de gerekli.

Hat: docking pozu → antechamber (GAFF2, yük mol2'den) → tleap (ff14SB + gaff2,
`mbondi3`) → sander belly-minimizasyon (`:LIG <@5`) → MMPBSA.py (`igb=2`,
0.15 M), tek kare.

Reseptör **PDBQT değil, hidrojenli PDB** olmalı; tleap PDBQT'nin atom tiplerini
okuyamaz. Arayüz reseptörü otomatik hazırlar
(`src/assets/scripts/prep_receptor_amber.py`):

- Disülfitler `CYX` olarak yeniden adlandırılır, `HG` hidrojeni atılır ve
  tleap'e `bond` satırları verilir. **Yalnızca adı CYX yapmak yetmez** —
  `bond` satırı olmadan tleap köprüyü kurmaz, iki kükürdü bağsız bırakır.
- Metale bakan histidinler `HID`/`HIE` olur: koordine eden azot protonsuz
  kalmalı, yoksa hidrojen metalle üst üste biner.
- Yapılan her değişiklik loga tek tek yazılır; sessiz "düzeltme" yok.

Paralel koşuda her ligand kendi alt dizinine iniyor. Bu bir ayrıntı değil:
antechamber scratch dosyalarını (`ANTECHAMBER_*.AC`, `ATOMTYPE.INF`) çalışma
dizinine sabit adlarla yazıyor; aynı dizinden paralel koşan iki ligand
birbirinin yüklerini alıyor ve bu hiçbir yerde hata vermiyor.

**Çıkan sayı bir yeniden sıralama ölçüsüdür, mutlak bağlanma serbest enerjisi
değil.** Tek kareden hesaplanır, entropi içermez; büyüklüğü, hatta işareti
minimizasyon seçimlerine duyarlıdır. Ki/IC50 ile karşılaştırırken sıralamaya
bakın, değere değil.

> Bilinen tutarsızlık: `mbondi3` yarıçap seti aslında `igb=8` için tanımlı;
> protokol `igb=2` ile koşuyor. Bu, doğrulanmış protokolden olduğu gibi
> devralındı — sayıları değiştirmemek için dokunulmadı. Sıfırdan kuruyorsanız
> `igb=2` ↔ `mbondi2`, `igb=8` ↔ `mbondi3` eşleşmesini düşünün.

### MD

GROMACS (`gmx`) ve `acpype` gerekiyor; `.pdbqt` pozlar için `obabel`.

**Kuvvet alanı ve su modeli.** İkisi de sabit liste değil: kurulu GROMACS'in
`share/gromacs/top/` dizini okunur, kuvvet alanları `*.ff` dizinlerinden, su
modelleri o kuvvet alanının kendi `watermodels.dat`'ından gelir. Sabit bir
liste, bu makinede olmayan bir kuvvet alanını ya da o kuvvet alanının
tanımadığı bir su modelini seçtirir; ikisi de `pdb2gmx`i düşürür.

Varsayılan **ff19SB + OPC** (`amber19sb.ff`). GROMACS 2026 ikisini de getiriyor
— ayrıca kurulum gerekmez, bu yüzden bu sekmede "kuvvet alanı kur" düğmesi de
yok. ff19SB torsiyonları OPC çözücüsü içinde türetildi ve GROMACS'in kendi
`forcefield.doc`'u ikisini birlikte "recommended" diye işaretliyor; başka bir su
modeli seçerseniz panel uyarı verir ama engellemez.

OPC dört bölgeli bir model: her suda sanal bir bölge (MW) var. Pratikte iki
sonucu oluyor:

- Çözücü kutusu site sayısına göre seçilir (`SOLVENT_BOX`): OPC/TIP4P-Ew →
  `tip4p.gro`, OPC3/TIP3P/SPC/E → `spc216.gro`. Dört bölgeli bir modeli
  `spc216` ile çözmek her molekülde bir atom eksik bırakır ve grompp
  "atom name … does not match" ile düşer. Kutusu bilinmeyen bir su modeli
  listelenmez.
- Atom sayısı ~%30 artar, hız buna göre düşer. Ölçülen: hCA IX + ligand,
  38 131 atom, RTX 5060 Laptop üzerinde **174 ns/gün**.

İyon dosyasını `pdb2gmx` su modeline göre kendisi seçiyor
(`amber19sb.ff/ions_opc.itp`); elle bir şey yapmak gerekmiyor.

Akış: ligand pozu → acpype (GAFF2/AM1-BCC) → `pdb2gmx` → topoloji birleştirme →
kutu/çözücü/iyon → EM → NVT → NPT → üretim → analiz (RMSD, RMSF, Rg, ligand
RMSD, H-bağ, son kare).

- Topoloji birleştirme `src/assets/scripts/merge_topology.py` ile yapılır.
  acpype `[ atomtypes ]` ve `[ moleculetype ]`'ı tek dosyaya yazıyor; GROMACS
  ise bütün atom tiplerinin ilk `[ moleculetype ]`'tan önce gelmesini şart
  koşuyor, dosyayı olduğu gibi `#include` etmek düşüyor. Script dosyayı ikiye
  böler, `#include`'ları doğru yere sokar ve ligandı `[ molecules ]` bölümünde
  proteinden hemen sonraya koyar — sıra koordinat dosyasıyla birebir aynı
  olmalı, yoksa grompp sistemi sessizce yanlış kurar.
- Ligand için ayrı bir konum kısıtı (`-DPOSRES_LIG`) üretilir: proteinin
  `posre.itp`'si ligandı kapsamıyor ve bunu hiçbir yerde söylemiyor.
- Sıcaklık iki banyoda bağlanır (`Solute` / `Solvent`); index grupları
  `make_index.py` ile, `make_ndx`'in kendi numaralarını okuyarak kurulur —
  numarayı sabit yazan bir script başka bir sistemde sessizce yanlış grubu
  seçiyor.
- Dengelemede `C-rescale`, üretimde `Parrinello-Rahman` kullanılır; kısıtlı
  aşamalarda `refcoord-scaling = com` ve `comm-mode = None`.
- Metal iyonları bağsız (nonbonded) kurulur. Açık çözücüde bu doğru davranır;
  asıl risk kısıtsız minimizasyonda metal–ligand mesafesinin kapanmasıdır, bu
  yüzden dengelemede metaller de kısıtlı gruba girer. Koşu sonunda mesafeyi
  denetleyin.
- Üretimde `-cpi` kullanılır ve tamamlanmış adımlar atlanır: yarıda kalan bir
  işi yeniden başlatmak baştan başlatmaz, kaldığı yerden sürer.
- `-update gpu` yalnızca üretimde verilir; kısıtlı aşamalarda desteklenmiyor ve
  mdrun orada sessizce CPU'ya düşüyor.

mdp şablonları `src/assets/mdp/` altında, okunur ve yorumlu. "Yalnızca sistemi
hazırla" seçeneği topolojiyi ve kutuyu üretip durur — sistemi kümede koşacaksanız.

## İş kuyruğu

AF3, MM-GBSA ve MD saatler, bazen günler sürüyor. Bu işler arayüzün içinde
değil, ayrı birer oturumda (`setsid`) koşuyor: arayüzü kapatmak onları
durdurmaz, tekrar açtığınızda kuyrukta kaldıkları yerden görünürler.

Her işin diskte bir dizini var:

```
~/.molstudio/jobs/<job_id>/
    job.json   ne olduğu ve parametreleri
    run.sh     üretilen kabuk script'i — elle de koşar
    log.txt    birleşik stdout+stderr, canlı
    status     QUEUED | RUNNING | DONE | FAILED | CANCELLED
    pid        süreç grubu id'si
```

`run.sh`'in elle koşabilir olması bilinçli: bir iş düştüğünde aynı komutu
terminalde tekrar edip hatayı yerinde görebiliyorsunuz. Durumu belirleyen tek
kaynak `status` dosyası ve onu script'in kendisi yazıyor; `RUNNING` yazılı ama
süreç yoksa iş ölmüş sayılır, "koşuyor" diye gösterilmez.

İptal, süreç grubunun tamamını vurur (`killpg`) — `gmx` ve `sander` alt
süreçleri geride kalmasın diye.

## Yapı

```
src/
  main.py
  core/
    config.py        ayarlar (~/.molstudio/config.json)
    jobs.py          kalıcı iş kuyruğu
    tools.py         harici araç keşfi
    runner.py        docking koşusu (motordan bağımsız)
    engines.py       motor kaydı: Vina-ACO, QuickVina2-GPU
    vina_aco.py      Vina-ACO ikilisi: bulma + derleme işi
    prepare.py       Meeko hazırlığı + yapı envanteri/temizleme
    af3.py           AF3 girdisi, koşusu, sonuç okuma
    mmgbsa.py        MM-GBSA iş üretimi
    md.py            GROMACS/acpype iş üretimi
    autosite.py      bağlanma cebi tahmini
    gpu.py           nvidia-smi sorgusu
  ui/
    main_window.py
    widgets/         prepare, param, result, viewer_2d/3d, job, af3,
                     mmgbsa, md panelleri
  assets/
    mdp/             GROMACS mdp şablonları
    scripts/         mmgbsa_workflow.bash, prep_receptor_amber.py,
                     merge_topology.py, make_index.py
```

3D görüntüleyici QtWebEngine istiyor (`pip install PySide6-Addons`; 3Dmol.js
depoda geliyor).
Yoksa arayüz yine açılır, yalnızca o panelin yerinde bir açıklama durur;
docking, AF3, MM-GBSA ve MD etkilenmez.

## Çalışma alanı

Sol menüdeki sekiz sayfaya sırayla Alt+1 ile Alt+8 arasındaki kısayollardan
ulaşabilirsiniz. F11 tam ekranı açıp kapatır. Dar pencerelerde menü simgelere
dönüşür. Görünüm menüsünden temayı değiştirebilirsiniz.

- Ana sayfa kalıcı kuyruktaki işleri gösterir. Uygulama içinde çalışan
  Docking işlemi bu sayılara dahil değildir. Sistem ölçümleri Linux üzerinde
  /proc ve ilk NVIDIA kartı için nvidia-smi kullanır. Çizgi, ölçüm alınamadığını belirtir.
- Projelerim klasörleri ve otomatik kaydedilen notları yerel kullanıcı
  ayarlarında tutar. PDF raporu klasör yolunu ve notları içerir. Kayıtlar
  hesaplama ayarlarını veya çıktı klasörlerini değiştirmez.
- Grafikler sayfasında başlıklı CSV veya TSV dosyalarını birlikte seçin.
  Ortak sayısal sütunları karşılaştırın. Grafik araç çubuğuyla yakınlaştırın
  veya grafiği PNG, SVG ya da PDF olarak kaydedin.

### Tercihler ve proje arşivleri

- **Tercihler → Dil** menüsünden Türkçe veya İngilizce seçin. Değişiklik
  sonraki açılışta uygulanır. Bazı teknik açıklamalar, hata iletileri ve
  dış araçların günlükleri özgün dilinde kalır.
- Açılış animasyonunu tıklayarak geçebilir veya Tercihler'den kapatabilirsiniz.
- MolStudio açıkken tamamlanan veya başarısız olan işler için masaüstü
  bildirimleri gönderilir. Görünürlük masaüstü ortamına ve bildirim izinlerine
  bağlıdır. Tercihler'den kapatabilirsiniz.
- **Projelerim → Arşivle** seçili klasörün tüm normal dosyalarını, gizli
  dosyaları, boş klasörleri ve notların o anki halini yeni bir ZIP'e yazar.
  Hedefi proje dışında seçin. Mevcut ZIP dosyalarının üzerine yazılmaz.
  Arşiv şifresizdir. Tutarlı bir kopya için dosyalara yazma bitince arşivleyin.
  Harici çıktılar, genel ayarlar ve uygulamanın ayrı iş kuyruğu otomatik
  olarak arşive eklenmez.
- Sembolik bağlar: dosyaya giden bir bağ içeriğiyle arşive yazılır — docking
  çıktısı ligandları `_batch_ligands/` altına böyle diziyor, yoksa hiçbir
  docking klasörü arşivlenemezdi. Dizine giden bağlar (döngü ve proje dışı
  ağaç riski) ile özel dosyalar atlanır; atlananlar arşiv bitince sayısı ve
  adlarıyla birlikte yazılır.
- **Projelerim → Arşiv aç** bir MolStudio ZIP'ini seçilen konumun altındaki
  yeni bir klasöre çıkarır ve notlarıyla birlikte projelere ekler.

## Testler

Testler yalnızca standart kütüphaneyi kullanır:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
```

| Dosya | Neyi kilitliyor |
|---|---|
| `test_prepare.py` | yapı envanteri, temizleme (metal kalır, ligand/su gider), altloc harfinin silinmesi, üretilen scriptlerin sözdizimi |
| `test_engines.py` | motor başına komut kurulumu; özellikle QuickVina'nın `--opencl_binary_path`'i ve iki motorun bayraklarının birbirine karışmaması |
| `test_jobs_wrapper.py` | iş durumunun, gövde `cd` etse ya da kendi `EXIT` trap'ini kursa da doğru raporlanması |
| `test_project_archive.py` | proje arşivi: sembolik bağlar, hedef çakışması |

## Lisans

MolStudio'nun ticari olmayan akademik, eğitim amaçlı ve kişisel kullanımı
ücretsizdir. MolStudio ile ürettiğiniz çalışmaları yayımlarken, sunarken
veya paylaşırken Alican'a ve MolStudio'ya atıf yapın ve depo bağlantısını
ekleyin. Önerilen atıf biçimi aşağıdadır.

> Alican (2026). *MolStudio: Integrated Molecular Modeling Suite*
> [Computer software]. https://github.com/itsraiko/MolStudio

Kullandığınız sürümü veya commit kimliğini de ekleyebilirsiniz.

**Ticari kullanımdan önce Alican'dan yazılı izin alın.** Şirket içi ticari
Ar-Ge, ücretli danışmanlık ve ticari ürünlere entegrasyon da bu kapsamdadır.
İzin talebinizi [depo üzerinden](https://github.com/itsraiko/MolStudio/issues) iletin. Talep göndermek tek
başına izin sağlamaz.

Yazılımın yeniden dağıtımı ve alt lisanslanması ayrıca yazılı izne tabidir.
Üçüncü taraf bileşenlerinin kendi koşulları geçerlidir.
[Tam lisans metnini okuyun](LICENSE).

### Üçüncü taraf

3Dmol.js 2.5.3 (BSD-3-Clause) `src/ui/static/` altında birlikte dağıtılıyor.
Telif notu `src/ui/static/3Dmol-LICENSE.txt` dosyasında; yeniden dağıtımda
korunması gerekiyor.
