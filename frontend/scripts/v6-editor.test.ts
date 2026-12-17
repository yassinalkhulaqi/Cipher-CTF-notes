import assert from "node:assert/strict";
import test from "node:test";

import {
  ALLOWED_ATTRIBUTES,
  BLOCK_KINDS,
  BlockKind,
  InlineKind,
  MAX_INDENT,
  OperationKind,
  attribute,
  blockText,
  canonicalJson,
  clamp,
  createBlock,
  defaultAttributes,
  defaultDocument,
  documentChecksum,
  documentOf,
  findBlock,
  isBlockKind,
  isCalloutTone,
  isInlineKind,
  isOperationKind,
  isValidBlockId,
  nextBlockId,
  plainText,
  stableChecksum,
  textToken,
  tokenDepth,
  validateDocument,
  type BlockDocument,
  type EditorBlock,
} from "../src/features/v6-editor/types";
import {
  countTokens,
  inlineText,
  normalizeInline,
  renderInline,
  tokenizeInline,
} from "../src/features/v6-editor/inline";
import {
  codeFence,
  documentFromMarkdown,
  documentToMarkdown,
  normalizeDocument,
  parseMarkdown,
  renderBlock,
  renderMarkdown,
  splitTableRow,
} from "../src/features/v6-editor/markdown";
import {
  applyOperation,
  applyOperations,
  convertBlock,
  deleteBlock,
  insertBlock,
  mergeBlocks,
  moveBlock,
  setBlockText,
  splitBlock,
  transformBlock,
} from "../src/features/v6-editor/operations";
import {
  changeAt,
  changedFields,
  changesOf,
  countsOf,
  diffDocuments,
  diffIsEmpty,
  gutterMarkers,
  summaryOf,
} from "../src/features/v6-editor/diff";
import {
  DEFAULT_SLASH_COMMANDS,
  SlashError,
  SlashRegistry,
  applySlashCommand,
  commandAttributes,
  matchCommand,
  normalizePrefix,
  scoreTerm,
} from "../src/features/v6-editor/slash";
import {
  SnapshotError,
  SnapshotStore,
  documentMatchesSnapshot,
  makeSnapshot,
  verifySnapshot,
} from "../src/features/v6-editor/snapshots";
import {
  keymapAction,
  isDestructive,
  shortcutLabel,
} from "../src/features/v6-editor/keymap";
import {
  activeSlashMatch,
  canRedo,
  canUndo,
  documentIsSaved,
  editorReducer,
  initialEditorState,
  slashMatches,
} from "../src/features/v6-editor/state";
import {
  EditorClient,
  EditorClientError,
  LocalEditorService,
  ROUTE,
  ROUTE_SUMMARIES,
} from "../src/features/v6-editor/api";

function doc(): BlockDocument {
  return documentOf([
    createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("hello")] }),
    createBlock("b2", BlockKind.PARAGRAPH, { inlines: [textToken("world")] }),
    createBlock("b3", BlockKind.PARAGRAPH, { inlines: [textToken("tail")] }),
  ]);
}

test("types: enums and guards", () => {
  assert.equal(BLOCK_KINDS.length, 8);
  assert.ok(isBlockKind("heading"));
  assert.ok(!isBlockKind("flashcard"));
  assert.ok(isInlineKind("strikethrough"));
  assert.ok(!isInlineKind("blink"));
  assert.ok(isCalloutTone("warning"));
  assert.ok(!isCalloutTone("shout"));
  assert.ok(isOperationKind("set_text"));
  assert.ok(!isOperationKind("rewrite"));
  assert.ok(isValidBlockId("b1"));
  assert.ok(isValidBlockId("intro-2"));
  assert.ok(!isValidBlockId("1abc"));
  assert.equal(clamp(9, 0, 3), 3);
  assert.equal(clamp(-1, 0, 3), 0);
});

test("types: canonical json and checksum are deterministic", () => {
  assert.equal(canonicalJson({ b: 1, a: [2, 3] }), '{"a":[2,3],"b":1}');
  assert.equal(stableChecksum({ a: 1, b: 2 }), stableChecksum({ b: 2, a: 1 }));
  assert.match(stableChecksum({ a: 1 }), /^[0-9a-f]{8}$/);
});

