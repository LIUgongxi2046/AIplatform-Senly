import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, RLock
from typing import Any, Literal
from uuid import UUID, uuid4

from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly.contracts.signing import parameter_digest


@dataclass(frozen=True)
class LocalSession:
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    device_session_id: UUID
    os_session_id: str
    target_ref: UUID
    status: str = "Authenticated"


class Coordinator:
    def __init__(
        self,
        database: Path,
        *,
        authorize: Callable[[DeviceCommand, ExecutionLease], None] | None = None,
        authorize_session: Callable[[], None] | None = None,
    ) -> None:
        self.database = database
        self._authorize = authorize
        self._authorize_session = authorize_session
        self._lock = RLock()
        self._stopped = Event()
        self._stopped.set()
        self._capture_stopped = Event()
        self._capture_stopped.set()
        self._speech_stopped = Event()
        self._speech_stopped.set()
        self.session: LocalSession | None = None
        self._observe: Callable[[], LocalSession] | None = None
        self._active: str | None = None
        self._lease: ExecutionLease | None = None
        self._bound_at = datetime.now(UTC)
        with closing(self._connect()) as connection, connection:
            connection.executescript(
                "CREATE TABLE IF NOT EXISTS actions ("
                "action_id TEXT PRIMARY KEY, ownership TEXT NOT NULL, status TEXT NOT NULL, "
                "result_ref TEXT);"
                "CREATE TABLE IF NOT EXISTS fences (scope TEXT PRIMARY KEY, fence TEXT NOT NULL);"
                "CREATE TABLE IF NOT EXISTS revoked_leases (lease_id TEXT PRIMARY KEY);"
                "CREATE TABLE IF NOT EXISTS device_input "
                "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), action_id TEXT, lease_id TEXT);"
                "CREATE TABLE IF NOT EXISTS stops "
                "(action_id TEXT PRIMARY KEY, result TEXT NOT NULL);"
                "CREATE TABLE IF NOT EXISTS native_events "
                "(sequence INTEGER PRIMARY KEY AUTOINCREMENT, cursor TEXT UNIQUE, "
                "device_session_id TEXT, content TEXT);"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    def bind(self, session: LocalSession, observe: Callable[[], LocalSession]) -> None:
        self.stop(str(session.device_session_id))
        with self._lock:
            if session.status != "Authenticated" or observe() != session:
                raise PermissionError("当前员工或OS会话不可验证")
            self.session = session
            self._observe = observe
            self._bound_at = datetime.now(UTC)
            self._stopped.clear()
            self._capture_stopped.clear()
            self._speech_stopped.clear()

    def invalidate(self) -> None:
        self.stop(str(UUID(int=0)))
        with self._lock:
            self.session = None
            self._observe = None

    def _authorize_current(self, operation: Callable[[], None]) -> None:
        authorized = False
        try:
            operation()
            authorized = True
        finally:
            # 授权失败废止原本地资格，重新取得身份仍需重新绑定及取得新租约。
            if not authorized:
                self.invalidate()

    def current_session(self, *, authorize: bool = True) -> LocalSession:
        session = self.session
        if authorize and self._authorize_session is not None:
            self._authorize_current(self._authorize_session)
        if session is None or self._observe is None or self._observe() != session:
            self.invalidate()
            raise PermissionError("当前员工或OS会话无效")
        return session

    @property
    def lease_id(self) -> str | None:
        if self._lease is None or self._stopped.is_set():
            return None
        return str(self._lease.lease_id)

    def _check(self, command: DeviceCommand, lease: ExecutionLease) -> None:
        session = self.session
        if self._stopped.is_set() or session is None or self._observe is None:
            raise PermissionError("本地输入资格已停止")
        if self._observe() != session or session.status != "Authenticated":
            self._stopped.set()
            raise PermissionError("当前员工、OS会话或目标已经变化")
        if self._stopped.is_set():
            raise PermissionError("本地输入资格已停止")
        expected = (
            session.environment_id,
            session.organization_id,
            session.principal_id,
            session.device_session_id,
            session.os_session_id,
            session.target_ref,
        )
        actual = (
            lease.environment_id,
            lease.organization_id,
            lease.principal_id,
            lease.device_session_id,
            lease.os_session_id,
            lease.target_ref,
        )
        if actual != expected or (
            command.device_session_id != lease.device_session_id
            or command.lease_id != lease.lease_id
            or command.action_id != lease.action_id
            or command.definition_version != lease.definition_version
            or command.parameter_hash != lease.parameter_hash
            or parameter_digest(command.parameters) != lease.parameter_hash
        ):
            raise PermissionError("命令与当前授权范围不一致")
        with closing(self._connect()) as connection, connection:
            if connection.execute(
                "SELECT 1 FROM revoked_leases WHERE lease_id=?", (str(lease.lease_id),)
            ).fetchone():
                raise PermissionError("租约已经撤销")
        if self._authorize is not None:
            authorize = self._authorize
            self._authorize_current(lambda: authorize(command, lease))
        if self._stopped.is_set():
            raise PermissionError("本地输入资格已停止")
        now = datetime.now(UTC)
        if (
            command.deadline <= now
            or lease.expires_at <= now
            or lease.issued_at > now
            or lease.issued_at >= lease.expires_at
            or lease.revoked_at is not None
        ):
            raise PermissionError("消息或租约期限无效")

    def execute(
        self,
        command: DeviceCommand,
        lease: ExecutionLease,
        adapter: Callable[[Callable[[Callable[[], str]], str]], str],
    ) -> dict[str, Any]:
        action_id = str(command.action_id)
        ownership = json.dumps(
            [
                str(value)
                for value in (
                    lease.environment_id,
                    lease.organization_id,
                    lease.principal_id,
                    command.device_session_id,
                    command.run_id,
                    command.step_id,
                    command.definition_version,
                    command.parameter_hash,
                    lease.target_ref,
                )
            ]
        )
        with self._lock, closing(self._connect()) as connection, connection:
            self._check(command, lease)
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                "SELECT * FROM actions WHERE action_id=?", (action_id,)
            ).fetchone()
            if previous is not None:
                if previous["ownership"] != ownership:
                    raise PermissionError("动作身份与原Run归属不一致")
                return dict(previous)
            if lease.issued_at < self._bound_at:
                raise PermissionError("当前会话需要重新取得执行授权")
            if self._active is not None:
                raise PermissionError("设备已有输入动作")
            if connection.execute("SELECT 1 FROM device_input").fetchone() is not None:
                raise PermissionError("设备已有持久输入动作")
            scope = str(lease.device_session_id)
            previous_fence = connection.execute(
                "SELECT fence FROM fences WHERE scope=?", (scope,)
            ).fetchone()
            if previous_fence is not None and int(lease.fence) <= int(previous_fence["fence"]):
                raise PermissionError("执行fence已经过期")
            connection.execute(
                "INSERT INTO fences VALUES (?, ?) "
                "ON CONFLICT(scope) DO UPDATE SET fence=excluded.fence",
                (scope, lease.fence),
            )
            # 发送前持久保存Unknown，进程中断后仅允许查询原动作。
            connection.execute(
                "INSERT INTO actions VALUES (?, ?, 'Unknown', NULL)", (action_id, ownership)
            )
            connection.execute(
                "INSERT INTO device_input VALUES (1, ?, ?)", (action_id, str(lease.lease_id))
            )
            self._active = action_id
            self._lease = lease
        result_ref = adapter(lambda operation: self._input(command, lease, operation))
        if not result_ref:
            raise ValueError("输入适配器必须提供原结果引用")
        with self._lock, closing(self._connect()) as connection, connection:
            self._check(command, lease)
            self._assert_input_owner(command, lease)
            connection.execute(
                "UPDATE actions SET status='Succeeded', result_ref=? WHERE action_id=?",
                (result_ref, action_id),
            )
            self._active = None
            self._lease = None
            connection.execute("DELETE FROM device_input WHERE action_id=?", (action_id,))
        return self.read(action_id, ownership)

    def _input(
        self, command: DeviceCommand, lease: ExecutionLease, operation: Callable[[], str]
    ) -> str:
        with self._lock:
            self._check(command, lease)
            if self._active != str(command.action_id) or self._lease != lease:
                raise PermissionError("动作输入资格已经变化")
            self._assert_input_owner(command, lease)
            if self._stopped.is_set():
                raise PermissionError("本地输入资格已停止")
            return operation()

    def _assert_input_owner(self, command: DeviceCommand, lease: ExecutionLease) -> None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute("SELECT * FROM device_input WHERE singleton=1").fetchone()
            if row is None or (row["action_id"], row["lease_id"]) != (
                str(command.action_id),
                str(lease.lease_id),
            ):
                raise PermissionError("持久输入资格已经撤销")

    def read(self, action_id: str, ownership: str) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM actions WHERE action_id=?", (action_id,)
            ).fetchone()
            if row is None:
                raise LookupError("原动作不存在")
            if row["ownership"] != ownership:
                raise PermissionError("原动作范围不一致")
            return dict(row)

    def stop(self, action_id: str) -> dict[str, Any]:
        # 独立信号立即阻止下次输入，无需等待云端、适配器或网络。
        self._stopped.set()
        self._capture_stopped.set()
        self._speech_stopped.set()
        with self._lock, closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT OR IGNORE INTO revoked_leases SELECT lease_id FROM device_input"
            )
            connection.execute("DELETE FROM device_input")
            if self._lease is not None:
                connection.execute(
                    "INSERT OR IGNORE INTO revoked_leases VALUES (?)", (str(self._lease.lease_id),)
                )
            self._active = None
            self._lease = None
            result = {
                "device_session_id": (
                    str(self.session.device_session_id) if self.session else str(UUID(int=0))
                ),
                "action_id": action_id,
                "stopped_capabilities": ["input"],
                "stopped_at": datetime.now(UTC).isoformat(),
                "cloud_delivery_state": "Pending",
            }
            connection.execute(
                "INSERT OR IGNORE INTO stops VALUES (?, ?)", (action_id, json.dumps(result))
            )
            row = connection.execute(
                "SELECT result FROM stops WHERE action_id=?", (action_id,)
            ).fetchone()
            assert row is not None
            return json.loads(row["result"])

    def stop_capability(
        self, action_id: str, capability: Literal["capture", "speech", "input"]
    ) -> dict[str, Any]:
        if capability == "input":
            return self.stop(action_id)
        if capability == "capture":
            self._capture_stopped.set()
        else:
            self._speech_stopped.set()
        with self._lock, closing(self._connect()) as connection, connection:
            result = {
                "device_session_id": (
                    str(self.session.device_session_id) if self.session else str(UUID(int=0))
                ),
                "action_id": action_id,
                "stopped_capabilities": [capability],
                "stopped_at": datetime.now(UTC).isoformat(),
                "cloud_delivery_state": "Pending",
            }
            connection.execute(
                "INSERT OR IGNORE INTO stops VALUES (?, ?)", (action_id, json.dumps(result))
            )
            row = connection.execute(
                "SELECT result FROM stops WHERE action_id=?", (action_id,)
            ).fetchone()
            assert row is not None
            return json.loads(row["result"])

    def record_native_event(
        self,
        event_type: str,
        action_id: str,
        deadline: str,
        result_schema_ref: str,
        result_ref: str,
    ) -> None:
        session = self.current_session(authorize=False)
        cursor = str(uuid4())
        event = {
            "protocol_version": "1.0.0",
            "message_id": str(uuid4()),
            "device_session_id": str(session.device_session_id),
            "action_id": action_id,
            "deadline": deadline,
            "event_type": event_type,
            "cursor": cursor,
            "result_schema_ref": result_schema_ref,
            "result_ref": result_ref,
        }
        with self._lock, closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO native_events(cursor, device_session_id, content) "
                "VALUES (?, ?, ?)",
                (cursor, str(session.device_session_id), json.dumps(event)),
            )

    def save_result(
        self,
        result_ref: str,
        content: dict[str, Any],
        deadline: str,
        *,
        authorize: bool = True,
    ) -> None:
        session = self.current_session(authorize=authorize)
        with self._lock, closing(self._connect()) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS native_results "
                "(result_ref TEXT PRIMARY KEY, device_session_id TEXT, content TEXT)"
            )
            connection.execute(
                "INSERT INTO native_results VALUES (?, ?, ?)",
                (result_ref, str(session.device_session_id), json.dumps(content)),
            )
            if "stopped_capabilities" in content:
                cursor = str(uuid4())
                event = {
                    "protocol_version": "1.0.0",
                    "message_id": str(uuid4()),
                    "device_session_id": str(session.device_session_id),
                    "action_id": content["action_id"],
                    "deadline": deadline,
                    "event_type": "input.stopped",
                    "cursor": cursor,
                    "result_schema_ref": "urn:senly:lld:native:1.0.0#/$defs/LocalStopResult",
                    "result_ref": result_ref,
                }
                connection.execute(
                    "INSERT INTO native_events(cursor, device_session_id, content) "
                    "VALUES (?, ?, ?)",
                    (cursor, str(session.device_session_id), json.dumps(event)),
                )

    def read_result(self, result_ref: str, device_session_id: str) -> dict[str, Any]:
        session = self.current_session()
        if str(session.device_session_id) != device_session_id:
            raise PermissionError("当前设备会话无效")
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM native_results WHERE result_ref=?", (result_ref,)
            ).fetchone()
            if row is None or row["device_session_id"] != device_session_id:
                raise PermissionError("当前设备会话无权读取结果")
            return json.loads(row["content"])

    def subscribe(self, cursor: str | None) -> dict[str, Any]:
        session = self.current_session()
        with self._lock, closing(self._connect()) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS subscriptions "
                "(subscription_id TEXT PRIMARY KEY, device_session_id TEXT, "
                "cursor TEXT, sequence INTEGER)"
            )
            subscription_id = str(uuid4())
            next_cursor = cursor if cursor is not None else str(uuid4())
            sequence = 0
            if cursor is not None:
                previous = connection.execute(
                    "SELECT sequence FROM native_events WHERE cursor=? AND device_session_id=?",
                    (cursor, str(session.device_session_id)),
                ).fetchone()
                if previous is None:
                    raise PermissionError("原生事件游标不属于当前会话")
                sequence = previous["sequence"]
            connection.execute(
                "INSERT INTO subscriptions VALUES (?, ?, ?, ?)",
                (subscription_id, str(session.device_session_id), next_cursor, sequence),
            )
            return {"subscription_id": subscription_id, "cursor": next_cursor}

    def events(self, subscription_id: str) -> list[dict[str, Any]]:
        session = self.current_session()
        with closing(self._connect()) as connection, connection:
            subscription = connection.execute(
                "SELECT * FROM subscriptions WHERE subscription_id=? AND device_session_id=?",
                (subscription_id, str(session.device_session_id)),
            ).fetchone()
            if subscription is None:
                raise PermissionError("原生订阅不属于当前会话")
            rows = connection.execute(
                "SELECT * FROM native_events WHERE device_session_id=? AND sequence>? "
                "ORDER BY sequence LIMIT 100",
                (str(session.device_session_id), subscription["sequence"]),
            ).fetchall()
            return [dict(json.loads(row["content"]), sequence=str(row["sequence"])) for row in rows]
