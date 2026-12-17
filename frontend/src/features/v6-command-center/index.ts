/**
 * Public surface of the v6 command-center feature.
 *
 * Consumers import from this barrel; every module stays independently
 * testable because the barrel only re-exports.
 */

export * from "./types";
export * from "./keybindings";
export * from "./when";
export * from "./search";
export * from "./macros";
export * from "./history";
export * from "./state";
export * from "./api";
export * from "./demo";
export { CommandPalette } from "./CommandPalette";
export { ShortcutMap } from "./ShortcutMap";
export { HistoryList } from "./HistoryList";
