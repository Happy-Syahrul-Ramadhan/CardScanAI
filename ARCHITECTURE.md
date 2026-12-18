# Arsitektur Proyek — CardScanAI

> Ubah kartu nama menjadi data kontak terstruktur dalam hitungan detik.

Proyek ini mengubah gambar kartu nama menjadi tabel kontak (CSV) melalui dua tahap utama: **OCR** (membaca teks dari gambar) dan **Ekstraksi LLM** (mengubah teks acak menjadi field terstruktur).

---

## 1. Gambaran Umum

```
┌──────────────┐     ┌─────────────────────┐     ┌──────────────────────┐     ┌───────────────┐
│  input/      │     │  Lapisan OCR        │     │  Lapisan Ekstraksi   │     │  output/ CSV  │
│  (*.jpeg)    │ ──▶ │  (gambar → teks)    │ ──▶ │  (teks → JSON/CSV)   │ ──▶ │  *.md, CSV    │
│  gambar      │     │                     │     │  DeepSeek LLM        │     │  data final   │
└──────────────┘     └─────────────────────┘     └──────────────────────┘     └───────────────┘
```

### Flowchart Arsitektur Sistem (ASCII)

```
                              +----------------------------+
                              |        1. INPUT            |
                              +----------------------------+
                                |                     |
                                | (batch)             | (web)
                                v                     v
              +----------------------+   +------------------------------+
              |  input/*.jpeg        |   |  Kamera / Upload (Streamlit) |
              +----------------------+   +------------------------------+
                                |                     |
                                +----------+----------+
                                           |
                                           v
              +---------------------------------------------------------+
              |                2. LAPISAN OCR  (gambar -> teks)          |
              +---------------------------------------------------------+
                                |                     |
                    +-----------+------------+        |  (pilihan backend)
                    |                        |        |
                    v                        v        v
        +--------------------+   +-------------------------+
        |  ocr_rapid.py      |   |  ocr_batch.py           |
        |  RapidOCR          |   |  baidu/Unlimited-OCR    |
        |  (lokal, CPU)      |   |  (HF Space + ZeroGPU)   |
        +--------------------+   +-------------------------+
                    |                        |
                    +-----------+------------+
                                |
                                v
        +-------------------------------------------------+
        |  output/<nama>/<nama>.md                         |
        |  (teks mentah per gambar, urutan atas -> bawah)  |
        +-------------------------------------------------+
                                |
                                v
        +---------------------------------------------------------+
        |          3. LAPISAN EKSTRAKSI  (teks -> data)            |
        |  groq_extract.py  /  app.py                              |
        |  DeepSeek via AtmoRouter (OpenAI-compatible)             |
        |  model: ali/deepseek-v4.1-flash-1214                     |
        +---------------------------------------------------------+
                                |
                                v
        +---------------------------------------------------------+
        |             4. OUTPUT  (data terstruktur)                |
        |  final data.csv                                          |
        |  (sumber, perusahaan, pic, Job title,                    |
        |   email, telpon kantor, no wa)                           |
        +---------------------------------------------------------+
                                |
                                v
        +---------------------------------------------------------+
        |  Streamlit: tabel + edit + Download CSV                  |
        +---------------------------------------------------------+

        -------------------------  secrets  ------------------------
        ATMOROUTER_API_KEY  (wajib, LLM)     -------->  Lapisan 3
        HF_TOKEN            (opsional, space) -------->  ocr_batch.py
```

### Flowchart Alur Proses OCR

