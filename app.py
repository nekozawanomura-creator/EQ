import json
import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(
    page_title="Earthquake Cloud Data Platform",
    page_icon="🌍",
    layout="wide",
)

MAG_ORDER = ["Minor", "Light", "Moderate", "Strong"]
DEPTH_ORDER = ["Shallow", "Intermediate", "Deep"]
DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

MAG_COLORS = {
    "Minor": "#9FA8DA",
    "Light": "#5C6BC0",
    "Moderate": "#283593",
    "Strong": "#FFB300",
}

DEPTH_COLORS = {
    "Shallow": "#26A69A",
    "Intermediate": "#5C6BC0",
    "Deep": "#1A237E",
}


def classify_magnitude(mag):
    if pd.isna(mag):
        return None
    if mag < 3.0:
        return "Minor"
    if mag < 4.0:
        return "Light"
    if mag < 5.0:
        return "Moderate"
    return "Strong"


def classify_depth(depth):
    if pd.isna(depth):
        return None
    if depth < 70.0:
        return "Shallow"
    if depth <= 300.0:
        return "Intermediate"
    return "Deep"


def extract_region(place):
    if pd.isna(place) or not str(place).strip():
        return "Unknown"
    text_val = str(place).strip()
    if "," in text_val:
        part = text_val.split(",")[-1].strip()
        return part if part else text_val
    return text_val


def get_db_config():
    """Baca kredensial database dari Streamlit Secrets ([database] atau key flat)."""
    try:
        secrets = st.secrets
    except Exception:
        return None

    if "database" in secrets:
        cfg = secrets["database"]
        db_cfg = {
            "host": cfg.get("host"),
            "port": cfg.get("port", 5432),
            "user": cfg.get("user"),
            "password": cfg.get("password"),
            "dbname": cfg.get("dbname") or cfg.get("database") or "postgres",
        }
    elif "SUPABASE_HOST" in secrets:
        db_cfg = {
            "host": secrets.get("SUPABASE_HOST"),
            "port": secrets.get("SUPABASE_PORT", 5432),
            "user": secrets.get("SUPABASE_USER"),
            "password": secrets.get("SUPABASE_PASSWORD"),
            "dbname": secrets.get("SUPABASE_DB", "postgres"),
        }
    elif "host" in secrets and "user" in secrets:
        db_cfg = {
            "host": secrets.get("host"),
            "port": secrets.get("port", 5432),
            "user": secrets.get("user"),
            "password": secrets.get("password"),
            "dbname": secrets.get("dbname") or secrets.get("database") or "postgres",
        }
    else:
        return None

    required = ("host", "user", "password", "dbname")
    if any(not db_cfg.get(k) for k in required):
        return None
    return db_cfg


@st.cache_resource
def get_engine(host: str, port: int, user: str, password: str, dbname: str):
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=user,
        password=password,
        host=host,
        port=int(port),
        database=dbname,
        query={"sslmode": "require"},
    )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=60)
