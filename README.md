# End-to-End Cloud Data Platform — Final Project IPSD Minggu ke-12

Platform ETL & analitik **100% cloud-hosted** dari **USGS Earthquake API** → **PySpark (Google Colab)** → **Supabase PostgreSQL** → **Streamlit Community Cloud**.

Proyek ini mengimplementasikan seluruh peningkatan dari *Demo Lab* ke **Final Project** (Slide 4–12) sekaligus mencakup seluruh kebutuhan **Tugas Individu (Langkah 6.2)**:

| Aspek | Implementasi Final Project |
| :--- | :--- |
| **Cakupan Data** | Window UTC terparameterisasi (`starttime` → `endtime`, ISO-8601) yang dipecah otomatis menjadi sub-window harian agar terhindar dari truncation & timeout. |
| **Kualitas Data** | Schema enforcement (`StructType`) + **Quality Gate & Quarantine** (`null_id`, `invalid_magnitude`, `invalid_coordinates`, `negative_or_null_depth`, `out_of_utc_window`) + deduplikasi `id` yang terhitung transparan. |
| **Enrichment** | `magnitude_category` (`Minor`, `Light`, `Moderate`, `Strong`), `depth_category` (`Shallow`, `Intermediate`, `Deep`), dimensi waktu UTC (`event_date`, `event_hour`, `day_of_week`), dan parsing negara/wilayah (`region`). |
| **Traceability** | Audit log level run pada tabel `public.pipeline_run_logs` (`run_id`, window UTC, jumlah `raw`/`clean`/`rejected`/`duplicate`, `rejection_details`, `status`, durasi, timestamp). |
| **Agregasi & Load** | Idempotent UPSERT (`ON CONFLICT (id) DO UPDATE`) + transaksi atomik (`engine.begin()`) untuk refresh agregasi multidimensi (`earthquakes_summary`, `earthquakes_depth_summary`) dan pencatatan audit log. |
| **Dashboard** | Analitik online multi-filter (tanggal UTC, wilayah, slider & kategori magnitudo/kedalaman, flag tsunami & alert), perbandingan KPI hasil filter vs total DB, tren harian, peta episentrum interaktif, distribusi kedalaman & waktu, tabel searchable + export CSV, dan **Monitor Run-Audit**. |

---

## Daftar File Proyek

| File | Fungsi |
| :--- | :--- |
| `supabase_setup.sql` | DDL 4 tabel Supabase (`earthquakes_clean`, `earthquakes_summary`, `earthquakes_depth_summary`, `pipeline_run_logs`) beserta indeks. |
| `Earthquake_Data_Pipeline.ipynb` | Notebook PySpark lengkap untuk Google Colab (Extract harian UTC, Quality Gate & Quarantine, Feature Engineering, Agregasi Multidimensi, Atomic UPSERT & Audit Log). |
| `app.py` | Aplikasi dashboard Streamlit multi-filter & run-audit monitor. |
| `requirements.txt` | Daftar paket Python untuk Streamlit Community Cloud. |
| `.streamlit/secrets.toml.example` | Contoh konfigurasi `[database]` untuk Streamlit Secrets. |
| `.gitignore` | Melindungi `.streamlit/secrets.toml` agar tidak ter-commit ke GitHub. |

---

## Panduan Langkah demi Langkah

### 1. Setup Database di Supabase PostgreSQL
1. Buat project baru di [https://supabase.com](https://supabase.com) (misal: `earthquake-monitoring`) dan simpan password database Anda.
2. Buka **SQL Editor → New query**, tempel seluruh isi `supabase_setup.sql`, lalu klik **Run**.
3. Pastikan 4 tabel sudah terbuat di **Table Editor**:
   - `earthquakes_clean`
   - `earthquakes_summary`
   - `earthquakes_depth_summary`
   - `pipeline_run_logs`
4. Klik **Connect** (atau **Project Settings → Database**) → pilih **Session Pooler (IPv4)** dan catat `SUPABASE_HOST`, `SUPABASE_PORT` (`5432`), `SUPABASE_DB` (`postgres`), `SUPABASE_USER`, dan `SUPABASE_PASSWORD`.

### 2. Jalankan Pipeline PySpark di Google Colab
1. Buka [https://colab.research.google.com](https://colab.research.google.com) → **File → Upload notebook** → unggah `Earthquake_Data_Pipeline.ipynb`.
2. Klik ikon **Key (Secrets)** di panel kiri Colab, tambahkan 5 secret di atas, lalu aktifkan (**ON**) *Notebook access*.
3. (Opsional) Atur `WINDOW_DAYS` atau isi `START_TIME_UTC` & `END_TIME_UTC` secara eksplisit di cell konfigurasi untuk memutar ulang window UTC tertentu.
4. Jalankan semua cell (**Runtime → Run all**) dan periksa output *Quality Gate Report* serta verifikasi 4 tabel Supabase.

### 3. Upload ke GitHub & Deploy ke Streamlit Community Cloud

#### Cara A — Tanpa Instalasi Git (Upload Langsung di Browser)
1. Buka [https://github.com/new](https://github.com/new), buat repository baru bernama `earthquake-streamlit-dashboard`.
2. Klik **uploading an existing file** (atau **Add file → Upload files**).
3. Drag & drop file dari `d:\IPSD 12` (`app.py`, `requirements.txt`, `supabase_setup.sql`, `Earthquake_Data_Pipeline.ipynb`, `README.md`, `.gitignore`), lalu klik **Commit changes**.  
   *(Jangan pernah upload `.streamlit/secrets.toml`!)*

#### Cara B — Menggunakan Git CLI (Setelah Install Git for Windows)
```powershell
cd "d:\IPSD 12"
git init -b main
git add app.py requirements.txt supabase_setup.sql Earthquake_Data_Pipeline.ipynb README.md .gitignore .streamlit/secrets.toml.example
git commit -m "Initial commit: End-to-End Earthquake Cloud Data Platform"
git remote add origin https://github.com/<USERNAME_GITHUB>/earthquake-streamlit-dashboard.git
git push -u origin main
```

#### Deploy di Streamlit Cloud
1. Buka [https://share.streamlit.io](https://share.streamlit.io) → sign in dengan GitHub → **Create app**.
2. Pilih repository `earthquake-streamlit-dashboard`, branch `main`, main file path `app.py`.
3. Buka **Advanced settings → Secrets**, lalu isi:
   ```toml
   [database]
   host = "YOUR_SUPABASE_POOLER_HOST"
   port = 5432
   user = "YOUR_SUPABASE_POOLER_USER"
   password = "YOUR_DATABASE_PASSWORD"
   dbname = "postgres"
   ```
4. Klik **Save** lalu **Deploy!**.

---

## Verifikasi Idempotency & Audit Log
1. Jalankan ulang `Earthquake_Data_Pipeline.ipynb` dengan window UTC yang sama atau tumpang tindih.
2. Buka dashboard Streamlit Cloud → klik **🔄 Refresh Data**.
3. Cek tab **🧾 Monitor Run-Audit**: run baru akan tercatat di `pipeline_run_logs` dengan jumlah `raw`, `clean`, `rejected`, dan `duplicate`, sementara total record di `earthquakes_clean` tidak terduplikasi.
