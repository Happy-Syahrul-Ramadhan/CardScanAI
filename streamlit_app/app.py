# -*- coding: utf-8 -*-
"""
Aplikasi Streamlit: Upload gambar -> OCR -> Ekstrak kontak (DeepSeek via AtmoRouter) -> CSV.

Backend OCR default: RapidOCR (lokal, CPU, tanpa kuota).
Opsional: switch ke Space baidu/Unlimited-OCR (butuh HF_TOKEN + ZeroGPU).

Cara jalan (dari folder D:/projek OCR):
    python -m streamlit run streamlit_app/app.py
"""

import io
import os
import re
import sys
import tempfile
import time

# IMPORTANT: onnxruntime harus dimuat SEBELUM pandas.
# Di Windows, pandas dan numpy membawa DLL msvcp140 versi berbeda; kalau
# pandas termuat duluan, onnxruntime_pybind11_state gagal inisialisasi
# ("DLL load failed ... initialization routine failed").
import onnxruntime  # noqa: F401  (dipaksa dimuat lebih dulu, dipakai oleh RapidOCR)

import pandas as pd
import streamlit as st

# Pastikan import dari project root bisa diakses (untuk reuse helper kalau perlu)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from openai import OpenAI, RateLimitError, APIConnectionError, APITimeoutError, InternalServerError

# ---------------------------------------------------------------
# KONFIGURASI
# ---------------------------------------------------------------
SPACE_URL     = "baidu/Unlimited-OCR"
BASE_URL      = "https://atmorouter.dev/v1"       # gateway AtmoRouter (OpenAI-compatible)
MODEL         = "ali/deepseek-v4.1-flash-1214"

OCR_BACKEND = "rapid"           # "rapid" (lokal, default) atau "space" (HF ZeroGPU)
MODE   = "gundam"               # hanya dipakai saat backend "space"
PROMPT = "document parsing."    # hanya dipakai saat backend "space"

# Retry LLM saat provider rate-limited / busy (429 capacity_saturated dll.)
LLM_MAX_RETRIES = 5
LLM_BASE_DELAY  = 15   # detik, dikali attempt (1,2,3,...) = 15s, 30s, 45s, ...

HEADERS = ["sumber", "perusahaan", "pic", "Job title", "email", "telpon kantor", "no wa"]

# Google Sheets tujuan (append otomatis / manual)
SHEET_KEY = "1_VfeWVCVYmCcnuj4EEsTxvmSYGhdZ_10tBuUBOZ3NRs"   # ID dari URL spreadsheet
SHEET_TAB = 0   # 0 = tab pertama (gid=0)
auto_sync = False   # di-override oleh toggle di sidebar

SYSTEM_PROMPT = """Kamu adalah asisten ekstraksi data kontak bisnis yang sangat teliti.
Kamu menerima teks hasil OCR dari sebuah kartu nama, signature email, atau profil perusahaan.
Tugasmu adalah mengelompokkan informasi ke dalam field JSON berikut:

- "perusahaan": nama perusahaan/organisasi.
- "pic": nama lengkap orang (Person In Charge / kontak).
- "job_title": jabatan/divisi/departemen lengkap persis seperti tertulis (mis. "Sales Manager", "CEO", "IT Support", "Marketing Executive", "Finance", "IT", "Marketing"). Ambil apa adanya dari kartu, JANGAN dikategorikan ulang. Jika tidak tertulis, isi "".
- "email": alamat email. Jika lebih dari satu, gabungkan dengan "; ".
- "telpon_kantor": nomor telepon kantor/landline (bukan WhatsApp).
- "no_wa": nomor WhatsApp (biasanya nomor HP/mobile).

ATURAN PENTING:
1. Jika suatu field tidak ditemukan, isi dengan string kosong "".
2. JANGAN mengarang data. Hanya ambil dari teks yang diberikan.
3. Untuk membedakan "telpon_kantor" vs "no_wa":
   - nomor yang jelas HP/mobile (umumnya 10-14 digit, sering berawalan 08/62/+62 atau +65) -> "no_wa".
   - nomor kantor/landline (berawalan kode area, atau tertulis "Telp/Telp kantor/Phone") -> "telpon_kantor".
   - Jika hanya ada satu nomor dan tidak bisa dipastikan jenisnya, masukkan ke "telpon_kantor" dan kosongkan "no_wa".
   - Jangan menaruh nomor yang sama di kedua field sekaligus kecuali teks memang menuliskan keduanya.
4. Normalisasi nomor: buang spasi, tanda hubung (-), dan tanda kurung, pertahankan awalan + jika ada.
5. Keluaran WAJIB berupa objek JSON valid dengan persis key-key di atas, tanpa teks tambahan.
"""

