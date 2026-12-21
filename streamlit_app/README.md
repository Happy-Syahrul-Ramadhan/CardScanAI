# CardScanAI

> Ubah kartu nama jadi data kontak terstruktur dalam hitungan detik.

Aplikasi web (Streamlit) untuk **upload gambar kartu nama → OCR → ekstrak data kontak (DeepSeek via AtmoRouter) → CSV**. Ideal untuk tim sales/marketing yang ingin mengubah tumpukan kartu nama menjadi database prospek siap pakai.

## Alur Kerja

```
🖼️ Upload gambar → 🔍 OCR (Baidu Unlimited-OCR) → 🧠 Ekstrak kontak (DeepSeek) → 📋 CSV
```

## Fitur

- 📥 Upload banyak gambar sekaligus (PNG, JPG, JPEG, BMP, WEBP, TIFF)
- 🎚️ Pilih mode OCR: `gundam` (preset crop) atau `base`
- 🤖 Klasifikasi data kontak otomatis dengan LLM (memahami konteks posisi acak hasil OCR)
- ✏️ Edit hasil langsung di tabel sebelum export
- ⬇️ Download hasil sebagai **CSV** (UTF-8, siap dibuka di Excel)
- 📊 Kirim langsung ke **Google Sheets** (append otomatis, anti-duplikat berdasarkan kolom `sumber`)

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
pip install -r requirements.txt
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
streamlit run app.py
```

Aplikasi terbuka di `http://localhost:8501`.

## Deploy ke Streamlit Cloud

1. Push repo ini ke GitHub.
2. Buka [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Pilih repo ini, branch `main`, main file `app.py`.
4. **Settings → Secrets**, isi:

```toml
ATMOROUTER_API_KEY = "sk-xxxx"
HF_TOKEN = "hf_xxxx"
```

5. Save & restart. Selesai.

> ⚠️ Jangan commit kredensial ke repository. Gunakan fitur **Secrets** di Streamlit Cloud.

## Kirim ke Google Sheets

Aplikasi bisa langsung menulis hasil ke spreadsheet (mode **append**, hindari duplikat berdasarkan `sumber`).

1. Buat **service account** di [Google Cloud Console](https://console.cloud.google.com) → *IAM & Admin → Service Accounts → Create Service Account*.
2. Aktifkan **Google Sheets API** di project yang sama, lalu generate key (JSON) dan unduh.
3. Buka spreadsheet tujuan → **Share** → tempel email `client_email` dari JSON tadi sebagai *Editor*.
4. Berikan kredensial ke aplikasi, salah satu dari:
   - **Lokal**: simpan file JSON ke `service_account.json` di root project, **atau**
   - **Streamlit Cloud**: tambahkan section `[gcp_service_account]` di Secrets (lihat contoh di `.streamlit/secrets.toml`).

Spreadsheet tujuan dikonfigurasi lewat `SHEET_KEY` dan `SHEET_TAB` di `app.py` (default: tab pertama / `gid=0`).

Aktifkan toggle **"Auto-kirim ke Google Sheets"** di sidebar agar setiap proses otomatis menulis ke spreadsheet, atau pakai tombol **"Kirim ke Google Sheets (append)"** untuk kirim manual.

## Catatan

- OCR menggunakan Space publik `baidu/Unlimited-OCR` (ZeroGPU) — kuota gratis terbatas. Tambahkan `HF_TOKEN` agar kuota memakai akun sendiri.
- Model bisa diganti di variabel `MODEL` pada `app.py`.
