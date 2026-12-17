import assert from "node:assert/strict";
import test from "node:test";

import {
  Alignment,
  CompletionKind,
  DispatchStatus,
  FlagType,
  OutputFormat,
  TokenKind,
  apiErrorFromReply,
  apiMetaFromWire,
  apiReplyFromWire,
  canonicalJson,
  clampLimit,
  commandSearchText,
  commandSpecFromWire,
  completionFromWire,
  dispatchResultFromWire,
  flagLabel,
  flagTypeLabel,
  formatIssue,
  helpPageFromWire,
  invocationFromWire,
  isOutputFormat,
  isRecord,
  macroDefinitionFromWire,
  parseFlagType,
  parseResultFromWire,
  readBoolean,
  readNumber,
  readString,
  readStringArray,
  renderFlagValue,
  titleCase,
  truncateText,
  usageLine,
  validationIssueFromWire,
  type ApiReply,
  type CommandSpec,
} from "../src/features/v6-automation-cli/types";
import {
  MAX_ARGV,
  TokenizeError,
  commandText,
  quoteWord,
  renderArgv,
  splitCommands,
  tokenize,
  tokenizeCommands,
} from "../src/features/v6-automation-cli/tokenize";
import {
  ParseCode,
  buildInvocation,
  parseArgv,
  parseScript,
  parseTokens,
  resolveCommand,
} from "../src/features/v6-automation-cli/parse";
import {
  formatCsv,
  formatJson,
  formatKeyValues,
  formatMarkdown,
  formatOutput,
  formatPlain,
  formatTable,
  displayWidth,
  normalizeRows,
  pad,
  renderCell,
  truncate,
} from "../src/features/v6-automation-cli/format";
import {
  commandHelpPage,
  flagDetail,
  flagDisplay,
  overviewHelpPage,
  positionalDisplay,
  renderCommandHelp,
  renderOverview,
  wrapText,
} from "../src/features/v6-automation-cli/help";
import {
  INITIAL_BROWSER_STATE,
  categoriesOf,
  commandBrowserReducer,
  effectiveSelection,
  filterCommands,
  moveSelection,
  previewRows,
  scoreCommand,
  selectedCommand,
} from "../src/features/v6-automation-cli/state";
import {
  AUTOMATION_ROUTES,
  AutomationApiError,
  AutomationClient,
  staticTransport,
  type Transport,
} from "../src/features/v6-automation-cli/api";

const NOTE_WIRE: Record<string, unknown> = {
  name: "note.create",
  summary: "Create a note",
  category: "notes",
  aliases: ["nc"],
  positionals: [
    {
      name: "title",
      summary: "Note title",
      required: true,
      variadic: false,
      type: "string",
      choices: [],
      default: "",
    },
  ],
  flags: [
    {
      name: "tag",
      type: "string",
      short: "t",
      summary: "Tag to attach",
      required: false,
      default: null,
      choices: [],
      repeatable: true,
      metavar: "",
      hidden: false,
    },
    {
      name: "format",
      type: "choice",
      short: "f",
      summary: "Output format",
      required: false,
      default: "table",
      choices: ["json", "table"],
      repeatable: false,
      metavar: "",
      hidden: false,
    },
    {
      name: "verbose",
      type: "boolean",
      short: "v",
      summary: "Verbose output",
      required: false,
      default: false,
      choices: [],
      repeatable: false,
      metavar: "",
      hidden: false,
    },
  ],
  examples: [{ argv: "note.create Hello", summary: "Create one" }],
  hidden: false,
  usage: "",
};

const EXPORT_WIRE: Record<string, unknown> = {
  name: "export",
  summary: "Export data",
  category: "output",
  aliases: [],
  positionals: [],
  flags: [
    {
      name: "format",
      type: "choice",
      short: "f",
      summary: "Output format",
      required: false,
      default: "table",
      choices: ["csv", "json", "table"],
      repeatable: false,
      metavar: "",
      hidden: false,
    },
    {
      name: "limit",
      type: "integer",
      short: "n",
      summary: "Row limit",
      required: false,
      default: 20,
      choices: [],
      repeatable: false,
      metavar: "",
      hidden: false,
    },
  ],
  examples: [],
  hidden: false,
  usage: "",
};