USER_PROMPT_TMPL = """Berikut teks hasil OCR. Ekstrak dan kembalikan JSON sesuai instruksi.

Teks OCR:
---
{text}
---

Kembalikan HANYA JSON (tanpa markdown, tanpa komentar)."""


# ---------------------------------------------------------------
# Helpers (OCR + LLM)
# ---------------------------------------------------------------

def _load_local_secrets_file() -> dict:
    """Baca .streamlit/secrets.toml langsung dari lokasi project (tidak peduli CWD)."""
    candidates = [
        os.path.join(ROOT, ".streamlit", "secrets.toml"),
        os.path.join(ROOT, "secrets.toml"),
    ]
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception:
            continue

        # 1) pakai tomllib (stdlib, Python 3.11+)
        try:
            import tomllib
            return tomllib.loads(content)
        except Exception:
            pass

        # 2) fallback: parse sederhana KEY = "value"
        out = {}
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                out[key] = val
        return out

    return {}


def _secret(name: str) -> str:
    """Baca kredensial: st.secrets (Cloud) -> secrets.toml lokal -> env var -> login HF (HF_TOKEN)."""
    # 1) Streamlit Cloud secrets
    try:
        val = st.secrets.get(name)
        if val:
            return str(val).strip()
    except Exception:
        pass

    # 2) file .streamlit/secrets.toml lokal (relatif thd app.py, apa pun CWD)
    try:
        local = _load_local_secrets_file()
        val = local.get(name)
        if val:
            return str(val).strip()
    except Exception:
        pass

    # 3) environment variable
    val = os.environ.get(name)
    if val:
        return val.strip()

    # 4) khusus HF_TOKEN: token tersimpan dari `hf auth login`
    if name == "HF_TOKEN":
        try:
            from huggingface_hub import get_token
            val = get_token()
            if val:
                return val
        except Exception:
            pass

    return ""


@st.cache_resource(show_spinner=False)
def get_rapid_ocr():
    """RapidOCR (lokal, CPU) — di-cache agar model tidak dimuat ulang."""
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


@st.cache_resource(show_spinner=False)
def get_ocr_client():
    """Client Space HF (hanya dipakai jika backend = 'space')."""
    from gradio_client import Client
    tok = _secret("HF_TOKEN") or _secret("HUGGING_FACE_HUB_TOKEN")
    return Client(SPACE_URL, token=tok or None, verbose=False)


@st.cache_resource(show_spinner=False)
def get_llm_client():
    key = _secret("ATMOROUTER_API_KEY")
    if not key:
        # Diagnostik aman: tampilkan hanya NAMA secret yang terbaca,
        # TIDAK PERNAH nilainya. Membantu deteksi typo pada nama key.
        try:
            names = sorted(str(k) for k in st.secrets.keys())
        except Exception:
            names = []
        st.error(
            "ATMOROUTER_API_KEY tidak ditemukan. Tambahkan di Secrets Streamlit Cloud "
            "(atau set env var lokal).\n\n"
            f"Secret yang terbaca saat ini: {names if names else '(tidak ada / gagal parse)'}"
        )
        st.stop()
    return OpenAI(api_key=key, base_url=BASE_URL)


# ---------------------------------------------------------------
# Google Sheets (gspread + Service Account)
# ---------------------------------------------------------------

def _normalize_service_account(cfg: dict) -> dict:
    """Pastikan private_key pakai newline asli (bukan literal \\n)."""
    cfg = dict(cfg or {})
    pk = cfg.get("private_key", "")
    if isinstance(pk, str) and "\\n" in pk:
        cfg["private_key"] = pk.replace("\\n", "\n")
    return cfg