test("types: block helpers", () => {
  const block = createBlock("b1", BlockKind.HEADING);
  assert.equal(attribute(block, "level", 1), 1);
  assert.equal(blockText(block), "");
  assert.deepEqual(defaultAttributes(BlockKind.LIST_ITEM), {
    ordered: false,
    checked: null,
    indent: 0,
  });
  assert.notEqual(
    defaultAttributes(BlockKind.LIST_ITEM),
    defaultAttributes(BlockKind.LIST_ITEM),
  );
  const table = createBlock("t1", BlockKind.TABLE, {
    attributes: { columns: ["a", "b"], rows: [["1", "2"]] },
  });
  assert.equal(blockText(table), "a b 1 2");
});

test("types: next block id", () => {
  assert.equal(nextBlockId({ blocks: [], title: "", revision: 0 }), "b1");
  assert.equal(nextBlockId(doc()), "b4");
  assert.equal(
    nextBlockId(documentOf([createBlock("p2", BlockKind.PARAGRAPH)]), "p"),
    "p3",
  );
});

test("types: document checksum ignores revision", () => {
  const document = doc();
  assert.equal(
    documentChecksum(document),
    documentChecksum({ ...document, revision: 9 }),
  );
});

test("types: validate document reports structured issues", () => {
  const duplicate = documentOf([
    createBlock("b1", BlockKind.PARAGRAPH),
    createBlock("b1", BlockKind.PARAGRAPH),
  ]);
  const report = validateDocument(duplicate);
  assert.equal(report.ok, false);
  assert.ok(report.issues.some((issue) => issue.code === "duplicate_id"));
  const badAttribute = documentOf([
    { ...createBlock("b1", BlockKind.PARAGRAPH), attributes: { level: 2 } },
  ]);
  assert.ok(
    validateDocument(badAttribute).issues.some(
      (issue) => issue.code === "unknown_attribute",
    ),
  );
  assert.equal(validateDocument(doc()).ok, true);
  assert.deepEqual(ALLOWED_ATTRIBUTES[BlockKind.CODE], ["language"]);
});

test("types: find block", () => {
  assert.equal(findBlock(doc(), "b2")?.id, "b2");
  assert.equal(findBlock(doc(), "zz"), undefined);
});

test("inline: tokenizes supported markup", () => {
  const kinds = (text: string) =>
    tokenizeInline(text).map((token) => token.kind);
  assert.deepEqual(kinds("plain"), [InlineKind.TEXT]);
  assert.deepEqual(kinds("**bold**"), [InlineKind.BOLD]);
  assert.deepEqual(kinds("__bold__"), [InlineKind.BOLD]);
  assert.deepEqual(kinds("*italic*"), [InlineKind.ITALIC]);
  assert.deepEqual(kinds("~~gone~~"), [InlineKind.STRIKETHROUGH]);
  assert.deepEqual(kinds("`code`"), [InlineKind.CODE]);
  assert.deepEqual(kinds("[x](https://a.b)"), [InlineKind.LINK]);
  assert.deepEqual(kinds(""), []);
});

test("inline: nesting, escapes and boundaries", () => {
  const nested = tokenizeInline("**a *b* c**");
  assert.equal(nested.length, 1);
  assert.equal(nested[0].children?.length, 3);
  assert.equal(inlineText(tokenizeInline("a\\*b")), "a*b");
  assert.equal(
    inlineText(tokenizeInline("snake_case_name")),
    "snake_case_name",
  );
  assert.deepEqual(
    tokenizeInline("_word_").map((token) => token.kind),
    [InlineKind.ITALIC],
  );
  assert.deepEqual(
    tokenizeInline("**open").map((token) => token.kind),
    [InlineKind.TEXT],
  );
  assert.equal(tokenizeInline("`**x**`")[0].kind, InlineKind.CODE);
  assert.equal(tokenizeInline("``a ` b``")[0].text, "a ` b");
});

test("inline: render round-trips", () => {
  for (const source of [
    "plain",
    "**bold**",
    "*italic*",
    "~~gone~~",
    "`code`",
    "[label](https://example.com)",
    "**a *b* c**",
    "a\\*b",
    "snake_case_name",
  ]) {
    const tokens = tokenizeInline(source);
    assert.deepEqual(tokenizeInline(renderInline(tokens)), tokens, source);
  }
  assert.equal(renderInline(tokenizeInline("__x__")), "**x**");
  assert.equal(countTokens(tokenizeInline("**a `b`**")), 3);
  assert.equal(
    normalizeInline(tokenizeInline("__a__"))[0].kind,
    InlineKind.BOLD,
  );
  assert.equal(tokenDepth(tokenizeInline("**a**")[0]), 2);
  assert.equal(plainText(tokenizeInline("a **b**")), "a b");
});

