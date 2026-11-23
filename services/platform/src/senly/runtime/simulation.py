from uuid import UUID

from senly.contracts.runtime_models import WaitResult

from .service import ExternalResolution


class SimulatedSourceReader:
    mode = "SIMULATED"

    def __init__(self) -> None:
        self.receipts: dict[UUID, ExternalResolution] = {}
        self.query_count = 0
        self.unknown_requests: dict[UUID, dict[str, object]] = {}
        self.conditions: dict[UUID, dict[str, object]] = {}

    def register_condition(self, wait: WaitResult) -> None:
        document = wait.model_dump(mode="json")
        previous = self.conditions.get(wait.wait_id)
        if previous is not None and previous != document:
            raise ValueError("原模拟条件已经绑定不同范围或参数")
        self.conditions[wait.wait_id] = document

    def verify_condition(self, wait: WaitResult) -> bool:
        return self.conditions.get(wait.wait_id) == wait.model_dump(mode="json")

    def register_unknown(self, wait: WaitResult) -> None:
        if wait.kind.value != "UNKNOWN_WRITE":
            raise ValueError("原模拟未知请求必须关联未知写入等待")
        document = wait.model_dump(mode="json")
        original = self.unknown_requests.get(wait.wait_id)
        if original is not None and original != document:
            raise ValueError("原模拟写入请求的范围及参数已经固定")
        self.unknown_requests[wait.wait_id] = document

    def verify_unknown(self, wait: WaitResult) -> bool:
        return self.unknown_requests.get(wait.wait_id) == wait.model_dump(mode="json")

    def register_receipt(self, wait_id: UUID, receipt: ExternalResolution) -> None:
        previous = self.receipts.get(wait_id)
        if previous is not None and previous != receipt:
            raise ValueError("原模拟来源回执已经固定")
        self.receipts[wait_id] = receipt

    def query_original(self, wait: WaitResult) -> ExternalResolution | None:
        if not self.verify_unknown(wait):
            raise PermissionError("当前范围没有所需原写入记录")
        self.query_count += 1
        return self.receipts.get(wait.wait_id)

    def query(self, wait_id: UUID, source_ref: str, resolution_ref: str) -> ExternalResolution:
        receipt = self.receipts.get(wait_id)
        if receipt is None:
            raise LookupError("原模拟来源请求尚未取得可靠回执")
        if (receipt.source_ref, receipt.resolution_ref) != (source_ref, resolution_ref):
            raise PermissionError("来源查询与原请求引用不一致")
        self.query_count += 1
        return receipt
