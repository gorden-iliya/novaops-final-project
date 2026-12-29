from typing import Protocol
from maya.schemas import PendingAccessResult, WebexHandoff

class WebexPort(Protocol):
    async def request_access(self, handoff: WebexHandoff) -> PendingAccessResult: ...

# for tests: records every call
class FakeWebexPort:
    def __init__(self) -> None:
        self.calls: list[WebexHandoff] = []

    async def request_access(self, handoff: WebexHandoff) -> PendingAccessResult:
        self.calls.append(handoff)
        return PendingAccessResult(request_id=f"fake-{handoff.idempotency_key}")