const HIDDEN_WIRE: Record<string, unknown> = {
  name: "internal.debug",
  summary: "Debug",
  category: "internal",
  hidden: true,
};

function specs(): readonly CommandSpec[] {
  return [
    commandSpecFromWire(NOTE_WIRE),
    commandSpecFromWire(EXPORT_WIRE),
    commandSpecFromWire(HIDDEN_WIRE),
  ];
}

function noteSpec(): CommandSpec {
  return commandSpecFromWire(NOTE_WIRE);
}

function errorReply(code: string, message: string, status = 400): ApiReply {
  return {
    status,
    body: {
      error: {
        code,
        message,
        details: {},
        issues: [{ code, message, path: "argv" }],
      },
      meta: { request_id: "req-000001", version: "6.0" },
    },
  };
}

test("types: record guards and readers", () => {
  assert.equal(isRecord({}), true);
  assert.equal(isRecord([]), false);
  assert.equal(isRecord(null), false);
  const record = {
    text: "x",
    flag: true,
    count: 3,
    list: ["a", 2, "b"],
    missing: undefined,
  };
  assert.equal(readString(record, "text"), "x");
  assert.equal(readString(record, "missing", "fallback"), "fallback");
  assert.equal(readBoolean(record, "flag"), true);
  assert.equal(readBoolean(record, "missing", false), false);
  assert.equal(readNumber(record, "count"), 3);
  assert.equal(readNumber(record, "missing", 7), 7);
  assert.deepEqual(readStringArray(record, "list"), ["a", "b"]);
  assert.deepEqual(readStringArray(record, "missing"), []);
});

test("types: enum parsing", () => {
  assert.equal(parseFlagType("choice"), FlagType.CHOICE);
  assert.equal(parseFlagType("nope"), FlagType.STRING);
  assert.equal(isOutputFormat("json"), true);
  assert.equal(isOutputFormat("yaml"), false);
  assert.equal(CompletionKind.FLAG, "flag");
  assert.equal(DispatchStatus.ERROR, "error");
  assert.equal(Alignment.CENTER, "center");
  assert.equal(TokenKind.SEPARATOR, "separator");
});

test("types: wire decoding defaults", () => {
  const issue = validationIssueFromWire({ code: "bad" });
  assert.equal(issue.message, "Invalid value");
  assert.equal(issue.path, "");
  const spec = commandSpecFromWire({});
  assert.equal(spec.category, "general");
  assert.equal(spec.flags.length, 0);
  assert.equal(invocationFromWire(null), null);
  const invocation = invocationFromWire({ command: "note.list" });
  assert.equal(invocation?.command, "note.list");
  assert.deepEqual(invocation?.positionals, []);
  const meta = apiMetaFromWire({ request_id: "req-1" });
  assert.equal(meta.requestId, "req-1");
  assert.equal(meta.version, "6.0");
  assert.equal(meta.page, 1);
  const reply = apiReplyFromWire({ status: 200, body: { data: 1 } });
  assert.equal(reply.status, 200);
  assert.equal(reply.body["data"], 1);
});

test("types: command spec decodes usage when absent", () => {
  const spec = noteSpec();
  assert.equal(spec.name, "note.create");
  assert.equal(spec.aliases[0], "nc");
  assert.equal(spec.flags.length, 3);
  assert.equal(spec.positionals.length, 1);
  assert.equal(spec.examples.length, 1);
  assert.equal(spec.usage, "redscribe note.create [options] <TITLE>");
});

