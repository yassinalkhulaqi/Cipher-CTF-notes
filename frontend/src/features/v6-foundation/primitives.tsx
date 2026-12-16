import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ComponentSize = "sm" | "md" | "lg";
export type Tone =
  | "neutral"
  | "accent"
  | "success"
  | "warning"
  | "danger"
  | "info";

export interface ButtonProps {
  children?: ReactNode;
  variant?: ButtonVariant;
  size?: ComponentSize;
  loading?: boolean;
  disabled?: boolean;
  fullWidth?: boolean;
  icon?: ReactNode;
  type?: "button" | "submit" | "reset";
  title?: string;
  ariaLabel?: string;
  pressed?: boolean;
  onClick?: () => void;
}

export interface IconButtonProps {
  label: string;
  icon: ReactNode;
  variant?: ButtonVariant;
  size?: ComponentSize;
  disabled?: boolean;
  pressed?: boolean;
  title?: string;
  onClick?: () => void;
}

export interface ChipProps {
  children: ReactNode;
  tone?: Tone;
  size?: ComponentSize;
  selected?: boolean;
  removable?: boolean;
  removeLabel?: string;
  onRemove?: () => void;
  onClick?: () => void;
}

export interface BadgeProps {
  children?: ReactNode;
  label?: string;
  tone?: Tone;
  count?: number;
  dot?: boolean;
}

export interface PanelProps {
  children?: ReactNode;
  title?: string;
  description?: string;
  actions?: ReactNode;
  footer?: ReactNode;
  padded?: boolean;
  className?: string;
  id?: string;
}

export interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: ReactNode;
  actionLabel?: string;
  onAction?: () => void;
}

export interface SkeletonProps {
  width?: string | number;
  height?: string | number;
  lines?: number;
  circle?: boolean;
  label?: string;
}

export interface TooltipProps {
  label: string;
  children: ReactNode;
  placement?: "top" | "bottom" | "left" | "right";
  shortcut?: string;
}

export interface ToastProps {
  title: string;
  message?: string;
  tone?: Tone;
  actionLabel?: string;
  onAction?: () => void;
  onDismiss?: () => void;
}

export interface FieldRenderProps {
  inputId: string;
  hintId: string;
  errorId: string;
  describedBy: string | undefined;
  invalid: boolean;
}

export interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  required?: boolean;
  id?: string;
  children: (props: FieldRenderProps) => ReactNode;
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps {
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  label?: string;
  id?: string;
  disabled?: boolean;
  ariaLabel?: string;
}

export interface ToggleProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
  id?: string;
}

export interface TabItem {
  id: string;
  label: string;
  disabled?: boolean;
}

export interface TabsProps {
  items: readonly TabItem[];
  active: string;
  onChange: (id: string) => void;
  ariaLabel?: string;
}

export interface DividerProps {
  label?: string;
  orientation?: "horizontal" | "vertical";
}

export interface ProgressProps {
  value: number;
  max?: number;
  label?: string;
  showValue?: boolean;
  tone?: Tone;
  indeterminate?: boolean;
}

export interface StatusDotProps {
  label: string;
  tone?: Tone;
  pulse?: boolean;
}

export interface KeyCapProps {
  children: ReactNode;
  modifier?: boolean;
}

export interface ScrollRegionProps {
  children: ReactNode;
  label: string;
  maxHeight?: string;
  className?: string;
}

export interface ModalProps {
  open: boolean;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  onClose: () => void;
  size?: "sm" | "md" | "lg";
  closeLabel?: string;
}

export function cx(...values: (string | false | null | undefined)[]): string {
  return values.filter((value): value is string => Boolean(value)).join(" ");
}

export function componentClass(name: string, suffix?: string): string {
  return suffix ? `v6-${name} v6-${name}--${suffix}` : `v6-${name}`;
}

export function buttonClassName(
  variant: ButtonVariant = "secondary",
  size: ComponentSize = "md",
  fullWidth = false,
): string {
  return cx(
    componentClass("button"),
    `v6-button--${variant}`,
    `v6-button--${size}`,
    fullWidth && "v6-button--full",
  );
}

