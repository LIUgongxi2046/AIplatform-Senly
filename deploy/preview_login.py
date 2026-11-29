import hmac
import secrets
from collections.abc import Callable, Mapping
from html import escape
from typing import Annotated, Literal
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from httpx import URL
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from senly.identity.simulation_environment import IdentityEnvironment

ADMIN = "senly.governance"
BUSINESS = "senly.employee"
DEVELOPMENT = "senly.developer"
SUPER = "senly.super"
ACCOUNTS = (BUSINESS, DEVELOPMENT, ADMIN, SUPER)
DISPLAY_NAMES = {
    BUSINESS: "测试业务员工",
    DEVELOPMENT: "测试应用开发员",
    ADMIN: "测试系统管理员",
    SUPER: "测试全权限超管",
}
ROLE_ACTIONS = {
    BUSINESS: frozenset({
        "application.run", "application.read", "artifact.read", "model.read", "model.call",
        "knowledge.read", "knowledge.write",
        "inventory.sync", "inventory.read", "inventory.recommendation.read",
        "inventory.recommendation.write", "inventory.approval.read",
        "inventory.approval.create", "inventory.approval.cancel",
        "fulfillment.submission.read", "fulfillment.submission.submit",
        "fulfillment.submission.query", "fulfillment.record.read",
        "fulfillment.record.create", "fulfillment.record.ingest",
        "fulfillment.record.receive", "fulfillment.difference.create",
        "fulfillment.partial.read", "fulfillment.partial.record",
        "fulfillment.acceptance.read", "fulfillment.acceptance.confirm",
        "fulfillment.duplicate.read", "fulfillment.duplicate.check",
        "business_object.read", "business_rule.read", "run.read",
        "case.create", "case.read", "case.assign", "case.accept", "case.return",
        "case.decide", "case.complete", "work_item.read", "work_item.create",
        "work_item.accept", "work_item.return", "work_item.complete", "handoff.read",
        "handoff.create", "handoff.accept", "handoff.return",
        "identity_mapping.read",
        "notification.read", "conversation.read", "conversation.write",
        "opportunity.read", "service_request.read", "service_request.write",
        "content.create", "content.complete",
        "pharmacy_task.read", "pharmacy_task.create",
        "pharmacy_material.read", "pharmacy_material.create",
        "pharmacy_review.read",
        "supplier_profile.read", "supplier_profile.create",
        "supplier_material.read", "supplier_material.create",
        "supplier_review.create", "supplier_submission.read", "supplier_submission.create",
        "training.course.read", "training.progress.write",
        "training.attempt.submit", "training.attempt.read",
        "support.ticket.read", "support.reply.write",
        "support.reply.read", "support.reply.confirm",
        "membership.campaign.read", "membership.campaign.write",
        "membership.campaign.review", "membership.outreach.create",
        "membership.outreach.read", "membership.consent.write",
        "recall.notice.read", "recall.notice.write",
        "recall.scope.confirm", "recall.task.assign", "recall.disposal.record",
        "replenishment.plan.read", "replenishment.plan.write", "replenishment.plan.adopt",
        "followup.task.read", "followup.task.write",
        "followup.task.review", "followup.task.outreach", "followup.consent.write",
        "metric.read", "analysis.issue.read", "analysis.issue.create",
        "use_case.read", "readiness.read", "acceptance.read",
        "adoption.read", "value_record.read", "support_item.read", "support_item.record",
        "expansion_review.read", "object_mapping.read",
        "notification.create", "notification.acknowledge",
        "desktop_session.read", "desktop_session.write", "desktop_session.revoke",
        "desktop.settings.read", "desktop.settings.write", "desktop.client_release.read",
        "context_grant.read", "context_grant.write", "context_grant.revoke",
        "context.policy.read", "context.policy.write",
        "context.target.read", "context.terms.read",
        "context.voice.read", "context.draft.write",
    }),
    DEVELOPMENT: frozenset({
        "application.run", "application.read", "application.create", "application.update_draft",
        "application.debug", "application.submit", "application.review", "application.publish",
        "project.read", "project.create", "model.read", "model.call", "usage.read", "run.read",
        "tool.read", "tool.write", "tool.invoke", "tool.verify", "api.read", "api.write",
        "asset_content.read", "asset_content.create",
        "data_recovery.read", "context.policy.read", "skill.create", "skill.read",
        "context_profile.create", "context_profile.read", "asset_revision.read",
        "asset_revision.create", "asset_revision.validate", "asset_revision.submit",
        "asset_revision.review", "asset_revision.publish",
        "data_recovery.write", "metric.read", "metric.create", "metric.update_draft",
        "metric.publish", "object_mapping.read", "object_mapping.create",
        "source_connection.read", "source_connection.update",
        "source_connection.validate", "source_connection.update_quality_rule",
        "data_sync.read", "data_sync.write", "data_lineage.read", "data_lineage.export",
        "data_table.read", "data_table.write",
        "data_product.read", "data_product.create", "data_product.update_draft",
        "data_product.sync",
        "business_object.read", "business_object.create", "business_object.update_draft",
        "business_object.validate", "business_object.publish",
        "business_rule.read", "business_rule.create", "business_rule.update_draft",
        "business_rule.validate", "business_rule.publish",
        "use_case.read", "readiness.read", "acceptance.read", "acceptance.create", "adoption.read",
        "mcp.read", "mcp.write", "mcp.invoke",
        "evaluation.run", "evaluation.read", "evaluation.read_snapshot", "evaluation.read_samples",
        "asset_revision.disable", "budget_scope.read", "model.access.read", "support_item.read",
        "notification.read", "desktop.client_release.read",
    }),
}


class PreviewAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    response_type: Literal["code"]
    client_id: str
    redirect_uri: str
    scope: str
    state: str = Field(min_length=1, max_length=512)
    nonce: str = Field(min_length=1, max_length=512)
    code_challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code_challenge_method: Literal["S256"]


def install_simulated_authorization(
    app: FastAPI,
    environment: IdentityEnvironment,
    accounts: tuple[Mapping[str, str], Mapping[str, str]] | None,
    dynamic_verifier: Callable[[str, str], tuple[bool | None, str | None]] | None = None,
) -> None:
    if environment.settings.mode != "SIMULATED":
        raise ValueError("本地授权入口仅适用于SIMULATED环境")
    origin = str(environment.settings.web_origin).rstrip("/")
    callback = origin + "/api/v1/auth/callback"

    def validate(authorization: PreviewAuthorization) -> None:
        if (
            authorization.client_id != environment.settings.client_id
            or authorization.redirect_uri != callback
            or "openid" not in authorization.scope.split()
        ):
            raise HTTPException(400, "SIMULATED身份请求需要当前客户端和项目回调地址")

    def issue(authorization: PreviewAuthorization, subject: str | None) -> RedirectResponse:
        code = secrets.token_urlsafe(32)
        environment.register_authorization_code(
            code, authorization.nonce, authorization.code_challenge, subject=subject,
        )
        destination = URL(callback, params={"code": code, "state": authorization.state})
        return RedirectResponse(
            str(destination),
            302 if subject is None else 303,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/__simulation/authorize", include_in_schema=False, response_model=None)
    def simulated_authorization(
        response_type: Literal["code"],
        client_id: str,
        redirect_uri: str,
        scope: str,
        state: Annotated[str, Query(min_length=1, max_length=512)],
        nonce: Annotated[str, Query(min_length=1, max_length=512)],
        code_challenge: Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{43}$")],
        code_challenge_method: Literal["S256"],
    ) -> HTMLResponse | RedirectResponse:
        authorization = PreviewAuthorization(
            response_type=response_type, client_id=client_id, redirect_uri=redirect_uri,
            scope=scope, state=state, nonce=nonce, code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
        validate(authorization)
        if accounts is not None:
            return login_page(authorization)
        return issue(authorization, None)

    if accounts is not None:
        passwords, subjects = accounts

        @app.post("/__simulation/authorize", include_in_schema=False, response_model=None)
        async def preview_authorization(request: Request) -> HTMLResponse | RedirectResponse:
            authorization, username, password = await read_login(request, origin)
            validate(authorization)
            dynamic_ok: bool | None = None
            dynamic_subject: str | None = None
            if dynamic_verifier is not None:
                dynamic_ok, dynamic_subject = dynamic_verifier(
                    username, password.get_secret_value()
                )
            if dynamic_ok is False:
                return login_page(authorization, invalid_username=username)
            if dynamic_ok is True and dynamic_subject is not None:
                target_record = environment.store.read_identity(
                    environment.settings.issuer, dynamic_subject
                )
                if target_record is None or not target_record.enabled:
                    return login_page(authorization, invalid_username=username)
                return issue(authorization, dynamic_subject)
            if not password_matches(passwords, username, password) or username not in subjects:
                return login_page(authorization, invalid_username=username)
            target_record = environment.store.read_identity(
                environment.settings.issuer, subjects[username]
            )
            if target_record is None or not target_record.enabled:
                return login_page(authorization, invalid_username=username)
            return issue(authorization, subjects[username])


def new_passwords() -> dict[str, str]:
    return {username: secrets.token_urlsafe(24) for username in ACCOUNTS}


def prepare_subjects(environment: IdentityEnvironment, *, resume: bool) -> dict[str, str]:
    if environment.settings.mode != "SIMULATED":
        raise ValueError("测试账户仅适用于SIMULATED环境")
    issuer = environment.settings.issuer
    primary = environment.identity
    subjects = {ADMIN: primary.subject}
    for username in (BUSINESS, DEVELOPMENT, SUPER):
        actions = (
            frozenset(grant.action for grant in primary.grants)
            | ROLE_ACTIONS[BUSINESS]
            | ROLE_ACTIONS[DEVELOPMENT]
            if username == SUPER
            else ROLE_ACTIONS[username]
        )
        if resume:
            current = environment.store.read_identity(issuer, username)
            if current is None or not current.enabled:
                raise ValueError("原测试账户不可使用")
        else:
            current = primary.model_copy(update={
                "subject": username,
                "principal": primary.principal.model_copy(update={
                    "principal_id": uuid4(), "display_name": DISPLAY_NAMES[username],
                }),
                "memberships": tuple(
                    item.model_copy(update={
                        "membership_id": uuid4(), "position_id": uuid4(), "role_ids": [uuid4()],
                    })
                    for item in primary.memberships
                ),
                "grants": tuple(
                    item.model_copy(update={"grant_id": uuid4(), "approval_ref": uuid4()})
                    for item in primary.grants if item.action in actions
                ),
            })
            environment.store.put_identity(current)
        subjects[username] = current.subject
    return subjects


def login_page(
    authorization: PreviewAuthorization, *, invalid_username: str | None = None,
) -> HTMLResponse:
    fields = "".join(
        f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'
        for name, value in authorization.model_dump().items()
    )
    error = ""
    invalid = ""
    if invalid_username is not None:
        error = (
            '<p class="preview-auth-error" id="auth-error" role="alert">'
            '账号或密码无效，请重新输入。</p>'
        )
        invalid = ' aria-invalid="true" aria-describedby="auth-error"'
    username_value = escape(invalid_username or "", quote=True)
    return HTMLResponse(
        f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Senly · 员工登录</title>
  <link rel="stylesheet" href="/prototype/business.css">
  <link rel="stylesheet" href="/prototype/workspace-refinement.css">
  <link rel="stylesheet" href="/prototype/preview-login.css">
</head>
<body>
  <main class="preview-auth">
    <section class="login-card preview-auth-card" aria-labelledby="preview-auth-title">
      <img class="login-character" src="/prototype/assets/master/ip-welcome.png" alt="Senly 助手">
      <h1 id="preview-auth-title">登录 Senly</h1>
      <p>企业工作空间</p>
      <div class="login-org">
        <img src="/prototype/assets/icons/users.svg" width="18" height="18" alt="">
        大药业集团
      </div>
      <p class="preview-auth-environment">本地仿真环境</p>
      <form class="preview-auth-form" method="post" action="/__simulation/authorize">
        {fields}
        {error}
        <label class="field" for="preview-username">账号</label>
        <input id="preview-username" name="username" value="{username_value}"
          autocomplete="username" required{invalid}>
        <label class="field" for="preview-password">密码</label>
        <input id="preview-password" name="password" type="password"
          autocomplete="current-password" required{invalid}>
        <button type="submit" class="button primary">登录</button>
      </form>
      <div class="login-policy">
        <a class="text-button" href="/#/L05">服务条款与隐私说明</a>
      </div>
    </section>
  </main>
</body>
</html>''',
        status_code=401 if invalid_username is not None else 200,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'self'; img-src 'self'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            ),
            "Referrer-Policy": "strict-origin",
        },
    )


async def read_login(request: Request, origin: str) -> tuple[PreviewAuthorization, str, SecretStr]:
    if request.headers.get("origin") != origin or not request.cookies.get("senly_oidc"):
        raise HTTPException(403, "测试登录需要当前浏览器会话")
    if request.headers.get("content-type") != "application/x-www-form-urlencoded":
        raise HTTPException(415, "测试登录需要表单请求")
    content = bytearray()
    async for part in request.stream():
        content.extend(part)
        if len(content) > 8192:
            raise HTTPException(413, "测试登录请求超过大小限制")
    fields = parse_qs(content.decode(), keep_blank_values=True, max_num_fields=16)
    expected = set(PreviewAuthorization.model_fields) | {"username", "password"}
    if set(fields) != expected or any(len(values) != 1 for values in fields.values()):
        raise HTTPException(400, "测试登录参数无效")
    username = fields.pop("username")[0]
    password = SecretStr(fields.pop("password")[0])
    authorization = PreviewAuthorization.model_validate(
        {name: values[0] for name, values in fields.items()}
    )
    return authorization, username, password


def password_matches(passwords: Mapping[str, str], username: str, password: SecretStr) -> bool:
    registered = passwords.get(username, "")
    matches = hmac.compare_digest(registered.encode(), password.get_secret_value().encode())
    return bool(registered) and matches
