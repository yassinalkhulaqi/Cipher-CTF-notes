/**
 * Block type picker: a labelled select that transforms the active block.
 */

import type { ReactElement } from "react";

import { BLOCK_KINDS, BLOCK_LABELS, type BlockKind } from "./types";

export interface BlockPickerProps {
  kind: BlockKind;
  onChange: (kind: BlockKind) => void;
  disabled?: boolean;
}

export function BlockPicker({
  kind,
  onChange,
  disabled = false,
}: BlockPickerProps): ReactElement {
  return (
    <label className="editor-picker">
      <span className="editor-picker-label">Block type</span>
      <select
        className="editor-picker-select"
        value={kind}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value as BlockKind)}
      >
        {BLOCK_KINDS.map((entry) => (
          <option key={entry} value={entry}>
            {BLOCK_LABELS[entry]}
          </option>
        ))}
      </select>
    </label>
  );
}
