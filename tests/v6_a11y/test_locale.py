"""Tests for plural rules, message formatting and catalog resolution."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.locale import (
    MessageError,
    base_key,
    catalog_index,
    catalog_issues,
    fallback_chain,
    format_message,
    format_message_safe,
    locale_chain,
    merge_catalogs,
    missing_keys,
    placeholders,
    plural_candidates,
    plural_category,
    plural_key,
    pseudo_catalog,
    pseudo_localize,
    resolve_message,
    resolve_text,
)
from redscribe.v6.a11y.types import LocaleCatalog, PluralCategory


class TestPluralRules:
    @pytest.mark.parametrize(
        ("count", "expected"),
        [
            (0, PluralCategory.ZERO),
            (1, PluralCategory.ONE),
            (2, PluralCategory.TWO),
            (3, PluralCategory.FEW),
            (10, PluralCategory.FEW),
            (11, PluralCategory.MANY),
            (99, PluralCategory.MANY),
            (100, PluralCategory.OTHER),
            (103, PluralCategory.FEW),
            (202, PluralCategory.OTHER),
        ],
    )
    def test_arabic(self, count: int, expected: PluralCategory) -> None:
        assert plural_category("ar", count) == expected
        assert plural_category("ar-EG", count) == expected

    @pytest.mark.parametrize(
        ("count", "expected"),
        [
            (0, PluralCategory.OTHER),
            (1, PluralCategory.ONE),
            (2, PluralCategory.OTHER),
            (-1, PluralCategory.ONE),
        ],
    )
    def test_english(self, count: int, expected: PluralCategory) -> None:
        assert plural_category("en", count) == expected

    def test_french_and_default(self) -> None:
        assert plural_category("fr", 0) == PluralCategory.ONE
        assert plural_category("fr", 1) == PluralCategory.ONE
        assert plural_category("fr", 2) == PluralCategory.OTHER
        assert plural_category("fr", 1_000_000) == PluralCategory.MANY
        assert plural_category("de", 1) == PluralCategory.ONE
        assert plural_category("de", 5) == PluralCategory.OTHER

    def test_requires_integer(self) -> None:
        with pytest.raises(ValueError):
            plural_category("en", 1.5)  # type: ignore[arg-type]

    def test_keys(self) -> None:
        assert plural_key("items", "few") == "items.few"
        assert plural_candidates("items", "en", 1) == ("items.one", "items.other", "items")
        assert plural_candidates("items", "ar", 0) == ("items.zero", "items.other", "items")
        assert plural_candidates("items", "ar", 2) == ("items.two", "items.other", "items")


class TestFormatting:
    def test_interpolation(self) -> None:
        assert format_message("Hello {name}", {"name": "Ada"}) == "Hello Ada"
        assert format_message("Count: {count}", {"count": 3}) == "Count: 3"
        assert format_message("Ratio {value}", {"value": 1.5}) == "Ratio 1.5"
        assert format_message("Flag {flag}", {"flag": True}) == "Flag true"
        assert format_message("Nothing {value}", {"value": None}) == "Nothing "

    def test_escaping(self) -> None:
        assert format_message("{{literal}} {name}", {"name": "x"}) == "{literal} x"
        assert format_message("{{}}") == "{}"

    @pytest.mark.parametrize(
        ("template", "code"),
        [
            ("Hello {name", "unclosed_brace"),
            ("Hello name}", "unmatched_brace"),
            ("Hello {bad name}", "invalid_placeholder"),
        ],
    )
    def test_malformed(self, template: str, code: str) -> None:
        with pytest.raises(MessageError) as caught:
            format_message(template)
        assert caught.value.code == code

    def test_missing_parameter(self) -> None:
        with pytest.raises(MessageError, match="Missing value"):
            format_message("Hello {name}")

    def test_safe(self) -> None:
        text, issues = format_message_safe("Hello {name}", {"name": "Ada"})
        assert text == "Hello Ada"
        assert issues == ()
        text, issues = format_message_safe("Hello {name}")
        assert text == "Hello {name}"
        assert issues[0].code == "unknown_parameter"

    def test_placeholders(self) -> None:
        assert placeholders("Hi {a} {{b}} {c} {a}") == ("a", "c")
        assert placeholders("plain") == ()
        with pytest.raises(MessageError):
            placeholders("{broken")


class TestCatalogs:
    def catalogs(self) -> dict[str, LocaleCatalog]:
        english = LocaleCatalog(
            "en",
            {
                "greet": "Hello {name}",
                "items.one": "{count} item",
                "items.other": "{count} items",
                "only_en": "English only",
            },
        )
        arabic = LocaleCatalog(
            "ar",
            {
                "greet": "مرحبا {name}",
                "items.zero": "لا عناصر",
                "items.one": "عنصر واحد",
                "items.two": "عنصران",
                "items.few": "{count} عناصر",
                "items.many": "{count} عنصرا",
                "items.other": "{count} عنصر",
            },
            fallbacks=("en",),
        )
        return catalog_index((english, arabic))

    def test_index(self) -> None:
        index = self.catalogs()
        assert tuple(index) == ("ar", "en")
        assert index["ar"].direction.value == "rtl"

    def test_resolve_plain(self) -> None:
        result = resolve_message(self.catalogs(), "greet", params={"name": "Ada"})
        assert result.text == "Hello Ada"
        assert result.locale == "en"
        assert result.key_used == "greet"
        assert result.found

    def test_resolve_locale(self) -> None:
        result = resolve_message(
            self.catalogs(),
            "greet",
            locale="ar-EG",
            params={"name": "Ada"},
        )
        assert result.text == "مرحبا Ada"
        assert result.locale == "ar"

    @pytest.mark.parametrize(
        ("count", "expected"),
        [
            (0, "لا عناصر"),
            (1, "عنصر واحد"),
            (2, "عنصران"),
            (5, "5 عناصر"),
            (42, "42 عنصرا"),
            (100, "100 عنصر"),
        ],
    )
    def test_resolve_plurals(self, count: int, expected: str) -> None:
        result = resolve_message(self.catalogs(), "items", locale="ar", count=count)
        assert result.text == expected

    def test_resolve_falls_back_to_english(self) -> None:
        result = resolve_message(self.catalogs(), "only_en", locale="ar")
        assert result.text == "English only"
        assert result.locale == "en"

    def test_resolve_plural_fallback_language(self) -> None:
        result = resolve_message(self.catalogs(), "items", locale="fr", count=1)
        assert result.text == "1 item"
        assert result.locale == "en"
        assert result.key_used == "items.one"

    def test_resolve_missing(self) -> None:
        result = resolve_message(self.catalogs(), "nope.nope")
        assert not result.found
        assert result.text == "nope.nope"
        assert result.key_used == ""

    def test_resolve_format_error(self) -> None:
        result = resolve_message(self.catalogs(), "greet")
        assert not result.found
        assert [issue.code for issue in result.issues] == ["unknown_parameter"]

    def test_resolve_text(self) -> None:
        assert resolve_text(self.catalogs(), "greet", params={"name": "Ada"}) == "Hello Ada"

    def test_chains(self) -> None:
        assert locale_chain("ar-EG") == ("ar-EG", "ar", "en")
        assert locale_chain("en-XA") == ("en-XA", "en")
        assert fallback_chain("ar-EG", {"ar", "en"}) == ("ar", "en")
        assert fallback_chain("de", {"ar", "en"}) == ("en",)
        assert fallback_chain("de") == ("de", "en")

    def test_merge(self) -> None:
        first = LocaleCatalog("en", {"a": "A"})
        second = LocaleCatalog("en", {"a": "A2", "b": "B"})
        other = LocaleCatalog("ar", {"c": "C"})
        merged = merge_catalogs((second, other, first))
        assert [catalog.locale for catalog in merged] == ["ar", "en"]
        assert merged[1].messages == {"a": "A", "b": "B"}

    def test_missing_keys(self) -> None:
        catalog = LocaleCatalog("en", {"a": "A"})
        assert missing_keys(catalog, ("a", "b", "c")) == ("b", "c")

    def test_base_key(self) -> None:
        assert base_key("items.one") == ("items", "one")
        assert base_key("items") == ("items", "")
        assert base_key("a.b.other") == ("a.b", "other")
        assert base_key("a.b.unknown") == ("a.b.unknown", "")

    def test_catalog_issues(self) -> None:
        catalog = LocaleCatalog(
            "en",
            {
                "items.one": "{count} item",
                "items.other": "{total} items",
                "rows.one": "{count} row",
                "blank": "  ",
            },
        )
        codes = {issue.code for issue in catalog_issues(catalog)}
        assert "placeholder_mismatch" in codes
        assert "missing_plural_other" in codes
        assert "blank_message" in codes
        assert catalog_issues(LocaleCatalog("en", {"ok.one": "{n} a", "ok.other": "{n} b"})) == ()

    def test_pseudo(self) -> None:
        text = pseudo_localize("Hello {name}")
        assert text == "⟦Ĥéļļó {name}··⟧"
        catalog = pseudo_catalog(LocaleCatalog("en", {"greet": "Hello {name}"}))
        assert catalog.locale == "en-XA"
        assert catalog.messages["greet"].startswith("⟦")
        assert "{name}" in catalog.messages["greet"]
