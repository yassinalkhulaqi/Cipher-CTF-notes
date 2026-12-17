"""v6 automation CLI: a safe, data-only command language toolkit.

The package provides declarative command specifications, a shell-like
tokenizer, a validating parser, deterministic output formatters, macro
expansion with cycle detection, generated help, prefix completion and a
dry-run dispatcher over a simulated context. It never executes a process and
never reads the wall clock.
"""

from redscribe.v6.automation_cli.api import AutomationApi, create_api
from redscribe.v6.automation_cli.cli import CliOutput, run_cli, run_script_text
from redscribe.v6.automation_cli.completion import complete_line, complete_tokens
from redscribe.v6.automation_cli.dispatch import (
    DEFAULT_COMMANDS,
    ContextSnapshot,
    Dispatcher,
    SimulatedContext,
)
from redscribe.v6.automation_cli.formatting import (
    display_width,
    format_output,
    format_table,
    pad,
    truncate,
)
from redscribe.v6.automation_cli.help import (
    command_help_page,
    overview_help_page,
    render_command_help,
    render_overview,
    wrap_text,
)
from redscribe.v6.automation_cli.macros import (
    expand_macro,
    resolve_bindings,
    substitute_variables,
    validate_macro_set,
)
from redscribe.v6.automation_cli.parse import parse_argv, parse_script, parse_tokens
from redscribe.v6.automation_cli.registry import CommandMatch, CommandRegistry
from redscribe.v6.automation_cli.service import (
    AutomationError,
    AutomationService,
    DispatchReport,
    create_service,
)
from redscribe.v6.automation_cli.storage import (
    MacroRevision,
    MacroStore,
    MacroStoreError,
)
from redscribe.v6.automation_cli.tokenize import (
    TokenizeError,
    quote_word,
    render_argv,
    split_commands,
    tokenize,
)
from redscribe.v6.automation_cli.types import (
    API_VERSION,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    ApiReply,
    CommandSpec,
    Completion,
    CompletionKind,
    DispatchResult,
    DispatchStatus,
    ExampleSpec,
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
)

__all__ = [
    "API_VERSION",
    "DEFAULT_COMMANDS",
    "ApiEnvelope",
    "ApiErrorBody",
    "ApiMeta",
    "ApiReply",
    "AutomationApi",
    "AutomationError",
    "AutomationService",
    "CliOutput",
    "CommandMatch",
    "CommandRegistry",
    "CommandSpec",
    "Completion",
    "CompletionKind",
    "ContextSnapshot",
    "DispatchReport",
    "DispatchResult",
    "DispatchStatus",
    "Dispatcher",
    "ExampleSpec",
    "FlagSpec",
    "FlagType",
    "FlagValue",
    "HelpPage",
    "HelpSection",
    "Invocation",
    "MacroDefinition",
    "MacroExpansion",
    "MacroRevision",
    "MacroStore",
    "MacroStoreError",
    "MacroVariable",
    "OutputFormat",
    "ParseResult",
    "PositionalSpec",
    "SimulatedContext",
    "Token",
    "TokenKind",
    "TokenizeError",
    "ValidationIssue",
    "canonical_json",
    "checksum",
    "command_help_page",
    "complete_line",
    "complete_tokens",
    "create_api",
    "create_service",
    "display_width",
    "expand_macro",
    "format_output",
    "format_table",
    "overview_help_page",
    "pad",
    "parse_argv",
    "parse_script",
    "parse_tokens",
    "quote_word",
    "render_argv",
    "render_command_help",
    "render_overview",
    "resolve_bindings",
    "run_cli",
    "run_script_text",
    "split_commands",
    "substitute_variables",
    "tokenize",
    "truncate",
    "validate_macro_set",
    "wrap_text",
]