test("markdown: parses block constructs", () => {
  const document = parseMarkdown(
    [
      "# Title",
      "",
      "paragraph",
      "continued",
      "",
      "- bullet",
      "  - nested",
      "1. ordered",
      "- [x] done",
      "",
      "> quote",
      "> second",
      "",
      "> [!WARNING]",
      "> careful",
      "",
      "```python",
      "x = 1",
      "```",
      "",
      "| a | b |",
      "| --- | --- |",
      "| 1 | 2 |",
      "",
      "---",
    ].join("\n"),
  );
  const kinds = document.blocks.map((block) => block.kind);
  assert.deepEqual(kinds, [
    BlockKind.HEADING,
    BlockKind.PARAGRAPH,
    BlockKind.LIST_ITEM,
    BlockKind.LIST_ITEM,
    BlockKind.LIST_ITEM,
    BlockKind.LIST_ITEM,
    BlockKind.QUOTE,
    BlockKind.CALLOUT,
    BlockKind.CODE,
    BlockKind.TABLE,
    BlockKind.DIVIDER,
  ]);
  assert.equal(document.blocks[0].attributes.level, 1);
  assert.equal(document.blocks[2].attributes.indent, 0);
  assert.equal(document.blocks[3].attributes.indent, 1);
  assert.equal(document.blocks[4].attributes.ordered, true);
  assert.equal(document.blocks[5].attributes.checked, true);
  assert.equal(document.blocks[7].attributes.tone, "warning");
  assert.equal(document.blocks[8].literal, "x = 1");
  assert.deepEqual(document.blocks[9].attributes.rows, [["1", "2"]]);
  assert.equal(document.blocks.length, 11);
});

test("markdown: ids are sequential and prefix configurable", () => {
  const document = parseMarkdown("# a\n\nb\n", { idPrefix: "x" });
  assert.deepEqual(
    document.blocks.map((block) => block.id),
    ["x1", "x2"],
  );
  assert.throws(
    () => parseMarkdown("a", { idPrefix: "1bad" }),
    /Invalid id prefix/,
  );
});

test("markdown: paragraph guard round-trips", () => {
  const block = createBlock("b1", BlockKind.PARAGRAPH, {
    inlines: [textToken("# not a heading")],
  });
  assert.equal(renderBlock(block), "\\# not a heading");
  assert.equal(
    parseMarkdown(renderBlock(block)).blocks[0].kind,
    BlockKind.PARAGRAPH,
  );
});

test("markdown: renders every block kind", () => {
  assert.equal(
    renderBlock(
      createBlock("b1", BlockKind.HEADING, {
        attributes: { level: 2 },
        inlines: [textToken("T")],
      }),
    ),
    "## T",
  );
  assert.equal(
    renderBlock(
      createBlock("b1", BlockKind.CODE, {
        literal: "x",
        attributes: { language: "py" },
      }),
    ),
    "```py\nx\n```",
  );
  assert.equal(
    renderBlock(createBlock("b1", BlockKind.CODE, { literal: "```" })).slice(
      0,
      4,
    ),
    "````",
  );
  assert.equal(renderBlock(createBlock("b1", BlockKind.DIVIDER)), "---");
  assert.equal(renderBlock(createBlock("b1", BlockKind.QUOTE)), ">");
  assert.equal(
    renderBlock(
      createBlock("b1", BlockKind.CALLOUT, {
        inlines: [textToken("careful")],
        attributes: { tone: "warning" },
      }),
    ),
    "> [!WARNING]\n> careful",
  );
  assert.equal(
    renderBlock(
      createBlock("b1", BlockKind.TABLE, {
        attributes: { columns: ["a|b"], rows: [["c\\d"]] },
      }),
    ),
    "| a\\|b |\n| --- |\n| c\\\\d |",
  );
});

test("markdown: list numbering and indentation", () => {
  const document = documentOf([
    createBlock("b1", BlockKind.LIST_ITEM, {
      inlines: [textToken("a")],
      attributes: { ordered: true },
    }),
    createBlock("b2", BlockKind.LIST_ITEM, {
      inlines: [textToken("b")],
      attributes: { ordered: true },
    }),
    createBlock("b3", BlockKind.LIST_ITEM, {
      inlines: [textToken("c")],
      attributes: { indent: 2 },
    }),
  ]);
  assert.deepEqual(renderMarkdown(document).split("\n\n"), [
    "1. a",
    "2. b",
    "    - c",
  ]);
});

