PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    width INTEGER,
    height INTEGER,
    date_taken TEXT,
    gps_lat REAL,
    gps_lon REAL,
    place_name TEXT,
    thumbnail_path TEXT,
    indexed_at TEXT,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | indexed | error | deleted
    error_message TEXT,
    ocr_text TEXT,
    is_document INTEGER NOT NULL DEFAULT 0,
    -- Number of distinct OCR text regions found. Also the "went through the
    -- CLIP-gated document classifier" marker: NULL => needs the reclassify
    -- pass (repository.reclassify_documents). Added via _migrate().
    ocr_region_count INTEGER,
    -- Document sub-type when is_document=1: id_card | receipt | screenshot |
    -- note | form (see app/ml/doc_classifier.py). NULL otherwise. Added via _migrate().
    doc_type TEXT,
    mood TEXT,
    -- Duplicate detection signals, populated during indexing (worker
    -- `_process_one`) and backfilled for pre-existing rows by the
    -- DuplicateMaintenance background thread. file_hash = SHA-256 hex of the
    -- raw file bytes; phash = 8-byte big-endian DCT perceptual hash of the
    -- thumbnail; capture_sig = EXIF fingerprint of the shutter actuation
    -- (camera + precise time + exposure) that groups RAW/JPEG/HEIC renditions
    -- of one photo. See app/indexing/{hashing,exif}.py. Added via _migrate().
    file_hash TEXT,
    phash BLOB,
    capture_sig TEXT
);

CREATE INDEX IF NOT EXISTS idx_photos_status ON photos(status);
CREATE INDEX IF NOT EXISTS idx_photos_date_taken ON photos(date_taken);
CREATE INDEX IF NOT EXISTS idx_photos_is_document ON photos(is_document);
CREATE INDEX IF NOT EXISTS idx_photos_mood ON photos(mood);
-- idx_photos_file_hash is created in repository._migrate() instead: on a
-- pre-column database this script runs before the ALTER TABLE that adds
-- file_hash, so the index can't be declared here.

-- External-content FTS5 index over photos.ocr_text (rowid = photos.id) --
-- manually kept in sync (insert/delete alongside the owning photos row,
-- mirroring how `embeddings` is manually managed) rather than via SQLite
-- triggers, for consistency with the rest of the codebase's explicit style.
CREATE VIRTUAL TABLE IF NOT EXISTS photos_fts USING fts5(
    ocr_text,
    content='photos',
    content_rowid='id',
    tokenize='porter unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS embeddings USING vec0(
    photo_id INTEGER PRIMARY KEY,
    embedding FLOAT[512]
);

CREATE TABLE IF NOT EXISTS scan_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    added_at TEXT NOT NULL
);

-- One row per detected face-in-a-photo instance. person_id is nullable only
-- transiently (assignment happens synchronously right after detection, in
-- the same worker step, so in practice it's always set before commit).
CREATE TABLE IF NOT EXISTS faces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER NOT NULL REFERENCES photos(id),
    person_id INTEGER REFERENCES people(id),
    score REAL,
    -- serialized float32[128], L2-normalized -- the individual face vector,
    -- kept so people can be merged/re-clustered from real data later (added
    -- after the first release, so NULL on pre-existing rows).
    embedding BLOB
);
CREATE INDEX IF NOT EXISTS idx_faces_photo_id ON faces(photo_id);
CREATE INDEX IF NOT EXISTS idx_faces_person_id ON faces(person_id);

-- One row per clustered identity. representative_embedding is a plain
-- serialized float32[128] blob (not a vec0 table) -- the number of distinct
-- people in a personal photo library is small (tens, not thousands), so
-- brute-force nearest-match in Python during indexing is simpler than an
-- ANN index and plenty fast at this scale.
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    representative_thumbnail_path TEXT,
    representative_embedding BLOB NOT NULL,
    face_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- User-created albums, entirely separate from the auto-detected structures
-- above (people/photos.place_name/photos.mood/photos.is_document) by
-- design: every row in this table is something a user explicitly made, so
-- "only user-created ones can be deleted" falls out for free -- there's
-- simply no delete path for the auto-detected data at all.
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,  -- 'people' | 'places' | 'moods' | 'documents'
    name TEXT NOT NULL,
    representative_thumbnail_path TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_collections_kind_name ON collections(kind, name);

CREATE TABLE IF NOT EXISTS collection_photos (
    collection_id INTEGER NOT NULL REFERENCES collections(id),
    photo_id INTEGER NOT NULL REFERENCES photos(id),
    added_at TEXT NOT NULL,
    PRIMARY KEY (collection_id, photo_id)
);
