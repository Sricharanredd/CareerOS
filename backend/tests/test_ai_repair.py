from __future__ import annotations

import json

import pytest

from app.ai.base import (
    ProviderEmptyOutput,
    ProviderInvalidOutput,
    ProviderJsonParseError,
    ProviderSchemaError,
    ProviderTruncatedOutput,
    ProviderUnsupportedFormat,
)
from app.ai.repair import validate_or_repair


def _payload(**overrides) -> dict:
    data = {
        "score": 74,
        "summary": "Good core-stack overlap; Kubernetes is not evidenced.",
        "alignment_explanation": "Python and MySQL appear in both documents.",
        "findings": [
            {
                "kind": "resume_evidence",
                "category": "matched_skill",
                "label": "Python APIs",
                "detail": "The resume shows production Python API work.",
            }
        ],
    }
    data.update(overrides)
    return data


def _valid() -> str:
    return json.dumps(_payload())


class Recorder:
    """Stands in for the adapter's regenerate call and records the hints it received."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.hints: list[str] = []

    def __call__(self, hint: str) -> str:
        self.hints.append(hint)
        return self.responses.pop(0)


def test_valid_output_is_not_repaired():
    regenerate = Recorder([])
    output = validate_or_repair(_valid(), regenerate, provider_name="stub", max_repairs=1)
    assert output.score == 74
    assert regenerate.hints == []


def test_invalid_output_is_repaired_with_a_field_hint():
    regenerate = Recorder([_valid()])
    output = validate_or_repair(
        '{"score": 200}', regenerate, provider_name="stub", max_repairs=1
    )
    assert output.score == 74
    assert len(regenerate.hints) == 1
    assert "score" in regenerate.hints[0]


def test_adapters_default_to_no_repair():
    regenerate = Recorder([_valid()])
    with pytest.raises(ProviderInvalidOutput):
        validate_or_repair("not json", regenerate, provider_name="stub")
    assert regenerate.hints == []


def test_a_second_failure_raises_invalid_json():
    regenerate = Recorder(["still not json"])
    with pytest.raises(ProviderJsonParseError) as error:
        validate_or_repair("not json", regenerate, provider_name="stub", max_repairs=1)
    assert error.value.code == "invalid_json"
    assert "JSON" in error.value.message
    assert len(regenerate.hints) == 1


def test_fenced_json_is_still_accepted():
    raw = "```json\n" + _valid() + "\n```"
    output = validate_or_repair(raw, Recorder([]), provider_name="stub")
    assert output.score == 74


def test_fenced_json_with_uppercase_language_and_surrounding_text_is_accepted():
    raw = "Here is the result:\n\n```JSON\n" + _valid() + "\n```\n\nHope this helps."
    output = validate_or_repair(raw, Recorder([]), provider_name="stub")
    assert output.score == 74


def test_json_followed_by_prose_is_accepted():
    raw = _valid() + "\n\nThis is the analysis you asked for."
    output = validate_or_repair(raw, Recorder([]), provider_name="stub")
    assert output.score == 74


def test_missing_required_field_is_a_schema_error_with_diagnostics():
    data = _payload()
    del data["findings"]
    with pytest.raises(ProviderSchemaError) as error:
        validate_or_repair(json.dumps(data), Recorder([]), provider_name="stub")

    assert error.value.code == "missing_fields"
    diagnostics = error.value.diagnostics
    assert diagnostics["stage"] == "schema"
    assert diagnostics["raw_chars"] > 0
    assert any(issue["loc"] == "findings" for issue in diagnostics["issues"])


def test_incorrect_field_type_is_a_schema_error_with_diagnostics():
    with pytest.raises(ProviderSchemaError) as error:
        validate_or_repair(
            json.dumps(_payload(score="high")), Recorder([]), provider_name="stub"
        )

    diagnostics = error.value.diagnostics
    assert any(issue["loc"] == "score" for issue in diagnostics["issues"])


def test_invalid_json_is_distinct():
    with pytest.raises(ProviderJsonParseError) as error:
        validate_or_repair("this is not json", Recorder([]), provider_name="stub")

    assert error.value.code == "invalid_json"
    assert error.value.diagnostics["stage"] == "json"


def test_empty_response_is_distinct():
    with pytest.raises(ProviderEmptyOutput) as error:
        validate_or_repair("   \n ", Recorder([]), provider_name="stub")

    assert error.value.code == "empty_response"
    assert error.value.diagnostics == {"stage": "empty", "raw_chars": 5}


def test_truncated_response_is_distinct():
    raw = (
        '{"score": 74, "summary": "ok", "alignment_explanation": "ok", '
        '"findings": [{"kind": "resume_evidence", "category": "matched_skill", '
        '"label": "x", "detail": "y"'
    )
    with pytest.raises(ProviderTruncatedOutput) as error:
        validate_or_repair(raw, Recorder([]), provider_name="stub")

    assert error.value.code == "truncated_response"
    assert error.value.diagnostics["truncated"] is True


def test_non_object_json_is_an_unsupported_format():
    with pytest.raises(ProviderUnsupportedFormat) as error:
        validate_or_repair("[1, 2, 3]", Recorder([]), provider_name="stub")

    assert error.value.code == "unsupported_response_format"
    assert error.value.diagnostics["json_type"] == "list"


def test_diagnostics_never_contain_raw_provider_text():
    marker = "SECRET_RESUME_MARKER"
    with pytest.raises(ProviderSchemaError) as error:
        validate_or_repair(
            json.dumps(_payload(summary=marker, score=200)),
            Recorder([]),
            provider_name="stub",
        )

    assert marker not in json.dumps(error.value.diagnostics)