test("types: parse and dispatch decoders", () => {
  const parsed = parseResultFromWire({
    ok: true,
    invocation: {
      command: "note.create",
      positionals: ["T"],
      flags: { tag: "a" },
    },
    issues: [],
    tokens: [{ kind: "word", value: "T", position: 2 }],
  });
  assert.equal(parsed.ok, true);
  assert.equal(parsed.invocation?.positionals[0], "T");
  assert.equal(parsed.tokens[0].position, 2);
  const failed = dispatchResultFromWire({
    sequence: 2,
    command: "note.show",
    status: "error",
    dry_run: true,
    ok: false,
    payload: { id: "x" },
    issues: [{ code: "not_found", message: "missing" }],
  });
  assert.equal(failed.status, DispatchStatus.ERROR);
  assert.equal(failed.dryRun, true);
  assert.equal(failed.issues[0].code, "not_found");
  const completion = completionFromWire({ kind: "flag", value: "--tag" });
  assert.equal(completion.kind, CompletionKind.FLAG);
  const macro = macroDefinitionFromWire({
    name: "m",
    summary: "M",
    steps: ["note.list"],
    variables: [{ name: "x", default: "1" }],
  });
  assert.equal(macro.variables[0].default, "1");
  const page = helpPageFromWire({
    title: "T",
    sections: [{ title: "S", lines: ["l"] }],
  });
  assert.equal(page.sections[0].lines[0], "l");
});

test("types: api error decoding", () => {
  const reply = errorReply("invalid_request", "Bad request");
  const error = apiErrorFromReply(reply);
  assert.equal(error?.code, "invalid_request");
  assert.equal(error?.issues[0].code, "invalid_request");
  assert.equal(apiErrorFromReply({ status: 200, body: {} }), null);
});

test("types: canonical JSON sorts keys", () => {
  assert.equal(canonicalJson({ b: 1, a: [2, 3] }), '{"a":[2,3],"b":1}');
  assert.equal(canonicalJson([1, "two", null]), '[1,"two",null]');
  assert.equal(
    canonicalJson({ nested: { z: true, a: false } }),
    '{"nested":{"a":false,"z":true}}',
  );
  assert.equal(canonicalJson("x"), '"x"');
});

test("types: display helpers", () => {
  assert.equal(
    usageLine(noteSpec()),
    "redscribe note.create [options] <TITLE>",
  );
  assert.equal(
    usageLine(commandSpecFromWire(EXPORT_WIRE), "rs"),
    "rs export [options]",
  );
  assert.equal(flagLabel(noteSpec().flags[0]), "-t, --tag STRING");
  assert.equal(flagLabel(noteSpec().flags[2]), "-v, --verbose");
  assert.equal(flagTypeLabel(noteSpec().flags[1]), "json|table");
  assert.equal(renderFlagValue(["a", "b"]), "a, b");
  assert.equal(renderFlagValue(true), "true");
  assert.equal(renderFlagValue(null), "");
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 0), "");
  assert.equal(clampLimit(50, 1, 10, 5), 10);
  assert.equal(clampLimit("x", 1, 10, 5), 5);
  assert.equal(titleCase("note_create-v6"), "Note Create V6");
  assert.match(
    commandSearchText(noteSpec()),
    /note\.create nc create a note notes/,
  );
  assert.equal(
    formatIssue({ code: "bad", message: "Broke", path: "a.b" }),
    "bad: Broke (a.b)",
  );
  assert.equal(
    formatIssue({ code: "bad", message: "Broke", path: "" }),
    "bad: Broke",
  );
});

test("tokenize: words, quotes, escapes and comments", () => {
  const values = (text: string) =>
    tokenize(text)
      .filter((token) => token.kind === TokenKind.WORD)
      .map((token) => token.value);
  assert.deepEqual(values("note.create hello world"), [
    "note.create",
    "hello",
    "world",
  ]);
  assert.deepEqual(values("  a\t b\r c "), ["a", "b", "c"]);
  assert.deepEqual(values("'hello world'"), ["hello world"]);
  assert.deepEqual(values('"a\\nb"'), ["a\nb"]);
  assert.deepEqual(values('"quote \\" inner"'), ['quote " inner']);
  assert.deepEqual(values('"unknown \\q"'), ["unknown \\q"]);
  assert.deepEqual(values("a\\ b"), ["a b"]);
  assert.deepEqual(values("pre'mid'\"post\""), ["premidpost"]);
  assert.deepEqual(values('""'), [""]);
  assert.deepEqual(values("tag#1"), ["tag#1"]);
  assert.deepEqual(values("note.list # comment\nnote.show x"), [
    "note.list",
    "note.show",
    "x",
  ]);
  const token = tokenize("'hi'")[0];
  assert.equal(token.quoted, true);
  assert.equal(token.raw, "'hi'");
});