def _load_service_account() -> dict:
    """Ambil kredensial service account dari beberapa sumber."""
    # 1) Streamlit Cloud: section [gcp_service_account]
    try:
        raw = st.secrets.get("gcp_service_account")
        if raw:
            cfg = dict(raw)  # support dict, Mapping, tomlkit Table, dll.
            if cfg.get("client_email"):
                return _normalize_service_account(cfg)
    except Exception:
        pass

    # 2) Secret string berisi JSON utuh
    for name in ("GCP_SERVICE_ACCOUNT_JSON", "GOOGLE_SERVICE_ACCOUNT_JSON"):
        val = _secret(name)
        if val:
            import json
            try:
                return json.loads(val)
            except Exception:
                pass

    # 3) File lokal: credentials/credentials.json (atau service_account.json)
    import json
    for path in (
        os.path.join(ROOT, "credentials", "credentials.json"),
        os.path.join(ROOT, ".streamlit", "service_account.json"),
        os.path.join(ROOT, "service_account.json"),
    ):
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {}


@st.cache_resource(show_spinner=False)
def get_gsheet_client():
    import gspread
    cfg = _load_service_account()
    if not cfg.get("client_email"):
        try:
            names = sorted(str(k) for k in st.secrets.keys())
        except Exception:
            names = []
        raise RuntimeError(
            "Kredensial Google Sheets tidak ditemukan.\n\n"
            f"Secret yang terbaca saat ini: {names if names else '(tidak ada / kosong)'}\n\n"
            "Untuk **Streamlit Cloud**, tambahkan section `[gcp_service_account]` di "
            "**Settings → Secrets**, lalu **Reboot/Rerun app** (ganti secret tidak selalu "
            "otomatis restart).\n"
            "```toml\n"
            "[gcp_service_account]\n"
            'type = "service_account"\n'
            'project_id = "..."\n'
            'private_key = """..."""\n'
            'client_email = "..."\n'
            'client_id = "..."\n'
            'token_uri = "https://oauth2.googleapis.com/token"\n'
            "```\n\n"
            "Untuk **lokal**, simpan file `service_account.json` di root project."
        )
    return gspread.service_account_from_dict(cfg)


def push_rows_to_sheets(rows: list[dict]) -> int:
    """Append baris baru ke Google Sheets (hindari duplikat berdasarkan 'sumber').
    Mengembalikan jumlah baris yang berhasil ditambahkan."""
    if not rows:
        return 0

    client = get_gsheet_client()
    sh = client.open_by_key(SHEET_KEY)
    ws = sh.get_worksheet(SHEET_TAB)

    existing = ws.get_all_values()
    existing_sumber = set()
    header_present = False
    if existing and existing[0] and "sumber" in existing[0]:
        idx = existing[0].index("sumber")
        header_present = True
        for r in existing[1:]:
            if idx < len(r) and r[idx].strip():
                existing_sumber.add(r[idx].strip())

    new_rows = [r for r in rows if str(r.get("sumber", "")).strip() not in existing_sumber]
    if not new_rows:
        return 0

    if not header_present:
        ws.append_row(HEADERS)

    values = [[str(r.get(h, "")) for h in HEADERS] for r in new_rows]
    ws.append_rows(values, value_input_option="RAW")
    return len(new_rows)


def _rapid_to_text(ocr, image_bytes: bytes) -> str:
    """OCR gambar memakai RapidOCR, gabungkan jadi teks (urutan atas-bawah)."""
    import cv2
    import numpy as np

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError("Gambar tidak bisa dibaca oleh OpenCV.")

    result, _elapse = ocr(img)
    if not result:
        return ""

    lines = []
    for box, text, _conf in result:
        y = min(p[1] for p in box)
        lines.append((y, str(text).strip()))

    lines.sort(key=lambda x: x[0])
    return "\n".join(t for _, t in lines if t).strip()


def run_ocr(image_bytes: bytes, filename: str, backend: str = OCR_BACKEND) -> str:
    """Dispatch ke backend OCR yang dipilih."""
    if backend == "space":
        from gradio_client import handle_file
        client = get_ocr_client()
        suffix = os.path.splitext(filename)[1] or ".png"
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp.write(image_bytes)
        tmp.close()
        try:
            job = client.submit(handle_file(tmp.name), MODE, PROMPT, api_name="/run_ocr")
            full = ""
            while not job.done():
                for item in job.outputs():
                    if isinstance(item, dict) and "text" in item:
                        full = item["text"]
                time.sleep(0.3)
            for item in job.outputs():
                if isinstance(item, dict) and "text" in item:
                    full = item["text"]
            if not full:
                raise RuntimeError("OCR menghasilkan teks kosong (cek kuota ZeroGPU HF).")
            return full.strip()
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
    else:
        ocr = get_rapid_ocr()
        return _rapid_to_text(ocr, image_bytes)


