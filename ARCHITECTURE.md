# Arsitektur Proyek — CardScanAI

> Ubah kartu nama menjadi data kontak terstruktur dalam hitungan detik.

Proyek ini mengubah gambar kartu nama menjadi tabel kontak (CSV) melalui dua tahap utama: **OCR** (membaca teks dari gambar) dan **Ekstraksi LLM** (mengubah teks acak menjadi field terstruktur).

---

## 1. Gambaran Umum

```
┌──────────────┐     ┌─────────────────────┐     ┌──────────────────────┐     ┌───────────────┐     ┌──────────────────┐
│  input/      │     │  Lapisan OCR        │     │  Lapisan Ekstraksi   │     │  output/ CSV  │     │  Google Sheets   │
│  (*.jpeg)    │ ──▶ │  (gambar → teks)    │ ──▶ │  (teks → JSON/CSV)   │ ──▶ │  *.md, CSV    │ ──▶ │  (append,        │
│  gambar      │     │                     │     │  DeepSeek LLM        │     │  data final   │     │   anti-duplikat) │
└──────────────┘     └─────────────────────┘     └──────────────────────┘     └───────────────┘     └──────────────────┘
```

### Flowchart Alur Proses di Streamlit (app.py)

Alur lengkap dari awal (upload) sampai data masuk ke Google Sheets:

```
                     +----------------------------------------+
                     | 1. INPUT (browser)                     |
                     |    Upload gambar (banyak) / Kamera     |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 2. PILIH BACKEND OCR  (sidebar)        |
                     |    rapid (lokal, CPU)                  |
                     |    space (baidu/Unlimited-OCR, HF)     |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 3. Klik "Proses Semua"                 |
                     |    load ATMOROUTER_API_KEY (LLM)       |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 4. LOOP setiap file gambar             |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 4a. OCR  (gambar -> teks)              |
                     |     rapid : RapidOCR lokal             |
                     |     space : HF Space (streaming)       |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 4b. Ekstraksi  (teks -> JSON)          |
                     |     DeepSeek via AtmoRouter             |
                     |     model: ali/deepseek-v4.1-flash-1214 |
                     |     (retry bila JSON kosong/invalid)   |
                     +----------------------------------------+
                                       |
                             +---------+-----------+
                             |                     |
                        data ada              data kosong
                             |                     |
                             v                     v
                  +------------------+   +--------------------------+
                  | 5a. Buat baris   |   | 5b. Warning + skip       |
                  | (7 kolom kontak) |   | (tidak masuk CSV/Sheets) |
                  +------------------+   +--------------------------+
                             |
                             v
                     +----------------------------------------+
                     | 6. Simpan ke saved_data.csv             |
                     |    merge anti-duplikat by 'sumber'      |
                     +----------------------------------------+
                                       |
                                       v
                     +----------------------------------------+
                     | 7. Tampilkan tabel + Download CSV       |
                     |    (bisa edit via st.data_editor)       |
                     +----------------------------------------+
                                       |
                             +---------+-----------+
                             |                     |
                       (auto_sync ON)      (tombol manual
                                           "Kirim ke Sheets")
                             |                     |
                             +---------+-----------+
                                       v
                     +----------------------------------------+
                     | 8. GOOGLE SHEETS  (append)             |
                     |    push_rows_to_sheets()               |
                     |    gspread + Service Account (GCP)     |
                     |    anti-duplikat by 'sumber'           |
                     |      - baris baru  -> append           |
                     |      - sudah ada   -> skip (0 baris)   |
                     +----------------------------------------+
```

### Flowchart Alur CLI (batch)

```
input/*.jpeg
   │
   ▼
[OCR]  ocr_rapid.py (RapidOCR lokal)   ATAU   ocr_batch.py (HF Space)
   │                                              │
   └────────────── output/<nama>/<nama>.md ───────┘
   │
   ▼
[Ekstraksi]  groq_extract.py  (DeepSeek via AtmoRouter)
   │
   ▼
final data.csv
```

### Secret & Backend (ringkas)

| Secret | Dipakai oleh | Fungsi |
|---|---|---|
| `ATMOROUTER_API_KEY` | `app.py`, `groq_extract.py` | LLM (wajib) |
| `HF_TOKEN` | `app.py` (mode space), `ocr_batch.py` | Kuota HF (opsional) |
| `GCP_SERVICE_ACCOUNT_JSON` | `app.py` (`push_rows_to_sheets`) | Google Sheets (opsional) |

| Backend OCR | File | Keterangan |
|---|---|---|
| RapidOCR (lokal) | `ocr_rapid.py` / `app.py` (default) | tanpa internet/kuota |
| HF Space | `ocr_batch.py` / `app.py` (mode space) | streaming + `clean_text()` + `.error.txt` |

### Dua jalur penggunaan

1. **Web (Streamlit)** — upload interaktif dari browser, langsung OCR → LLM → CSV → Sheets (flowchart atas).
2. **CLI (batch)** — proses seluruh folder `input/` sekaligus dengan dua script terpisah (`ocr_*.py` lalu `groq_extract.py`).

