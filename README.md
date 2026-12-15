# Streamlit App — Kartu Nama OCR + Ekstrak Kontak

Aplikasi web untuk: **upload gambar kartu nama → OCR → ekstrak data kontak (Groq) → CSV**.

## Cara menjalankan

1. Set environment variable dulu (PowerShell):

```powershell
$env:GROQ_API_KEY = "gsk_xxxx"
# HF token sudah tersimpan via `hf auth login`; kalau belum:
$env:HF_TOKEN = "hf_xxxx"
```

2. Jalankan dari folder project:

```powershell
cd "D:\projek OCR"
python -m streamlit run streamlit_app/app.py
```

Aplikasi akan terbuka otomatis di browser (biasanya `http://localhost:8501`).

## Fitur

- Upload banyak gambar sekaligus (png/jpg/jpeg/bmp/webp/tif).
- Pilih mode OCR (`gundam` / `base`).
- Hasil ditampilkan dalam tabel dan bisa **diedit langsung**.
- Download hasil sebagai **CSV** (encoding UTF-8, siap dibuka di Excel).

## Catatan

- OCR memakai Space HF `baidu/Unlimited-OCR` (ZeroGPU) — butuh login HF untuk kuota lebih longgar.
- Ekstraksi memakai Groq model `qwen/qwen3.8-27b`.
- Kolom hasil: `sumber, perusahaan, pic, role pic, Job title, email, telpon kantor, no wa`.