test("markdown: round-trips samples", () => {
  const samples = [
    "# Title\n\nHello **bold** _italic_ `code` ~~gone~~ [x](https://a.b/c).\n",
    "| a | b |\n| --- | --- |\n| 1 | 2 |\n",
    "> quote line\n> second\n",
    "> [!WARNING]\n> careful\n",
    "1. one\n2. two\n   - nested\n",
    "- [x] done\n- [ ] todo\n",
    "```py\nx = 1\n\n```\n",
    "---\n\nplain\n",
    "\\# not a heading\n",
    "```\n```\n",
    "a\nb\n\nc\n",
  ];
  for (const sample of samples) {
    const document = parseMarkdown(sample);
    const once = renderMarkdown(document);
    assert.equal(renderMarkdown(parseMarkdown(once)), once, sample);
    assert.deepEqual(parseMarkdown(once), document, sample);
  }
});

test("markdown: normalization drops empty rich blocks only", () => {
  const document = documentOf([
    createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("x")] }),
    createBlock("b2", BlockKind.PARAGRAPH),
    createBlock("b3", BlockKind.CODE),
  ]);
  assert.deepEqual(
    normalizeDocument(document).blocks.map((block) => block.id),
    ["b1", "b3"],
  );
  assert.equal(parseMarkdown(renderMarkdown(document)).blocks.length, 2);
  assert.equal(
    documentToMarkdown(
      documentOf([
        createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("x")] }),
      ]),
    ),
    "x\n",
  );
  assert.equal(documentToMarkdown({ blocks: [], title: "", revision: 0 }), "");
  assert.equal(documentFromMarkdown("a\n\n\n\nb").blocks.length, 2);
  assert.equal(codeFence("x"), "```\nx\n```");
  assert.equal(splitTableRow("| a \\| b | c |").join(","), "a | b,c");
  assert.equal(defaultDocument().blocks[0].kind, BlockKind.PARAGRAPH);
});

test("operations: insert and move", () => {
  const inserted = insertBlock(
    doc(),
    createBlock("b9", BlockKind.PARAGRAPH),
    1,
  );
  assert.equal(inserted.changed, true);
  assert.deepEqual(
    inserted.document.blocks.map((block) => block.id),
    ["b1", "b9", "b2", "b3"],
  );
  const duplicate = insertBlock(
    doc(),
    createBlock("b2", BlockKind.PARAGRAPH),
    0,
  );
  assert.equal(duplicate.issues[0].code, "duplicate_id");
  assert.equal(
    moveBlock(doc(), "b1", 2)
      .document.blocks.map((b) => b.id)
      .join(","),
    "b2,b3,b1",
  );
  assert.equal(moveBlock(doc(), "b2", 1).changed, false);
});

test("operations: split and merge", () => {
  const block = createBlock("b1", BlockKind.PARAGRAPH, {
    inlines: [textToken("a"), textToken("b"), textToken("c")],
  });
  const split = splitBlock(documentOf([block]), "b1", 1);
  assert.equal(split.document.blocks.length, 2);
  assert.equal(split.document.blocks[1].id, "b2");
  assert.equal(
    mergeBlocks(split.document, "b1").document.blocks[0].inlines.length,
    3,
  );
  const unsupported = splitBlock(
    documentOf([
      createBlock("t1", BlockKind.TABLE, {
        attributes: { columns: ["a"], rows: [] },
      }),
    ]),
    "t1",
    0,
  );
  assert.equal(unsupported.issues[0].code, "unsupported_operation");
  assert.equal(mergeBlocks(doc(), "b3").issues.length, 1);
});

test("operations: indent, transform, delete, set text", () => {
  const item = createBlock("b1", BlockKind.LIST_ITEM);
  const indented = applyOperation(documentOf([item]), {
    kind: OperationKind.INDENT,
    blockId: "b1",
    offset: 2,
  });
  assert.equal(indented.document.blocks[0].attributes.indent, 2);
  const outdented = applyOperation(indented.document, {
    kind: OperationKind.OUTDENT,
    blockId: "b1",
  });
  assert.equal(outdented.document.blocks[0].attributes.indent, 1);
  assert.equal(
    applyOperation(documentOf([item]), {
      kind: OperationKind.INDENT,
      blockId: "b1",
      offset: 99,
    }).document.blocks[0].attributes.indent,
    MAX_INDENT,
  );
  assert.equal(
    transformBlock(doc(), "b1", BlockKind.HEADING).document.blocks[0].kind,
    BlockKind.HEADING,
  );
  assert.equal(deleteBlock(doc(), "b2").document.blocks.length, 2);
  assert.equal(
    deleteBlock(documentOf([createBlock("b1", BlockKind.PARAGRAPH)]), "b1")
      .document.blocks[0].id,
    "b2",
  );
  assert.equal(
    setBlockText(doc(), "b1", "**new**").document.blocks[0].inlines[0].kind,
    InlineKind.BOLD,
  );
  assert.equal(setBlockText(doc(), "b1", "hello").changed, false);
});