test("tokenize: positions and separators", () => {
  const tokens = tokenize("ab  cd;e\nf");
  assert.deepEqual(
    tokens.map((token) => [token.kind, token.value, token.position]),
    [
      [TokenKind.WORD, "ab", 0],
      [TokenKind.WORD, "cd", 4],
      [TokenKind.SEPARATOR, ";", 6],
      [TokenKind.WORD, "e", 7],
      [TokenKind.SEPARATOR, "\n", 8],
      [TokenKind.WORD, "f", 9],
    ],
  );
});

test("tokenize: errors carry codes and positions", () => {
  assert.throws(
    () => tokenize("echo 'oops"),
    (error: unknown) =>
      error instanceof TokenizeError &&
      error.code === "unterminated_quote" &&
      error.position === 5 &&
      error.issue.path === "argv.5",
  );
  assert.throws(() => tokenize('echo "oops'), TokenizeError);
  assert.throws(() => tokenize("echo \\"), TokenizeError);
  assert.throws(() => tokenize("x".repeat(MAX_ARGV + 1)), TokenizeError);
  assert.throws(() => tokenize("a b c", { maxTokens: 2 }), TokenizeError);
  assert.throws(() => tokenize("a", { maxTokens: 0 }), RangeError);
});

test("tokenize: splitting and rendering", () => {
  const groups = tokenizeCommands("a b; c\n\nd");
  assert.deepEqual(
    groups.map((group) => group.map((token) => token.value)),
    [["a", "b"], ["c"], ["d"]],
  );
  assert.deepEqual(splitCommands(tokenize(";;")), []);
  assert.equal(quoteWord("plain"), "plain");
  assert.equal(quoteWord(""), '""');
  assert.equal(quoteWord("a b"), '"a b"');
  assert.equal(
    renderArgv(["note.create", "hello world"]),
    'note.create "hello world"',
  );
  const roundTrip = ["a b", 'q"q', "", "line\nbreak"];
  const reparsed = tokenize(renderArgv(roundTrip))
    .filter((token) => token.kind === TokenKind.WORD)
    .map((token) => token.value);
  assert.deepEqual(reparsed, roundTrip);
  assert.equal(
    commandText(tokenize("note.show 'note one'")),
    'note.show "note one"',
  );
});

test("parse: resolves names and aliases", () => {
  assert.equal(resolveCommand(specs(), "note.create")?.name, "note.create");
  assert.equal(resolveCommand(specs(), "NC")?.name, "note.create");
  assert.equal(resolveCommand(specs(), "ghost"), null);
});

test("parse: flags, defaults and repeats", () => {
  const result = parseArgv(
    "note.create Hello --tag a -t b --format json -v",
    specs(),
  );
  assert.equal(result.ok, true);
  const invocation = result.invocation;
  assert.ok(invocation);
  assert.equal(invocation.command, "note.create");
  assert.deepEqual(invocation.positionals, ["Hello"]);
  assert.deepEqual(invocation.flags["tag"], ["a", "b"]);
  assert.equal(invocation.flags["format"], "json");
  assert.equal(invocation.flags["verbose"], true);
  assert.equal(
    invocation.source,
    "note.create Hello --tag a -t b --format json -v",
  );
});

test("parse: defaults are filled", () => {
  const result = parseArgv("export", specs());
  assert.equal(result.ok, true);
  assert.equal(result.invocation?.flags["format"], "table");
  assert.equal(result.invocation?.flags["limit"], 20);
});

test("parse: inline values and short clusters", () => {
  const inline = parseArgv("note.create T --format=json", specs());
  assert.equal(inline.invocation?.flags["format"], "json");
  const cluster = parseArgv("note.create T -vt x", specs());
  assert.equal(cluster.invocation?.flags["verbose"], true);
  assert.equal(cluster.invocation?.flags["tag"], "x");
  const attached = parseArgv("note.create T -tb", specs());
  assert.equal(attached.invocation?.flags["tag"], "b");
  const booleanInline = parseArgv("note.create T --verbose=false", specs());
  assert.equal(booleanInline.invocation?.flags["verbose"], false);
});

