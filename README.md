<img width="1672" height="941" alt="CardScanAI_OCR_sensor" src="https://github.com/user-attachments/assets/67f9df59-a332-4a74-adce-047775a6d283" />

<img width="1683" height="2715" alt="OCR Flow" src="https://github.com/user-attachments/assets/f9512a4f-fd83-4b87-92cc-e9616247f513" />

# CardScanAI

> Ubah kartu nama jadi data kontak terstruktur dalam hitungan detik.

Aplikasi web (Streamlit) untuk **upload gambar kartu nama → OCR → ekstrak data kontak (DeepSeek via AtmoRouter) → CSV**. Ideal untuk tim sales/marketing yang ingin mengubah tumpukan kartu nama menjadi database prospek siap pakai.

## Alur Kerja

```
🖼️ Upload gambar → 🔍 OCR (RapidOCR / Baidu Unlimited-OCR) → 🧠 Ekstrak kontak (DeepSeek) → 📋 CSV
```

## Struktur Repo

| Path | Keterangan |
|---|---|
| `streamlit_app/app.py` | Aplikasi Streamlit (upload → OCR → ekstrak → CSV) |
| `streamlit_app/requirements.txt` | Dependensi aplikasi web |
| `groq_extract.py` | CLI: ekstrak kontak dari hasil OCR (`output/*.md`) → `final data.csv` |
| `ocr_batch.py` | CLI: OCR batch via Space `baidu/Unlimited-OCR` (Hugging Face) |
| `ocr_rapid.py` | CLI: OCR batch via RapidOCR (lokal, CPU, tanpa kuota) |

## Fitur

- 📥 Upload banyak gambar sekaligus (PNG, JPG, JPEG, BMP, WEBP, TIFF)
- 🎚️ Pilih backend OCR: RapidOCR (lokal) atau Space HF `baidu/Unlimited-OCR`
- 🤖 Klasifikasi data kontak otomatis dengan LLM (memahami konteks posisi acak hasil OCR)
- ✏️ Edit hasil langsung di tabel sebelum export
- ⬇️ Download hasil sebagai **CSV** (UTF-8, siap dibuka di Excel)

## Kolom Hasil

| Kolom | Keterangan |
|---|---|
| `sumber` | Nama file asal |
| `perusahaan` | Nama perusahaan |
| `pic` | Nama kontak (Person In Charge) |
| `Job title` | Jabatan/divisi/departemen lengkap |
| `email` | Alamat email |
| `telpon kantor` | Nomor telepon kantor/landline |
| `no wa` | Nomor WhatsApp/HP |

## Teknologi

| Komponen | Layanan |
|---|---|
| OCR | RapidOCR (lokal, CPU) — opsional: [baidu/Unlimited-OCR](https://huggingface.co/baidu/Unlimited-OCR) (Space HF) |
| Ekstraksi | [AtmoRouter](https://atmorouter.dev) — model `ali/deepseek-v4.1-flash-1214` |
| UI | [Streamlit](https://streamlit.io) |

## Cara Menjalankan (Lokal)

### 1. Clone repo

```bash
git clone https://github.com/Happy-Syahrul-Ramadhan/CardScanAI.git
cd CardScanAI
```

### 2. Install dependensi

```bash
pip install -r streamlit_app/requirements.txt
```

### 3. Set kredensial

Buat file `.streamlit/secrets.toml` di root repo:

```toml
ATMOROUTER_API_KEY = "sk-xxxx"
HF_TOKEN = "hf_xxxx"
```

> - `ATMOROUTER_API_KEY`: dari https://atmorouter.dev/dashboard → API Keys
> - `HF_TOKEN`: dari https://huggingface.co/settings/tokens (untuk kuota ZeroGPU lebih longgar)

### 4. Jalankan

```bash
python -m streamlit run streamlit_app/app.py
```

Aplikasi terbuka di `http://localhost:8501`.

## Alur CLI (batch)

```bash
# 1) OCR semua gambar di input/ (pilih salah satu)
python ocr_rapid.py    # lokal, tanpa kuota
# atau
python ocr_batch.py   # via Space HF baidu/Unlimited-OCR

# 2) Ekstrak kontak dari output/*.md -> final data.csv
python groq_extract.py
```

## Deploy ke Streamlit Cloud

1. Push repo ini ke GitHub.
2. Buka [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Pilih repo ini, branch `main`, main file `streamlit_app/app.py`.
4. **Settings → Secrets**, isi:

```toml
ATMOROUTER_API_KEY = "sk-xxxx"
HF_TOKEN = "hf_xxxx"
```

5. Save & restart. Selesai.

> ⚠️ Jangan commit kredensial ke repository. Gunakan fitur **Secrets** di Streamlit Cloud.

## Catatan

- OCR menggunakan Space publik `baidu/Unlimited-OCR` (ZeroGPU) — kuota gratis terbatas. Tambahkan `HF_TOKEN` agar kuota memakai akun sendiri.
- Model bisa diganti di variabel `MODEL` pada `streamlit_app/app.py` atau `groq_extract.py`.