test("operations: convert block maps content", () => {
  const paragraph = createBlock("b1", BlockKind.PARAGRAPH, {
    inlines: [textToken("x = 1")],
  });
  const code = convertBlock(paragraph, BlockKind.CODE);
  assert.equal(code.literal, "x = 1");
  assert.equal(code.inlines.length, 0);
  const back = convertBlock(code, BlockKind.PARAGRAPH);
  assert.equal(back.inlines.length, 1);
  const table = convertBlock(code, BlockKind.TABLE);
  assert.deepEqual(table.attributes.columns, ["Text"]);
  assert.equal(convertBlock(paragraph, BlockKind.PARAGRAPH), paragraph);
});

test("operations: fold stops on failure", () => {
  const result = applyOperations(doc(), [
    { kind: OperationKind.DELETE, blockId: "zz" },
    { kind: OperationKind.DELETE, blockId: "b1" },
  ]);
  assert.ok(result.issues.length > 0);
  assert.equal(result.document.blocks.length, 3);
  assert.equal(applyOperations(doc(), []).changed, false);
});

test("diff: id-based alignment", () => {
  const before = documentOf([
    createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("x")] }),
    createBlock("b2", BlockKind.PARAGRAPH, { inlines: [textToken("y")] }),
  ]);
  const after = documentOf([
    createBlock("b2", BlockKind.PARAGRAPH, { inlines: [textToken("y")] }),
    createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("changed")] }),
    createBlock("b3", BlockKind.PARAGRAPH),
  ]);
  const diff = diffDocuments(before, after);
  const counts = countsOf(diff);
  assert.equal(counts.moved, 1);
  assert.equal(counts.changed, 1);
  assert.equal(counts.added, 1);
  assert.equal(summaryOf(diff).includes("changed"), true);
  assert.equal(diffIsEmpty(diff), false);
  assert.equal(changesOf(diff, "added")[0].blockId, "b3");
  assert.equal(changeAt(diff, "b3")?.kind, "added");
  assert.equal(gutterMarkers(diff).b3, "added");
  assert.deepEqual(changedFields(before.blocks[0], after.blocks[1]), [
    "inlines",
  ]);
});

test("diff: empty and removal", () => {
  assert.equal(diffIsEmpty(diffDocuments(doc(), doc())), true);
  const removed = diffDocuments(
    doc(),
    documentOf([createBlock("b1", BlockKind.PARAGRAPH)]),
  );
  assert.equal(countsOf(removed).removed, 2);
});

test("slash: registry search", () => {
  const registry = new SlashRegistry();
  assert.deepEqual(registry.categories(), [
    "advanced",
    "basic",
    "callouts",
    "lists",
  ]);
  assert.equal(
    registry.search("head")[0].command.id.startsWith("heading"),
    true,
  );
  assert.equal(registry.search("h2")[0].command.id, "heading-2");
  assert.ok(
    registry.search("todo").some((match) => match.command.id === "checklist"),
  );
  assert.ok(
    registry
      .search("", { category: "callouts" })
      .every((match) => match.command.category === "callouts"),
  );
  assert.equal(registry.search("", { limit: 2 }).length, 2);
  assert.equal(registry.search("zzzz").length, 0);
  assert.equal(registry.best("tabl")?.id, "table");
  assert.equal(registry.forKind(BlockKind.HEADING).length, 3);
  assert.equal(DEFAULT_SLASH_COMMANDS.length, 14);
  assert.throws(() => registry.search("", { limit: 0 }), SlashError);
});

test("slash: mutations and prefix scoring", () => {
  const registry = new SlashRegistry();
  assert.equal(registry.unregister("code"), true);
  assert.equal(registry.unregister("code"), false);
  assert.throws(
    () =>
      new SlashRegistry([DEFAULT_SLASH_COMMANDS[0], DEFAULT_SLASH_COMMANDS[0]]),
    SlashError,
  );
  assert.equal(normalizePrefix("  /HEAD "), "head");
  assert.ok(scoreTerm("heading", "head") > scoreTerm("heading", "ing"));
  assert.equal(scoreTerm("heading", ""), 0);
  assert.equal(matchCommand(DEFAULT_SLASH_COMMANDS[0], "zzz"), null);
});