def load_data(host: str, port: int, user: str, password: str, dbname: str):
    engine = get_engine(host, port, user, password, dbname)
    with engine.connect() as conn:
        df_clean = pd.read_sql(
            text("SELECT * FROM public.earthquakes_clean ORDER BY event_time DESC"),
            conn,
        )
        try:
            df_summary = pd.read_sql(
                text("SELECT * FROM public.earthquakes_summary"),
                conn,
            )
        except Exception:
            df_summary = pd.DataFrame()

        try:
            df_depth_summary = pd.read_sql(
                text("SELECT * FROM public.earthquakes_depth_summary ORDER BY total_events DESC"),
                conn,
            )
        except Exception:
            df_depth_summary = pd.DataFrame()

        try:
            df_logs = pd.read_sql(
                text("SELECT * FROM public.pipeline_run_logs ORDER BY executed_at DESC LIMIT 100"),
                conn,
            )
        except Exception:
            df_logs = pd.DataFrame()

    # Normalisasi tipe & backfill kolom enrichment jika ada data historis
    if not df_clean.empty:
        df_clean["event_time"] = pd.to_datetime(df_clean["event_time"], utc=True, errors="coerce")

        if "event_date" not in df_clean.columns or df_clean["event_date"].isna().any():
            df_clean["event_date"] = df_clean["event_time"].dt.date
        else:
            df_clean["event_date"] = pd.to_datetime(df_clean["event_date"], errors="coerce").dt.date

        if "event_hour" not in df_clean.columns or df_clean["event_hour"].isna().any():
            df_clean["event_hour"] = df_clean["event_time"].dt.hour

        if "day_of_week" not in df_clean.columns or df_clean["day_of_week"].isna().any():
            df_clean["day_of_week"] = df_clean["event_time"].dt.day_name()

        if "region" not in df_clean.columns:
            df_clean["region"] = df_clean["place"].apply(extract_region)
        else:
            missing_reg = df_clean["region"].isna() | (df_clean["region"].astype(str).str.strip() == "")
            if missing_reg.any():
                df_clean.loc[missing_reg, "region"] = df_clean.loc[missing_reg, "place"].apply(extract_region)

        if "magnitude_category" not in df_clean.columns:
            df_clean["magnitude_category"] = df_clean["magnitude"].apply(classify_magnitude)
        else:
            missing_mag = df_clean["magnitude_category"].isna()
            if missing_mag.any():
                df_clean.loc[missing_mag, "magnitude_category"] = (
                    df_clean.loc[missing_mag, "magnitude"].apply(classify_magnitude)
                )

        if "depth_category" not in df_clean.columns:
            df_clean["depth_category"] = df_clean["depth_km"].apply(classify_depth)
        else:
            missing_depth = df_clean["depth_category"].isna()
            if missing_depth.any():
                df_clean.loc[missing_depth, "depth_category"] = (
                    df_clean.loc[missing_depth, "depth_km"].apply(classify_depth)
                )

        df_clean["alert_label"] = df_clean["alert"].fillna("None").astype(str).str.lower()
        df_clean["tsunami_int"] = df_clean["tsunami"].fillna(0).astype(int)

        if df_depth_summary.empty:
            df_depth_summary = (
                df_clean.dropna(subset=["depth_category"])
                .groupby("depth_category", as_index=False)
                .agg(
                    total_events=("id", "count"),
                    average_magnitude=("magnitude", lambda s: round(s.mean(), 2)),
                    maximum_magnitude=("magnitude", lambda s: round(s.max(), 2)),
                    average_depth_km=("depth_km", lambda s: round(s.mean(), 2)),
                    tsunami_events=("tsunami_int", "sum"),
                )
                .sort_values("total_events", ascending=False)
            )

    return df_clean, df_summary, df_depth_summary, df_logs


# ==================== Header & Refresh ====================
header_left, header_right = st.columns([4, 1])
with header_left:
    st.title("🌍 Global Earthquake Cloud Data Platform")
    st.caption(
        "End-to-End Analytics: USGS API (Window UTC) → PySpark (Google Colab) → "
        "Supabase PostgreSQL → Streamlit Cloud"
    )
