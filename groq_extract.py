# -*- coding: utf-8 -*-
"""
Ekstrak data kontak terstruktur dari hasil OCR (file .md) menggunakan DeepSeek LLM
via AtmoRouter (OpenAI-compatible).

Cara kerja:
  - Baca semua file .md di OCR_OUTPUT_DIR (hasil dari ocr_batch.py).
  - Kirim teksnya ke model DeepSeek, minta hasil JSON terstruktur.
  - Gabungkan semua hasil ke SATU file CSV: "final data.csv".

Kolom CSV: sumber, perusahaan, pic, Job title, email, telpon kantor, no wa

Penggunaan:
  1. Pastikan ATMOROUTER_API_KEY sudah di-set (lihat bawah).
  2. python groq_extract.py   (nama file tetap, isi sudah pakai DeepSeek)
"""

import csv
import json
import os
import re
import sys
import time

from openai import OpenAI

# ---------------------------------------------------------------
# KONFIGURASI
# ---------------------------------------------------------------
BASE_URL        = "https://atmorouter.dev/v1"   # gateway AtmoRouter (OpenAI-compatible)
MODEL           = "ali/deepseek-v4.1-flash-1214"
OCR_OUTPUT_DIR  = r"D:\projek OCR\output"        # folder hasil ocr_batch.py
CSV_PATH        = r"D:\projek OCR\final data.csv"

# Isi langsung di sini ATAU set env var ATMOROUTER_API_KEY.
ATMOROUTER_API_KEY = ""

TEMPERATURE     = 0.0          # 0 = konsisten/deterministik
MAX_RETRIES     = 4            # retry saat kena rate-limit

# ---------------------------------------------------------------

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


def get_api_key() -> str:
    key = ATMOROUTER_API_KEY.strip()
    if key:
        return key
    return os.environ.get("ATMOROUTER_API_KEY", "").strip()


def _parse_json(text: str) -> dict:
    """Parse JSON dari output model, toleran terhadap code fence."""
    if not text:
        return {}
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        text = m.group(0)
    try:
        return json.loads(text)
    except Exception:
        return {}


def extract_contact(client: OpenAI, ocr_text: str) -> dict:
    # Batasi teks input agar output JSON tetap di bawah limit token
    ocr_text = (ocr_text or "").strip()
    if len(ocr_text) > 3000:
        ocr_text = ocr_text[:3000]

    # DeepSeek tidak menerima argumen `response_format={"type": "json_object"}`.
    # Cukup minta JSON lewat prompt (SYSTEM_PROMPT + USER_PROMPT_TMPL sudah menginstruksikannya).
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": USER_PROMPT_TMPL.format(text=ocr_text)},
                ],
                temperature=TEMPERATURE,
                max_tokens=900,
            )
            content = resp.choices[0].message.content or ""
            data = _parse_json(content)
            if data:
                return data
            last_err = ValueError("JSON kosong/tidak valid: " + content[:200])
        except Exception as e:
            last_err = e
            # jika error karena rate-limit, langsung stop (tidak perlu retry)
            if "429" in str(e) or "rate_limit" in str(e):
                raise RuntimeError(f"Rate-limit tercapai: {e}")
            wait = 2 ** attempt
            time.sleep(wait)
    raise RuntimeError(f"Gagal setelah {MAX_RETRIES}x percobaan: {last_err}")


def norm(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def main():
    key = get_api_key()
    if not key:
        sys.exit("ATMOROUTER_API_KEY tidak ditemukan. Set env var ATMOROUTER_API_KEY atau isi variabel ATMOROUTER_API_KEY di script.")

    if not os.path.isdir(OCR_OUTPUT_DIR):
        sys.exit(f"Folder OCR output tidak ditemukan: {OCR_OUTPUT_DIR}")

    md_files = []
    for root, _dirs, files in os.walk(OCR_OUTPUT_DIR):
        for f in files:
            if f.lower().endswith(".md"):
                md_files.append(os.path.join(root, f))
    md_files.sort()

    if not md_files:
        sys.exit(f"Tidak ada file .md di {OCR_OUTPUT_DIR}. Jalankan ocr_batch.py dulu.")

    client = OpenAI(api_key=key, base_url=BASE_URL)
    print(f"Model: {MODEL}  (via {BASE_URL})")
    print(f"Ditemukan {len(md_files)} file .md. Mulai ekstraksi...\n")

    HEADERS = ["sumber", "perusahaan", "pic", "Job title", "email", "telpon kantor", "no wa"]

    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()

    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)

        for i, md_path in enumerate(md_files, 1):
            sumber = os.path.relpath(md_path, OCR_OUTPUT_DIR)
            print(f"[{i}/{len(md_files)}] {sumber} ...")

            try:
                with open(md_path, "r", encoding="utf-8") as fp:
                    ocr_text = fp.read()

                if not ocr_text.strip():
                    print("    !! teks kosong, dilewati.")
                    continue

                data = extract_contact(client, ocr_text)

                row = {
                    "sumber": sumber,
                    "perusahaan": norm(data.get("perusahaan")),
                    "pic": norm(data.get("pic")),
                    "Job title": norm(data.get("job_title")),
                    "email": norm(data.get("email")),
                    "telpon kantor": norm(data.get("telpon_kantor")),
                    "no wa": norm(data.get("no_wa")),
                }
                writer.writerow(row)
                print(f"    -> {row['perusahaan'] or '-'} | {row['pic'] or '-'} | {row['Job title'] or '-'} | {row['email'] or '-'}")
            except Exception as e:
                print(f"    !! GAGAL: {e}")
                writer.writerow({
                    "sumber": sumber,
                    "perusahaan": "", "pic": "",
                    "Job title": "", "email": "", "telpon kantor": "", "no wa": "",
                })

    print("\nSelesai. CSV final:", CSV_PATH)


if __name__ == "__main__":
    main()
