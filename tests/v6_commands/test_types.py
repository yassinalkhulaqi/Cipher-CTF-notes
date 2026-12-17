"""Tests for the immutable command-center contracts."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.types import (
    API_VERSION,
    MAX_BINDINGS,
    ArgumentKind,
    CommandArgument,
    CommandDefinition,
    HandlerDescriptor,
    InvocationRecord,
    InvocationStatus,
    KeyChord,
    KeyStroke,
    MacroDefinition,
    MacroStep,
    MatchKind,
    Platform,
    binding_template,
    canonical_json,
    canonical_key,
    canonical_modifier,
    canonical_modifiers,
    first_issue,
    is_command_id,
    normalize_keyword,
    platform_from_system,
)


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("mac", Platform.MAC),
            ("macOS", Platform.MAC),
            ("darwin", Platform.MAC),
            ("Win32", Platform.WINDOWS),
            (" LINUX ", Platform.LINUX),
        ],
    )
    def test_platform_parsing(self, raw: str, expected: Platform) -> None:
        assert Platform.parse(raw) is expected
        assert Platform.parse(expected) is expected

    @pytest.mark.parametrize("raw", ["", "beos", "plan9"])
    def test_platform_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown platform"):
            Platform.parse(raw)

    def test_platform_primary_modifier(self) -> None:
        assert Platform.MAC.primary_modifier == "meta"
        assert Platform.WINDOWS.primary_modifier == "ctrl"
        assert Platform.LINUX.primary_modifier == "ctrl"
        assert Platform.MAC.label == "macOS"

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("exact", MatchKind.EXACT),
            ("PREFIX", MatchKind.PREFIX),
            (" keyword ", MatchKind.KEYWORD),
            ("Acronym", MatchKind.ACRONYM),
        ],
    )
    def test_match_kind_parsing(self, raw: str, expected: MatchKind) -> None:
        assert MatchKind.parse(raw) is expected

    def test_match_kind_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown match kind"):
            MatchKind.parse("fuzzy")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("string", ArgumentKind.STRING),
            ("NUMBER", ArgumentKind.NUMBER),
            (" boolean ", ArgumentKind.BOOLEAN),
            ("choice", ArgumentKind.CHOICE),
            ("entity", ArgumentKind.ENTITY),
        ],
    )
    def test_argument_kind_parsing(self, raw: str, expected: ArgumentKind) -> None:
        assert ArgumentKind.parse(raw) is expected

    def test_argument_kind_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown argument kind"):
            ArgumentKind.parse("file")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ok", InvocationStatus.OK),
            ("FAILED", InvocationStatus.FAILED),
            (" denied ", InvocationStatus.DENIED),
            ("cancelled", InvocationStatus.CANCELLED),
        ],
    )
    def test_invocation_status_parsing(self, raw: str, expected: InvocationStatus) -> None:
        assert InvocationStatus.parse(raw) is expected

    def test_invocation_status_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown invocation status"):
            InvocationStatus.parse("skipped")


class TestKeyNormalization:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ctrl", "ctrl"),
            ("Control", "ctrl"),
            ("cmd", "meta"),
            ("super", "meta"),
            ("option", "alt"),
            ("SHIFT", "shift"),
            ("mod", "mod"),
        ],
    )
    def test_canonical_modifier(self, raw: str, expected: str) -> None:
        assert canonical_modifier(raw) == expected

    def test_canonical_modifier_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown modifier"):
            canonical_modifier("hyper")

    def test_canonical_modifiers_dedupes_and_orders(self) -> None:
        assert canonical_modifiers(["shift", "ctrl", "SHIFT", "alt"]) == (
            "ctrl",
            "alt",
            "shift",
        )

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("p", "P"),
            ("esc", "Escape"),
            ("RETURN", "Enter"),
            ("pgdn", "PageDown"),
            ("f5", "F5"),
            ("F24", "F24"),
            ("plus", "+"),
            ("/", "/"),
        ],
    )
    def test_canonical_key(self, raw: str, expected: str) -> None:
        assert canonical_key(raw) == expected

    @pytest.mark.parametrize("raw", ["", "nope", "ctrl", "F25"])
    def test_canonical_key_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError):
            canonical_key(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (" Save Note ", "save note"),
            ("SAVE   note", "save note"),
        ],
    )
    def test_normalize_keyword(self, raw: str, expected: str) -> None:
        assert normalize_keyword(raw) == expected

    @pytest.mark.parametrize("raw", ["", "   ", "bad@keyword"])
    def test_normalize_keyword_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_keyword(raw)

    def test_platform_from_system(self) -> None:
        assert platform_from_system("darwin") is Platform.MAC
        assert platform_from_system("win32") is Platform.WINDOWS
        assert platform_from_system("linux") is Platform.LINUX
        assert platform_from_system("freebsd") is Platform.LINUX


class TestKeyStroke:
    def test_parse_single(self) -> None:
        stroke = KeyStroke.parse("Ctrl+Shift+P")
        assert stroke.key == "P"
        assert stroke.modifiers == ("ctrl", "shift")
        assert stroke.canonical() == "ctrl+shift+p"

    def test_parse_mod(self) -> None:
        stroke = KeyStroke.parse("Mod+K")
        assert stroke.modifiers == ("mod",)
        assert stroke.resolved(Platform.MAC).modifiers == ("meta",)
        assert stroke.resolved(Platform.LINUX).modifiers == ("ctrl",)

    def test_mod_exclusive_with_ctrl_and_meta(self) -> None:
        with pytest.raises(ValueError, match="Mod cannot be combined"):
            KeyStroke.parse("Mod+Ctrl+K")
        with pytest.raises(ValueError, match="Mod cannot be combined"):
            KeyStroke(key="K", modifiers=("mod", "meta"))

    @pytest.mark.parametrize("raw", ["", "Ctrl+", "+K", "Ctrl+Shift"])
    def test_parse_rejects_incomplete(self, raw: str) -> None:
        with pytest.raises(ValueError):
            KeyStroke.parse(raw)

    def test_matches(self) -> None:
        stroke = KeyStroke.parse("Ctrl+K")
        assert stroke.matches(key="k", ctrl=True)
        assert not stroke.matches(key="k")
        assert not stroke.matches(key="j", ctrl=True)
        assert not stroke.matches(key="k", ctrl=True, shift=True)
        with pytest.raises(ValueError, match="Resolve Mod"):
            KeyStroke.parse("Mod+K").matches(key="k", ctrl=True)

    def test_label(self) -> None:
        assert KeyStroke.parse("Ctrl+Shift+P").label(Platform.LINUX) == "Ctrl+Shift+P"
        assert KeyStroke.parse("Mod+K").label(Platform.MAC) == "⌘K"
        assert KeyStroke.parse("Ctrl+Alt+Shift+P").label(Platform.MAC) == "⌃⌥⇧P"
        assert KeyStroke.parse("Mod+K").label(Platform.WINDOWS) == "Ctrl+K"

    def test_from_mapping(self) -> None:
        stroke = KeyStroke.from_mapping({"key": "k", "modifiers": ["shift", "ctrl"]})
        assert stroke.modifiers == ("ctrl", "shift")
        assert stroke.as_dict() == {"key": "K", "modifiers": ["ctrl", "shift"]}


class TestKeyChord:
    def test_parse_chord(self) -> None:
        chord = KeyChord.parse("g g")
        assert chord.is_chord
        assert len(chord.strokes) == 2
        assert chord.label() == "G G"

    def test_parse_single(self) -> None:
        chord = KeyChord.parse("Mod+Shift+P")
        assert not chord.is_chord
        assert chord.label(Platform.MAC) == "⇧⌘P"

    def test_requires_strokes(self) -> None:
        with pytest.raises(ValueError, match="at least one stroke"):
            KeyChord(strokes=())

    def test_max_strokes(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            KeyChord.parse("g g g g g")

    def test_strokes_must_be_keystrokes(self) -> None:
        with pytest.raises(ValueError, match="KeyStroke"):
            KeyChord(strokes=("g",))  # type: ignore[arg-type]

    def test_resolved_and_canonical(self) -> None:
        chord = KeyChord.parse("Mod+K")
        assert chord.resolved(Platform.MAC).strokes[0].modifiers == ("meta",)
        assert chord.canonical(Platform.MAC) == "meta+k"
        assert chord.canonical(Platform.LINUX) == "ctrl+k"

    def test_from_sequence(self) -> None:
        chord = KeyChord.from_sequence([KeyStroke.parse("g"), "g"])
        assert chord.is_chord

    def test_matches_event(self) -> None:
        assert KeyChord.parse("Ctrl+Shift+K").matches_event(key="k", ctrl=True, shift=True)
        assert not KeyChord.parse("Ctrl+K").matches_event(key="k", ctrl=True, shift=True)

    def test_as_dict(self) -> None:
        payload = KeyChord.parse("Mod+K").as_dict()
        assert payload["strokes"] == [{"key": "K", "modifiers": ["mod"]}]


def make_command(command_id: str = "note.create", **overrides: object) -> CommandDefinition:
    values: dict[str, object] = {
        "id": command_id,
        "title": "Create note",
        "category": "Notes",
        "keywords": ("new", "write"),
        "bindings": (KeyChord.parse("Mod+N"),),
        "handler": HandlerDescriptor(kind="service", target="note.create"),
        "description": "Create a note",
    }
    values.update(overrides)
    return CommandDefinition(**values)  # type: ignore[arg-type]


class TestCommandArgument:
    def test_defaults(self) -> None:
        argument = CommandArgument(name="title")
        assert argument.kind is ArgumentKind.STRING
        assert not argument.required
        assert argument.choices == ()

    def test_rejects_bad_name(self) -> None:
        with pytest.raises(ValueError, match="Invalid argument name"):
            CommandArgument(name="Title")
        with pytest.raises(ValueError, match="Invalid argument name"):
            CommandArgument(name="1title")

    def test_required_with_default_conflict(self) -> None:
        with pytest.raises(ValueError, match="Required arguments cannot have a default"):
            CommandArgument(name="title", required=True, default="x")

    def test_choices_require_choice_kind(self) -> None:
        with pytest.raises(ValueError, match="Choice arguments require choices"):
            CommandArgument(name="mode", kind=ArgumentKind.CHOICE)
        with pytest.raises(ValueError, match="Only choice arguments"):
            CommandArgument(name="mode", choices=("a", "b"))

    def test_choices_unique(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            CommandArgument(name="mode", kind=ArgumentKind.CHOICE, choices=("a", "a"))

    @pytest.mark.parametrize(
        ("kind", "value", "expected"),
        [
            (ArgumentKind.STRING, "text", "text"),
            (ArgumentKind.NUMBER, 3, 3),
            (ArgumentKind.NUMBER, 1.5, 1.5),
            (ArgumentKind.BOOLEAN, True, True),
            (ArgumentKind.BOOLEAN, "true", True),
            (ArgumentKind.BOOLEAN, "false", False),
            (ArgumentKind.CHOICE, "b", "b"),
            (ArgumentKind.ENTITY, "note:alpha", "note:alpha"),
        ],
    )
    def test_coerce(self, kind: ArgumentKind, value: object, expected: object) -> None:
        choices = ("a", "b") if kind is ArgumentKind.CHOICE else ()
        argument = CommandArgument(name="value", kind=kind, choices=choices)
        assert argument.coerce(value) == expected

    @pytest.mark.parametrize(
        ("kind", "value"),
        [
            (ArgumentKind.STRING, 3),
            (ArgumentKind.NUMBER, "3"),
            (ArgumentKind.NUMBER, True),
            (ArgumentKind.BOOLEAN, "yes"),
            (ArgumentKind.CHOICE, "z"),
            (ArgumentKind.ENTITY, "nocolon"),
        ],
    )
    def test_coerce_rejects(self, kind: ArgumentKind, value: object) -> None:
        choices = ("a", "b") if kind is ArgumentKind.CHOICE else ()
        with pytest.raises(ValueError):
            CommandArgument(name="value", kind=kind, choices=choices).coerce(value)

    def test_required_coerce_rejects_none(self) -> None:
        with pytest.raises(ValueError, match="required"):
            CommandArgument(name="title", required=True).coerce(None)

    def test_as_dict(self) -> None:
        payload = CommandArgument(name="mode", kind="choice", choices=("a", "b")).as_dict()
        assert payload["kind"] == "choice"
        assert payload["choices"] == ["a", "b"]


class TestHandlerDescriptor:
    def test_defaults(self) -> None:
        handler = HandlerDescriptor(kind="route", target="note.create")
        assert handler.kind == "route"
        assert handler.as_dict() == {
            "kind": "route",
            "target": "note.create",
            "payload": {},
        }

    def test_kind_normalized(self) -> None:
        assert HandlerDescriptor(kind=" ROUTE ", target="x").kind == "route"

    def test_rejects_unknown_kind(self) -> None:
        with pytest.raises(ValueError, match="Unknown handler kind"):
            HandlerDescriptor(kind="shell", target="x")

    def test_rejects_blank_target(self) -> None:
        with pytest.raises(ValueError, match="target"):
            HandlerDescriptor(kind="route", target="")

    def test_noop_target_defaults(self) -> None:
        assert HandlerDescriptor(kind="noop").target == "noop"

    def test_payload_must_be_mapping(self) -> None:
        with pytest.raises(ValueError, match="payload"):
            HandlerDescriptor(kind="route", target="x", payload=[])  # type: ignore[arg-type]


class TestCommandDefinition:
    def test_valid_command(self) -> None:
        command = make_command()
        assert command.id == "note.create"
        assert command.bindings[0].canonical() == "ctrl+n"
        assert command.bindings[0].canonical(Platform.MAC) == "meta+n"
        assert command.search_text().startswith("note.create")
        assert command.has_handler

    def test_keywords_normalized(self) -> None:
        command = make_command(keywords=(" New ", "WRITE"))
        assert command.keywords == ("new", "write")

    def test_keywords_duplicate_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            make_command(keywords=("new", "NEW"))

    def test_too_many_keywords(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            make_command(keywords=tuple(f"k{index}" for index in range(13)))

    def test_too_many_bindings(self) -> None:
        bindings = tuple(KeyChord.parse(f"Ctrl+{chr(65 + index)}") for index in range(9))
        assert len(bindings) > MAX_BINDINGS
        with pytest.raises(ValueError, match="at most"):
            make_command(bindings=bindings)

    def test_duplicate_bindings_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            make_command(bindings=(KeyChord.parse("Ctrl+K"), KeyChord.parse("ctrl+k")))

    def test_accepts_binding_text(self) -> None:
        command = make_command(bindings=("Mod+K", "g g"))
        assert [binding.label() for binding in command.bindings] == ["Ctrl+K", "G G"]

    @pytest.mark.parametrize("command_id", ["", "Note.Create", "1note", "note..create"])
    def test_rejects_invalid_id(self, command_id: str) -> None:
        with pytest.raises(ValueError, match="Invalid command id"):
            make_command(command_id)

    def test_rejects_blank_title(self) -> None:
        with pytest.raises(ValueError, match="title"):
            make_command(title="  ")

    def test_rejects_invalid_category(self) -> None:
        with pytest.raises(ValueError, match="category"):
            make_command(category="Notes!")

    def test_rejects_long_when(self) -> None:
        with pytest.raises(ValueError, match="When clause"):
            make_command(when="x" * 300)

    def test_flags_must_be_boolean(self) -> None:
        with pytest.raises(ValueError, match="flags"):
            make_command(enabled="yes")

    def test_arguments_unique(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            make_command(arguments=(CommandArgument(name="x"), CommandArgument(name="x")))

    def test_argument_lookup(self) -> None:
        command = make_command(arguments=(CommandArgument(name="title"),))
        assert command.argument("title") is not None
        assert command.argument("missing") is None

    def test_bind_arguments(self) -> None:
        command = make_command(
            arguments=(
                CommandArgument(name="title", required=True),
                CommandArgument(name="count", kind=ArgumentKind.NUMBER, default=1),
            )
        )
        assert command.bind_arguments({"title": "x"}) == {"title": "x", "count": 1}
        with pytest.raises(ValueError, match="Unknown arguments"):
            command.bind_arguments({"title": "x", "bogus": 1})
        with pytest.raises(ValueError, match="required"):
            command.bind_arguments({})

    def test_with_helpers(self) -> None:
        command = make_command()
        assert command.with_enabled(False).enabled is False
        assert command.with_when("editor.focused").when == "editor.focused"
        assert command.with_bindings(()).bindings == ()
        assert command.with_priority(9).priority == 9
        assert command.id == "note.create"

    def test_round_trip(self) -> None:
        command = make_command(
            arguments=(CommandArgument(name="title", required=True),),
            when="engagement.active",
            hidden=True,
            priority=3,
        )
        assert CommandDefinition.from_dict(command.as_dict()) == command

    def test_from_dict_accepts_binding_text(self) -> None:
        command = CommandDefinition.from_dict(
            {"id": "x.y", "title": "X", "bindings": ["Mod+K", "g g"]}
        )
        assert len(command.bindings) == 2

    def test_from_dict_accepts_wire_strokes(self) -> None:
        command = CommandDefinition.from_dict(
            {
                "id": "x.y",
                "title": "X",
                "bindings": [
                    {"strokes": [{"key": "k", "modifiers": ["ctrl", "shift"]}]},
                ],
            }
        )
        assert command.bindings[0].canonical() == "ctrl+shift+k"

    def test_from_dict_accepts_text_wire(self) -> None:
        command = CommandDefinition.from_dict(
            {"id": "x.y", "title": "X", "bindings": [{"text": "Mod+K"}]}
        )
        assert command.bindings[0].label() == "Ctrl+K"

    def test_from_dict_rejects_bad_shape(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            CommandDefinition.from_dict([])  # type: ignore[arg-type]


class TestMacroTypes:
    def test_step_normalizes(self) -> None:
        step = MacroStep(command_id="note.create", arguments={"title": "$input.title"})
        assert step.arguments == {"title": "$input.title"}
        assert step.input_refs() == ("title",)
        assert step.step_refs() == ()

    def test_step_rejects_bad_argument(self) -> None:
        with pytest.raises(ValueError, match="argument name"):
            MacroStep(command_id="note.create", arguments={"Bad": "x"})

    def test_step_rejects_non_string_template(self) -> None:
        with pytest.raises(ValueError, match="templates must be strings"):
            MacroStep(command_id="note.create", arguments={"title": 3})  # type: ignore[dict-item]

    def test_step_refs(self) -> None:
        step = MacroStep(command_id="x.y", arguments={"id": "${step1.id}"})
        assert step.step_refs() == ((1, "id"),)

    def test_macro_requires_steps(self) -> None:
        with pytest.raises(ValueError, match="at least one step"):
            MacroDefinition(name="m", title="M", steps=())

    def test_macro_inputs_unique(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            MacroDefinition(
                name="m",
                title="M",
                steps=(MacroStep(command_id="x.y"),),
                inputs=("a", "a"),
            )

    def test_macro_round_trip(self) -> None:
        macro = MacroDefinition(
            name="triage",
            title="Triage",
            steps=(MacroStep(command_id="x.y", arguments={"id": "$input.id"}),),
            inputs=("id",),
        )
        assert MacroDefinition.from_dict(macro.as_dict()) == macro

    def test_macro_from_dict_rejects_bad_steps(self) -> None:
        with pytest.raises(ValueError, match="steps"):
            MacroDefinition.from_dict({"name": "m", "title": "M", "steps": "nope"})


class TestInvocationRecord:
    def test_valid(self) -> None:
        record = InvocationRecord(sequence=1, command_id="note.create")
        assert record.status is InvocationStatus.OK
        assert record.source == "palette"
        assert record.key() == record.key()

    def test_rejects_bad_sequence(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            InvocationRecord(sequence=0, command_id="note.create")
        with pytest.raises(ValueError, match="integer"):
            InvocationRecord(sequence=True, command_id="note.create")

    def test_rejects_bad_command(self) -> None:
        with pytest.raises(ValueError, match="command id"):
            InvocationRecord(sequence=1, command_id="Note")

    def test_rejects_bad_source(self) -> None:
        with pytest.raises(ValueError, match="source"):
            InvocationRecord(sequence=1, command_id="note.create", source="robot")

    def test_rejects_bad_macro(self) -> None:
        with pytest.raises(ValueError, match="macro"):
            InvocationRecord(sequence=1, command_id="note.create", macro="Bad Name")

    def test_arguments_copied(self) -> None:
        values = {"a": 1}
        record = InvocationRecord(sequence=1, command_id="note.create", arguments=values)
        values["a"] = 2
        assert record.arguments == {"a": 1}

    def test_as_dict(self) -> None:
        payload = InvocationRecord(sequence=3, command_id="x.y", status="denied").as_dict()
        assert payload["status"] == "denied"
        assert payload["sequence"] == 3


class TestHelpers:
    def test_binding_template(self) -> None:
        assert binding_template("$input.query") == ("input:query",)
        assert binding_template("${step2.id}") == ("step:2:id",)
        assert binding_template("literal") == ()

    def test_is_command_id(self) -> None:
        assert is_command_id("note.create")
        assert is_command_id("vault.lock")
        assert not is_command_id("Note.Create")
        assert not is_command_id(None)

    def test_first_issue(self) -> None:
        assert first_issue(()) is None
        assert first_issue([ArgumentKind.STRING]) == ArgumentKind.STRING  # type: ignore[arg-type]

    def test_api_version(self) -> None:
        assert API_VERSION == "6.0"

    def test_canonical_json_re_export(self) -> None:
        assert canonical_json({"b": 2, "a": 1}) == '{"a":1,"b":2}'
