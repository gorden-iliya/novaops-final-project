from typing import Protocol
from maya.schemas import CallerContext, Evidence

class EvidenceRetriever(Protocol):
    async def retrieve(
            self, query: str, *, caller: CallerContext,
            subject_employee_id: str | None = None, limit: int = 5,
    ) -> list[Evidence]: ...