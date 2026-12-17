import { useId } from "react";

import {
  AdapterManifest,
  ConfigField,
  FieldType,
  ValidationIssue,
  fieldIsSecret,
  issuesAt,
} from "./types";

export interface AdapterConfigFormProps {
  manifest: AdapterManifest;
  values: Record<string, unknown>;
  issues?: readonly ValidationIssue[];
  onChange: (name: string, value: unknown) => void;
  onSubmit: () => void;
  onCancel?: () => void;
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

function parseTextValue(field: ConfigField, raw: string): unknown {
  if (field.fieldType === FieldType.INTEGER) {
    if (raw.trim() === "") return null;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? Math.trunc(parsed) : raw;
  }
  if (field.fieldType === FieldType.NUMBER) {
    if (raw.trim() === "") return null;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : raw;
  }
  if (field.fieldType === FieldType.JSON) {
    if (raw.trim() === "") return null;
    try {
      return JSON.parse(raw) as unknown;
    } catch {
      return raw;
    }
  }
  return raw;
}

function FieldControl({
  field,
  value,
  describedBy,
  invalid,
  onChange,
}: {
  field: ConfigField;
  value: unknown;
  describedBy: string | undefined;
  invalid: boolean;
  onChange: (value: unknown) => void;
}) {
  const inputId = useId();
  const hintId = `${inputId}-hint`;
  const label = field.description || field.name;
  const common = {
    id: inputId,
    name: field.name,
    "aria-invalid": invalid,
    "aria-describedby": describedBy ?? hintId,
    "aria-required": field.required,
  };
  let control;
  if (field.fieldType === FieldType.BOOLEAN) {
    control = (
      <input
        {...common}
        type="checkbox"
        checked={value === true}
        onChange={(event) => onChange(event.target.checked)}
      />
    );
  } else if (field.fieldType === FieldType.ENUM) {
    control = (
      <select
        {...common}
        value={displayValue(value)}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Select…</option>
        {field.choices.map((choice) => (
          <option key={choice} value={choice}>
            {choice}
          </option>
        ))}
      </select>
    );
  } else if (
    field.fieldType === FieldType.TEXT ||
    field.fieldType === FieldType.JSON
  ) {
    control = (
      <textarea
        {...common}
        rows={field.fieldType === FieldType.JSON ? 5 : 3}
        value={displayValue(value)}
        onChange={(event) =>
          onChange(parseTextValue(field, event.target.value))
        }
      />
    );
  } else {
    control = (
      <input
        {...common}
        type={
          fieldIsSecret(field)
            ? "password"
            : field.fieldType === FieldType.INTEGER ||
                field.fieldType === FieldType.NUMBER
              ? "number"
              : "text"
        }
        min={field.minimum ?? undefined}
        max={field.maximum ?? undefined}
        value={displayValue(value)}
        onChange={(event) =>
          onChange(parseTextValue(field, event.target.value))
        }
      />
    );
  }
  return (
    <div className="v6i-field">
      <label htmlFor={inputId} className="v6i-field__label">
        {label}
        {field.required ? (
          <span className="v6i-field__required" aria-hidden="true">
            {" "}
            *
          </span>
        ) : null}
      </label>
      {control}
      <p className="v6i-field__hint" id={hintId}>
        {field.fieldType}
        {fieldIsSecret(field) ? " · stored in memory only" : ""}
        {field.choices.length > 0
          ? ` · one of ${field.choices.join(", ")}`
          : ""}
      </p>
    </div>
  );
}

export function AdapterConfigForm({
  manifest,
  values,
  issues = [],
  onChange,
  onSubmit,
  onCancel,
}: AdapterConfigFormProps) {
  const titleId = useId();
  return (
    <form
      className="v6i-config"
      aria-labelledby={titleId}
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <h3 id={titleId} className="v6i-config__title">
        Configure {manifest.name}
      </h3>
      {manifest.configFields.length === 0 ? (
        <p className="v6i-empty">This adapter takes no configuration.</p>
      ) : (
        manifest.configFields.map((field) => {
          const fieldIssues = issuesAt(issues, `config.${field.name}`);
          const invalid = fieldIssues.length > 0;
          return (
            <div key={field.name}>
              <FieldControl
                field={field}
                value={values[field.name] ?? field.defaultValue}
                describedBy={undefined}
                invalid={invalid}
                onChange={(value) => onChange(field.name, value)}
              />
              {fieldIssues.map((entry) => (
                <p
                  key={`${entry.code}-${entry.path}`}
                  className="v6i-field__error"
                  role="alert"
                >
                  {entry.message}
                </p>
              ))}
            </div>
          );
        })
      )}
      <div className="v6i-config__actions">
        <button type="submit" className="v6i-button v6i-button--primary">
          Save configuration
        </button>
        {onCancel ? (
          <button
            type="button"
            className="v6i-button v6i-button--ghost"
            onClick={onCancel}
          >
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  );
}
