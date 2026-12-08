from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import pytest

from tidas_sdk import (
    create_contact,
    create_flow,
    create_flow_property,
    create_lcia_method,
    create_life_cycle_model,
    create_process,
    create_source,
    create_unit_group,
)
from tidas_sdk.xml.serializer import dataset_to_xml

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
TEST_DATA_DIR = Path(__file__).resolve().parents[3] / "test-data"
RFC3339_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


def _entity_seed(root_key: str, info_key: str, extra_attrs: dict[str, str] | None = None) -> dict[str, object]:
    root: dict[str, object] = {
        "@xmlns": f"http://lca.jrc.it/ILCD/{root_key}",
        "@xmlns:common": "http://lca.jrc.it/ILCD/Common",
        "@xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "@version": "1.1",
        "@xsi:schemaLocation": "http://lca.jrc.it/ILCD/Example.xsd",
        info_key: {"dataSetInformation": {"common:UUID": "11111111-1111-4111-8111-111111111111"}},
        "administrativeInformation": {"dataEntryBy": {"common:timeStamp": None}},
    }
    if extra_attrs:
        root.update(extra_attrs)
    return {root_key: root}


def _minimal_entity_cases():
    return [
        ("contact", create_contact, _entity_seed("contactDataSet", "contactInformation"), "contactDataSet"),
        (
            "flow",
            create_flow,
            _entity_seed(
                "flowDataSet",
                "flowInformation",
                {
                    "@xmlns:ecn": "http://eplca.jrc.ec.europa.eu/ILCD/Extensions/2018/ECNumber",
                    "@locations": "../ILCDLocations.xml",
                },
            ),
            "flowDataSet",
        ),
        ("flow_property", create_flow_property, _entity_seed("flowPropertyDataSet", "flowPropertiesInformation"), "flowPropertyDataSet"),
        ("lcia_method", create_lcia_method, _entity_seed("LCIAMethodDataSet", "LCIAMethodInformation"), "LCIAMethodDataSet"),
        (
            "life_cycle_model",
            create_life_cycle_model,
            _entity_seed(
                "lifeCycleModelDataSet",
                "lifeCycleModelInformation",
                {
                    "@xmlns:acme": "http://acme.com/custom",
                    "@locations": "../ILCDLocations.xml",
                },
            ),
            "lifeCycleModelDataSet",
        ),
        ("process", create_process, {}, "processDataSet"),
        ("source", create_source, _entity_seed("sourceDataSet", "sourceInformation"), "sourceDataSet"),
        ("unit_group", create_unit_group, _entity_seed("unitGroupDataSet", "unitGroupInformation"), "unitGroupDataSet"),
    ]


@pytest.mark.parametrize(
    ("entity_name", "factory", "seed", "root_key"),
    _minimal_entity_cases(),
)
def test_all_entities_serialize_json_string_and_rfc3339_xml_timestamps(
    entity_name: str,
    factory,
    seed: dict[str, object],
    root_key: str,
) -> None:
    entity = factory(deepcopy(seed))

    raw_ts = entity.to_json(mode="python")[root_key]["administrativeInformation"][
        "dataEntryBy"
    ]["common:timeStamp"]
    assert isinstance(raw_ts, datetime), f"{entity_name} should default to datetime"

    json_text = entity.to_json_string()
    parsed = json.loads(json_text)
    ts = parsed[root_key]["administrativeInformation"]["dataEntryBy"]["common:timeStamp"]
    assert isinstance(ts, str), f"{entity_name} timestamp should serialize to string"
    assert RFC3339_TIMESTAMP_RE.fullmatch(ts), f"{entity_name} invalid JSON timestamp: {ts}"

    xml_text = entity.to_xml()
    match = re.search(r"<common:timeStamp>([^<]+)</common:timeStamp>", xml_text)
    assert match is not None, f"{entity_name} missing <common:timeStamp> in XML"
    assert RFC3339_TIMESTAMP_RE.fullmatch(match.group(1)), (
        f"{entity_name} invalid XML timestamp: {match.group(1)}"
    )


def test_dataset_to_xml_formats_native_datetime_as_rfc3339() -> None:
    xml_text = dataset_to_xml(
        {
            "root": {
                "common:timeStamp": datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
            }
        }
    )
    assert "<common:timeStamp>2026-01-02T03:04:05Z</common:timeStamp>" in xml_text