Keduanya memakai lapisan OCR dan ekstraksi yang sama (`run_ocr()` & `extract_contact()`).

---

## 2. Struktur Direktori

```
projek OCR/
├── ocr_rapid.py          # OCR lokal (RapidOCR, CPU, tanpa internet/kuota)
├── ocr_batch.py          # OCR via Space Hugging Face (baidu/Unlimited-OCR, ZeroGPU)
├── groq_extract.py       # Ekstraksi kontak dari *.md → final data.csv (DeepSeek via AtmoRouter)
├── final data.csv        # Hasil akhir gabungan (sumber, perusahaan, pic, ...)
│
├── input/                # Gambar kartu nama sumber
├── output/               # Hasil OCR, satu folder per gambar → <nama>.md
│
├── streamlit_app/        # Aplikasi web
│   ├── app.py            # UI + orkestrasi (OCR → LLM → CSV)
│   ├── requirements.txt  # Dependensi Python
│   ├── packages.txt      # Dependensi OS (libgl1, libglib2.0-0 untuk OpenCV)
│   ├── saved_data.csv    # Persistensi hasil (diabaikan git)
│   └── README.md         # Dokumentasi pengguna
│
├── .streamlit/
│   └── secrets.toml      # Kredensial lokal (ATMOROUTER_API_KEY, HF_TOKEN, GCP) — diabaikan git
├── credentials/
│   └── credentials.json  # Service account Google Sheets (GCP) — diabaikan git
└── .gitignore
```

---

## 3. Komponen Utama

### 3.1 Lapisan OCR (gambar → teks)

Terdapat **dua backend** yang saling menggantikan (`swap-in/swap-out`):

| File | Backend | Karakteristik |
|---|---|---|
| `ocr_rapid.py` | **RapidOCR** (PP-OCR ONNX) | Lokal, CPU, tanpa GPU, tanpa kuota. Default. |
| `ocr_batch.py` | **baidu/Unlimited-OCR** (HF Space) | Hosted, ZeroGPU, butuh koneksi + `HF_TOKEN`. |

**Alur `ocr_rapid.py`:**
1. Daftar gambar di `input/` (filter ekstensi gambar).
2. Muat model `RapidOCR()` sekali saja.
3. Per gambar: jalankan OCR → kumpulkan kotak teks → **urutkan per baris (koordinat Y)** → gabung jadi teks.
4. Simpan ke `output/<nama>/<nama>.md` (skip jika sudah ada).

**Alur `ocr_batch.py`:** sama, tapi mengirim tiap gambar ke Space HF via `gradio_client` (streaming), lalu membersihkan whitespace (`clean_text`) dan menyimpan `*.md` + `*.error.txt` bila gagal.

### 3.2 Lapisan Ekstraksi (teks → data terstruktur)

File: `groq_extract.py` (nama historis; kini memakai **DeepSeek**, bukan Groq).

- Baca semua `*.md` di `output/` (hasil OCR).
- Kirim teks ke **DeepSeek** via gateway **AtmoRouter** (`https://atmorouter.dev/v1`, OpenAI-compatible).
- Model: `ali/deepseek-v4.1-flash-1214`, `temperature=0` (deterministik).
- Prompt system meminta **JSON** dengan field: `perusahaan`, `pic`, `job_title`, `email`, `telpon_kantor`, `no_wa`.
- Hasil JSON diparse (toleran terhadap code fence), lalu **digabung menjadi satu** `final data.csv`.

**Kolom CSV final:**

| Kolom | Isi |
|---|---|
| `sumber` | Path relatif file `.md` asal |
| `perusahaan` | Nama perusahaan |
| `pic` | Nama kontak (Person In Charge) |
| `Job title` | Jabatan/divisi lengkap |
| `email` | Email (multi email dipisah `; `) |
| `telpon kantor` | Telepon landline |
| `no wa` | Nomor WhatsApp/HP |

**Penanganan error/retry:** `MAX_RETRIES=4` dengan backoff eksponensial; rate-limit (429) langsung berhenti tanpa retry.

### 3.3 Aplikasi Web (Streamlit)

File: `streamlit_app/app.py` — menyatukan kedua lapisan di atas ke dalam UI interaktif.

- **Input**: upload banyak gambar atau kamera.
- **OCR**: default `rapid` (lokal), opsi `space` (HF).
- **Ekstraksi**: LLM DeepSeek via AtmoRouter.
- **Output**: tabel (`st.dataframe`), bisa diedit (`st.data_editor`), diunduh sebagai CSV.
- **Persistensi**: hasil disimpan ke `saved_data.csv` dan di-*merge* berdasarkan `sumber` agar tidak duplikat.

### 3.4 Lapisan Google Sheets (CSV → spreadsheet)

Implementasi di dalam `streamlit_app/app.py` (fungsi `push_rows_to_sheets()`).

- **Backend**: `gspread` + Google Service Account (GCP).
- **Tujuan**: menulis hasil ekstraksi ke spreadsheet Google (mode **append**, anti-duplikat berdasarkan kolom `sumber`).
- **Konfigurasi target**: `SHEET_KEY` (ID dari URL spreadsheet) dan `SHEET_TAB` (default `0` = tab pertama).
- **Pemicu pengiriman** (dua cara):
  1. **Auto-sync** — toggle sidebar *"Auto-kirim ke Google Sheets"*; setelah `Proses Semua` selesai, baris baru otomatis di-*append*.
  2. **Manual** — tombol *"Kirim ke Google Sheets (append)"* di bawah tabel hasil.
