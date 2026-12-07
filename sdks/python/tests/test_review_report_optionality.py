import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft7Validator, RefResolver
from pydantic import ValidationError

from tidas_sdk import create_process
from tidas_sdk.generated.tidas_lciamethods import (
    ValidationReviewItem,
    ValidationReviewOption0,
)
from tidas_sdk.generated.tidas_processes import (
    ProcessDataSetModellingAndValidationValidation,
    ProcessReview,
)


SCHEMA_ROOT = Path(__file__).parents[1] / "src" / "tidas_sdk" / "schemas"


def _review_validator(dataset_type: str) -> Draft7Validator:
    data_types = json.loads((SCHEMA_ROOT / "tidas_data_types.json").read_text())
    schema = json.loads((SCHEMA_ROOT / f"tidas_{dataset_type}.json").read_text())
    if dataset_type == "processes":
        review = schema["properties"]["processDataSet"]["properties"][
            "modellingAndValidation"
        ]["properties"]["validation"]["properties"]["review"]
    else:
        review = schema["properties"]["LCIAMethodDataSet"]["properties"][
            "modellingAndValidation"
        ]["properties"]["validation"]["properties"]["review"]
    resolver = RefResolver.from_schema(
        schema,
        store={
            "tidas_data_types.json": data_types,
            "/tidas_data_types.json": data_types,
        },
    )
    return Draft7Validator(review, resolver=resolver)


def _leaf_errors(errors):
    for error in errors:
        if error.context:
            yield from _leaf_errors(error.context)
        else:
            yield error


LOCALIZED_TEXT = {"@xml:lang": "en", "#text": "Reviewed documentation"}


def _reference(kind: str) -> dict[str, Any]:
    identifier = "11111111-1111-1111-1111-111111111111" if kind == "contact data set" else "22222222-2222-2222-2222-222222222222"
    directory = "contacts" if kind == "contact data set" else "sources"
    return {
        "@type": kind,
        "@refObjectId": identifier,
        "@version": "01.00.000",
        "@uri": f"../{directory}/{identifier}.xml",
        "common:shortDescription": LOCALIZED_TEXT,
    }


def _review(dataset_type: str) -> dict[str, Any]:
    return {
        "@type": "Independent external review",
        "common:scope": {
            "@name": "Documentation",
            "common:method": {
                "@name": "Documentation" if dataset_type == "processes" else "Expert judgement"
            },
        },
        "common:reviewDetails": LOCALIZED_TEXT,
        "common:referenceToNameOfReviewerAndInstitution": _reference("contact data set"),
    }


@pytest.mark.parametrize("dataset_type", ["processes", "lciamethods"])
def test_complete_review_report_is_optional_but_validated_when_supplied(dataset_type: str) -> None:
    validator = _review_validator(dataset_type)
    review = _review(dataset_type)
    validator.validate(review)
    validator.validate(
        {**review, "common:referenceToCompleteReviewReport": _reference("source data set")}
    )
    incomplete = {
        **review,
        "common:referenceToCompleteReviewReport": {
            "@refObjectId": "22222222-2222-2222-2222-222222222222"
        },
    }
    assert list(validator.iter_errors(incomplete))


@pytest.mark.parametrize("dataset_type", ["processes", "lciamethods"])
def test_other_completed_review_fields_remain_required(dataset_type: str) -> None:
    errors = list(
        _review_validator(dataset_type).iter_errors(
            {"@type": "Independent external review"}
        )
    )
    messages = "\n".join(error.message for error in _leaf_errors(errors))
    for field in (
        "common:scope",
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
    ):
        assert field in messages


def test_process_review_pydantic_enforces_conditional_required_fields() -> None:
    assert ProcessReview.model_validate({"@type": "Not reviewed"}).type == "Not reviewed"
    assert ProcessReview.model_validate(_review("processes")).type == "Independent external review"

    with pytest.raises(ValidationError) as exc_info:
        ProcessReview.model_validate({"@type": "Independent external review"})
    rendered = str(exc_info.value)
    for field in (
        "common:scope",
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
    ):
        assert field in rendered

    with pytest.raises(ValidationError, match="common:reviewDetails"):
        ProcessReview.model_validate({**_review("processes"), "common:reviewDetails": []})

    control_path = Path(__file__).resolve().parents[3] / "test-data" / "process-exchange-amount-control.json"
    process_payload = json.loads(control_path.read_text(encoding="utf-8"))
    process_payload["processDataSet"]["modellingAndValidation"]["validation"]["review"] = {
        "@type": "Independent external review"
    }
    process = create_process(process_payload)
    assert process.validate(mode="pydantic") is False


