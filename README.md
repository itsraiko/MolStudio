# Vina‑CUDA GUI — Starter

## Yapı
```
project/
  requirements.txt
  run.sh
  src/
    __init__.py
    main.py
    ui/
      __init__.py
      main_window.py
      widgets/
        __init__.py
        param_panel.py
    core/
      __init__.py
      config.py
      gpu.py
      runner.py
```

## Kurulum & Çalıştırma
```bash
chmod +x run.sh
./run.sh
# veya
python3 -m pip install -r requirements.txt
python3 -m src.main
```

## İlk Çalıştırma
- Vina‑CUDA ikili dosya yolunu belirtin (örn. `/usr/local/bin/vina-cuda`).
- `receptor.pdbqt` ve `.pdbqt` ligandların bulunduğu klasörü seçin.
- **Yolu Doğrula** → **Docking Başlat**.

> Not: Bu bir MVP'dir. Sonraki adımlar: çoklu GPU, CPU fallback (AutoDock Vina), CSV dışa aktarım, 3D viewer, otomatik hazırlama.
