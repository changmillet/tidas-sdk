import json
from pathlib import Path
from typing import Any

from tidas_sdk import TidasProcess, create_process, create_process_from_xml
from tidas_sdk.xml.parser import dataset_from_xml


SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<processDataSet xmlns="http://lca.jrc.it/ILCD/Process"
                xmlns:common="http://lca.jrc.it/ILCD/Common"
                xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
                version="1.1"
                locations="../ILCDLocations.xml"
                xsi:schemaLocation="http://lca.jrc.it/ILCD/Process ../../schemas/ILCD_ProcessDataSet.xsd">
  <processInformation>
    <dataSetInformation>
      <common:UUID>123e4567-e89b-12d3-a456-426614174000</common:UUID>
      <name>
        <baseName xml:lang="en">Sample Process</baseName>
      </name>
    </dataSetInformation>
    <quantitativeReference type="Reference flow(s)">
      <referenceToReferenceFlow>1</referenceToReferenceFlow>
      <functionalUnitOrOther xml:lang="en">1 kg of output</functionalUnitOrOther>
    </quantitativeReference>
  </processInformation>
  <administrativeInformation>
    <dataEntryBy>
      <common:timeStamp>2024-01-01T00:00:00Z</common:timeStamp>
    </dataEntryBy>
    <publicationAndOwnership/>
  </administrativeInformation>
</processDataSet>
"""


def _write_xml(tmp_path: Path) -> Path:
    xml_path = tmp_path / "process.xml"
    xml_path.write_text(SAMPLE_XML, encoding="utf-8")
    return xml_path


def _extract_multilang_text(value: Any) -> str:
    if isinstance(value, list):
        return value[0]["#text"]
    return value["#text"]


def test_tidas_process_from_xml(tmp_path: Path) -> None:
    xml_path = _write_xml(tmp_path)

    process = TidasProcess.from_xml(xml_path)
    dataset = process.to_json()

    info = dataset["processDataSet"]["processInformation"]
    assert info["dataSetInformation"]["common:UUID"] == "123e4567-e89b-12d3-a456-426614174000"
    assert _extract_multilang_text(info["dataSetInformation"]["name"]["baseName"]) == "Sample Process"
    assert info["quantitativeReference"]["@type"] == "Reference flow(s)"
    assert _extract_multilang_text(info["quantitativeReference"]["functionalUnitOrOther"]) == "1 kg of output"

    xml_output = process.to_xml()
    assert "<processDataSet" in xml_output
    assert "<baseName" in xml_output


def test_factory_create_process_from_xml(tmp_path: Path) -> None:
    xml_path = _write_xml(tmp_path)
    process = create_process_from_xml(xml_path)
    dataset = process.to_json()
    assert (
        _extract_multilang_text(
            dataset["processDataSet"]["processInformation"]["dataSetInformation"]["name"]["baseName"]
        )
        == "Sample Process"
    )


def test_single_exchange_process_xml_roundtrips_and_validates() -> None:
    control_path = (
        Path(__file__).resolve().parents[3]
        / "test-data"
        / "process-exchange-amount-control.json"
    )
    payload = json.loads(control_path.read_text(encoding="utf-8"))
    payload["processDataSet"]["exchanges"]["exchange"] = [
        payload["processDataSet"]["exchanges"]["exchange"][0]
    ]

    process = create_process(payload)
    xml_output = process.to_xml()
    assert xml_output.count("<exchange ") == 1

    reloaded = TidasProcess.from_xml(xml_output)
    reloaded_exchanges = reloaded.to_json(mode="json")["processDataSet"]["exchanges"]["exchange"]
    assert isinstance(reloaded_exchanges, list)
    assert len(reloaded_exchanges) == 1
    assert reloaded.validate(mode="pydantic") is True

    validated = TidasProcess.from_xml(xml_output, validate_on_init=True)
    assert validated.validate(mode="both") is True


def test_single_elementary_flow_category_xml_remains_list() -> None:
    parsed = dataset_from_xml(
        """<?xml version="1.0" encoding="UTF-8"?>
<flowDataSet xmlns="http://lca.jrc.it/ILCD/Flow" xmlns:common="http://lca.jrc.it/ILCD/Common">
  <flowInformation>
    <dataSetInformation>
      <classificationInformation>
        <common:elementaryFlowCategorization>
          <common:category level="0" catId="1">Emissions</common:category>
        </common:elementaryFlowCategorization>
      </classificationInformation>
    </dataSetInformation>
  </flowInformation>
</flowDataSet>"""
    )
    categories = parsed["flowDataSet"]["flowInformation"]["dataSetInformation"][
        "classificationInformation"
    ]["common:elementaryFlowCategorization"]["common:category"]
    assert isinstance(categories, list)
    assert len(categories) == 1