```
                 +---------------------------+
                 |  Mulai (baca input/)      |
                 +---------------------------+
                               |
                               v
                 +---------------------------+
                 |  List file gambar         |
                 |  (*.png *.jpg *.jpeg      |
                 |   *.bmp *.webp *.tif)     |
                 +---------------------------+
                               |
                               v
                 +---------------------------+
                 |  Ada gambar?              |
                 +---------------------------+
                    |              |
               tidak|              | ya
                    v              v
           +----------------+  +---------------------------+
           |  sys.exit()    |  |  Muat model OCR (sekali)  |
           |  "Tidak ada    |  |  - RapidOCR() lokal       |
           |   gambar"      |  |  - / Client HF Space      |
           +----------------+  +---------------------------+
                               |
                               v
                    +----------------------+
                    |  Loop tiap gambar    |
                    +----------------------+
                               |
                               v
                 +---------------------------+
                 |  output/<nama>/<nama>.md  |
                 |  sudah ada?               |
                 +---------------------------+
                    |              |
               sudah|              | belum
                    v              v
           +----------------+  +---------------------------+
           |  SKIP          |  |  OCR gambar              |
           |  (lanjut)      |  |  (kotak teks + skor)     |
           +----------------+  +---------------------------+
                    |                       |
                    +-----------+-----------+
                                |
                                v
                 +---------------------------+
                 |  Urutkan per baris       |
                 |  (koordinat Y terkecil)  |
                 +---------------------------+
                                |
                                v
                 +---------------------------+
                 |  Gabung teks per baris   |
                 |  -> strip()              |
                 +---------------------------+
                                |
                                v
                 +---------------------------+
                 |  Simpan ke <nama>.md     |
                 |  (utf-8)                 |
                 +---------------------------+
                                |
                    +-----------+-----------+
                    |                       |
                berhasil                 gagal
                    |                       |
                    v                       v
           +----------------+   +---------------------------+
           |  print "-> md" |   |  print "!! GAGAL"         |
           +----------------+   |  tulis <nama>.error.txt   |
                    |           |  (khusus ocr_batch)       |
                    +-----------+---------------------------+
                                |
                                v
                 +---------------------------+
                 |  Ada gambar berikutnya?   |
                 +---------------------------+
                    |              |
                masih|              | habis
                    v              v
           (loop kembali)  +---------------------------+
                           |  Selesai -> output/       |
                           +---------------------------+

        -----------------  backend  -----------------
        ocr_rapid.py : RapidOCR (lokal)  -> langsung, tanpa error.txt
        ocr_batch.py : HF Space (streaming) -> + clean_text() + error.txt
```

1. **CLI (batch)** — proses seluruh folder `input/` sekaligus.
2. **Web (Streamlit)** — upload interaktif satu/beberapa gambar dari browser.

Keduanya memakai komponen OCR dan ekstraksi yang sama.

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
│   └── secrets.toml      # Kredensial lokal (ATMOROUTER_API_KEY, HF_TOKEN) — diabaikan git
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

Urutan pembacaan secret (di `app.py._secret()`):
1. `st.secrets` (Streamlit Cloud)
2. `.streamlit/secrets.toml` lokal
3. environment variable
4. `hf auth login` (khusus `HF_TOKEN`)

`.gitignore` memastikan `secrets.toml`, `input/`, `output/`, `*.csv`, dan `__pycache__/` tidak ikut ke repository.

---

## 6. Ketergantungan Antar Komponen

```
ocr_batch.py ─┐
              ├──▶ output/*.md ──▶ groq_extract.py ──▶ final data.csv
ocr_rapid.py ─┘                              ▲
                                             │
            streamlit_app/app.py ────────────┘ (memuat ulang logika OCR + LLM)
```

- `ocr_rapid.py` dan `ocr_batch.py` **independen** dan menghasilkan output yang sama bentuknya (`output/<nama>/<nama>.md`).
- `groq_extract.py` **bergantung** pada output OCR.
- `app.py` **mereimplementasi** logika OCR dan LLM (tidak import script CLI, tapi fungsi-fungsi yang sama), supaya bisa berjalan di Streamlit Cloud.

---

## 7. Teknologi

| Komponen | Teknologi |
|---|---|
| OCR lokal | `rapidocr-onnxruntime` (PP-OCR ONNX), `opencv-python` |
| OCR cloud | `gradio_client` → Space `baidu/Unlimited-OCR` |
| LLM | `openai` SDK → AtmoRouter → `ali/deepseek-v4.1-flash-1214` |
| UI | `streamlit` + `pandas` |
| Persistensi | CSV (`utf-8-sig` agar kompatibel Excel) |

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
