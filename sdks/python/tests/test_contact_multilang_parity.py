from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tidas_sdk import create_contact
from tidas_sdk.core.multilang import MultiLangList, deep_wrap_multilang


def _localized_text(text: str) -> dict[str, str]:
    return {"@xml:lang": "en", "#text": text}


def _reference_payload(*, type_name: str, ref_object_id: str, short_description: str) -> dict[str, object]:
    return {
        "@type": type_name,
        "@refObjectId": ref_object_id,
        "@version": "01.00.000",
        "@uri": f"https://example.com/{ref_object_id}",
        "common:shortDescription": _localized_text(short_description),
    }


def _contact_payload() -> dict[str, object]:
    return {
        "contactDataSet": {
            "@xmlns": "http://lca.jrc.it/ILCD/Contact",
            "@xmlns:common": "http://lca.jrc.it/ILCD/Common",
            "@xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "@version": "1.1",
            "@xsi:schemaLocation": "http://lca.jrc.it/ILCD/Contact ../../schemas/ILCD_ContactDataSet.xsd",
            "contactInformation": {
                "dataSetInformation": {
                    "common:UUID": "08b5c3f5-e917-4fec-a883-28cb7bc2e604",
                    "common:shortName": _localized_text("ZMJ"),
                    "common:name": [_localized_text("Zhong Miaojiu")],
                    "classificationInformation": {
                        "common:classification": {
                            "common:class": {
                                "@level": "0",
                                "@classId": "contact",
                                "#text": "Contact",
                            }
                        }
                    },
                }
            },
            "administrativeInformation": {
                "dataEntryBy": {
                    "common:timeStamp": "2026-04-02T00:00:00",
                    "common:referenceToDataSetFormat": _reference_payload(
                        type_name="source data set",
                        ref_object_id="00000000-0000-0000-0000-000000000001",
                        short_description="ILCD format reference",
                    ),
                },
                "publicationAndOwnership": {
                    "common:dataSetVersion": "01.01.000",
                    "common:referenceToOwnershipOfDataSet": _reference_payload(
                        type_name="contact data set",
                        ref_object_id="00000000-0000-0000-0000-000000000002",
                        short_description="Owner contact reference",
                    ),
                },
            },
        }
    }


def test_deep_wrap_multilang_wraps_nested_single_item_dicts() -> None:
    payload = {
        "contactDataSet": {
            "contactInformation": {
                "dataSetInformation": {
                    "common:shortName": _localized_text("ZMJ"),
                }
            }
        }
    }

    wrapped = deep_wrap_multilang(payload)
    short_name = wrapped["contactDataSet"]["contactInformation"]["dataSetInformation"]["common:shortName"]

    assert isinstance(short_name, MultiLangList)
    assert short_name.get_text() == "ZMJ"


def test_contact_pydantic_validation_accepts_single_object_multilang_fields() -> None:
    entity = create_contact(_contact_payload())

    assert entity.validate(mode="pydantic") is True

    short_name = entity.contact_data_set.contact_information.data_set_information.common_short_name
    assert isinstance(short_name, MultiLangList)
    assert short_name.get_text() == "ZMJ"


def test_contact_pydantic_rejects_duplicates_inside_one_declared_field() -> None:
    payload = deepcopy(_contact_payload())
    info = payload["contactDataSet"]["contactInformation"]["dataSetInformation"]
    info["common:name"] = [_localized_text("First name"), _localized_text("Second name")]
    entity = create_contact(payload)
    before = entity.to_json()

    assert entity.validate(mode="pydantic") is False
    error = entity.last_validation_error()
    assert error is not None
    duplicate = next(issue for issue in error.errors() if issue["type"] == "duplicate_language_entry")
    assert duplicate["ctx"] == {"language": "en", "index": 1, "first_index": 0}
    assert entity.to_json() == before

    info["common:name"][1]["@xml:lang"] = "de"
    assert create_contact(payload).validate(mode="pydantic") is True


