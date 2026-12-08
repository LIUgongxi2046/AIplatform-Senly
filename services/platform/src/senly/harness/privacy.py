import re

from pydantic import JsonValue

PRIVATE_FIELD = re.compile(
    r"(?:^|_)(?:authorization|cookie|credential|credentials|password|secret|token|"
    r"api_key|employee_account|employee_name|identity_number|phone|mobile|email|"
    r"raw_body|raw_text|sensitive_text)(?:$|_)"
)
PRIVATE_TEXT = re.compile(
    r"(?i)(?:\bBearer\s+[\w.+/=-]+|\b(?:sk|sec|ghp|xoxb)[_-][a-z0-9_-]{8,}\b|"
    r"(?:密码|密钥|员工账号|员工姓名|身份证号|password|api[_ -]?key|employee[_ -]?account)"
    r"\s*[:：=]\s*[^\s,;，；]+|"
    r"(?<!\d)\d{17}[0-9x](?!\d)|"
    r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+|"
    r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)|"
    r"(?<!\d)0\d{2,3}[- ]\d{7,8}(?!\d))"
)
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _private_field(name: str) -> bool:
    normalized = CAMEL_BOUNDARY.sub("_", name).lower().replace("-", "_")
    return bool(PRIVATE_FIELD.search(normalized))


def sanitize(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return {name: sanitize(item) for name, item in value.items() if not _private_field(name)}
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        return PRIVATE_TEXT.sub("[REDACTED]", value)
    return value
