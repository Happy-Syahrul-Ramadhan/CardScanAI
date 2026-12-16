# -*- coding: utf-8 -*-
"""
Entry point Streamlit Cloud.

Aplikasi asli ada di streamlit_app/app.py. File ini hanya meneruskannya,
supaya Streamlit Cloud (yang memakai main module `app.py` di root repo)
tetap jalan tanpa mengubah setting dashboard.

`runpy.run_path` dipakai agar `__file__` di dalam app asli tetap menunjuk
ke streamlit_app/app.py (dipakai untuk mencari secrets.toml & saved_data.csv).
"""

import os
import runpy

_HERE = os.path.dirname(os.path.abspath(__file__))
_REAL_APP = os.path.join(_HERE, "streamlit_app", "app.py")

runpy.run_path(_REAL_APP, run_name="__main__")