- **Anti-duplikat**: baca seluruh nilai kolom `sumber` yang sudah ada di sheet, lalu hanya kirim baris yang `sumber`-nya belum ada. Jika header belum ada, tulis `HEADERS` terlebih dahulu.

---

## 4. Alur Data

```
input/*.jpeg
   │  (OCR)
   ▼
output/<nama>/<nama>.md      ← teks mentah per gambar (urutan atas→bawah)
   │  (LLM ekstraksi)
   ▼
final data.csv               ← gabungan semua hasil, 1 baris per gambar
   │  (gspread append)
   ▼
Google Sheets                ← baris baru ditambahkan, anti-duplikat by 'sumber'
```

Contoh hasil `output/...md`:
```
BUKOPIN Finance
Yus Mansyur
Manager Treasury & Relasi Bank
(021) 7260756,7245014
081210888511
y.mansyur@bukopinfinance.co.id
```

Contoh baris di `final data.csv`:
```
sumber,perusahaan,pic,Job title,email,telpon kantor,no wa
...,BUKOPIN Finance,Yus Mansyur,Manager Treasury & Relasi Bank,y.mansyur@...,"0217260756,0217245014",081210888511
```

---

## 5. Konfigurasi & Kredensial

| Kunci | Dipakai oleh | Fungsi |
|---|---|---|
| `ATMOROUTER_API_KEY` | `groq_extract.py`, `app.py` | Ekstraksi kontak (LLM) — **wajib** |
| `HF_TOKEN` | `ocr_batch.py`, `app.py` (mode `space`) | Kuota ZeroGPU HF — opsional |
| `GCP_SERVICE_ACCOUNT_JSON` / `GOOGLE_SERVICE_ACCOUNT_JSON` | `app.py` (`push_rows_to_sheets`) | Kredensial Google Sheets — opsional |

Urutan pembacaan secret (di `app.py._secret()`):
1. `st.secrets` (Streamlit Cloud)
2. `.streamlit/secrets.toml` lokal
3. environment variable
4. `hf auth login` (khusus `HF_TOKEN`)

**Urutan pembacaan service account Google Sheets** (di `app.py._load_service_account()`):
1. `st.secrets["gcp_service_account"]` (section TOML di Streamlit Cloud)
2. env var `GCP_SERVICE_ACCOUNT_JSON` / `GOOGLE_SERVICE_ACCOUNT_JSON` (string JSON utuh)
3. file lokal `credentials/credentials.json`, `.streamlit/service_account.json`, atau `service_account.json`

`.gitignore` memastikan `secrets.toml`, `credentials/`, `input/`, `output/`, `*.csv`, dan `__pycache__/` tidak ikut ke repository.

---

## 6. Ketergantungan Antar Komponen

```
ocr_batch.py ─┐
              ├──▶ output/*.md ──▶ groq_extract.py ──▶ final data.csv
ocr_rapid.py ─┘                              ▲
                                             │
            streamlit_app/app.py ────────────┘ (memuat ulang logika OCR + LLM)
                  │
                  └──▶ push_rows_to_sheets() ──▶ Google Sheets
                       (gspread + service account)
```

- `ocr_rapid.py` dan `ocr_batch.py` **independen** dan menghasilkan output yang sama bentuknya (`output/<nama>/<nama>.md`).
- `groq_extract.py` **bergantung** pada output OCR.
- `app.py` **mereimplementasi** logika OCR dan LLM (tidak import script CLI, tapi fungsi-fungsi yang sama), supaya bisa berjalan di Streamlit Cloud.
- Google Sheets **hanya** diakses dari `app.py` (tidak ada di `groq_extract.py`), sehingga jalur CLI (`ocr_rapid.py`/`ocr_batch.py` → `groq_extract.py`) murni berhenti di CSV.

---

## 7. Teknologi

| Komponen | Teknologi |
|---|---|
| OCR lokal | `rapidocr-onnxruntime` (PP-OCR ONNX), `opencv-python` |
| OCR cloud | `gradio_client` → Space `baidu/Unlimited-OCR` |
| LLM | `openai` SDK → AtmoRouter → `ali/deepseek-v4.1-flash-1214` |
| UI | `streamlit` + `pandas` |
| Persistensi | CSV (`utf-8-sig` agar kompatibel Excel) |
| Google Sheets | `gspread` + `google-auth` (Service Account GCP) |

**Catatan teknis penting:** di `app.py`, `onnxruntime` sengaja diimpor **sebelum** `pandas` karena konflik DLL `msvcp140` di Windows.

---

## 8. Cara Menjalankan

```bash
# OCR batch lokal → hasil ke output/
python ocr_rapid.py

# Ekstraksi kontak → final data.csv
python groq_extract.py

# Aplikasi web
python -m streamlit run streamlit_app/app.py
```
