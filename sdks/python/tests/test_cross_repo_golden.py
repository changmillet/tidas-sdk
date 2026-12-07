"""Cross-repo golden regression tests for single-exchange XML and LifeCycleModel."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re

from jsonschema import Draft7Validator
from pydantic import ValidationError
import pytest

from tidas_sdk import (
    TidasLifeCycleModel,
    TidasProcess,
    create_life_cycle_model,
    create_life_cycle_model_from_json,
    create_process_from_json,
    create_process_from_xml,
)
from tidas_sdk.schemas import load_schema
from tidas_sdk.xml.parser import dataset_from_xml

FIXTURES_DIR = Path(__file__).resolve().parents[3] / "sdks" / "typescript" / "tests" / "fixtures"
GOLDEN_SINGLE_EXCHANGE_XML_PATH = FIXTURES_DIR / "golden-single-exchange-process.xml"
GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH = FIXTURES_DIR / "golden-life-cycle-model.json"

REQUIRED_LCM_CAMEL_KEYS = (
    "lifeCycleModelDataSet",
    "lifeCycleModelInformation",
    "dataSetInformation",
    "common:UUID",
    "baseName",
    "treatmentStandardsRoutes",
    "mixAndLocationTypes",
    "functionalUnitFlowProperties",
    "classificationInformation",
    "quantitativeReference",
    "referenceToReferenceProcess",
    "processInstance",
    "@dataSetInternalID",
    "@multiplicationFactor",
    "referenceToProcess",
    "outputExchange",
    "downstreamProcess",
    "modellingAndValidation",
    "complianceDeclarations",
    "administrativeInformation",
    "common:commissionerAndGoal",
    "dataEntryBy",
    "common:timeStamp",
    "publicationAndOwnership",
    "common:dataSetVersion",
    "common:permanentDataSetURI",
)


def _collect_keys(node: object) -> set[str]:
    keys: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            keys.add(str(key))
            keys.update(_collect_keys(value))
    elif isinstance(node, list):
        for item in node:
            keys.update(_collect_keys(item))
    return keys


def test_golden_single_exchange_process_xml_parses_validates_and_roundtrips() -> None:
    xml_text = GOLDEN_SINGLE_EXCHANGE_XML_PATH.read_text(encoding="utf-8")
    assert len(re.findall(r"<exchange\b", xml_text)) == 1

    raw_parsed = dataset_from_xml(xml_text)
    raw_exchanges = raw_parsed["processDataSet"]["exchanges"]["exchange"]
    assert isinstance(raw_exchanges, list)
    assert len(raw_exchanges) == 1
    assert raw_exchanges[0]["@dataSetInternalID"] == "1"
    assert raw_exchanges[0]["exchangeDirection"] == "Output"

    process = TidasProcess.from_xml(GOLDEN_SINGLE_EXCHANGE_XML_PATH, validate_on_init=True)
    assert process.validate(mode="pydantic") is True
    assert process.validate(mode="jsonschema") is True
    assert process.validate(mode="both") is True

    # JSON round-trip preserves 1-element list and schema/model validity
    json_payload = process.to_json(mode="json")
    assert isinstance(json_payload["processDataSet"]["exchanges"]["exchange"], list)
    assert len(json_payload["processDataSet"]["exchanges"]["exchange"]) == 1

    json_text = process.to_json_string()
    parsed_json = json.loads(json_text)
    assert isinstance(parsed_json["processDataSet"]["exchanges"]["exchange"], list)
    assert len(parsed_json["processDataSet"]["exchanges"]["exchange"]) == 1

    from_json = create_process_from_json(json_text, validate=True, validation_mode="both")
    assert from_json.validate(mode="both") is True
    assert len(from_json.to_json(mode="json")["processDataSet"]["exchanges"]["exchange"]) == 1

    # XML round-trip emits exactly one <exchange> and reloads into a 1-element list
    roundtrip_xml = process.to_xml()
    assert len(re.findall(r"<exchange\b", roundtrip_xml)) == 1

    from_xml_factory = create_process_from_xml(
        roundtrip_xml, validate=True, validation_mode="pydantic"
    )
    assert from_xml_factory.validate(mode="pydantic") is True

    from_xml = TidasProcess.from_xml(roundtrip_xml, validate_on_init=True)
    assert from_xml.validate(mode="both") is True
    roundtrip_json = from_xml.to_json(mode="json")
    roundtrip_exchanges = roundtrip_json["processDataSet"]["exchanges"]["exchange"]
    assert isinstance(roundtrip_exchanges, list)
    assert len(roundtrip_exchanges) == 1
    assert roundtrip_exchanges[0]["@dataSetInternalID"] == "1"
    assert roundtrip_exchanges[0]["meanAmount"] == "1"
    assert roundtrip_exchanges[0]["resultingAmount"] == "1"
    assert (
        roundtrip_json["processDataSet"]["processInformation"]["dataSetInformation"]["common:UUID"]
        == "66666666-6666-4666-8666-666666666666"
    )


def test_golden_life_cycle_model_validates_serializes_and_preserves_exact_casing() -> None:
    raw_json_text = GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH.read_text(encoding="utf-8")
    golden_payload = json.loads(raw_json_text)

    assert "lifeCycleModelDataSet" in golden_payload
    assert "lifecycleModelDataSet" not in golden_payload

    model = create_life_cycle_model_from_json(
        GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH,
        validate=True,
        validation_mode="both",
    )
    assert isinstance(model, TidasLifeCycleModel)
    assert model.validate(mode="pydantic") is True
    assert model.validate(mode="jsonschema") is True
    assert model.validate(mode="both") is True

    # Serialized JSON preserves exact camelCase/PascalCase keys and never emits wrong casing
    serialized_dict = model.to_json(mode="json")
    assert list(serialized_dict.keys()) == ["lifeCycleModelDataSet"]
    assert "lifecycleModelDataSet" not in serialized_dict

    serialized_json = model.to_json_string()
    assert '"lifeCycleModelDataSet"' in serialized_json
    assert '"lifeCycleModelInformation"' in serialized_json
    assert "lifecycleModelDataSet" not in serialized_json
    assert "lifecycleModelInformation" not in serialized_json

    reparsed_dict = json.loads(serialized_json)
    all_keys = _collect_keys(reparsed_dict)
    for expected_key in REQUIRED_LCM_CAMEL_KEYS:
        assert expected_key in all_keys, f"Missing expected key: {expected_key}"
    assert "lifecycleModelDataSet" not in all_keys
    assert "lifecycleModelInformation" not in all_keys

    # JSON round-trip validates in both modes
    reloaded_from_json = create_life_cycle_model_from_json(
        serialized_json,
        validate=True,
        validation_mode="both",
    )
    assert reloaded_from_json.validate(mode="both") is True
    assert (
        reloaded_from_json.to_json(mode="json")["lifeCycleModelDataSet"][
            "lifeCycleModelInformation"
        ]["dataSetInformation"]["common:UUID"]
        == "e05e869c-b9bc-4cc6-b672-85e4dfa8d208"
    )

    # XML round-trip preserves exact <lifeCycleModelDataSet> / <lifeCycleModelInformation> casing
    xml_output = model.to_xml()
    assert "<lifeCycleModelDataSet " in xml_output
    assert "<lifeCycleModelInformation>" in xml_output
    assert "lifecycleModelDataSet" not in xml_output
    assert "lifecycleModelInformation" not in xml_output

    parsed_from_xml = dataset_from_xml(xml_output)
    assert list(parsed_from_xml.keys()) == ["lifeCycleModelDataSet"]
    assert "lifeCycleModelInformation" in parsed_from_xml["lifeCycleModelDataSet"]
    assert "lifecycleModelInformation" not in parsed_from_xml["lifeCycleModelDataSet"]

    reloaded_from_xml = create_life_cycle_model(parsed_from_xml)
    assert reloaded_from_xml.validate(mode="pydantic") is True

    # Constructing with validate_on_init=True validates via Pydantic and coerces XML text integers
    validated_from_json = TidasLifeCycleModel(deepcopy(golden_payload), validate_on_init=True)
    assert validated_from_json.validate(mode="pydantic") is True
    assert validated_from_json.validate(mode="both") is True

    validated_from_xml = TidasLifeCycleModel(parsed_from_xml, validate_on_init=True)
    assert validated_from_xml.validate(mode="pydantic") is True
    assert validated_from_xml.validate(mode="jsonschema") is True
    assert validated_from_xml.validate(mode="both") is True
    assert (
        validated_from_xml.to_json(mode="json")["lifeCycleModelDataSet"][
            "lifeCycleModelInformation"
        ]["quantitativeReference"]["referenceToReferenceProcess"]
        == 0
    )

    # Explicitly setting conflicting optional fields to None still fails Pydantic revalidation
    explicit_null_payload = deepcopy(golden_payload)
    first_proc = explicit_null_payload["lifeCycleModelDataSet"]["lifeCycleModelInformation"][
        "technology"
    ]["processes"]["processInstance"][0]
    first_proc["scalingFactor"] = None
    first_proc["scalingFactors"] = None
    explicit_null_model = create_life_cycle_model(explicit_null_payload, validate=False)
    assert explicit_null_model.validate(mode="pydantic") is False

    # Coerced XML payload also passes both validators via the standard factory
    coerced_from_xml = deepcopy(parsed_from_xml)
    qref = coerced_from_xml["lifeCycleModelDataSet"]["lifeCycleModelInformation"][
        "quantitativeReference"
    ]
    qref["referenceToReferenceProcess"] = int(qref["referenceToReferenceProcess"])
    reloaded_both = create_life_cycle_model(
        coerced_from_xml,
        validate=True,
        validation_mode="both",
    )
    assert reloaded_both.validate(mode="both") is True


def test_life_cycle_model_rejects_misspelled_root_key() -> None:
    golden_payload = json.loads(GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH.read_text(encoding="utf-8"))
    wrong_case_payload = {"lifecycleModelDataSet": deepcopy(golden_payload["lifeCycleModelDataSet"])}

    # Pydantic validation rejects the wrong-cased root key and requires lifeCycleModelDataSet
    with pytest.raises(ValidationError) as exc_info:
        TidasLifeCycleModel(wrong_case_payload, validate_on_init=True)
    assert any(err["loc"] == ("lifeCycleModelDataSet",) for err in exc_info.value.errors())

    with pytest.raises(ValidationError):
        create_life_cycle_model(wrong_case_payload, validate=True, validation_mode="pydantic")

    # Shipped JSON Schema also requires lifeCycleModelDataSet at the root
    schema = load_schema("tidas_lifecyclemodels.json")
    errors = list(Draft7Validator(schema).iter_errors(wrong_case_payload))
    assert any(
        err.validator == "required" and "'lifeCycleModelDataSet'" in err.message
        for err in errors
    )
