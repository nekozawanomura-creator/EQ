-- ============================================================================
-- Final Project IPSD Minggu ke-12: End-to-End Cloud Data Platform
-- Setup 4 Tabel di Supabase PostgreSQL (FACT, AGG x2, AUDIT)
-- Jalankan script ini di Supabase -> SQL Editor -> New query -> Run
-- ============================================================================

-- 1. FACT TABLE: Event gempa bumi bersih, terdeduplikasi, dan ter-enrich
CREATE TABLE IF NOT EXISTS public.earthquakes_clean (
    id TEXT PRIMARY KEY,
    magnitude DOUBLE PRECISION,
    place TEXT,
    region TEXT,
    event_time TIMESTAMPTZ,
    event_date DATE,
    event_hour INTEGER,
    day_of_week TEXT,
    longitude DOUBLE PRECISION,
    latitude DOUBLE PRECISION,
    depth_km DOUBLE PRECISION,
    magnitude_type TEXT,
    alert TEXT,
    tsunami INTEGER,
    significance INTEGER,
    event_type TEXT,
    magnitude_category TEXT,
    depth_category TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Migrasi aman jika tabel earthquakes_clean sudah pernah dibuat dari versi demo lab
ALTER TABLE public.earthquakes_clean
    ADD COLUMN IF NOT EXISTS region TEXT,
    ADD COLUMN IF NOT EXISTS event_date DATE,
    ADD COLUMN IF NOT EXISTS event_hour INTEGER,
    ADD COLUMN IF NOT EXISTS day_of_week TEXT,
    ADD COLUMN IF NOT EXISTS magnitude_category TEXT,
    ADD COLUMN IF NOT EXISTS depth_category TEXT;

CREATE INDEX IF NOT EXISTS idx_earthquakes_clean_event_time
    ON public.earthquakes_clean (event_time DESC);
CREATE INDEX IF NOT EXISTS idx_earthquakes_clean_event_date
    ON public.earthquakes_clean (event_date);
CREATE INDEX IF NOT EXISTS idx_earthquakes_clean_region
    ON public.earthquakes_clean (region);

-- 2. AGG TABLE 1: Agregasi multidimensi berdasarkan waktu, wilayah, dan keparahan
-- (Rebuild struktur tabel agregasi agar kompatibel jika sebelumnya memakai skema demo lab)
DROP TABLE IF EXISTS public.earthquakes_summary;
CREATE TABLE public.earthquakes_summary (
    event_date DATE NOT NULL,
    region TEXT NOT NULL,
    magnitude_category TEXT NOT NULL,
    total_events BIGINT NOT NULL,
    average_magnitude DOUBLE PRECISION,
    maximum_magnitude DOUBLE PRECISION,
    average_depth_km DOUBLE PRECISION,
    tsunami_events BIGINT DEFAULT 0,
    generated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (event_date, region, magnitude_category)
);

-- 3. AGG TABLE 2: Agregasi berdasarkan zona kedalaman
-- Shallow: < 70 km | Intermediate: 70-300 km | Deep: > 300 km
DROP TABLE IF EXISTS public.earthquakes_depth_summary;
CREATE TABLE public.earthquakes_depth_summary (
    depth_category TEXT PRIMARY KEY,
    total_events BIGINT NOT NULL,
    average_magnitude DOUBLE PRECISION,
    maximum_magnitude DOUBLE PRECISION,
    average_depth_km DOUBLE PRECISION,
    tsunami_events BIGINT DEFAULT 0,
    generated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. AUDIT TABLE: Audit log level run untuk setiap eksekusi pipeline ETL
CREATE TABLE IF NOT EXISTS public.pipeline_run_logs (
    run_id TEXT PRIMARY KEY,
    window_start TIMESTAMPTZ NOT NULL,
    window_end TIMESTAMPTZ NOT NULL,
    raw_records INTEGER NOT NULL,
    clean_records INTEGER NOT NULL,
    rejected_records INTEGER NOT NULL,
    duplicate_records INTEGER DEFAULT 0,
    rejection_details TEXT,
    status TEXT NOT NULL,
    error_message TEXT,
    duration_seconds DOUBLE PRECISION,
    executed_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pipeline_run_logs_executed_at
    ON public.pipeline_run_logs (executed_at DESC);
