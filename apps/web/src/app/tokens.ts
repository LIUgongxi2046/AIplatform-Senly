import tokens from "../../../../design/ui/new/Senly_AIplatform_v10/tokens.json";
import type { CSSProperties } from "react";

export const semanticTokens: CSSProperties & Record<`--${string}`, string> = {
  fontFamily: `${tokens.typography.family}, sans-serif`,
  "--color-brand-primary": tokens.color.brand.primary,
  "--color-action-primary": tokens.color.action.primary,
  "--color-action-hover": tokens.color.action.hover,
  "--color-action-pressed": tokens.color.action.pressed,
  "--color-surface-base": tokens.color.surface.base,
  "--color-surface-sidebar": tokens.color.surface.sidebar,
  "--color-surface-selected": tokens.color.surface.selected,
  "--color-text-primary": tokens.color.text.primary,
  "--color-text-secondary": tokens.color.text.secondary,
  "--color-feedback-error": tokens.color.feedback.error,
  "--color-feedback-warning": tokens.color.feedback.warning,
  "--color-border": tokens.color.border.default,
  "--space-1": `${tokens.space["1"]}px`,
  "--space-4": `${tokens.space["4"]}px`,
  "--space-5": `${tokens.space["5"]}px`,
  "--radius-sm": `${tokens.radius.sm}px`,
  "--radius-md": `${tokens.radius.md}px`,
  "--radius-lg": `${tokens.radius.lg}px`,
};
