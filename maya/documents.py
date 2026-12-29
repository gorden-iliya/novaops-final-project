import os
import re
from datetime import date
from pathlib import Path

from pydantic import BaseModel

DATA_DIR = Path(
    os.environ.get("NOVAOPS_DATA_DIR", Path(__file__).resolve().parent.parent / "data")
)

EVERYONE = ["UG_REGULAR", "UG_HR", "UG_IT"]

# folder -> (collection, sensitivity, who may read it)
COLLECTIONS = {
    "policies": ("policy", "internal", EVERYONE),
    "it_kb": ("it_kb", "internal", EVERYONE),
    "memos": ("memo", "internal", EVERYONE),
    "employment": ("employment", "restricted", ["UG_HR"]),
}

# employment deocument -> the employees it is about
SUBJECTS = {
    "ben_walker_offer_letter": ["E019"],
    "ben_walker_preboarding_summary": ["E019"],
    "contractor_access_addendum": ["E014", "E015"],
    "equipment_responsibility_form": ["E001"],
    "maya_cohen_offer_letter": ["E001"],
    "maya_cohen_onboarding_summary": ["E001"],
    "noam_sharon_remote_work_addendum": ["E003"],
    "rachel_stein_customer_success_access_profile": ["E010"],
}

DATE_LINE = re.compile(
    r"^(?:Last updated|Effective date|Date): (\d{4}-\d{2}-\d{2})", re.MULTILINE
)

class DocumentChunk(BaseModel):
    chunk_id: str
    source_path: str
    collection: str
    section: str
    text: str
    sensitivity: str
    audience: list[str]
    subject_employee_ids: list[str]
    updated_on: date | None

def chunk_document(path: Path) -> list[DocumentChunk]:
    folder = path.parent.name
    collection, sensitivity, audience = COLLECTIONS[folder]
    # An unlabelled employment document stops here with a KeyError.
    subjects = SUBJECTS[path.stem] if folder == "employment" else []

    text = path.read_text(encoding="utf-8").strip()
    title = text.splitlines()[0].removeprefix("# ")
    found = DATE_LINE.search(text)
    updated_on = date.fromisoformat(found.group(1)) if found else None

    chunks = []
    for number, part in enumerate(re.split(r"^## ", text, flags=re.MULTILINE)):
        section = "Overview" if number == 0 else part.splitlines()[0]
        chunks.append(DocumentChunk(
            chunk_id=f"{folder}/{path.stem}#{number}",
            source_path=f"{folder}/{path.name}",
            collection=collection,
            section=section,
            text=part.strip() if number == 0 else f"{title}\n\n{part.strip()}",
            sensitivity=sensitivity,
            audience=audience,
            subject_employee_ids=subjects,
            updated_on=updated_on,
        ))
    return chunks

def load_chunks(data_dir: Path = DATA_DIR) -> list[DocumentChunk]:
    return [
        chunk
        for folder in COLLECTIONS
        for path in sorted((data_dir / folder).glob("*.md"))
        for chunk in chunk_document(path)
    ]