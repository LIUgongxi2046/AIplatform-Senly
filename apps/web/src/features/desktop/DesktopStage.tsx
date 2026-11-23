import type { ReactNode } from "react";
import { ActionLink, Icon, IpArt } from "../../components/screen";

/**
 * 桌面助手外框，对应原型 `desktop()`（app.js:114）。
 * 页面头部统一为“桌面助手”，右栏为“助手设置”入口；内部为
 * `.desktop-stage`，左栏 `.desktop-context`，右栏 `.assistant-panel`。
 */
export function DesktopStage({
  body,
  launchers,
}: {
  body: ReactNode;
  launchers?: ReactNode;
}) {
  return (
    <>
      <div className="page-head">
        <div className="title-group">
          <h1>桌面助手</h1>
        </div>
        <div className="actions">
          <ActionLink href="#Y02" label="助手设置" kind="button" />
        </div>
      </div>
      {launchers}
      <div className="desktop-stage">
        <div className="desktop-context">
          <span className="date-label">senly 工作空间</span>
          <h2>工作所需，随时唤起</h2>
          <p>Alt + Space</p>
          <div className="desktop-shortcuts">
            <ActionLink href="#W01" label="我的工作" />
            <ActionLink href="#Z04" label="设备状态" />
          </div>
        </div>
        <section className="assistant-panel">
          <div className="assistant-top">
            <strong>senly</strong>
            <div className="actions">
              <ActionLink href="#Y02" label="设置" kind="text-button" />
              <ActionLink href="#Y01" label="首页" kind="text-button" />
            </div>
          </div>
          {body}
        </section>
      </div>
    </>
  );
}

/** 原型 `assistant-welcome` 的助手形象（app.js:117）。 */
export function AssistantCharacter() {
  return <IpArt className="assistant-character" />;
}

/** 原型 `assistant-option` 入口卡片（app.js:117）。 */
export function AssistantOption({
  icon,
  title,
  subtitle,
  target,
}: {
  icon: string;
  title: string;
  subtitle: string;
  target: string;
}) {
  return (
    <a className="assistant-option" href={`#${target}`}>
      <Icon name={icon} />
      <span>
        {title}
        <small>{subtitle}</small>
      </span>
    </a>
  );
}