export function chipClassName(
  tone: Tone = "neutral",
  selected = false,
): string {
  return cx(
    componentClass("chip"),
    `v6-chip--${tone}`,
    selected && "v6-chip--selected",
  );
}

export function badgeClassName(tone: Tone = "neutral"): string {
  return cx(componentClass("badge"), `v6-badge--${tone}`);
}

export function panelClassName(padded: boolean, extra?: string): string {
  return cx(componentClass("panel"), padded && "v6-panel--padded", extra);
}

export function toneLabel(tone: Tone): string {
  const labels: Record<Tone, string> = {
    neutral: "Neutral",
    accent: "Accent",
    success: "Success",
    warning: "Warning",
    danger: "Danger",
    info: "Info",
  };
  return labels[tone];
}

export function normalizeProgress(value: number, max = 100): number {
  if (!Number.isFinite(value) || !Number.isFinite(max) || max <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((value / max) * 100)));
}

export function progressLabel(
  value: number,
  max = 100,
  showValue = true,
): string {
  if (!showValue) return "Progress";
  return `${normalizeProgress(value, max)}% of ${max}`;
}

export function toastRole(tone: Tone): "alert" | "status" {
  return tone === "danger" || tone === "warning" ? "alert" : "status";
}

export function tooltipDescriptionId(baseId: string): string {
  return `${baseId}-tooltip`;
}

export function tooltipClass(placement: string): string {
  const safe = ["top", "bottom", "left", "right"].includes(placement)
    ? placement
    : "top";
  return `v6-tooltip v6-tooltip--${safe}`;
}

export function tabsKeyboardTarget(
  items: readonly TabItem[],
  active: string,
  key: string,
): string | null {
  const enabled = items.filter((item) => !item.disabled);
  if (enabled.length === 0) return null;
  const index = enabled.findIndex((item) => item.id === active);
  if (key === "Home") return enabled[0].id;
  if (key === "End") return enabled[enabled.length - 1].id;
  if (key === "ArrowRight" || key === "ArrowDown") {
    return enabled[(index + 1) % enabled.length].id;
  }
  if (key === "ArrowLeft" || key === "ArrowUp") {
    return enabled[(index - 1 + enabled.length) % enabled.length].id;
  }
  return null;
}

export function fieldIds(baseId: string): FieldRenderProps {
  const invalid = false;
  return {
    inputId: `${baseId}-input`,
    hintId: `${baseId}-hint`,
    errorId: `${baseId}-error`,
    describedBy: undefined,
    invalid,
  };
}

export function describeToggle(checked: boolean): string {
  return checked ? "on" : "off";
}

export function statusDotText(tone: Tone, label: string): string {
  return `${label} (${toneLabel(tone)})`;
}

export function keyCapText(value: string): string {
  const labels: Record<string, string> = {
    ArrowUp: "↑",
    ArrowDown: "↓",
    ArrowLeft: "←",
    ArrowRight: "→",
    Escape: "Esc",
    Enter: "↵",
    Control: "Ctrl",
    Meta: "⌘",
  };
  return labels[value] ?? value;
}

export function modalSizeClass(size: "sm" | "md" | "lg"): string {
  return `v6-modal v6-modal--${size}`;
}

export function modalHeadingId(baseId: string): string {
  return `${baseId}-heading`;
}

export function isNavigationKey(key: string): boolean {
  return (
    key === "Home" ||
    key === "End" ||
    key === "ArrowLeft" ||
    key === "ArrowRight" ||
    key === "ArrowUp" ||
    key === "ArrowDown"
  );
}

export function skeletonWidth(value: string | number | undefined): string {
  if (value === undefined) return "100%";
  return typeof value === "number" ? `${value}px` : value;
}

export function selectId(
  baseId: string | undefined,
  generated: string,
): string {
  return baseId ?? `v6-select-${generated}`;
}

export function optionLabel(
  options: readonly SelectOption[],
  value: string,
): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

