"""Load every document chunk into postgres. Run: python -m maya.ingest"""

from contextlib import closing

from maya.database import connect, embed_text, to_pgvector
from maya.documents import load_chunks

INSERT = """
    INSERT INTO maya_chunks (
        chunk_id, source_path, collection, section, text, sensitivity,
        audience, subject_employee_ids, updated_on, embedding
    ) VALUES (
        %(chunk_id)s, %(source_path)s, %(collection)s, %(section)s, %(text)s,
        %(sensitivity)s, %(audience)s, %(subject_employee_ids)s, %(updated_on)s,
        %(embedding)s::vector
    )
"""

def ingest(embed=embed_text) -> int:
    chunks = load_chunks()
    if not chunks:
        raise RuntimeError("No documents found. Check NOVAOPS_DATA_DIR.")

    with closing(connect()) as conn:
        rows = []
        for number, chunk in enumerate(chunks, start=1):
            rows.append({**chunk.model_dump(), "embedding": to_pgvector(embed(chunk.text))})
            print(f"embedded {number}/{len(chunks)}: {chunk.chunk_id}")

        # On transaction: if anything fails, the old rows stay in place.
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM maya_chunks")
            cur.executemany(INSERT, rows)
    return len(rows)

if __name__ == "__main__":
    print(f"maya_chunks now holds {ingest()} chunks")