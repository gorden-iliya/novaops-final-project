"""Collect the evidence a turn needs, with at most one refined search."""
from pathlib import PurePosixPath

from pydantic import BaseModel

from maya.retrieval import EvidenceRetriever
from maya.schemas import CallerContext, ContextPlan, Evidence

class EvidenceSet(BaseModel):
    evidence: list[Evidence]
    missing: list[str]      # required documents that were not found
    refined: bool           # True if the second search ran

def find_missing(required: list[str], evidence: list[Evidence]) -> list[str]:
    """Required file names that no retrieved chunk came from."""
    found = {PurePosixPath(e.citation.source_path).name for e in evidence}
    return [name for name in required if name not in found]

def refine_query(missing: list[str]) -> str:
    """onboarding_policy.md -> onboarding policy"""
    return ", ".join(PurePosixPath(name).stem.replace("_", " ") for name in missing)

async def gather_evidence(
        retriever: EvidenceRetriever,
        query: str,
        *,
        plan: ContextPlan,
        caller: CallerContext,
        limit: int = 8
) -> EvidenceSet:
    async def search(text: str) -> list[Evidence]:
        return await retriever.retrieve(
            text, caller=caller, subject_employee_id=plan.subject_employee_id, limit=limit
        )
    
    evidence = await search(query)
    missing = find_missing(plan.required_evidence, evidence)
    if not missing:
        return EvidenceSet(evidence=evidence, missing=[], refined=False)

    # One refined search only. there is no loop, so a third search is impossible.
    # 'seen' is a unique set
    seen = {e.citation.chunk_id for e in evidence}
    for extra in await search(refine_query(missing)):
        if extra.citation.chunk_id not in seen:
            seen.add(extra.citation.chunk_id)
            evidence.append(extra)

    return EvidenceSet(
        evidence=evidence,
        missing=find_missing(plan.required_evidence, evidence),
        refined=True
    )
