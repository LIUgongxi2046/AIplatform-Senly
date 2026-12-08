import operator
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from math import isfinite
from time import perf_counter_ns
from typing import NoReturn, TypeGuard, cast
from uuid import UUID

from senly.contracts.governance_upgrade_models import HookDecision, HookMountPoint, Scope

from .errors import reject

type Facts = Mapping[str, object]
type Predicate = Callable[[Facts], bool | None]
type Scalar = str | bool | int | float | None

FIELD = re.compile(
    r"(?:plugin|budget|tool|params|store|device|session|proposal|source|output|unit|approval|schema)"
    r"(?:\.[a-z0-9][a-z0-9_]*)+"
)
COMPARISONS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}
SCOPE_ORDER = {Scope.ENTERPRISE_MANDATORY: 0, Scope.ORG_POLICY: 1, Scope.APP_TEMPLATE: 2}
DECISION_ORDER = {HookDecision.Allow: 0, HookDecision.Ask: 1, HookDecision.Deny: 2}
MISSING = object()


def _invalid() -> NoReturn:
    reject(422, "HOOK_AST_INVALID", "Hook 条件包含无效字段、操作或表达式复杂度")


def _scalar(value: object) -> TypeGuard[Scalar]:
    return (
        value is None
        or type(value) in (str, bool, int)
        or isinstance(value, float) and isfinite(value)
    )


def _same(left: object, right: object) -> bool:
    if type(left) is type(right) or type(left) in (int, float) and type(right) in (int, float):
        return left == right
    return False


def _mapping(value: object) -> TypeGuard[Facts]:
    return isinstance(value, Mapping)


def _compare(left: object, comparison: str, right: Scalar | tuple[Scalar, ...]) -> bool | None:
    if comparison == "in" and isinstance(right, tuple):
        return any(_same(left, item) for item in right)
    if comparison == "contains":
        if isinstance(left, str) and isinstance(right, str):
            return right in left
        if isinstance(left, (tuple, list)):
            return any(_same(item, right) for item in cast(Sequence[object], left))
        return None
    if not _scalar(left):
        return None
    if comparison in ("eq", "ne"):
        equal = _same(left, right)
        return equal if comparison == "eq" else not equal
    if isinstance(left, (int, float)) and isinstance(right, (int, float)) and (
        not isinstance(left, bool) and not isinstance(right, bool)
    ):
        return COMPARISONS[comparison](left, right)
    return None


def _field_predicate(path: tuple[str, ...], comparison: str,
                     expected: Scalar | tuple[Scalar, ...]) -> Predicate:
    def evaluate(facts: Facts) -> bool | None:
        value: object = facts
        for segment in path:
            if not _mapping(value):
                return None
            value = value.get(segment, MISSING)
        if value is MISSING:
            return None
        return _compare(value, comparison, expected)
    return evaluate


def _combine(children: tuple[Predicate, ...], match: bool) -> Predicate:
    def evaluate(facts: Facts) -> bool | None:
        unknown = False
        for child in children:
            result = child(facts)
            if result is match:
                return match
            unknown |= result is None
        return None if unknown else not match
    return evaluate


def compile_ast(document: object) -> Predicate:
    nodes = 0

    def compile_node(node: object, depth: int) -> Predicate:
        nonlocal nodes
        nodes += 1
        if depth > 6 or nodes > 32 or not isinstance(node, dict):
            _invalid()
        expression = cast(dict[str, object], node)
        match expression:
            case {"op": ("all" | "any") as op, "children": children} if len(expression) == 2:
                if not isinstance(children, list):
                    _invalid()
                child_nodes = cast(list[object], children)
                if not 1 <= len(child_nodes) <= 32:
                    _invalid()
                predicates = tuple(compile_node(child, depth + 1) for child in child_nodes)
                return _combine(predicates, op == "any")
            case {"op": "not", "child": child} if len(expression) == 2:
                predicate = compile_node(child, depth + 1)

                def negate(facts: Facts) -> bool | None:
                    value = predicate(facts)
                    return None if value is None else not value
                return negate
            case {
                "op": "cmp", "field": str(path), "comparator": str(comparison), "value": value,
            } if len(expression) == 4 and FIELD.fullmatch(path):
                if comparison == "in":
                    if isinstance(value, list):
                        values = cast(list[object], value)
                        if len(values) <= 64 and all(_scalar(item) for item in values):
                            return _field_predicate(
                                tuple(path.split(".")), comparison,
                                tuple(cast(list[Scalar], values)),
                            )
                    _invalid()
                if comparison in ("eq", "ne", "contains", *COMPARISONS) and _scalar(value):
                    return _field_predicate(tuple(path.split(".")), comparison, value)
            case _:
                _invalid()
        _invalid()

    return compile_node(document, 1)


@dataclass(frozen=True)
class HookRule:
    policy_id: UUID
    version: int
    mount_point: HookMountPoint
    priority: int
    scope: Scope
    decision: HookDecision
    document: object = field(repr=False, compare=False)
    evaluate: Predicate = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "evaluate", compile_ast(self.document))


@dataclass(frozen=True)
class Verdict:
    decision: HookDecision
    policy_id: UUID | None
    policy_version: int | None
    reason_code: str
    latency_ns: int


def decide(point: HookMountPoint, rules: Sequence[HookRule], facts: Facts) -> Verdict:
    started = perf_counter_ns()
    selected: HookRule | None = None
    decision = HookDecision.Allow
    reason = "NO_POLICY_MATCH"
    for rule in sorted(rules, key=lambda item: (
        SCOPE_ORDER[item.scope], item.priority, item.policy_id,
    )):
        if rule.mount_point != point:
            continue
        result = rule.evaluate(facts)
        if (result is None and rule.scope == Scope.ENTERPRISE_MANDATORY
                and rule.decision != HookDecision.Allow):
            selected, decision, reason = rule, HookDecision.Deny, "MANDATORY_FACT_UNAVAILABLE"
            break
        if result is not True:
            continue
        if selected is None or DECISION_ORDER[rule.decision] > DECISION_ORDER[decision]:
            selected, decision, reason = rule, rule.decision, "POLICY_MATCH"
        if rule.scope == Scope.ENTERPRISE_MANDATORY and rule.decision == HookDecision.Deny:
            break
    return Verdict(
        decision, selected.policy_id if selected else None, selected.version if selected else None,
        reason, perf_counter_ns() - started,
    )