test("slash: applies commands to blocks", () => {
  const registry = new SlashRegistry();
  const warning = registry.get("callout-warning");
  assert.ok(warning);
  const applied = applySlashCommand(
    createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("careful")] }),
    warning,
  );
  assert.equal(applied.kind, BlockKind.CALLOUT);
  assert.equal(applied.attributes.tone, "warning");
  assert.equal(applied.inlines.length, 1);
  assert.equal(commandAttributes(warning).tone, "warning");
  const heading = registry.get("heading-2");
  assert.ok(heading);
  assert.equal(commandAttributes(heading).level, 2);
});

test("snapshots: monotonic revisions and restore", () => {
  const store = new SnapshotStore();
  const first = store.record(doc(), "first");
  const second = store.record(doc());
  assert.equal(first.revision, 1);
  assert.equal(second.revision, 2);
  assert.equal(store.restore(1).blocks.length, 3);
  assert.equal(store.latest()?.revision, 2);
  assert.equal(store.first()?.revision, 1);
  assert.equal(store.size, 2);
  assert.throws(() => store.restore(9), SnapshotError);
  assert.equal(verifySnapshot(first), true);
  assert.equal(documentMatchesSnapshot(first.document, first), true);
});

test("snapshots: pruning never reuses revisions", () => {
  const store = new SnapshotStore([], 1);
  store.record(doc());
  store.record(doc());
  assert.deepEqual(store.revisions(), [2]);
  assert.equal(store.record(doc()).revision, 3);
  assert.deepEqual(store.prune(2), []);
  assert.throws(() => store.prune(0), SnapshotError);
});

test("snapshots: checksums detect tampering", () => {
  const snapshot = makeSnapshot(1, doc());
  assert.equal(verifySnapshot(snapshot), true);
  assert.equal(verifySnapshot({ ...snapshot, label: "tampered" }), false);
  assert.throws(
    () => new SnapshotStore([{ ...snapshot, label: "tampered" }]),
    SnapshotError,
  );
  assert.throws(() => makeSnapshot(0, doc()), SnapshotError);
  const exported = new SnapshotStore().export();
  assert.deepEqual(exported, []);
});

test("snapshots: export round-trip and diff", () => {
  const store = new SnapshotStore();
  store.record(doc(), "one");
  store.record(
    documentOf([
      createBlock("b1", BlockKind.PARAGRAPH, { inlines: [textToken("x")] }),
    ]),
  );
  const rebuilt = SnapshotStore.fromExport(store.export());
  assert.deepEqual(rebuilt.revisions(), [1, 2]);
  assert.equal(rebuilt.diff(1, 2).changes.length > 0, true);
  rebuilt.clear();
  assert.equal(rebuilt.size, 0);
});

test("keymap: history and snapshot shortcuts", () => {
  const context = {
    document: doc(),
    activeBlockId: "b1",
    slashOpen: false,
    slashIndex: 0,
  };
  assert.equal(
    keymapAction({ key: "z", ctrlKey: true }, context)?.type,
    "history/undo",
  );
  assert.equal(
    keymapAction({ key: "Z", metaKey: true, shiftKey: true }, context)?.type,
    "history/redo",
  );
  assert.equal(
    keymapAction({ key: "y", ctrlKey: true }, context)?.type,
    "history/redo",
  );
  assert.equal(
    keymapAction({ key: "s", ctrlKey: true }, context)?.type,
    "snapshot/save",
  );
  assert.equal(shortcutLabel({ type: "history/undo" }), "Ctrl+Z");
});

test("keymap: editing shortcuts", () => {
  const context = {
    document: doc(),
    activeBlockId: "b1",
    slashOpen: false,
    slashIndex: 0,
  };
  const enter = keymapAction({ key: "Enter" }, context);
  assert.equal(enter?.type, "operation/apply");
  assert.equal(keymapAction({ key: "Tab" }, context)?.type, "operation/apply");
  assert.equal(
    keymapAction({ key: "Tab", shiftKey: true }, context)?.type,
    "operation/apply",
  );
  assert.equal(
    keymapAction({ key: "ArrowUp", altKey: true }, context)?.type,
    "active/move",
  );
  assert.equal(
    keymapAction({ key: "ArrowDown", altKey: true }, context)?.type,
    "active/move",
  );
  assert.equal(keymapAction({ key: "/" }, context)?.type, "slash/open");
  assert.equal(keymapAction({ key: "Escape" }, context)?.type, "focus/toggle");
  assert.equal(keymapAction({ key: "a" }, context), null);
});