export function clampLines(lines: number): number {
  if (!Number.isFinite(lines)) return 1;
  return Math.min(12, Math.max(1, Math.round(lines)));
}

export function Button({
  children,
  variant = "secondary",
  size = "md",
  loading = false,
  disabled = false,
  fullWidth = false,
  icon,
  type = "button",
  title,
  ariaLabel,
  pressed,
  onClick,
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClassName(variant, size, fullWidth)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      aria-label={ariaLabel}
      aria-pressed={pressed}
      title={title}
      onClick={onClick}
    >
      {icon !== undefined && (
        <span className="v6-button__icon" aria-hidden="true">
          {icon}
        </span>
      )}
      <span className="v6-button__label">{children}</span>
      {loading && <span className="v6-button__spinner" aria-hidden="true" />}
    </button>
  );
}

export function IconButton({
  label,
  icon,
  variant = "ghost",
  size = "md",
  disabled = false,
  pressed,
  title,
  onClick,
}: IconButtonProps) {
  return (
    <button
      type="button"
      className={cx(
        componentClass("icon-button"),
        `v6-icon-button--${variant}`,
        `v6-icon-button--${size}`,
      )}
      aria-label={label}
      aria-pressed={pressed}
      title={title ?? label}
      disabled={disabled}
      onClick={onClick}
    >
      <span aria-hidden="true">{icon}</span>
    </button>
  );
}

export function Chip({
  children,
  tone = "neutral",
  size = "md",
  selected = false,
  removable = false,
  removeLabel = "Remove",
  onRemove,
  onClick,
}: ChipProps) {
  const content = (
    <>
      <span className="v6-chip__label">{children}</span>
      {removable && (
        <button
          type="button"
          className="v6-chip__remove"
          aria-label={removeLabel}
          onClick={onRemove}
        >
          <span aria-hidden="true">×</span>
        </button>
      )}
      {size === "sm" && <span className="v6-chip__size" aria-hidden="true" />}
    </>
  );
  if (onClick !== undefined && !removable) {
    return (
      <button
        type="button"
        className={chipClassName(tone, selected)}
        aria-pressed={selected}
        onClick={onClick}
      >
        {content}
      </button>
    );
  }
  return (
    <span
      className={chipClassName(tone, selected)}
      aria-pressed={selected || undefined}
    >
      {content}
    </span>
  );
}

export function Badge({
  children,
  label,
  tone = "neutral",
  count,
  dot = false,
}: BadgeProps) {
  return (
    <span
      className={badgeClassName(tone)}
      aria-label={label ?? (count === undefined ? undefined : `${count} items`)}
    >
      {dot && <span className="v6-badge__dot" aria-hidden="true" />}
      <span className="v6-badge__content">{children ?? count}</span>
    </span>
  );
}

export function Panel({
  children,
  title,
  description,
  actions,
  footer,
  padded = true,
  className,
  id,
}: PanelProps) {
  const generated = useId();
  const headingId = `${generated}-heading`;
  return (
    <section
      className={panelClassName(padded, className)}
      aria-labelledby={title ? headingId : undefined}
      id={id}
    >
      {(title !== undefined || actions !== undefined) && (
        <header className="v6-panel__header">
          <div className="v6-panel__heading-group">
            {title !== undefined && (
              <h2 className="v6-panel__title" id={headingId}>
                {title}
              </h2>
            )}
            {description !== undefined && (
              <p className="v6-panel__description">{description}</p>
            )}
          </div>
          {actions !== undefined && (
            <div className="v6-panel__actions">{actions}</div>
          )}
        </header>
      )}
      <div className="v6-panel__body">{children}</div>
      {footer !== undefined && (
        <footer className="v6-panel__footer">{footer}</footer>
      )}
    </section>
  );
}

export function EmptyState({
  title,
  description,
  icon,
  actionLabel,
  onAction,
}: EmptyStateProps) {
  return (
    <div className={componentClass("empty")} role="status">
      {icon !== undefined && (
        <div className="v6-empty__icon" aria-hidden="true">
          {icon}
        </div>
      )}
      <p className="v6-empty__title">{title}</p>
      {description !== undefined && (
        <p className="v6-empty__description">{description}</p>
      )}
      {actionLabel !== undefined && (
        <Button variant="primary" size="sm" onClick={onAction}>
          {actionLabel}
        </Button>
      )}
    </div>
  );
}