@pytest.mark.parametrize("bad_timestamp", ["not-a-date", "2026-02-30T00:00:00Z", ""])
def test_flow_preserves_invalid_timestamp_and_rejects_in_both_modes(bad_timestamp: str) -> None:
    payload = json.loads(
        (FIXTURES_DIR / "flow-validation-parity.json").read_text(encoding="utf-8")
    )
    payload["flowDataSet"]["modellingAndValidation"]["LCIMethod"]["typeOfDataSet"] = (
        "Elementary flow"
    )
    payload["flowDataSet"]["flowInformation"]["dataSetInformation"]["name"]["baseName"][0][
        "#text"
    ] = "Clean flow name"
    payload["flowDataSet"]["flowInformation"]["dataSetInformation"]["common:synonyms"][0][
        "#text"
    ] = "clean synonym"
    payload["flowDataSet"]["administrativeInformation"]["dataEntryBy"]["common:timeStamp"] = (
        bad_timestamp
    )

    flow = create_flow(payload)

    assert (
        flow.flow_data_set.administrative_information.data_entry_by.common_time_stamp
        == bad_timestamp
    )
    assert flow.validate(mode="pydantic") is False
    assert flow.validate(mode="jsonschema") is False


@pytest.mark.parametrize("bad_timestamp", ["not-a-date", "2026-02-30T00:00:00Z", ""])
def test_process_preserves_invalid_timestamp_and_rejects_in_both_modes(bad_timestamp: str) -> None:
    payload = json.loads(
        (TEST_DATA_DIR / "process-exchange-amount-control.json").read_text(encoding="utf-8")
    )
    payload["processDataSet"]["administrativeInformation"]["dataEntryBy"]["common:timeStamp"] = (
        bad_timestamp
    )

    process = create_process(payload)

    assert (
        process.process_data_set.administrative_information.data_entry_by.common_time_stamp
        == bad_timestamp
    )
    assert process.validate(mode="pydantic") is False
    assert process.validate(mode="jsonschema") is False


def test_date_only_timestamp_is_not_mutated_to_datetime_now() -> None:
    payload = json.loads(
        (TEST_DATA_DIR / "process-exchange-amount-control.json").read_text(encoding="utf-8")
    )
    payload["processDataSet"]["administrativeInformation"]["dataEntryBy"]["common:timeStamp"] = (
        "2026-01-01"
    )

    process = create_process(payload)
    assert (
        process.process_data_set.administrative_information.data_entry_by.common_time_stamp
        == "2026-01-01"
    )
    assert process.validate(mode="jsonschema") is False


@pytest.mark.parametrize(
    ("entity_name", "factory", "root_key", "info_key"),
    [
        ("contact", create_contact, "contactDataSet", "contactInformation"),
        ("flow", create_flow, "flowDataSet", "flowInformation"),
        ("flow_property", create_flow_property, "flowPropertyDataSet", "flowPropertiesInformation"),
        ("lcia_method", create_lcia_method, "LCIAMethodDataSet", "LCIAMethodInformation"),
        ("life_cycle_model", create_life_cycle_model, "lifeCycleModelDataSet", "lifeCycleModelInformation"),
        ("process", create_process, "processDataSet", "processInformation"),
        ("source", create_source, "sourceDataSet", "sourceInformation"),
        ("unit_group", create_unit_group, "unitGroupDataSet", "unitGroupInformation"),
    ],
)
def test_all_entities_construct_from_empty_dict_and_preserve_empty_timestamp(
    entity_name: str,
    factory,
    root_key: str,
    info_key: str,
) -> None:
    empty_entity = factory({})
    dumped = empty_entity.to_json(mode="json")
    dataset = dumped[root_key]
    assert dataset["@xmlns"], f"{entity_name} should populate default @xmlns"
    assert dataset[info_key]["dataSetInformation"]["common:UUID"], (
        f"{entity_name} should populate default common:UUID"
    )
    ts = dataset["administrativeInformation"]["dataEntryBy"]["common:timeStamp"]
    assert RFC3339_TIMESTAMP_RE.fullmatch(ts), f"{entity_name} default timestamp invalid: {ts}"

    empty_ts_entity = factory(
        {
            root_key: {
                "administrativeInformation": {
                    "dataEntryBy": {"common:timeStamp": ""},
                }
            }
        }
    )
    assert (
        empty_ts_entity.to_json(mode="json")[root_key]["administrativeInformation"]["dataEntryBy"][
            "common:timeStamp"
        ]
        == ""
    )
    assert empty_ts_entity.validate(mode="pydantic") is False