test("parse: boolean negation", () => {
  const result = parseArgv("note.create T --no-verbose", specs());
  assert.equal(result.invocation?.flags["verbose"], false);
  const invalid = parseArgv("note.create T --no-verbose=true", specs());
  assert.deepEqual(
    invalid.issues.map((entry) => entry.code),
    ["invalid_flag_value"],
  );
});

test("parse: double dash ends flags", () => {
  const result = parseArgv("note.create -- --tag", specs());
  assert.equal(result.ok, true);
  assert.deepEqual(result.invocation?.positionals, ["--tag"]);
  assert.equal(result.invocation?.flags["tag"], undefined);
});

test("parse: structured errors", () => {
  const codes = (text: string) =>
    parseArgv(text, specs()).issues.map((entry) => entry.code);
  assert.deepEqual(codes(""), [ParseCode.EMPTY]);
  assert.deepEqual(codes("ghost"), [ParseCode.UNKNOWN_COMMAND]);
  assert.deepEqual(codes("note.create"), [ParseCode.MISSING_POSITIONAL]);
  assert.deepEqual(codes("note.create a b"), [ParseCode.UNEXPECTED_POSITIONAL]);
  assert.deepEqual(codes("note.create T --nope"), [ParseCode.UNKNOWN_FLAG]);
  assert.deepEqual(codes("note.create T -z"), [ParseCode.UNKNOWN_FLAG]);
  assert.deepEqual(codes("note.create T --tag"), [
    ParseCode.MISSING_FLAG_VALUE,
  ]);
  assert.deepEqual(codes("note.create T --tag --verbose"), [
    ParseCode.MISSING_FLAG_VALUE,
  ]);
  assert.deepEqual(codes("note.create T --format yaml"), [
    ParseCode.INVALID_CHOICE,
  ]);
  assert.deepEqual(codes("export --limit many"), [
    ParseCode.INVALID_FLAG_VALUE,
  ]);
  assert.deepEqual(codes("note.create T --format json --format table"), [
    ParseCode.DUPLICATE_FLAG,
  ]);
  const failed = parseArgv("ghost", specs());
  assert.equal(failed.invocation, null);
  assert.equal(failed.ok, false);
});

test("parse: tokenizer failures become issues", () => {
  const result = parseArgv("note.create 'oops", specs());
  assert.deepEqual(
    result.issues.map((entry) => entry.code),
    ["unterminated_quote"],
  );
  assert.deepEqual(result.tokens, []);
});

test("parse: scripts", () => {
  const results = parseScript("note.create A; export\nghost", specs());
  assert.equal(results.length, 3);
  assert.equal(results[0].ok, true);
  assert.equal(results[1].ok, true);
  assert.equal(results[2].ok, false);
  const broken = parseScript("'oops", specs());
  assert.equal(broken.length, 1);
  assert.equal(broken[0].ok, false);
});

test("parse: tokens directly", () => {
  const tokens = tokenize("note.create Hello; export");
  const result = parseTokens(tokens, specs());
  assert.equal(result.ok, true);
  assert.equal(result.tokens.length, 2);
});

test("parse: buildInvocation", () => {
  const invocation = buildInvocation(noteSpec(), ["T"], { tag: ["a", "b"] });
  assert.deepEqual(invocation.positionals, ["T"]);
  assert.deepEqual(invocation.flags["tag"], ["a", "b"]);
  assert.equal(invocation.flags["format"], "table");
  assert.throws(
    () => buildInvocation(noteSpec(), [], { nope: 1 }),
    /Unknown flag/,
  );
  assert.throws(() => buildInvocation(noteSpec(), []), /at least/);
  assert.throws(() => buildInvocation(noteSpec(), ["a", "b"]), /at most/);
  assert.throws(
    () => buildInvocation(noteSpec(), ["T"], { format: ["json", "table"] }),
    /not repeatable/,
  );
});

test("format: unicode widths", () => {
  assert.equal(displayWidth("hello"), 5);
  assert.equal(displayWidth("你好"), 4);
  assert.equal(displayWidth("e\u0301"), 1);
  assert.equal(displayWidth(""), 0);
});

