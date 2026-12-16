# -*- coding: utf-8 -*-
"""
Batch OCR via RapidOCR (lokal, CPU, tanpa GPU, tanpa kuota).

Pengganti ocr_batch.py yang tidak butuh koneksi internet / Space HF / ZeroGPU.

Cara kerja:
  - Baca semua gambar di INPUT_DIR.
  - OCR lokal pakai RapidOCR (PP-OCR ONNX).
  - Buat satu folder per gambar di OUTPUT_DIR, simpan hasil sebagai <nama>.md.

Penggunaan:
  python ocr_rapid.py
"""

import os
import sys

from rapidocr_onnxruntime import RapidOCR

# ---------------------------------------------------------------
# KONFIGURASI
# ---------------------------------------------------------------
INPUT_DIR  = r"D:\projek OCR\input"
OUTPUT_DIR = r"D:\projek OCR\output"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}

# ---------------------------------------------------------------

def ocr_to_markdown(ocr, image_path: str) -> str:
    """Jalankan OCR dan gabungkan hasilnya per baris (urutan atas-bawah)."""
    result, _elapse = ocr(image_path)

    if not result:
        return ""

    lines = []
    for box, text, conf in result:
        # ambil koordinat Y untuk urutan baris (rata-rata y sudut kiri-atas)
        y = min(p[1] for p in box)
        lines.append((y, text.strip()))

    # urutkan dari atas ke bawah
    lines.sort(key=lambda x: x[0])

    # gabungkan
    text = "\n".join(t for _, t in lines if t)
    return text.strip()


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

    print("Memuat model RapidOCR (sekali saja)...")
    ocr = RapidOCR()
    print(f"Ditemukan {len(images)} gambar. Mulai OCR lokal...\n")

    for i, fname in enumerate(images, 1):
        image_path = os.path.join(INPUT_DIR, fname)
        base = os.path.splitext(fname)[0]
        out_dir = os.path.join(OUTPUT_DIR, base)
        os.makedirs(out_dir, exist_ok=True)
        md_path = os.path.join(out_dir, base + ".md")

        if os.path.exists(md_path):
            print(f"[{i}/{len(images)}] SKIP (sudah ada): {fname}")
            continue

        print(f"[{i}/{len(images)}] Memproses: {fname} ...")
        try:
            text = ocr_to_markdown(ocr, image_path)
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"    -> {md_path}  ({len(text)} karakter)")
        except Exception as e:
            print(f"    !! GAGAL: {e}")

    print("\nSelesai. Hasil ada di:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