@pytest.mark.parametrize("review_model", [ValidationReviewOption0, ValidationReviewItem])
def test_lcia_review_pydantic_enforces_conditional_required_fields(review_model: Any) -> None:
    assert review_model.model_validate({"@type": "Not reviewed"}).type == "Not reviewed"
    assert review_model.model_validate(_review("lciamethods")).type == "Independent external review"

    scope_alias_review = {
        **{k: v for k, v in _review("lciamethods").items() if k != "common:scope"},
        "scope": {
            "@name": "Documentation",
            "method": {"@name": "Expert judgement"},
        },
    }
    assert review_model.model_validate(scope_alias_review).type == "Independent external review"

    with pytest.raises(ValidationError) as exc_info:
        review_model.model_validate({"@type": "Independent external review"})
    rendered = str(exc_info.value)
    for field in (
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
        "scope",
        "common:scope",
    ):
        assert field in rendered


def test_process_review_accepts_singleton_and_ordered_non_empty_arrays() -> None:
    first = {"@type": "Not reviewed"}
    second = {"@type": "Not reviewed"}

    singleton = ProcessDataSetModellingAndValidationValidation.model_validate(
        {"review": first}
    )
    assert isinstance(singleton.review, ProcessReview)
    assert singleton.review.type == "Not reviewed"

    multiple = ProcessDataSetModellingAndValidationValidation.model_validate(
        {"review": [first, second]}
    )
    assert isinstance(multiple.review, list)
    assert [review.type for review in multiple.review] == [
        "Not reviewed",
        "Not reviewed",
    ]

    with pytest.raises(ValidationError):
        ProcessDataSetModellingAndValidationValidation.model_validate({"review": []})


def test_process_review_reports_invalid_second_item_at_index_one() -> None:
    errors = list(
        _review_validator("processes").iter_errors(
            [
                _review("processes"),
                {"@type": "Independent external review"},
            ]
        )
    )
    paths = [list(error.absolute_path) for error in _leaf_errors(errors)]
    messages = "\n".join(error.message for error in _leaf_errors(errors))
    assert paths.count([1]) >= 3
    for field in (
        "common:scope",
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
    ):
        assert field in messages


def test_process_review_pydantic_enforces_conditional_required_fields() -> None:
    assert ProcessReview.model_validate({"@type": "Not reviewed"}).type == "Not reviewed"
    assert ProcessReview.model_validate(_review("processes")).type == "Independent external review"

    with pytest.raises(ValidationError) as exc_info:
        ProcessReview.model_validate({"@type": "Independent external review"})
    rendered = str(exc_info.value)
    for field in (
        "common:scope",
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
    ):
        assert field in rendered

    with pytest.raises(ValidationError, match="common:reviewDetails"):
        ProcessReview.model_validate({**_review("processes"), "common:reviewDetails": []})

    control_path = Path(__file__).resolve().parents[3] / "test-data" / "process-exchange-amount-control.json"
    process_payload = json.loads(control_path.read_text(encoding="utf-8"))
    process_payload["processDataSet"]["modellingAndValidation"]["validation"]["review"] = {
        "@type": "Independent external review"
    }
    process = create_process(process_payload)
    assert process.validate(mode="pydantic") is False


@pytest.mark.parametrize("review_model", [ValidationReviewOption0, ValidationReviewItem])
def test_lcia_review_pydantic_enforces_conditional_required_fields(review_model: Any) -> None:
    assert review_model.model_validate({"@type": "Not reviewed"}).type == "Not reviewed"
    assert review_model.model_validate(_review("lciamethods")).type == "Independent external review"

    scope_alias_review = {
        **{k: v for k, v in _review("lciamethods").items() if k != "common:scope"},
        "scope": {
            "@name": "Documentation",
            "method": {"@name": "Expert judgement"},
        },
    }
    assert review_model.model_validate(scope_alias_review).type == "Independent external review"

    with pytest.raises(ValidationError) as exc_info:
        review_model.model_validate({"@type": "Independent external review"})
    rendered = str(exc_info.value)
    for field in (
        "common:reviewDetails",
        "common:referenceToNameOfReviewerAndInstitution",
        "scope",
        "common:scope",
    ):
        assert field in rendered