export function Skeleton({
  width,
  height,
  lines = 1,
  circle = false,
  label,
}: SkeletonProps) {
  const count = clampLines(lines);
  return (
    <div
      className={cx(
        componentClass("skeleton"),
        circle && "v6-skeleton--circle",
      )}
      style={{ width: skeletonWidth(width) }}
      role="presentation"
      aria-hidden="true"
      data-label={label}
    >
      {Array.from({ length: count }, (_, index) => (
        <span
          key={index}
          className="v6-skeleton__line"
          style={height === undefined ? undefined : { height: `${height}px` }}
        />
      ))}
    </div>
  );
}

export function Tooltip({
  label,
  children,
  placement = "top",
  shortcut,
}: TooltipProps) {
  const baseId = useId();
  const descriptionId = tooltipDescriptionId(baseId);
  const [visible, setVisible] = useState(false);
  const text = shortcut ? `${label} (${shortcut})` : label;
  return (
    <span
      className="v6-tooltip__anchor"
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
      onFocus={() => setVisible(true)}
      onBlur={() => setVisible(false)}
    >
      <span className="v6-tooltip__trigger" aria-describedby={descriptionId}>
        {children}
      </span>
      {visible && (
        <span
          id={descriptionId}
          className={tooltipClass(placement)}
          role="tooltip"
        >
          {text}
        </span>
      )}
    </span>
  );
}

export function Toast({
  title,
  message,
  tone = "info",
  actionLabel,
  onAction,
  onDismiss,
}: ToastProps) {
  return (
    <div
      className={cx(componentClass("toast"), `v6-toast--${tone}`)}
      role={toastRole(tone)}
    >
      <div className="v6-toast__content">
        <p className="v6-toast__title">{title}</p>
        {message !== undefined && (
          <p className="v6-toast__message">{message}</p>
        )}
      </div>
      {actionLabel !== undefined && (
        <Button size="sm" variant="ghost" onClick={onAction}>
          {actionLabel}
        </Button>
      )}
      {onDismiss !== undefined && (
        <IconButton
          label="Dismiss notification"
          icon="×"
          size="sm"
          onClick={onDismiss}
        />
      )}
    </div>
  );
}

