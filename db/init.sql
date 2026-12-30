-- Runs once, when the database volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS maya_chunks (
    chunk_id                    TEXT PRIMARY KEY,
    source_path                 TEXT NOT NULL,
    collection                  TEXT NOT NULL,
    section                     TEXT NOT NULL,
    text                        TEXT NOT NULL,
    sensitivity                 TEXT NOT NULL,
    audience                    TEXT[] NOT NULL,
    subject_employee_ids        TEXT[] NOT NULL,
    updated_on                  DATE,
    embedding                   VECTOR(1024) NOT NULL
)
