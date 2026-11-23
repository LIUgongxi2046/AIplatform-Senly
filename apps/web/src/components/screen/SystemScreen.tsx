import { ActionLink } from "./Actions";
import { Icon, IpArt } from "./Icon";
import type { ReactNode } from "react";
import type { ScreenDefinition } from "./types";

export interface SystemScreenProps {
  screen: ScreenDefinition | Pick<ScreenDefinition, "title" | "primary_action">;
  variant: "login" | "maintenance";
  /** 登录页展示的当前组织名称。 */
  organization: string;
  /** 登录入口或返回工作台的链接。 */
  primaryHref: string;
  termsHref?: string | undefined;
  supportHref?: string | undefined;
  loginNavigation?: { back: ReactNode; breadcrumb: ReactNode } | undefined;
}

/**
 * 系统页，对应原型 `systemPage()`（app.js:135）。
 * 登录与维护两种状态共用 `system` 布局。
 */
export function SystemScreen({
  screen,
  variant,
  organization,
  primaryHref,
  termsHref = "#L05",
  supportHref = "#X03",
  loginNavigation,
}: SystemScreenProps) {
  if (variant === "login") {
    return (
      <div
        className={loginNavigation ? "login-card heading-with-path" : "login-card"}
      >
        <IpArt className="login-character" />
        {loginNavigation?.back}
        <h1>{screen.title}</h1>
        {loginNavigation?.breadcrumb}
        <p>企业工作空间</p>
        <div className="login-org">
          <Icon name="users" />
          {organization}
        </div>
        <ActionLink
          href={primaryHref}
          label={screen.primary_action}
          kind="button primary"
        />
        <div className="login-policy">
          <ActionLink
            href={termsHref}
            label="服务条款与隐私说明"
            kind="text-button"
          />
        </div>
      </div>
    );
  }
  return (
    <div className="system-state">
      <Icon name="clock" />
      <h1>{screen.title}</h1>
      <p>当前服务正在维护，请稍后重试</p>
      <div className="actions">
        <ActionLink
          href={primaryHref}
          label="返回工作台"
          kind="button primary"
        />
        <ActionLink href={supportHref} label="联系支持" kind="button" />
      </div>
    </div>
  );
}