test("format: truncate and pad", () => {
  assert.equal(truncate("abcde", 5), "abcde");
  assert.equal(truncate("abcdef", 4), "abc…");
  assert.equal(truncate("abc", 0), "");
  assert.equal(truncate("你好世", 4), "你…");
  assert.equal(pad("ab", 4), "ab  ");
  assert.equal(pad("ab", 4, Alignment.RIGHT), "  ab");
  assert.equal(pad("ab", 5, Alignment.CENTER), " ab  ");
  assert.equal(pad("abcd", 2), "abcd");
});

test("format: renderCell", () => {
  assert.equal(renderCell(null), "");
  assert.equal(renderCell(true), "true");
  assert.equal(renderCell(3), "3");
  assert.equal(renderCell("x"), "x");
});

test("format: table alignment and truncation", () => {
  const text = formatTable(
    ["id", "title"],
    [
      ["note-0001", "First"],
      ["note-0002", "Second"],
    ],
  );
  const lines = text.split("\n");
  assert.equal(lines.length, 4);
  assert.ok(lines[1].startsWith("-"));
  assert.equal(lines[2].indexOf("First"), lines[3].indexOf("Second"));
  const right = formatTable(["n"], [["1"], ["100"]], {
    align: [Alignment.RIGHT],
  });
  assert.deepEqual(right.split("\n"), ["  n", "---", "  1", "100"]);
  const capped = formatTable(["t"], [["abcdefgh"]], { maxWidth: 4 });
  assert.ok(capped.includes("…"));
  assert.equal(formatTable(["a"], []), "a");
});

test("format: normalizeRows validation", () => {
  assert.deepEqual(normalizeRows(["a"], [["x"]]), {
    headers: ["a"],
    rows: [["x"]],
  });
  assert.deepEqual(normalizeRows(["a"], [{ a: "x" }]).rows, [["x"]]);
  assert.throws(() => normalizeRows([], []), /At least one column/);
  assert.throws(() => normalizeRows(["a", "a"], []), /unique/);
  assert.throws(() => normalizeRows(["a", "b"], [["x"]]), /cells for/);
  assert.throws(() => normalizeRows(["a"], [{ b: 1 }]), /unknown columns/);
});

test("format: csv quoting", () => {
  assert.equal(formatCsv(["a", "b"], [["1", "2"]]), "a,b\n1,2");
  const quoted = formatCsv(["a"], [["x,y"], ['say "hi"'], [" padded "]]);
  assert.deepEqual(quoted.split("\n"), [
    "a",
    '"x,y"',
    '"say ""hi"""',
    '" padded "',
  ]);
  assert.equal(formatCsv(["a", "b"], [["1", "2"]], ";"), "a;b\n1;2");
  assert.throws(() => formatCsv(["a"], [], ""), /Delimiter/);
});

test("format: markdown escaping", () => {
  const text = formatMarkdown(
    ["a"],
    [["x|y"], ["back\\slash"], ["multi\nline"]],
  );
  assert.ok(text.includes("x\\|y"));
  assert.ok(text.includes("back\\\\slash"));
  assert.ok(text.includes("multi<br>line"));
  assert.ok(text.startsWith("| a |\n| --- |"));
});

test("format: json canonical", () => {
  assert.equal(formatJson(["b", "a"], [["2", "1"]]), '[{"a":"1","b":"2"}]');
  assert.equal(formatJson(["a"], []), "[]");
});

test("format: plain", () => {
  assert.equal(
    formatPlain(["a"], [["plain"], ["with space"], ["x=y"], [""]]),
    ["a=plain", 'a="with space"', 'a="x=y"', 'a=""'].join("\n"),
  );
});

test("format: dispatch", () => {
  for (const entry of Object.values(OutputFormat)) {
    assert.ok(formatOutput(["a"], [["x"]], entry).length > 0);
  }
  assert.throws(() => formatOutput(["a"], [], "yaml"), /Unknown output format/);
  assert.equal(
    formatOutput(["n"], [["100"]], OutputFormat.TABLE, {
      align: [Alignment.RIGHT],
    }).split("\n")[2],
    "100",
  );
  assert.equal(formatKeyValues({ b: 2, a: "x" }), "a  x\nb  2");
});