test("keymap: slash navigation", () => {
  const context = {
    document: doc(),
    activeBlockId: "b1",
    slashOpen: true,
    slashIndex: 0,
  };
  assert.deepEqual(keymapAction({ key: "ArrowDown" }, context), {
    type: "slash/move",
    delta: 1,
  });
  assert.deepEqual(keymapAction({ key: "ArrowUp" }, context), {
    type: "slash/move",
    delta: -1,
  });
  assert.equal(keymapAction({ key: "Enter" }, context)?.type, "slash/apply");
  assert.equal(keymapAction({ key: "Escape" }, context)?.type, "slash/close");
  assert.equal(keymapAction({ key: "Tab" }, context), null);
});

test("keymap: backspace merges empty blocks", () => {
  const document = doc();
  const empty = { ...document.blocks[1], inlines: [] };
  const withEmpty = {
    ...document,
    blocks: [document.blocks[0], empty, document.blocks[2]],
  };
  const context = {
    document: withEmpty,
    activeBlockId: "b2",
    slashOpen: false,
    slashIndex: 0,
  };
  const action = keymapAction({ key: "Backspace" }, context);
  assert.equal(action?.type, "operation/apply");
  assert.ok(isDestructive(action as never));
  const code = {
    ...withEmpty,
    blocks: [{ ...document.blocks[0], kind: BlockKind.CODE, literal: "" }],
  };
  assert.equal(
    keymapAction(
      { key: "Enter" },
      { ...context, document: code, activeBlockId: "b1" },
    ),
    null,
  );
});

test("state: operation history and undo/redo", () => {
  let state = initialEditorState();
  assert.equal(canUndo(state), false);
  state = editorReducer(state, {
    type: "operation/apply",
    operation: { kind: OperationKind.SET_TEXT, blockId: "b1", text: "hello" },
  });
  assert.equal(canUndo(state), true);
  assert.equal(state.document.blocks[0].inlines.length, 1);
  state = editorReducer(state, { type: "history/undo" });
  assert.equal(state.document.blocks[0].inlines.length, 0);
  assert.equal(canRedo(state), true);
  state = editorReducer(state, { type: "history/redo" });
  assert.equal(state.document.blocks[0].inlines.length, 1);
});

test("state: navigation, focus and slash menu", () => {
  let state = initialEditorState(doc());
  state = editorReducer(state, { type: "active/move", delta: 1 });
  assert.equal(state.activeBlockId, "b2");
  state = editorReducer(state, { type: "focus/toggle" });
  assert.equal(state.focusMode, true);
  state = editorReducer(state, { type: "slash/open" });
  assert.equal(state.slashOpen, true);
  state = editorReducer(state, { type: "slash/query", query: "head" });
  assert.equal(state.slashIndex, 0);
  assert.ok(slashMatches("head").length > 0);
  assert.equal(activeSlashMatch(state)?.command.id.startsWith("heading"), true);
  state = editorReducer(state, { type: "slash/move", delta: 1 });
  assert.equal(state.slashIndex, 1);
  state = editorReducer(state, { type: "slash/close" });
  assert.equal(state.slashOpen, false);
});

test("state: slash apply transforms the active block", () => {
  let state = initialEditorState();
  state = editorReducer(state, { type: "slash/open" });
  state = editorReducer(state, { type: "slash/query", query: "h2" });
  state = editorReducer(state, { type: "slash/apply" });
  assert.equal(state.slashOpen, false);
  assert.equal(state.document.blocks[0].kind, BlockKind.HEADING);
  assert.equal(state.document.blocks[0].attributes.level, 2);
  assert.equal(state.undo.length, 1);
});