with header_right:
    st.write("")
    if st.button("🔄 Refresh Data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

db_cfg = get_db_config()
if db_cfg is None:
    st.error("Konfigurasi `[database]` belum ditemukan atau belum lengkap di **Streamlit Secrets**.")
    st.markdown(
        """
        **Cara memperbaiki di Streamlit Community Cloud:**
        1. Buka menu **Manage app** (pojok kanan bawah) → klik **⋮ (Settings)** → pilih tab **Secrets**.
        2. Tempel konfigurasi berikut dengan kredensial **Session Pooler (IPv4)** Supabase Anda, lalu klik **Save**:
        ```toml
        [database]
        host = "aws-0-ap-southeast-1.pooler.supabase.com"
        port = 5432
        user = "postgres.<project-ref>"
        password = "PASSWORD_DATABASE_ANDA"
        dbname = "postgres"
        ```
        3. Setelah disimpan, aplikasi akan otomatis me-reload dan terhubung ke Supabase.
        """
    )
    st.stop()

if "<project-ref>" in str(db_cfg["user"]) or "<" in str(db_cfg["user"]) or ">" in str(db_cfg["user"]):
    st.error(
        f"Nilai `user` di Streamlit Secrets masih berupa placeholder: `{db_cfg['user']}`."
    )
    st.info(
        "Buka Supabase → tombol **Connect** → **Session pooler** → **View parameters**, "
        "lalu salin nilai `user` asli Anda (contoh: `postgres.abcdefghijklmnopqrst`, **tanpa** tanda `<` dan `>`) "
        "ke **Streamlit Cloud → Manage app → Settings → Secrets**, lalu klik **Save**."
    )
    st.stop()

try:
    df_clean, df_summary, df_depth_summary, df_logs = load_data(
        db_cfg["host"],
        int(db_cfg["port"]),
        db_cfg["user"],
        db_cfg["password"],
        db_cfg["dbname"],
    )
except Exception as exc:
    st.cache_resource.clear()
    st.error(f"Gagal terhubung atau membaca data dari Supabase PostgreSQL: `{exc}`")
    st.info(
        "Pastikan Anda menggunakan kredensial **Session Pooler (IPv4)** Supabase, "
        "`supabase_setup.sql` sudah dijalankan, dan password di Secrets sudah benar."
    )
    st.stop()

if df_clean.empty:
    st.warning(
        "Belum ada data di `public.earthquakes_clean`. "
        "Silakan jalankan notebook `Earthquake_Data_Pipeline.ipynb` di Google Colab terlebih dahulu."
    )
    st.stop()

# ==================== Multi-Filter Sidebar (Slide 12) ====================
st.sidebar.header("🎛️ Filter Analitik")

# 1. Rentang tanggal UTC
valid_dates = df_clean["event_date"].dropna()
min_date = valid_dates.min()
max_date = valid_dates.max()

date_range = st.sidebar.date_input(
    "Rentang Tanggal (UTC)",
    value=(min_date, max_date),
    min_value=min_date,
    max_value=max_date,
)
if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    start_date, end_date = date_range[0], date_range[1]
elif isinstance(date_range, (tuple, list)) and len(date_range) == 1:
    start_date = end_date = date_range[0]
else:
    start_date = end_date = date_range

# 2. Negara / Wilayah (region)
all_regions = sorted(df_clean["region"].dropna().unique().tolist())
selected_regions = st.sidebar.multiselect(
    "Negara / Wilayah (Region)",
    options=all_regions,
    default=[],
    placeholder="Semua wilayah",
)

# 3. Magnitudo (Slider + Kategori)
mag_min_bound = float(max(0.0, round(float(df_clean["magnitude"].min()), 1)))
mag_max_bound = float(max(mag_min_bound + 0.5, round(float(df_clean["magnitude"].max()) + 0.1, 1)))
mag_range = st.sidebar.slider(
    "Rentang Magnitudo",
    min_value=0.0,
    max_value=max(8.0, mag_max_bound),
    value=(0.0, max(8.0, mag_max_bound)),
    step=0.1,
)

selected_mag_cats = st.sidebar.multiselect(
    "Kategori Magnitudo",
    options=MAG_ORDER,
    default=MAG_ORDER,
    help="Minor (< 3.0), Light (3.0–<4.0), Moderate (4.0–<5.0), Strong (≥ 5.0)",
)

# 4. Kedalaman (Slider + Kategori)
depth_max_bound = float(max(10.0, round(float(df_clean["depth_km"].max()) + 1.0, 0)))
depth_range = st.sidebar.slider(
    "Rentang Kedalaman (km)",
    min_value=0.0,
    max_value=depth_max_bound,
    value=(0.0, depth_max_bound),
    step=5.0,
)

selected_depth_cats = st.sidebar.multiselect(
    "Kategori Kedalaman",
    options=DEPTH_ORDER,
    default=DEPTH_ORDER,
    help="Shallow (< 70 km), Intermediate (70–300 km), Deep (> 300 km)",
)

# 5. Flag Tsunami & Alert Level
tsunami_filter = st.sidebar.selectbox(
    "Flag Tsunami",
    options=["Semua", "Hanya Tsunami Alert (1)", "Tanpa Tsunami Alert (0)"],
    index=0,
)

alert_options = sorted(df_clean["alert_label"].unique().tolist())
selected_alerts = st.sidebar.multiselect(
    "Level Alert (PAGER)",
    options=alert_options,
    default=alert_options,
)

# 6. Pencarian Lokasi
search_place = st.sidebar.text_input("Cari Lokasi (place)", placeholder="Contoh: Alaska, Japan, Indonesia")

# Terapkan seluruh filter
filtered = df_clean[
    (df_clean["event_date"] >= start_date)
    & (df_clean["event_date"] <= end_date)
    & (df_clean["magnitude"] >= mag_range[0])
    & (df_clean["magnitude"] <= mag_range[1])
    & (df_clean["depth_km"] >= depth_range[0])
    & (df_clean["depth_km"] <= depth_range[1])
    & (df_clean["magnitude_category"].isin(selected_mag_cats))
    & (df_clean["depth_category"].isin(selected_depth_cats))
    & (df_clean["alert_label"].isin(selected_alerts))
].copy()

if selected_regions:
    filtered = filtered[filtered["region"].isin(selected_regions)]

if tsunami_filter == "Hanya Tsunami Alert (1)":
    filtered = filtered[filtered["tsunami_int"] == 1]
elif tsunami_filter == "Tanpa Tsunami Alert (0)":
    filtered = filtered[filtered["tsunami_int"] == 0]

if search_place:
    filtered = filtered[filtered["place"].str.contains(search_place, case=False, na=False)]

# Info ringkas sidebar
st.sidebar.markdown("---")
st.sidebar.caption(f"Data tersimpan di DB: **{len(df_clean):,}** event")
st.sidebar.caption(f"Rentang DB (UTC): **{min_date}** → **{max_date}**")
if not df_logs.empty:
    last_log = df_logs.iloc[0]
    st.sidebar.caption(f"Run terakhir: `{last_log['status']}` ({last_log['executed_at']})")

# ==================== KPI: Perbandingan Hasil Filter vs Total ====================
total_all = len(df_clean)
total_filtered = len(filtered)
pct_filtered = (total_filtered / total_all * 100.0) if total_all else 0.0

avg_mag_all = float(df_clean["magnitude"].mean()) if total_all else 0.0
avg_mag_filt = float(filtered["magnitude"].mean()) if total_filtered else 0.0

max_mag_all = float(df_clean["magnitude"].max()) if total_all else 0.0
max_mag_filt = float(filtered["magnitude"].max()) if total_filtered else 0.0

avg_depth_all = float(df_clean["depth_km"].mean()) if total_all else 0.0
avg_depth_filt = float(filtered["depth_km"].mean()) if total_filtered else 0.0

tsunami_all = int(df_clean["tsunami_int"].sum()) if total_all else 0
tsunami_filt = int(filtered["tsunami_int"].sum()) if total_filtered else 0

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric(
    "Events (Filtered vs Total)",
    f"{total_filtered:,}",
    delta=f"{pct_filtered:.1f}% dari {total_all:,}",
    delta_color="off",
)
k2.metric(
    "Avg Magnitude",
    f"{avg_mag_filt:.2f}",
    delta=f"{avg_mag_filt - avg_mag_all:+.2f} vs total ({avg_mag_all:.2f})",
)
k3.metric(
    "Max Magnitude",
    f"{max_mag_filt:.2f}",
    delta=f"Total max: {max_mag_all:.2f}",
    delta_color="off",
)
k4.metric(
    "Avg Depth (km)",
    f"{avg_depth_filt:.1f}",
    delta=f"{avg_depth_filt - avg_depth_all:+.1f} vs total ({avg_depth_all:.1f})",
    delta_color="inverse",
)
k5.metric(
    "Tsunami Alerts",
    f"{tsunami_filt:,}",
    delta=f"Total DB: {tsunami_all:,}",
    delta_color="off",
)

# ==================== Tabs Analitik ====================
tab_overview, tab_dist, tab_table, tab_audit = st.tabs([
    "🗺️ Overview, Tren & Peta",
    "📊 Distribusi & Agregasi Multidimensi",
    "🔎 Tabel Data & Ekspor",
    "🧾 Monitor Run-Audit",
])

# -------------------- TAB 1: Overview, Tren & Peta --------------------
with tab_overview:
    if filtered.empty:
        st.info("Tidak ada event yang cocok dengan kombinasi filter saat ini.")
    else:
        st.subheader("Tren Aktivitas Gempa Harian (UTC)")
        daily_trend = (
            filtered.groupby("event_date", as_index=False)
            .agg(
                total_events=("id", "count"),
                average_magnitude=("magnitude", lambda s: round(s.mean(), 2)),
                max_magnitude=("magnitude", lambda s: round(s.max(), 2)),
            )
            .sort_values("event_date")
        )

        trend_left, trend_right = st.columns(2)
        with trend_left:
            fig_trend_cnt = px.area(
                daily_trend,
                x="event_date",
                y="total_events",
                markers=True,
                title="Jumlah Event per Hari (UTC)",
                labels={"event_date": "Tanggal (UTC)", "total_events": "Total Events"},
            )
            st.plotly_chart(fig_trend_cnt, use_container_width=True)

        with trend_right:
            fig_trend_mag = px.line(
                daily_trend,
                x="event_date",
                y=["average_magnitude", "max_magnitude"],
                markers=True,
                title="Rata-rata & Maksimum Magnitudo Harian (UTC)",
                labels={"event_date": "Tanggal (UTC)", "value": "Magnitude", "variable": "Metrik"},
            )
            st.plotly_chart(fig_trend_mag, use_container_width=True)

        st.subheader("Peta Episentrum Gempa Interaktif")
        map_df = filtered.dropna(subset=["latitude", "longitude"]).copy()
        if not map_df.empty:
            map_df["marker_size"] = map_df["magnitude"].clip(lower=0.5)
            fig_map = px.scatter_geo(
                map_df,
                lat="latitude",
                lon="longitude",
                color="magnitude_category",
                size="marker_size",
                size_max=18,
                color_discrete_map=MAG_COLORS,
                category_orders={"magnitude_category": MAG_ORDER},
                hover_name="place",
                hover_data={
                    "region": True,
                    "magnitude": ":.2f",
                    "depth_km": ":.1f",
                    "depth_category": True,
                    "event_time": True,
                    "tsunami_int": True,
                    "alert_label": True,
                    "marker_size": False,
                },
                projection="natural earth",
            )
            fig_map.update_layout(
                margin={"r": 0, "t": 10, "l": 0, "b": 0},
                height=480,
                legend_title_text="Magnitude Category",
            )
            st.plotly_chart(fig_map, use_container_width=True)
        else:
            st.info("Tidak ada data koordinat yang valid untuk peta.")

# -------------------- TAB 2: Distribusi & Agregasi Multidimensi --------------------
with tab_dist:
    row1_left, row1_right = st.columns(2)

    with row1_left:
        st.subheader("Distribusi Kategori Magnitudo (Filtered)")
        if not filtered.empty:
            mag_dist = (
                filtered.groupby("magnitude_category", as_index=False)
                .agg(
                    total_events=("id", "count"),
                    average_magnitude=("magnitude", lambda s: round(s.mean(), 2)),
                    average_depth_km=("depth_km", lambda s: round(s.mean(), 2)),
                )
            )
            fig_mag = px.bar(
                mag_dist,
                x="magnitude_category",
                y="total_events",
                color="magnitude_category",
                color_discrete_map=MAG_COLORS,
                category_orders={"magnitude_category": MAG_ORDER},
                text="total_events",
                hover_data=["average_magnitude", "average_depth_km"],
                labels={"magnitude_category": "Magnitude Category", "total_events": "Total Events"},
            )
            fig_mag.update_traces(textposition="outside")
            fig_mag.update_layout(showlegend=False)
            st.plotly_chart(fig_mag, use_container_width=True)
        else:
            st.info("Tidak ada data untuk filter saat ini.")

    with row1_right:
        st.subheader("Agregasi Zona Kedalaman (Warehouse Summary)")
        if not df_depth_summary.empty:
            plot_depth = df_depth_summary.copy()
            plot_depth["label"] = plot_depth.apply(
                lambda r: f"{int(r['total_events']):,} (Avg Mag: {r['average_magnitude']:.2f})",
                axis=1,
            )
            fig_depth_bar = px.bar(
                plot_depth,
                x="depth_category",
                y="total_events",
                color="depth_category",
                color_discrete_map=DEPTH_COLORS,
                category_orders={"depth_category": DEPTH_ORDER},
                text="label",
                hover_data=["average_magnitude", "maximum_magnitude", "average_depth_km"],
                labels={"depth_category": "Depth Category", "total_events": "Total Events"},
            )
            fig_depth_bar.update_traces(textposition="outside")
            fig_depth_bar.update_layout(showlegend=False)
            st.plotly_chart(fig_depth_bar, use_container_width=True)
        else:
            st.info("Tabel `earthquakes_depth_summary` masih kosong.")

    st.markdown("---")
    row2_left, row2_right = st.columns(2)

    with row2_left:
        st.subheader("Histogram Distribusi Kedalaman (km, Filtered)")
        if not filtered.empty:
            fig_hist = px.histogram(
                filtered.dropna(subset=["depth_km"]),
                x="depth_km",
                color="depth_category",
                nbins=35,
                color_discrete_map=DEPTH_COLORS,
                category_orders={"depth_category": DEPTH_ORDER},
                labels={"depth_km": "Kedalaman (km)", "count": "Jumlah Event", "depth_category": "Zona"},
            )
            st.plotly_chart(fig_hist, use_container_width=True)
        else:
            st.info("Tidak ada data kedalaman untuk filter saat ini.")

    with row2_right:
        st.subheader("Top 15 Wilayah (Region) Paling Aktif (Filtered)")
        if not filtered.empty:
            top_regions = (
                filtered.groupby("region", as_index=False)
                .agg(
                    total_events=("id", "count"),
                    average_magnitude=("magnitude", lambda s: round(s.mean(), 2)),
                    max_magnitude=("magnitude", lambda s: round(s.max(), 2)),
                )
                .sort_values("total_events", ascending=False)
                .head(15)
            )
            fig_region = px.bar(
                top_regions.sort_values("total_events", ascending=True),
                x="total_events",
                y="region",
                orientation="h",
                color="average_magnitude",
                color_continuous_scale="YlOrRd",
                text="total_events",
                hover_data=["average_magnitude", "max_magnitude"],
                labels={
                    "total_events": "Total Events",
                    "region": "Region",
                    "average_magnitude": "Avg Mag",
                },
            )
            st.plotly_chart(fig_region, use_container_width=True)
        else:
            st.info("Tidak ada data wilayah untuk filter saat ini.")

    st.markdown("---")
    row3_left, row3_right = st.columns(2)

    with row3_left:
        st.subheader("Distribusi per Hari dalam Seminggu (UTC)")
        if not filtered.empty:
            dow_df = (
                filtered.groupby("day_of_week", as_index=False)
                .agg(total_events=("id", "count"))
            )
            fig_dow = px.bar(
                dow_df,
                x="day_of_week",
                y="total_events",
                category_orders={"day_of_week": DAY_ORDER},
                text="total_events",
                labels={"day_of_week": "Hari (UTC)", "total_events": "Total Events"},
            )
            fig_dow.update_traces(textposition="outside")
            st.plotly_chart(fig_dow, use_container_width=True)

    with row3_right:
        st.subheader("Distribusi per Jam Kejadian (UTC 0–23)")
        if not filtered.empty:
            hour_df = (
                filtered.groupby("event_hour", as_index=False)
                .agg(total_events=("id", "count"))
                .sort_values("event_hour")
            )
            fig_hour = px.bar(
                hour_df,
                x="event_hour",
                y="total_events",
                text="total_events",
                labels={"event_hour": "Jam (UTC)", "total_events": "Total Events"},
            )
            fig_hour.update_xaxes(dtick=2)
            st.plotly_chart(fig_hour, use_container_width=True)

    with st.expander("📋 Lihat Tabel Agregasi Pra-Hitung (earthquakes_summary & earthquakes_depth_summary)"):
        st.markdown("**`public.earthquakes_depth_summary`**")
        st.dataframe(df_depth_summary, use_container_width=True)
        st.markdown("**`public.earthquakes_summary` (Top 100 baris)**")
        st.dataframe(df_summary.head(100), use_container_width=True)

# -------------------- TAB 3: Tabel Data & Ekspor --------------------
with tab_table:
    st.subheader("Cleaned Earthquake Records (Searchable)")
    quick_search = st.text_input(
        "Pencarian Cepat (ID, Lokasi, Wilayah, atau Tipe Event)",
        placeholder="Ketik kata kunci...",
    )

    display_df = filtered.drop(columns=["alert_label", "tsunami_int"], errors="ignore")
    if quick_search:
        mask = (
            display_df["id"].astype(str).str.contains(quick_search, case=False, na=False)
            | display_df["place"].astype(str).str.contains(quick_search, case=False, na=False)
            | display_df["region"].astype(str).str.contains(quick_search, case=False, na=False)
            | display_df["event_type"].astype(str).str.contains(quick_search, case=False, na=False)
        )
        display_df = display_df[mask]

    st.caption(f"Menampilkan **{len(display_df):,}** baris.")
    st.download_button(
        label="⬇️ Download Data Filtered (CSV)",
        data=display_df.to_csv(index=False).encode("utf-8"),
        file_name=f"earthquakes_{start_date}_to_{end_date}.csv",
        mime="text/csv",
    )
    st.dataframe(display_df, use_container_width=True, height=500)

# -------------------- TAB 4: Monitor Run-Audit (pipeline_run_logs) --------------------
with tab_audit:
    st.subheader("Pipeline Run-Audit Monitor (`public.pipeline_run_logs`)")
    if df_logs.empty:
        st.info(
            "Belum ada log eksekusi di `public.pipeline_run_logs`. "
            "Jalankan notebook Final Project di Google Colab untuk mencatat audit run pertama."
        )
    else:
        total_runs = len(df_logs)
        success_runs = int((df_logs["status"] == "SUCCESS").sum())
        success_rate = (success_runs / total_runs * 100.0) if total_runs else 0.0
        total_rejected_all = int(df_logs["rejected_records"].fillna(0).sum())
        latest_run = df_logs.iloc[0]

        a1, a2, a3, a4 = st.columns(4)
        a1.metric("Total Pipeline Runs", f"{total_runs:,}")
        a2.metric("Success Rate", f"{success_rate:.1f}%", delta=f"{success_runs}/{total_runs} SUCCESS", delta_color="off")
        a3.metric("Last Run Status", str(latest_run["status"]), delta=f"{latest_run.get('duration_seconds', 0):.1f}s", delta_color="off")
        a4.metric("Total Quarantined Rows", f"{total_rejected_all:,}")

        st.markdown("**Kualitas Data per Eksekusi (Clean vs Quarantined vs Duplicates)**")
        chart_logs = df_logs.head(20).sort_values("executed_at").copy()
        chart_logs["run_label"] = chart_logs["run_id"].astype(str)
        melted_logs = chart_logs.melt(
            id_vars=["run_label"],
            value_vars=["clean_records", "rejected_records", "duplicate_records"],
            var_name="metric",
            value_name="rows",
        )
        fig_audit = px.bar(
            melted_logs,
            x="run_label",
            y="rows",
            color="metric",
            barmode="stack",
            color_discrete_map={
                "clean_records": "#26A69A",
                "rejected_records": "#EF5350",
                "duplicate_records": "#FFB300",
            },
            labels={"run_label": "Run ID", "rows": "Jumlah Baris", "metric": "Status Baris"},
        )
        st.plotly_chart(fig_audit, use_container_width=True)

        st.markdown("**Detail Breakdown Quarantine pada Run Terakhir**")
        raw_details = latest_run.get("rejection_details")
        if raw_details:
            try:
                parsed = json.loads(raw_details)
                if parsed:
                    st.json(parsed)
                else:
                    st.success("Run terakhir bersih: 0 record masuk quarantine.")
            except Exception:
                st.code(str(raw_details))
        else:
            st.success("Run terakhir bersih: 0 record masuk quarantine.")

        st.markdown("**Riwayat Eksekusi Pipeline**")
        st.dataframe(df_logs, use_container_width=True)