test("help: wrapping and displays", () => {
  assert.deepEqual(wrapText("the quick brown fox", 9), [
    "the quick",
    "brown fox",
  ]);
  assert.deepEqual(wrapText("abcdefghij", 4), ["abcd", "efgh", "ij"]);
  assert.deepEqual(wrapText("", 10), []);
  assert.throws(() => wrapText("x", 0), /positive/);
  assert.equal(flagDisplay(noteSpec().flags[0]), "-t, --tag STRING");
  assert.equal(flagDisplay(noteSpec().flags[2]), "-v, --verbose");
  assert.match(flagDetail(noteSpec().flags[1]), /default: "table"/);
  assert.equal(flagDetail(noteSpec().flags[0]), " (repeatable)");
  assert.equal(positionalDisplay(noteSpec().positionals[0]), "TITLE");
});

test("help: command pages", () => {
  const page = commandHelpPage(noteSpec());
  assert.equal(page.title, "note.create - Create a note");
  assert.deepEqual(
    page.sections.map((section) => section.title),
    ["Arguments:", "Options:", "Aliases:", "Examples:"],
  );
  const options = page.sections.find((section) => section.title === "Options:");
  assert.ok(options?.lines.some((line) => line.includes("--format")));
  const text = renderCommandHelp(noteSpec());
  assert.ok(text.includes("Usage: redscribe note.create"));
  assert.ok(text.includes("  nc"));
  assert.throws(() => renderCommandHelp(noteSpec(), "redscribe", 10), /width/);
});

test("help: overview grouping", () => {
  const page = overviewHelpPage(specs());
  assert.deepEqual(
    page.sections.map((section) => section.title),
    ["Notes:", "Output:"],
  );
  const text = renderOverview(specs());
  assert.ok(text.includes("automation command reference"));
  assert.ok(text.includes("(aliases: nc)"));
  assert.ok(!text.includes("internal.debug"));
});

test("state: reducer transitions", () => {
  let state = INITIAL_BROWSER_STATE;
  state = commandBrowserReducer(state, { type: "query/set", query: "note" });
  assert.equal(state.query, "note");
  assert.equal(state.selected, "");
  state = commandBrowserReducer(state, { type: "select", name: "note.create" });
  assert.equal(state.selected, "note.create");
  state = commandBrowserReducer(state, {
    type: "category/set",
    category: "notes",
  });
  assert.equal(state.category, "notes");
  assert.equal(state.selected, "");
  state = commandBrowserReducer(state, {
    type: "format/set",
    format: OutputFormat.JSON,
  });
  assert.equal(state.format, OutputFormat.JSON);
  state = commandBrowserReducer(state, {
    type: "preview/set",
    argv: "note.list",
  });
  assert.equal(state.previewArgv, "note.list");
  assert.deepEqual(
    commandBrowserReducer(state, { type: "state/reset" }),
    INITIAL_BROWSER_STATE,
  );
});

test("state: scoring and filtering", () => {
  const [note, exportSpec, hidden] = specs();
  assert.equal(scoreCommand(note, ""), 1);
  assert.equal(scoreCommand(note, "note.create"), 100);
  assert.equal(scoreCommand(note, "note"), 80);
  assert.equal(scoreCommand(note, "nc"), 70);
  assert.equal(scoreCommand(note, "create"), 60);
  assert.equal(scoreCommand(note, "notes"), 40);
  assert.equal(scoreCommand(note, "zzz"), 0);
  assert.deepEqual(
    filterCommands(specs(), "note").map((entry) => entry.name),
    ["note.create"],
  );
  assert.deepEqual(
    filterCommands(specs(), "", "output").map((entry) => entry.name),
    ["export"],
  );
  assert.deepEqual(filterCommands(specs(), "debug"), []);
  assert.deepEqual(categoriesOf(specs()), ["notes", "output"]);
  assert.equal(selectedCommand(specs(), "export")?.name, "export");
  assert.equal(selectedCommand(specs(), "ghost"), null);
  assert.equal(effectiveSelection(specs(), "ghost")?.name, "note.create");
  assert.equal(effectiveSelection([], "ghost"), null);
  const visible = filterCommands(specs(), "");
  assert.equal(moveSelection(visible, "", 1), "export");
  assert.equal(moveSelection(visible, "export", 1), "note.create");
  assert.equal(moveSelection(visible, "note.create", 1), "note.create");
  assert.equal(moveSelection(visible, "note.create", -1), "export");
  assert.equal(moveSelection([], "x", 1), "");
  assert.equal(hidden.hidden, true);
});

