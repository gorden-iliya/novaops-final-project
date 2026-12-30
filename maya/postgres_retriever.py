import asyncio
import logging
from contextlib import closing

from psycopg2.extras import RealDictCursor

from maya.database import connect, embed_text, to_pgvector
from maya.policy import access_filter, authorize
from maya.reranker import rerank
from maya.schemas import CallerContext, Evidence, EvidenceCitation

log = logging.getLogger(__name__)

CANDIDATES = 20 # retrieve wide
MIN_SCORE = 0.3 # rerank narrow
MAX_PER_DOCUMENT = 2

def search_chunks(
        caller: CallerContext,
        subject_employee_id: str | None,
        vector: list[float],
        limit: int = CANDIDATES
) -> list[dict]:
    """Nearest chunks, best first. The access filter is part of the query."""
    where, params = access_filter(caller)
    if subject_employee_id is not None:
        # General documents plus the ones about this person, nobody else's.
        where += " AND (subject_employee_ids = '{}' OR %(subject)s = ANY(subject_employee_ids))"

    sql = f"""
          SELECT chunk_id, source_path, section, text, updated_on
          FROM maya_chunks
          WHERE {where}
          ORDER BY embedding <=>%(vector)s::vector
          LIMIT %(limit)s
    """
    # merges the 3 properties with the existing properties in the 'params' dictionary
    params |= {
        "subject": subject_employee_id,
        "vector": to_pgvector(vector),
        "limit": limit
    }
    with closing(connect()) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]

def choose_best(rows: list[dict], scores: dict[int, float], limit: int) -> list[dict]:
    """Best scores first, with at most two chunks from any one document."""
    order = sorted(
        (i for i, score in scores.items() if score >= MIN_SCORE),
        key=lambda i: (-scores[i], i),
    )
    chosen: list[dict] = []
    per_document: dict[str, int] = {}
    for i in order:
        path = rows[i]["source_path"]
        if len(chosen) < limit and per_document.get(path, 0) < MAX_PER_DOCUMENT:
            chosen.append(rows[i])
            per_document[path] = per_document.get(path, 0) + 1
    return chosen

class PostgresEvidenceRetriever:
    """Implements EvidenceRetriever. Tests can pass fake functions."""

    def __init__(self, *, embed=embed_text, search=search_chunks, rerank=rerank) -> None:
        self._ember = embed
        self._search = search
        self._rerank = rerank

    async def retrieve(
            self,
            query: str,
            *,
            caller: CallerContext,
            subject_employee_id: str | None = None,
            limit: int = 5
    ) -> list[Evidence]:
        authorize(caller, subject_employee_id) # denied callers stop here

        # These calls bloc, so run them in a thread to keep the graph responsive.
        vector = await asyncio.to_thread(self._ember, query)
        rows = await asyncio.to_thread(self._search, caller, subject_employee_id, vector)
        if not rows:
            return []

        scores = await asyncio.to_thread(self._rerank, query, [row["text"] for row in rows])
        if scores:
            rows = choose_best(rows, scores, limit)
        else:
            log.warning("Rerank reply was unusable; using the search order instead.")
            rows = rows[:limit]

        return [
            Evidence(
                text=row["text"],
                citation=EvidenceCitation(
                    source_path=row["source_path"],
                    chunk_id=row["chunk_id"],
                    section=row["section"]
                ),
                updated_on=row["updated_on"]
            )
            for row in rows
        ]