export function Field({
  label,
  hint,
  error,
  required = false,
  id,
  children,
}: FieldProps) {
  const generated = useId();
  const baseId = id ?? `v6-field-${generated}`;
  const inputId = `${baseId}-input`;
  const hintId = `${baseId}-hint`;
  const errorId = `${baseId}-error`;
  const describedBy =
    hint !== undefined && error !== undefined
      ? `${hintId} ${errorId}`
      : hint !== undefined
        ? hintId
        : error !== undefined
          ? errorId
          : undefined;
  return (
    <div className={cx(componentClass("field"), error && "v6-field--invalid")}>
      <label className="v6-field__label" htmlFor={inputId}>
        {label}
        {required && (
          <span className="v6-field__required" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children({
        inputId,
        hintId,
        errorId,
        describedBy,
        invalid: error !== undefined,
      })}
      {hint !== undefined && (
        <p className="v6-field__hint" id={hintId}>
          {hint}
        </p>
      )}
      {error !== undefined && (
        <p className="v6-field__error" id={errorId} role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function Select({
  value,
  options,
  onChange,
  label,
  id,
  disabled = false,
  ariaLabel,
}: SelectProps) {
  const generated = useId();
  const resolved = selectId(id, generated);
  return (
    <span className={componentClass("select")}>
      {label !== undefined && (
        <label className="v6-select__label" htmlFor={resolved}>
          {label}
        </label>
      )}
      <select
        id={resolved}
        className="v6-select__control"
        value={value}
        disabled={disabled}
        aria-label={ariaLabel ?? label}
        onChange={(event) => onChange(event.target.value)}
      >
        {options.map((option) => (
          <option
            key={option.value}
            value={option.value}
            disabled={option.disabled}
          >
            {option.label}
          </option>
        ))}
      </select>
    </span>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  description,
  disabled = false,
  id,
}: ToggleProps) {
  const generated = useId();
  const resolved = selectId(id, generated);
  return (
    <div className={componentClass("toggle")}>
      <div className="v6-toggle__text">
        <label className="v6-toggle__label" htmlFor={resolved}>
          {label}
        </label>
        {description !== undefined && (
          <p className="v6-toggle__description">{description}</p>
        )}
      </div>
      <button
        id={resolved}
        type="button"
        role="switch"
        className={cx(
          componentClass("toggle-switch"),
          checked && "v6-toggle-switch--on",
        )}
        aria-checked={checked}
        aria-label={label}
        aria-describedby={description ? `${resolved}-description` : undefined}
        disabled={disabled}
        onClick={() => onChange(!checked)}
      >
        <span className="v6-toggle-switch__thumb" aria-hidden="true" />
        <span className="v6-visually-hidden">{describeToggle(checked)}</span>
      </button>
      {description !== undefined && (
        <span id={`${resolved}-description`} className="v6-visually-hidden">
          {description}
        </span>
      )}
    </div>
  );
}

export function Tabs({
  items,
  active,
  onChange,
  ariaLabel = "Sections",
}: TabsProps) {
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (!isNavigationKey(event.key)) return;
    const target = tabsKeyboardTarget(items, active, event.key);
    if (target !== null) {
      event.preventDefault();
      onChange(target);
    }
  };
  return (
    <div
      className={componentClass("tabs")}
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={handleKeyDown}
    >
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          id={`v6-tab-${item.id}`}
          className={cx(
            componentClass("tab"),
            active === item.id && "v6-tab--active",
          )}
          aria-selected={active === item.id}
          aria-controls={`v6-tabpanel-${item.id}`}
          tabIndex={active === item.id ? 0 : -1}
          disabled={item.disabled}
          onClick={() => onChange(item.id)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export function Divider({ label, orientation = "horizontal" }: DividerProps) {
  if (label === undefined) {
    return (
      <hr
        className={cx(componentClass("divider"), `v6-divider--${orientation}`)}
        aria-orientation={orientation}
      />
    );
  }
  return (
    <div
      className={cx(componentClass("divider"), "v6-divider--labeled")}
      role="separator"
      aria-orientation={orientation}
    >
      <span className="v6-divider__label">{label}</span>
    </div>
  );
}

export function Progress({
  value,
  max = 100,
  label = "Progress",
  showValue = true,
  tone = "accent",
  indeterminate = false,
}: ProgressProps) {
  const percent = normalizeProgress(value, max);
  return (
    <div
      className={cx(
        componentClass("progress"),
        indeterminate && "v6-progress--indeterminate",
      )}
    >
      <div className="v6-progress__header">
        <span className="v6-progress__label">{label}</span>
        {showValue && !indeterminate && (
          <span className="v6-progress__value">{percent}%</span>
        )}
      </div>
      <div
        className={cx(
          componentClass("progress-track"),
          `v6-progress-track--${tone}`,
        )}
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={indeterminate ? undefined : percent}
        aria-valuetext={
          indeterminate ? "Indeterminate" : progressLabel(value, max)
        }
      >
        <div
          className="v6-progress__fill"
          style={indeterminate ? undefined : { width: `${percent}%` }}
        />
      </div>
    </div>
  );
}

export function StatusDot({
  label,
  tone = "neutral",
  pulse = false,
}: StatusDotProps) {
  return (
    <span
      className={cx(
        componentClass("status-dot"),
        `v6-status-dot--${tone}`,
        pulse && "v6-status-dot--pulse",
      )}
      aria-label={statusDotText(tone, label)}
      title={label}
    >
      <span className="v6-status-dot__glyph" aria-hidden="true" />
      <span className="v6-visually-hidden">{statusDotText(tone, label)}</span>
    </span>
  );
}

export function KeyCap({ children, modifier = false }: KeyCapProps) {
  return (
    <kbd
      className={cx(
        componentClass("keycap"),
        modifier && "v6-keycap--modifier",
      )}
    >
      {typeof children === "string" ? keyCapText(children) : children}
    </kbd>
  );
}

export function ScrollRegion({
  children,
  label,
  maxHeight,
  className,
}: ScrollRegionProps) {
  return (
    <div
      className={cx(componentClass("scroll-region"), className)}
      role="region"
      aria-label={label}
      tabIndex={0}
      style={maxHeight === undefined ? undefined : { maxHeight }}
    >
      {children}
    </div>
  );
}

export function Modal({
  open,
  title,
  children,
  footer,
  onClose,
  size = "md",
  closeLabel = "Close dialog",
}: ModalProps) {
  const generated = useId();
  const headingId = modalHeadingId(generated);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handler = (event: globalThis.KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose]);

  useEffect(() => {
    if (!open) return;
    dialogRef.current?.focus();
  }, [open]);

  if (!open) return null;

  return (
    <div className="v6-modal__backdrop" onMouseDown={onClose}>
      <div
        ref={dialogRef}
        className={modalSizeClass(size)}
        role="dialog"
        aria-modal="true"
        aria-labelledby={headingId}
        tabIndex={-1}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="v6-modal__header">
          <h2 className="v6-modal__title" id={headingId}>
            {title}
          </h2>
          <IconButton label={closeLabel} icon="×" size="sm" onClick={onClose} />
        </header>
        <div className="v6-modal__body">{children}</div>
        {footer !== undefined && (
          <footer className="v6-modal__footer">{footer}</footer>
        )}
      </div>
    </div>
  );
}

export function VisuallyHidden({ children }: { children: ReactNode }) {
  return <span className="v6-visually-hidden">{children}</span>;
}

export function ButtonGroup({ children }: { children: ReactNode }) {
  return <div className="v6-button-group">{children}</div>;
}

export function IconText({
  icon,
  children,
}: {
  icon: ReactNode;
  children: ReactNode;
}) {
  return (
    <span className="v6-icon-text">
      <span className="v6-icon-text__icon" aria-hidden="true">
        {icon}
      </span>
      <span className="v6-icon-text__label">{children}</span>
    </span>
  );
}

export function componentInventory(): string[] {
  return [
    "button",
    "icon-button",
    "chip",
    "badge",
    "panel",
    "empty",
    "skeleton",
    "tooltip",
    "toast",
    "field",
    "select",
    "toggle",
    "toggle-switch",
    "tabs",
    "tab",
    "divider",
    "progress",
    "progress-track",
    "status-dot",
    "keycap",
    "scroll-region",
    "modal",
    "visually-hidden",
    "button-group",
    "icon-text",
  ];
}

export function toneClassFor(tone: Tone, component: string): string {
  return `v6-${component}--${tone}`;
}

export function sizeClassFor(size: ComponentSize, component: string): string {
  return `v6-${component}--${size}`;
}

export function ariaLabelFor(action: string, target?: string): string {
  return target ? `${action} ${target}` : action;
}

export function isDisabled(state: {
  disabled?: boolean;
  loading?: boolean;
}): boolean {
  return state.disabled === true || state.loading === true;
}

export function fieldErrorText(error: string | undefined): string | null {
  return error === undefined || error.trim().length === 0 ? null : error;
}

export function tabState(
  items: readonly TabItem[],
  active: string,
): Record<string, boolean> {
  const result: Record<string, boolean> = {};
  for (const item of items) result[item.id] = item.id === active;
  return result;
}

export function toastDismissLabel(title: string): string {
  return `Dismiss ${title}`;
}

export function progressToneFor(percent: number): Tone {
  if (percent >= 90) return "danger";
  if (percent >= 70) return "warning";
  return "success";
}

export function selectOptionValues(options: readonly SelectOption[]): string[] {
  return options.map((option) => option.value);
}

export function chipRemoveLabel(label: string): string {
  return `Remove ${label}`;
}