def _parse_json(text: str) -> dict:
    if not text:
        return {}
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        text = m.group(0)
    try:
        import json
        return json.loads(text)
    except Exception:
        return {}


def _retry_after_seconds(err) -> int:
    """Ambil `retry_after_seconds` dari body error AtmoRouter/OpenAI kalau ada."""
    try:
        resp = getattr(err, "response", None)
        if resp is not None:
            data = resp.json()
            return int(data.get("error", {}).get("retry_after_seconds", 0))
    except Exception:
        pass
    return 0


def extract_contact(client: OpenAI, ocr_text: str) -> dict:
    # Batasi teks input agar output JSON tetap di bawah limit token
    ocr_text = (ocr_text or "").strip()
    if len(ocr_text) > 3000:
        ocr_text = ocr_text[:3000]

    # DeepSeek tidak menerima argumen `response_format={"type": "json_object"}`.
    # Cukup minta JSON lewat prompt (SYSTEM_PROMPT + USER_PROMPT_TMPL sudah menginstruksikannya).
    last_err = None
    for attempt in range(LLM_MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": USER_PROMPT_TMPL.format(text=ocr_text)},
                ],
                temperature=0.0,
                max_tokens=900,
            )
            raw = resp.choices[0].message.content or ""
            data = _parse_json(raw)
            if data and not _data_is_empty(data):
                return data
            # JSON kosong/tidak valid: coba lagi (model kadang butuh percobaan kedua)
            last_err = ValueError("Hasil ekstraksi kosong/tidak valid: " + raw[:200])
            if attempt < LLM_MAX_RETRIES - 1:
                time.sleep(LLM_BASE_DELAY)
        except RateLimitError as e:
            last_err = e
            delay = _retry_after_seconds(e) or (LLM_BASE_DELAY * (attempt + 1))
            if attempt < LLM_MAX_RETRIES - 1:
                time.sleep(delay)
        except (APIConnectionError, APITimeoutError, InternalServerError) as e:
            last_err = e
            if attempt < LLM_MAX_RETRIES - 1:
                time.sleep(LLM_BASE_DELAY)

    raise last_err


def _data_is_empty(data: dict) -> bool:
    """True jika tidak ada satu pun field kontak yang terisi (hasil ekstraksi kosong)."""
    for k in ("perusahaan", "pic", "job_title", "email", "telpon_kantor", "no_wa"):
        if str(data.get(k, "")).strip():
            return False
    return True


def _row_is_empty(row: dict) -> bool:
    """True jika baris final tidak punya satu pun data kontak (semua kolom kecuali sumber kosong)."""
    for h in ("perusahaan", "pic", "Job title", "email", "telpon kantor", "no wa"):
        if str(row.get(h, "")).strip():
            return False
    return True


def _coerce_str(value) -> str:
    """Normalisasi nilai jadi string; None/NaN jadi ''."""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    return str(value)


def _rows_to_records(rows: list[dict]) -> list[dict]:
    """Normalisasi semua nilai jadi string (hindari campur tipe float/str)."""
    return [{h: _coerce_str(r.get(h)) for h in HEADERS} for r in rows]


def to_csv_bytes(rows: list[dict]) -> bytes:
    df = pd.DataFrame(_rows_to_records(rows), columns=HEADERS)
    buf = io.BytesIO()
    df.to_csv(buf, index=False, encoding="utf-8-sig")
    return buf.getvalue()


# ---------------------------------------------------------------
# Persistensi (supaya data tidak hilang saat refresh)
# ---------------------------------------------------------------
APP_DIR   = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "saved_data.csv")


def load_saved_rows() -> list[dict]:
    """Baca data tersimpan dari saved_data.csv (jika ada)."""
    if not os.path.exists(DATA_FILE):
        return []
    try:
        df = pd.read_csv(DATA_FILE, encoding="utf-8-sig", dtype=str)
        # pastikan kolom sesuai HEADERS
        df = df.reindex(columns=HEADERS)
        return _rows_to_records(df.fillna("").to_dict(orient="records"))
    except Exception:
        return []


