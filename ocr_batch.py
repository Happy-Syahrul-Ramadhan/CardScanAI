# -*- coding: utf-8 -*-
"""
Batch OCR via Baidu "Unlimited-OCR" Hugging Face Space (tanpa download model).

Cara kerja:
  - Baca semua gambar di folder INPUT_DIR.
  - Kirim satu per satu ke Space baidu/Unlimited-OCR (hosted, ZeroGPU).
  - Buat satu folder per gambar di OUTPUT_DIR, simpan hasil sebagai <nama>.md.

Penggunaan:
  python ocr_batch.py

Atur variabel di bawah sesuai kebutuhan.
"""

import os
import re
import sys
import time

from gradio_client import Client, handle_file

# ---------------------------------------------------------------
# KONFIGURASI
# ---------------------------------------------------------------
SPACE_URL = "baidu/Unlimited-OCR"      # nama Space di HF (klien menyelesaikannya sendiri)
INPUT_DIR  = r"D:\projek OCR\input"
OUTPUT_DIR = r"D:\projek OCR\output"

MODE       = "gundam"                    # "gundam" (default) atau "base"
PROMPT     = "document parsing."        # prompt OCR (ditempel setelah <image>)

# Token Hugging Face untuk kuota ZeroGPU lebih longgar.
# Kosongkan ("") untuk memakai token yang sudah tersimpan di mesin ini (hf login),
# atau isi langsung dengan token dari https://huggingface.co/settings/tokens
HF_TOKEN   = ""

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}


def get_hf_token() -> str:
    """Ambil token HF: dari HF_TOKEN -> env var -> login tersimpan di mesin."""
    tok = HF_TOKEN.strip()
    if tok:
        return tok
    tok = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if tok and tok.strip():
        return tok.strip()
    try:
        from huggingface_hub import get_token
        tok = get_token()
        if tok:
            return tok
    except Exception:
        pass
    return ""

# ---------------------------------------------------------------

def clean_text(text: str) -> str:
    """Bersihkan spasi berlebih tapi pertahankan baris baru."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def run_ocr_on_image(client: Client, image_path: str):
    """Kirim satu gambar, kumpulkan hasil streaming sampai done."""
    job = client.submit(
        handle_file(image_path),
        MODE,
        PROMPT,
        api_name="/run_ocr",
    )

    full_text = ""
    while not job.done():
        for item in job.outputs():
            if isinstance(item, dict) and "text" in item:
                full_text = item["text"]  # server mengirim teks akumulatif
        time.sleep(0.3)

    # Ambil teks final
    for item in job.outputs():
        if isinstance(item, dict) and "text" in item:
            full_text = item["text"]

    if not full_text:
        raise RuntimeError("OCR menghasilkan teks kosong untuk " + os.path.basename(image_path))

    return clean_text(full_text)


def main():
    if not os.path.isdir(INPUT_DIR):
        sys.exit(f"Folder input tidak ditemukan: {INPUT_DIR}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    images = sorted(
        f for f in os.listdir(INPUT_DIR)
        if os.path.splitext(f)[1].lower() in IMAGE_EXTS
    )
    if not images:
        sys.exit(f"Tidak ada gambar di {INPUT_DIR}")

    hf_token = get_hf_token()
    print(f"Menghubungkan ke Space: {SPACE_URL}")
    if hf_token:
        print(f"Login HF: aktif (token ...{hf_token[-6:]})")
        client = Client(SPACE_URL, token=hf_token)
    else:
        print("Login HF: TIDAK ADA token (anonim) — kuota ZeroGPU terbatas.")
        client = Client(SPACE_URL)
    print(f"Ditemukan {len(images)} gambar. Mulai OCR...\n")

    for i, fname in enumerate(images, 1):
        image_path = os.path.join(INPUT_DIR, fname)
        base = os.path.splitext(fname)[0]
        out_dir = os.path.join(OUTPUT_DIR, base)
        os.makedirs(out_dir, exist_ok=True)
        md_path = os.path.join(out_dir, base + ".md")

        # Lewati jika sudah pernah diproses
        if os.path.exists(md_path):
            print(f"[{i}/{len(images)}] SKIP (sudah ada): {fname}")
            continue

        print(f"[{i}/{len(images)}] Memproses: {fname} ...")
        try:
            text = run_ocr_on_image(client, image_path)
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"    -> {md_path}  ({len(text)} karakter)")
        except Exception as e:
            print(f"    !! GAGAL: {e}")
            with open(os.path.join(out_dir, base + ".error.txt"), "w", encoding="utf-8") as f:
                f.write(str(e))

    print("\nSelesai. Hasil ada di:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
