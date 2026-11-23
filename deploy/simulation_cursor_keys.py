import secrets
from enum import StrEnum

from pydantic import SecretStr


class CursorConsumer(StrEnum):
    RUNTIME = "runtime"
    MODEL_DIRECTORY = "model_directory"
    CASE_LISTS = "case_lists"
    IDENTITY_DIRECTORY = "identity_directory"
    NOTIFICATIONS = "notifications"
    NOTIFICATION_WORKER = "notification_worker"
    CASE_NOTIFICATIONS = "case_notifications"
    ASSETS = "assets"
    ACCESS_GRANTS = "access_grants"
    QUALITY = "quality"


LEGACY_CURSOR_ORDER = (
    CursorConsumer.RUNTIME,
    CursorConsumer.MODEL_DIRECTORY,
    CursorConsumer.CASE_LISTS,
    CursorConsumer.IDENTITY_DIRECTORY,
    CursorConsumer.NOTIFICATIONS,
    CursorConsumer.NOTIFICATION_WORKER,
    CursorConsumer.CASE_NOTIFICATIONS,
    CursorConsumer.ASSETS,
    CursorConsumer.ACCESS_GRANTS,
)


def restore_cursor_keys(
    saved: dict[CursorConsumer, SecretStr] | tuple[SecretStr, ...] | None,
) -> dict[CursorConsumer, SecretStr]:
    if saved is None:
        return {consumer: SecretStr(secrets.token_urlsafe(48)) for consumer in CursorConsumer}
    keys: dict[CursorConsumer, SecretStr]
    if isinstance(saved, tuple):
        if len(saved) not in (len(LEGACY_CURSOR_ORDER) - 1, len(LEGACY_CURSOR_ORDER)):
            raise ValueError("历史游标密钥记录的格式无效")
        keys = dict(zip(LEGACY_CURSOR_ORDER[: len(saved)], saved, strict=True))
        if CursorConsumer.ACCESS_GRANTS not in keys:
            keys[CursorConsumer.ACCESS_GRANTS] = SecretStr(secrets.token_urlsafe(48))
    else:
        keys = dict(saved)
    if keys.keys() == set(CursorConsumer) - {CursorConsumer.QUALITY}:
        keys[CursorConsumer.QUALITY] = SecretStr(secrets.token_urlsafe(48))
    if keys.keys() != set(CursorConsumer):
        raise ValueError("恢复材料的游标密钥与当前消费服务不一致")
    values = {key.get_secret_value() for key in keys.values()}
    if len(values) != len(keys) or any(len(value) < 32 for value in values):
        raise ValueError("恢复材料的游标密钥无效")
    return keys