def save_rows(rows: list[dict]) -> None:
    """Tulis rows ke saved_data.csv."""
    df = pd.DataFrame(_rows_to_records(rows), columns=HEADERS)
    df.to_csv(DATA_FILE, index=False, encoding="utf-8-sig")


def merge_rows(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    """Gabung baris berdasarkan 'sumber' (hindari duplikat, perbarui yang lama)."""
    by_sumber = {r.get("sumber", ""): r for r in existing}
    for r in new_rows:
        by_sumber[r.get("sumber", "")] = r
    return list(by_sumber.values())


# ---------------------------------------------------------------
# UI
# ---------------------------------------------------------------

st.set_page_config(page_title="Kartu Nama OCR + Kontak", layout="wide")
st.title("🖼️ Kartu Nama → OCR → Data Kontak (CSV)")
st.caption("Upload gambar kartu nama, hasilnya diekstrak jadi tabel dan bisa diunduh sebagai CSV.")

with st.sidebar:
    st.header("⚙️ Pengaturan")

    backend = st.selectbox(
        "Backend OCR",
        ["rapid", "space"],
        index=0,
        format_func=lambda b: "RapidOCR (lokal, CPU)" if b == "rapid" else "baidu/Unlimited-OCR (HF Space)",
    )

    mode = "gundam"
    if backend == "space":
        mode = st.selectbox("Mode OCR", ["gundam", "base"], index=0)

    st.write(f"**Model**: `{MODEL}`")

    with st.expander("Prasyarat (Secrets)"):
        st.markdown(
            "- `ATMOROUTER_API_KEY` → wajib (ekstraksi kontak).\n"
            "- `HF_TOKEN` → hanya jika backend = HF Space.\n\n"
            "Di **Streamlit Cloud** → Settings → Secrets:\n"
            "```toml\n"
            "ATMOROUTER_API_KEY = \"sk-...\"\n"
            "HF_TOKEN = \"hf_...\"\n"
            "```\n\n"
            "Untuk jalan **lokal**, isi file `.streamlit/secrets.toml`."
        )

    st.divider()
    auto_sync = st.toggle(
        "Auto-kirim ke Google Sheets",
        value=False,
        help="Setelah proses, baris baru otomatis ditambahkan (append) ke spreadsheet.",
    )
    st.markdown("**Alur**: upload → OCR → LLM → CSV → Sheets")

# Global override
globals()["MODE"] = mode

# Muat data yang sudah tersimpan (supaya tidak hilang saat refresh)
saved_rows = load_saved_rows()

tab_upload, tab_cam = st.tabs(["📁 Upload Gambar", "📷 Ambil Foto"])

# --- Tab 1: Upload gambar ---
with tab_upload:
    uploaded = st.file_uploader(
        "Upload gambar kartu nama (bisa banyak)",
        type=["png", "jpg", "jpeg", "bmp", "webp", "tif", "tiff"],
        accept_multiple_files=True,
    )

# --- Tab 2: Ambil foto ---
with tab_cam:
    camera_shot = st.camera_input("Ambil foto kartu nama")

# Gabungkan input: foto kamera dianggap 1 file tambahan
files_to_process = []
if uploaded:
    files_to_process.extend(uploaded)
if camera_shot is not None:
    files_to_process.append(camera_shot)

if files_to_process:
    st.info(f"{len(files_to_process)} file siap diproses. Klik tombol di bawah untuk mulai.")

if st.button("🚀 Proses Semua", type="primary", disabled=not files_to_process):
    client = get_llm_client()
    new_rows = []
    progress = st.progress(0.0)
    status = st.empty()

    total = len(files_to_process)
    for i, f in enumerate(files_to_process):
        # nama file: untuk foto kamera pakai nama khusus
        name = getattr(f, "name", "kamera.png") or "kamera.png"
        if name == "kamera.png" and f is camera_shot:
            name = f"kamera_{time.strftime('%Y%m%d_%H%M%S')}.png"

        status.write(f"**[{i+1}/{total}]** OCR ({backend}): {name} ...")
        try:
            ocr_text = run_ocr(f.read(), name, backend=backend)
        except Exception as e:
            st.error(f"OCR gagal untuk {name}: {e}")
            continue

        status.write(f"**[{i+1}/{total}]** Ekstrak kontak: {name} ...")
        try:
            data = extract_contact(client, ocr_text)
        except Exception as e:
            st.error(f"Ekstrak kontak gagal untuk {name}: {e}")
            data = {}

        row = {
            "sumber": name,
            "perusahaan": str(data.get("perusahaan", "")).strip(),
            "pic": str(data.get("pic", "")).strip(),
            "Job title": str(data.get("job_title", "")).strip(),
            "email": str(data.get("email", "")).strip(),
            "telpon kantor": str(data.get("telpon_kantor", "")).strip(),
            "no wa": str(data.get("no_wa", "")).strip(),
        }
        if _row_is_empty(row):
            st.warning(f"⚠️ {name}: tidak ada data kontak yang berhasil diekstrak (dilewati).")
            progress.progress((i + 1) / total)
            continue
        new_rows.append(row)
        progress.progress((i + 1) / total)

    progress.progress(1.0)
    status.write("Selesai ✅")

    # Gabung dengan data tersimpan (hindari duplikat) lalu simpan permanen
    merged = merge_rows(saved_rows, new_rows)
    save_rows(merged)
    st.session_state["rows"] = merged
    if new_rows:
        st.success(f"Tersimpan {len(new_rows)} baris baru (total {len(merged)} baris).")
    else:
        st.warning("Tidak ada baris dengan data kontak yang berhasil diekstrak.")

    if auto_sync:
        try:
            added = push_rows_to_sheets(new_rows)
            skipped = len(new_rows) - added
            if added:
                st.success(
                    f"Google Sheets: {added} baris baru ditambahkan"
                    + (f", {skipped} dilewati (sudah ada di sheet)." if skipped else ".")
                )
            elif new_rows:
                st.info(
                    "Google Sheets: tidak ada baris baru yang ditambahkan — "
                    f"{len(new_rows)} baris hasil proses sudah ada di spreadsheet (duplikat)."
                )
            else:
                st.info("Google Sheets: tidak ada baris baru untuk dikirim.")
        except Exception as e:
            st.error(f"Gagal kirim ke Google Sheets: {e}")

# Tampilkan hasil: prioritaskan session, kalau tidak ada ambil dari file tersimpan
rows = st.session_state.get("rows")
if not rows:
    rows = saved_rows

if rows:
    st.subheader("📋 Hasil Ekstraksi")
    st.dataframe(pd.DataFrame(_rows_to_records(rows), columns=HEADERS), width="stretch")

    csv_bytes = to_csv_bytes(rows)
    st.download_button(
        "⬇️ Download CSV (final data)",
        data=csv_bytes,
        file_name="final data.csv",
        mime="text/csv",
    )

    if st.button("⬆️ Kirim ke Google Sheets (append)"):
        try:
            added = push_rows_to_sheets(rows)
            skipped = len(rows) - added
            if added:
                st.success(
                    f"Berhasil menambahkan {added} baris ke Google Sheets"
                    + (f", {skipped} dilewati (sudah ada di sheet)." if skipped else ".")
                )
            else:
                st.info(
                    f"Tidak ada baris baru — {len(rows)} baris sudah ada di spreadsheet (duplikat)."
                )
        except Exception as e:
            st.error(f"Gagal kirim ke Google Sheets: {e}")

    if st.button("🗑️ Hapus semua data tersimpan"):
        try:
            os.remove(DATA_FILE)
        except OSError:
            pass
        st.session_state["rows"] = []
        st.rerun()

    # Editor manual sederhana
    with st.expander("✏️ Edit hasil sebelum download"):
        edited = st.data_editor(
            pd.DataFrame(_rows_to_records(rows), columns=HEADERS),
            num_rows="dynamic",
            width="stretch",
            key="editor",
        )
        if st.button("Gunakan hasil edit untuk download"):
            csv_bytes2 = to_csv_bytes(edited.to_dict(orient="records"))
            st.download_button(
                "⬇️ Download CSV (hasil edit)",
                data=csv_bytes2,
                file_name="final data (edited).csv",
                mime="text/csv",
            )