test("state: snapshots save, restore and diff", () => {
  let state = initialEditorState(doc());
  state = editorReducer(state, { type: "snapshot/save", label: "one" });
  assert.equal(state.snapshots.length, 1);
  assert.equal(documentIsSaved(state), true);
  const savedDocument = state.document;
  state = editorReducer(state, {
    type: "operation/apply",
    operation: { kind: OperationKind.DELETE, blockId: "b1" },
  });
  assert.equal(documentIsSaved(state), false);
  state = editorReducer(state, { type: "diff/toggle" });
  assert.equal(state.diffMode, true);
  assert.ok(state.diff.changes.length > 0);
  state = editorReducer(state, { type: "snapshot/save" });
  assert.equal(state.snapshots.length, 2);
  state = editorReducer(state, { type: "snapshot/restore", revision: 1 });
  assert.deepEqual(
    state.document.blocks.map((block) => block.id),
    savedDocument.blocks.map((block) => block.id),
  );
  state = editorReducer(state, { type: "snapshot/restore", revision: 99 });
  assert.equal(state.status, "missing r99");
});

test("state: reset and status", () => {
  let state = initialEditorState();
  state = editorReducer(state, { type: "status/set", status: "working" });
  assert.equal(state.status, "working");
  state = editorReducer(state, { type: "state/reset", document: doc() });
  assert.equal(state.document.blocks.length, 3);
  assert.equal(state.undo.length, 0);
});

test("api: routes and envelopes", async () => {
  const service = new LocalEditorService(doc());
  const client = new EditorClient({ service });
  const state = await client.state();
  assert.equal(state.meta.requestId, "req-000001");
  assert.equal(state.meta.version, "6.0");
  assert.equal(state.data.revision, 0);
  assert.deepEqual(
    Object.values(ROUTE).every((route) => route in ROUTE_SUMMARIES),
    true,
  );
  const second = await client.state();
  assert.equal(second.meta.requestId, "req-000002");
  assert.equal(client.requestCount(), 2);
  assert.equal(client.lastRequest()?.route, ROUTE.STATE);
});

test("api: apply, undo and redo", async () => {
  const service = new LocalEditorService(doc());
  const client = new EditorClient({ service });
  const applied = await client.apply({
    kind: OperationKind.DELETE,
    blockId: "b1",
  });
  assert.equal(applied.data.changed, true);
  assert.equal(service.documentState().blocks.length, 2);
  await assert.rejects(
    client.apply({ kind: OperationKind.DELETE, blockId: "zz" }),
    (error: unknown) =>
      error instanceof EditorClientError && error.code === "invalid_operation",
  );
  await client.undo();
  assert.equal(service.documentState().blocks.length, 3);
  await client.redo();
  assert.equal(service.documentState().blocks.length, 2);
  await assert.rejects(
    client.redo(),
    (error: unknown) =>
      error instanceof EditorClientError && error.code === "empty_history",
  );
});

test("api: autosave, restore and diff", async () => {
  const service = new LocalEditorService(doc());
  const client = new EditorClient({ service });
  const saved = await client.autosave("one");
  assert.equal(saved.data.changed, true);
  const again = await client.autosave();
  assert.equal(again.data.changed, false);
  await client.apply({ kind: OperationKind.DELETE, blockId: "b1" });
  await client.autosave();
  const diff = await client.diff({ since: 1 });
  assert.equal((diff.data.counts as Record<string, number>).removed, 1);
  await client.restore(1);
  assert.equal(service.documentState().blocks.length, 3);
  const snapshots = await client.snapshots();
  assert.equal(snapshots.data.length, 2);
});

test("api: parse, render, slash, validate and health", async () => {
  const service = new LocalEditorService(defaultDocument());
  const client = new EditorClient({ service });
  const parsed = await client.parse("# Title\n\nbody", "T");
  assert.equal(parsed.data.title, "T");
  assert.equal(parsed.data.blocks[0].kind, BlockKind.HEADING);
  const rendered = await client.render(parsed.data);
  assert.equal(rendered.data.markdown, "# Title\n\nbody");
  const slash = await client.slash("head");
  const matches = slash.data.matches as { command: { id: string } }[];
  assert.equal(matches[0].command.id.startsWith("heading"), true);
  const validated = await client.validate();
  assert.equal(validated.data.ok, true);
  const health = await client.health();
  assert.equal(health.data.blocks, 1);
  assert.equal(health.data.valid, true);
});

test("api: failures carry codes and statuses", async () => {
  const client = new EditorClient();
  await assert.rejects(client.call("editor.nope"), (error: unknown) => {
    return error instanceof EditorClientError && error.status === 404;
  });
  await assert.rejects(
    client.call(ROUTE.PARSE, { markdown: 5 }),
    (error: unknown) => {
      return (
        error instanceof EditorClientError && error.code === "invalid_request"
      );
    },
  );
  await assert.rejects(client.restore(9), (error: unknown) => {
    return error instanceof EditorClientError && error.code === "editor_error";
  });
});
