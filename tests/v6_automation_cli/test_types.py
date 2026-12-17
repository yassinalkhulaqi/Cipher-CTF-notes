"""Tests for the immutable automation value types."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.automation_cli.types import (
    API_VERSION,
    MAX_CHOICES,
    Alignment,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    ApiReply,
    CommandSpec,
    Completion,
    CompletionKind,
    DispatchResult,
    DispatchStatus,
    FlagSpec,
    FlagType,
    FlagValue,
    HelpPage,
    HelpSection,
    Invocation,
    MacroDefinition,
    MacroExpansion,
    MacroVariable,
    OutputFormat,
    ParseResult,
    PositionalSpec,
    Token,
    TokenKind,
    ValidationIssue,
    canonical_json,
    checksum,
    clamp_int,
    paginate,
    parse_enum,
    quote_etag,
    require_int,
    require_text,
    to_jsonable,
)


class TestValidationIssue:
    def test_fields_and_dict(self) -> None:
        issue = ValidationIssue(code="bad", message="Something failed", path="a.b")
        assert issue.as_dict() == {
            "code": "bad",
            "message": "Something failed",
            "path": "a.b",
        }

    def test_at_moves_path(self) -> None:
        issue = ValidationIssue(code="bad", message="x").at("commands.note")
        assert issue.path == "commands.note"

    @pytest.mark.parametrize(("code", "message"), [("", "x"), ("x", "")])
    def test_blank_fields_rejected(self, code: str, message: str) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            ValidationIssue(code=code, message=message)

    def test_frozen(self) -> None:
        issue = ValidationIssue(code="a", message="b")
        with pytest.raises(FrozenInstanceError):
            issue.code = "c"  # type: ignore[misc]


class TestJsonHelpers:
    def test_canonical_json_sorts_and_compacts(self) -> None:
        assert canonical_json({"b": 1, "a": [2, 3]}) == '{"a":[2,3],"b":1}'

    def test_canonical_json_renders_dataclasses_and_enums(self) -> None:
        value = {"flag": FlagSpec(name="tag"), "format": OutputFormat.JSON}
        rendered = canonical_json(value)
        assert '"format":"json"' in rendered
        assert '"name":"tag"' in rendered

    def test_canonical_json_ascii_only(self) -> None:
        assert canonical_json({"k": "\u00e9"}) == '{"k":"\\u00e9"}'

    def test_canonical_json_sets_are_sorted(self) -> None:
        first = canonical_json({"k": {"b", "a"}})
        second = canonical_json({"k": {"a", "b"}})
        assert first == second

    def test_checksum_is_stable(self) -> None:
        assert checksum({"a": 1}) == checksum({"a": 1})
        assert checksum({"a": 1}) != checksum({"a": 2})
        assert len(checksum("x")) == 64

    def test_quote_etag(self) -> None:
        etag = quote_etag({"a": 1})
        assert etag.startswith('W/"')
        assert etag.endswith('"')

    def test_to_jsonable_nested(self) -> None:
        value = to_jsonable({"t": (TokenKind.WORD, FlagType.STRING)})
        assert value == {"t": ["word", "string"]}


class TestScalarHelpers:
    def test_parse_enum(self) -> None:
        assert parse_enum(OutputFormat, "JSON", "format") is OutputFormat.JSON
        assert parse_enum(OutputFormat, OutputFormat.CSV, "format") is OutputFormat.CSV
        with pytest.raises(ValueError, match="Unknown format"):
            parse_enum(OutputFormat, "yaml", "format")

    def test_require_text(self) -> None:
        assert require_text("  hello ", "label") == "hello"
        with pytest.raises(ValueError, match="non-blank"):
            require_text("   ", "label")
        with pytest.raises(ValueError, match="exceeds"):
            require_text("x" * 10, "label", limit=5)

    def test_require_int(self) -> None:
        assert require_int(3, "n", minimum=1) == 3
        for bad in (True, "3", 1.5):
            with pytest.raises(ValueError, match="integer"):
                require_int(bad, "n")
        with pytest.raises(ValueError, match=">="):
            require_int(0, "n", minimum=1)

    def test_clamp_int(self) -> None:
        assert clamp_int(5, 0, 10, 1) == 5
        assert clamp_int(-5, 0, 10, 1) == 0
        assert clamp_int(50, 0, 10, 1) == 10
        assert clamp_int("x", 0, 10, 7) == 7
        assert clamp_int(True, 0, 10, 7) == 7

    def test_paginate(self) -> None:
        items = tuple(range(10))
        assert paginate(items, page=1, per_page=3) == ((0, 1, 2), 10)
        assert paginate(items, page=4, per_page=3) == ((9,), 10)
        assert paginate(items, page=9, per_page=3) == ((), 10)
        for page, per_page in ((0, 3), (1, 0), (True, 3), (1, True)):
            with pytest.raises(ValueError):
                paginate(items, page=page, per_page=per_page)


class TestEnums:
    def test_flag_type_parse(self) -> None:
        assert FlagType.parse("CHOICE") is FlagType.CHOICE
        with pytest.raises(ValueError, match="Unknown flag type"):
            FlagType.parse("float")

    def test_output_format_parse(self) -> None:
        assert OutputFormat.parse("markdown") is OutputFormat.MARKDOWN
        assert OutputFormat.JSON.as_dict() == "json"
        with pytest.raises(ValueError):
            OutputFormat.parse("xml")

    def test_alignment_parse(self) -> None:
        assert Alignment.parse("RIGHT") is Alignment.RIGHT
        with pytest.raises(ValueError):
            Alignment.parse("justify")

    def test_enum_wire_values(self) -> None:
        assert TokenKind.WORD.as_dict() == "word"
        assert CompletionKind.FLAG.value == "flag"
        assert DispatchStatus.OK.as_dict() == "ok"


class TestFlagSpec:
    def test_defaults(self) -> None:
        flag = FlagSpec(name="tag")
        assert flag.type is FlagType.STRING
        assert flag.long_form == "--tag"
        assert flag.short_form == ""
        assert flag.takes_value
        assert flag.display == "STRING"
        assert flag.as_dict()["name"] == "tag"

    def test_short_and_metavar(self) -> None:
        flag = FlagSpec(name="format", short="f", metavar="FORMAT")
        assert flag.short_form == "-f"
        assert flag.display == "FORMAT"

    def test_boolean_display_and_value(self) -> None:
        flag = FlagSpec(name="verbose", type=FlagType.BOOLEAN, default=False)
        assert not flag.takes_value
        assert flag.display == "BOOLEAN"
        assert flag.default is False

    def test_choice_display(self) -> None:
        flag = FlagSpec(name="format", type=FlagType.CHOICE, choices=("json", "csv"))
        assert flag.display == "json|csv"

    def test_invalid_name(self) -> None:
        for name in ("", "Tag", "1tag", "ta g"):
            with pytest.raises(ValueError, match="Invalid flag name"):
                FlagSpec(name=name)

    def test_invalid_short(self) -> None:
        for short in ("ab", "1", "-"):
            with pytest.raises(ValueError, match="Invalid short flag"):
                FlagSpec(name="tag", short=short)

    def test_choice_requires_choices(self) -> None:
        with pytest.raises(ValueError, match="at least one choice"):
            FlagSpec(name="format", type=FlagType.CHOICE)

    def test_non_choice_rejects_choices(self) -> None:
        with pytest.raises(ValueError, match="Only choice flags"):
            FlagSpec(name="tag", choices=("a",))

    def test_duplicate_choices(self) -> None:
        with pytest.raises(ValueError, match="Duplicate choice"):
            FlagSpec(name="format", type=FlagType.CHOICE, choices=("a", "a"))

    def test_too_many_choices(self) -> None:
        choices = tuple(f"c{index}" for index in range(MAX_CHOICES + 1))
        with pytest.raises(ValueError, match="choices"):
            FlagSpec(name="format", type=FlagType.CHOICE, choices=choices)

    def test_required_with_default_rejected(self) -> None:
        with pytest.raises(ValueError, match="cannot have a default"):
            FlagSpec(name="tag", required=True, default="x")

    def test_default_is_validated(self) -> None:
        with pytest.raises(ValueError, match="integer"):
            FlagSpec(name="limit", type=FlagType.INTEGER, default="nope")
        with pytest.raises(ValueError, match="integer"):
            FlagSpec(name="limit", type=FlagType.INTEGER, default=True)
        with pytest.raises(ValueError, match="boolean"):
            FlagSpec(name="verbose", type=FlagType.BOOLEAN, default="maybe")
        with pytest.raises(ValueError, match="one of"):
            FlagSpec(name="format", type=FlagType.CHOICE, choices=("a",), default="b")

    def test_string_default_must_be_string(self) -> None:
        with pytest.raises(ValueError, match="string"):
            FlagSpec(name="tag", default=3)

    def test_invalid_metavar(self) -> None:
        with pytest.raises(ValueError, match="Invalid metavar"):
            FlagSpec(name="tag", metavar="1BAD")


class TestPositionalSpec:
    def test_defaults(self) -> None:
        positional = PositionalSpec(name="title")
        assert positional.required
        assert positional.display == "TITLE"
        assert positional.as_dict()["name"] == "title"

    def test_variadic_cannot_be_required(self) -> None:
        with pytest.raises(ValueError, match="cannot be required"):
            PositionalSpec(name="files", variadic=True)

    def test_default_cannot_be_required(self) -> None:
        with pytest.raises(ValueError, match="cannot have a default"):
            PositionalSpec(name="title", default="x")

    def test_choices_display(self) -> None:
        positional = PositionalSpec(
            name="kind", required=False, type=FlagType.CHOICE, choices=("note", "finding")
        )
        assert positional.display == "note|finding"


class TestCommandSpec:
    def test_defaults(self) -> None:
        spec = CommandSpec(name="note.create", summary="Create a note")
        assert spec.category == "general"
        assert spec.all_names() == ("note.create",)
        assert spec.usage() == "redscribe note.create"
        assert spec.as_dict()["usage"] == "redscribe note.create"

    def test_full_usage(self) -> None:
        spec = CommandSpec(
            name="note.tag",
            summary="Tag a note",
            aliases=("nt",),
            positionals=(
                PositionalSpec(name="id"),
                PositionalSpec(name="extra", required=False),
                PositionalSpec(name="rest", variadic=True, required=False),
            ),
            flags=(FlagSpec(name="tag", short="t"),),
        )
        assert spec.usage() == "redscribe note.tag [options] <ID> [EXTRA] [REST...]"
        assert spec.all_names() == ("note.tag", "nt")
        assert spec.flag("tag") is not None
        assert spec.flag_by_short("t") is not None
        assert spec.flag("missing") is None
        assert spec.flag_by_short("z") is None
        assert spec.positional("id") is not None
        assert spec.positional("nope") is None
        assert spec.variadic is not None

    def test_invalid_name(self) -> None:
        for name in ("", "Note", "1note", "no te"):
            with pytest.raises(ValueError, match="Invalid command name"):
                CommandSpec(name=name, summary="x")

    def test_blank_summary(self) -> None:
        with pytest.raises(ValueError, match="summary"):
            CommandSpec(name="note", summary=" ")

    def test_alias_validation(self) -> None:
        with pytest.raises(ValueError, match="duplicates command name"):
            CommandSpec(name="note", summary="x", aliases=("note",))
        with pytest.raises(ValueError, match="unique"):
            CommandSpec(name="note", summary="x", aliases=("a", "a"))
        with pytest.raises(ValueError, match="Invalid alias"):
            CommandSpec(name="note", summary="x", aliases=("Bad Alias",))

    def test_variadic_must_be_last(self) -> None:
        with pytest.raises(ValueError, match="Only the last positional"):
            CommandSpec(
                name="note",
                summary="x",
                positionals=(
                    PositionalSpec(name="files", variadic=True, required=False),
                    PositionalSpec(name="title"),
                ),
            )

    def test_duplicate_positionals(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            CommandSpec(
                name="note",
                summary="x",
                positionals=(PositionalSpec(name="id"), PositionalSpec(name="id")),
            )

    def test_duplicate_flags(self) -> None:
        with pytest.raises(ValueError, match="Flag names must be unique"):
            CommandSpec(
                name="note",
                summary="x",
                flags=(FlagSpec(name="tag"), FlagSpec(name="tag")),
            )

    def test_duplicate_shorts(self) -> None:
        with pytest.raises(ValueError, match="Short flag names must be unique"):
            CommandSpec(
                name="note",
                summary="x",
                flags=(FlagSpec(name="tag", short="t"), FlagSpec(name="title", short="t")),
            )

    def test_too_many_aliases(self) -> None:
        aliases = tuple(f"a{index}" for index in range(9))
        with pytest.raises(ValueError, match="aliases"):
            CommandSpec(name="note", summary="x", aliases=aliases)


class TestToken:
    def test_word(self) -> None:
        token = Token(TokenKind.WORD, "value", "raw", 3, quoted=True)
        assert token.is_word
        assert not token.looks_like_flag
        assert token.as_dict()["position"] == 3

    def test_flag_detection(self) -> None:
        assert Token(TokenKind.WORD, "--tag", "--tag", 0).looks_like_flag
        assert not Token(TokenKind.WORD, "-", "-", 0).looks_like_flag
        assert not Token(TokenKind.WORD, "--tag", "--tag", 0, quoted=True).looks_like_flag
        assert not Token(TokenKind.SEPARATOR, ";", ";", 0).looks_like_flag

    def test_separator_validation(self) -> None:
        with pytest.raises(ValueError, match="Invalid separator"):
            Token(TokenKind.SEPARATOR, "|", "|", 0)

    def test_negative_position(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            Token(TokenKind.WORD, "x", "x", -1)


class TestInvocation:
    def test_flag_accessors(self) -> None:
        invocation = Invocation(
            command="note.create",
            positionals=("Title",),
            flags=(FlagValue("tag", "a"), FlagValue("tag", "b"), FlagValue("body", "x")),
        )
        assert invocation.argument(0) == "Title"
        assert invocation.argument(5, "fallback") == "fallback"
        assert invocation.flag("tag") == "b"
        assert invocation.flag("missing", 7) == 7
        assert invocation.flag_values("tag") == ("a", "b")
        assert invocation.has_flag("body")
        assert not invocation.has_flag("nope")
        assert invocation.flag_names() == ("tag", "body")
        assert invocation.flag_map() == {"tag": ["a", "b"], "body": "x"}

    def test_as_dict(self) -> None:
        invocation = Invocation(command="note.list", flags=(FlagValue("limit", 5),))
        assert invocation.as_dict() == {
            "command": "note.list",
            "positionals": [],
            "flags": {"limit": 5},
            "source": "",
        }

    def test_invalid_command(self) -> None:
        with pytest.raises(ValueError, match="Invalid invocation command"):
            Invocation(command="Bad Command")

    def test_non_string_positional(self) -> None:
        with pytest.raises(ValueError, match="Positional values"):
            Invocation(command="note.list", positionals=(1,))  # type: ignore[arg-type]

    def test_flagvalue_as_dict(self) -> None:
        assert FlagValue("limit", 5).as_dict() == {"name": "limit", "value": 5}


class TestParseResult:
    def test_empty(self) -> None:
        result = ParseResult()
        assert not result.ok
        assert result.first_issue() is None
        assert result.codes() == ()
        assert result.as_dict() == {
            "ok": False,
            "invocation": None,
            "issues": [],
            "tokens": [],
        }

    def test_ok(self) -> None:
        invocation = Invocation(command="note.list")
        result = ParseResult(invocation=invocation)
        assert result.ok
        assert result.as_dict()["invocation"] == invocation.as_dict()

    def test_issues(self) -> None:
        issue = ValidationIssue(code="bad", message="Bad input")
        result = ParseResult(invocation=Invocation(command="note.list"), issues=(issue,))
        assert not result.ok
        assert result.codes() == ("bad",)
        assert result.first_issue() is issue


class TestMacroTypes:
    def test_variable(self) -> None:
        variable = MacroVariable(name="target", default="note-0001", summary="Target note")
        assert not variable.required
        assert variable.as_dict()["default"] == "note-0001"
        assert MacroVariable(name="other").required

    def test_invalid_variable(self) -> None:
        for name in ("", "1x", "with space"):
            with pytest.raises(ValueError, match="Invalid macro variable"):
                MacroVariable(name=name)

    def test_default_must_be_string(self) -> None:
        with pytest.raises(ValueError, match="defaults must be strings"):
            MacroVariable(name="x", default=1)  # type: ignore[arg-type]

    def test_macro(self) -> None:
        macro = MacroDefinition(
            name="triage",
            summary="Triage a note",
            steps=("note.show ${target}", "note.tag ${target} --tag triaged"),
            variables=(MacroVariable(name="target"),),
        )
        assert macro.required_variables == ("target",)
        assert macro.variable("target") is not None
        assert macro.variable("nope") is None
        assert macro.as_dict()["steps"][0] == "note.show ${target}"

    def test_macro_requires_steps(self) -> None:
        with pytest.raises(ValueError, match="at least one step"):
            MacroDefinition(name="empty", summary="x", steps=())

    def test_macro_too_many_steps(self) -> None:
        steps = tuple("note.list" for _ in range(65))
        with pytest.raises(ValueError, match="at most"):
            MacroDefinition(name="big", summary="x", steps=steps)

    def test_macro_duplicate_variables(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            MacroDefinition(
                name="dup",
                summary="x",
                steps=("note.list",),
                variables=(MacroVariable(name="a"), MacroVariable(name="a")),
            )

    def test_expansion(self) -> None:
        expansion = MacroExpansion(
            macro="triage",
            invocations=(Invocation(command="note.list"),),
            issues=(ValidationIssue(code="bad", message="x"),),
        )
        assert not expansion.ok
        payload = expansion.as_dict()
        assert payload["macro"] == "triage"
        assert len(payload["invocations"]) == 1


class TestDispatchResult:
    def test_ok_result(self) -> None:
        result = DispatchResult(
            sequence=1,
            command="note.list",
            status=DispatchStatus.OK,
            dry_run=True,
            payload={"count": 0},
        )
        assert result.ok
        assert result.as_dict()["sequence"] == 1

    def test_error_result(self) -> None:
        result = DispatchResult(
            sequence=2,
            command="note.show",
            status=DispatchStatus.ERROR,
            dry_run=False,
            issues=(ValidationIssue(code="not_found", message="missing"),),
        )
        assert not result.ok
        assert result.as_dict()["issues"][0]["code"] == "not_found"

    def test_sequence_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match=">="):
            DispatchResult(
                sequence=0,
                command="x",
                status=DispatchStatus.OK,
                dry_run=True,
            )


class TestCompletion:
    def test_fields(self) -> None:
        entry = Completion(kind=CompletionKind.FLAG, value="--tag", detail="Tag")
        assert entry.as_dict() == {
            "kind": "flag",
            "value": "--tag",
            "label": "--tag",
            "detail": "Tag",
        }

    def test_blank_value(self) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            Completion(kind=CompletionKind.FLAG, value="")


class TestHelpTypes:
    def test_render(self) -> None:
        page = HelpPage(
            title="note.create",
            usage="redscribe note.create <TITLE>",
            sections=(HelpSection(title="Options:", lines=("-t, --tag",)),),
        )
        rendered = page.render()
        assert "note.create" in rendered
        assert "Usage: redscribe note.create <TITLE>" in rendered
        assert "  -t, --tag" in rendered
        assert page.as_dict()["sections"][0]["title"] == "Options:"


class TestApiTypes:
    def test_meta(self) -> None:
        meta = ApiMeta(request_id="req-000001", page=2, per_page=10, total=30)
        assert meta.as_dict()["version"] == API_VERSION
        with pytest.raises(ValueError, match="positive"):
            ApiMeta(page=0)
        with pytest.raises(ValueError, match="negative"):
            ApiMeta(total=-1)

    def test_envelope(self) -> None:
        envelope = ApiEnvelope(data={"a": 1}, meta=ApiMeta(request_id="req-1"))
        payload = envelope.as_dict()
        assert payload["data"] == {"a": 1}
        assert payload["meta"]["request_id"] == "req-1"

    def test_error_body(self) -> None:
        body = ApiErrorBody(
            code="bad",
            message="Bad",
            issues=(ValidationIssue(code="x", message="y"),),
        )
        payload = body.as_dict()
        assert payload["code"] == "bad"
        assert payload["issues"][0]["code"] == "x"
        with pytest.raises(ValueError):
            ApiErrorBody(code="", message="x")

    def test_reply_accessors(self) -> None:
        reply = ApiReply(
            status=200,
            body={"data": 1, "meta": {"request_id": "req-1", "etag": 'W/"x"'}},
        )
        assert reply.ok
        assert reply.data() == 1
        assert reply.request_id == "req-1"
        assert reply.etag == 'W/"x"'
        assert reply.error() == {}

    def test_error_reply_accessors(self) -> None:
        reply = ApiReply(status=404, body={"error": {"code": "not_found"}})
        assert not reply.ok
        assert reply.data() is None
        assert reply.error()["code"] == "not_found"
        assert reply.request_id == ""

    def test_invalid_reply(self) -> None:
        with pytest.raises(ValueError, match="Invalid HTTP status"):
            ApiReply(99)
        with pytest.raises(ValueError, match="must be a mapping"):
            ApiReply(200, [])  # type: ignore[arg-type]