def test_contact_pydantic_validation_still_rejects_empty_reference_objects() -> None:
    payload = deepcopy(_contact_payload())
    data_set_information = payload["contactDataSet"]["contactInformation"]["dataSetInformation"]
    publication_and_ownership = payload["contactDataSet"]["administrativeInformation"]["publicationAndOwnership"]

    data_set_information["referenceToContact"] = {}
    data_set_information["referenceToLogo"] = {}
    publication_and_ownership["common:referenceToPrecedingDataSetVersion"] = {}

    entity = create_contact(payload)

    assert entity.validate(mode="pydantic") is False

    error = entity.last_validation_error()
    assert error is not None

    rendered = str(error)
    assert "referenceToContact" in rendered or "reference_to_contact" in rendered
    assert "referenceToLogo" in rendered or "reference_to_logo" in rendered
    assert (
        "referenceToPrecedingDataSetVersion" in rendered
        or "common_reference_to_preceding_data_set_version" in rendered
    )
    assert "common:shortName" not in rendered
    assert "common_short_name" not in rendered


def test_contact_preserves_invalid_multilang_entries_and_enforces_bounds_and_required() -> None:
    # 1. Invalid entry with empty @xml:lang must not be silently dropped on init
    payload_empty_lang = deepcopy(_contact_payload())
    info = payload_empty_lang["contactDataSet"]["contactInformation"]["dataSetInformation"]
    info["common:name"] = [
        {"@xml:lang": "en", "#text": "OK"},
        {"@xml:lang": "", "#text": "bad"},
    ]
    contact_empty_lang = create_contact(payload_empty_lang)
    dumped_names = contact_empty_lang.to_json(mode="json")["contactDataSet"][
        "contactInformation"
    ]["dataSetInformation"]["common:name"]
    assert len(dumped_names) == 2
    assert dumped_names[1] == {"@xml:lang": "", "#text": "bad"}
    assert contact_empty_lang.validate(mode="pydantic") is False
    assert contact_empty_lang.validate(mode="jsonschema") is False

    # 2. Missing #text entry must not be dropped and must fail validation
    payload_missing_text = deepcopy(_contact_payload())
    payload_missing_text["contactDataSet"]["contactInformation"]["dataSetInformation"][
        "common:name"
    ] = [{"@xml:lang": "en"}]
    contact_missing_text = create_contact(payload_missing_text)
    assert contact_missing_text.validate(mode="pydantic") is False
    assert contact_missing_text.validate(mode="jsonschema") is False

    # 3. Required StringMultiLang field rejects empty list []
    payload_empty_required = deepcopy(_contact_payload())
    payload_empty_required["contactDataSet"]["contactInformation"]["dataSetInformation"][
        "common:shortName"
    ] = []
    assert create_contact(payload_empty_required).validate(mode="pydantic") is False

    # 4. StringMultiLang (500) and STMultiLang (1000) enforce exact length limits
    payload_ok_bounds = deepcopy(_contact_payload())
    ok_info = payload_ok_bounds["contactDataSet"]["contactInformation"]["dataSetInformation"]
    ok_info["common:shortName"] = [_localized_text("a" * 500)]
    ok_info["contactAddress"] = [_localized_text("b" * 1000)]
    assert create_contact(payload_ok_bounds).validate(mode="pydantic") is True

    payload_too_long_500 = deepcopy(payload_ok_bounds)
    payload_too_long_500["contactDataSet"]["contactInformation"]["dataSetInformation"][
        "common:shortName"
    ] = [_localized_text("a" * 501)]
    assert create_contact(payload_too_long_500).validate(mode="pydantic") is False

    payload_too_long_1000 = deepcopy(payload_ok_bounds)
    payload_too_long_1000["contactDataSet"]["contactInformation"]["dataSetInformation"][
        "contactAddress"
    ] = [_localized_text("b" * 1001)]
    assert create_contact(payload_too_long_1000).validate(mode="pydantic") is False