test("state: preview rows", () => {
  const parsed = parseArgv("note.create Hello --tag a", specs());
  assert.ok(parsed.invocation);
  const rows = previewRows(parsed.invocation);
  assert.deepEqual(rows[0], ["command", "note.create"]);
  assert.deepEqual(rows[1], ["source", "note.create Hello --tag a"]);
  assert.deepEqual(rows[2], ["argument 1", "Hello"]);
  assert.deepEqual(rows[3], ["tag", "a"]);
  assert.deepEqual(rows[4], ["format", "table"]);
});

test("api: client decodes successful replies", async () => {
  const transport = staticTransport({
    [AUTOMATION_ROUTES.commandsList]: () => ({
      items: [NOTE_WIRE],
      page: 1,
      per_page: 20,
      total: 1,
    }),
    [AUTOMATION_ROUTES.commandsGet]: () => NOTE_WIRE,
    [AUTOMATION_ROUTES.parse]: () => ({
      ok: true,
      invocation: { command: "note.create", positionals: ["T"], flags: {} },
      issues: [],
      tokens: [],
    }),
    [AUTOMATION_ROUTES.complete]: () => ({
      suggestions: [{ kind: "flag", value: "--tag" }],
    }),
    [AUTOMATION_ROUTES.help]: () => ({
      title: "note.create",
      usage: "redscribe note.create",
      sections: [],
    }),
    [AUTOMATION_ROUTES.format]: () => ({ text: "a\n1" }),
    [AUTOMATION_ROUTES.dispatch]: () => ({
      sequence: 1,
      command: "note.list",
      status: "ok",
      dry_run: true,
      ok: true,
      payload: {},
      issues: [],
    }),
    [AUTOMATION_ROUTES.macroList]: () => ({
      macros: [{ name: "m", summary: "M", steps: ["note.list"] }],
    }),
    [AUTOMATION_ROUTES.validate]: () => ({ ok: true }),
    [AUTOMATION_ROUTES.commandsSearch]: () => ({
      matches: [{ name: "note.create", summary: "Create", score: 90 }],
    }),
  });
  const client = new AutomationClient(transport);
  const page = await client.listCommands({ query: "note", perPage: 5 });
  assert.equal(page.total, 1);
  assert.equal(page.items[0].name, "note.create");
  assert.equal(
    (await client.getCommand("note.create")).summary,
    "Create a note",
  );
  assert.equal((await client.parse("note.create T")).ok, true);
  assert.equal((await client.complete("--t"))[0].value, "--tag");
  assert.equal((await client.help("note.create")).title, "note.create");
  assert.equal(await client.format(["a"], [["1"]]), "a\n1");
  assert.equal((await client.dispatch("note.list")).ok, true);
  assert.equal((await client.listMacros())[0].name, "m");
  assert.equal(await client.validate(), true);
  assert.equal((await client.searchCommands("note"))[0].name, "note.create");
});

test("api: client raises typed errors", async () => {
  const transport: Transport = async (route) =>
    route === AUTOMATION_ROUTES.parse
      ? errorReply("invalid_request", "Bad request", 400)
      : errorReply("unknown_route", "Unknown route: x", 404);
  const client = new AutomationClient(transport);
  await assert.rejects(
    () => client.parse("x"),
    (error: unknown) =>
      error instanceof AutomationApiError &&
      error.code === "invalid_request" &&
      error.status === 400 &&
      error.issues[0].code === "invalid_request",
  );
  await assert.rejects(
    () => client.getCommand("x"),
    (error: unknown) =>
      error instanceof AutomationApiError && error.code === "unknown_route",
  );
});
