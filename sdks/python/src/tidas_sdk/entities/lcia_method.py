"""
High level wrapper for LCIAMethod datasets.
"""
from __future__ import annotations

from typing import Any, Mapping, cast
from uuid import uuid4

from ..core.base import TidasEntity
from ..generated.tidas_lciamethods import (
    LCIAMethodDataSetAdministrativeInformationDataEntryBy,
    LCIAMethodDataSetAdministrativeInformationPublicationAndOwnership,
    LCIAMethodDataSetLCIAMethodInformationDataSetInformation,
    Lciamethods,
    LciamethodsLCIAMethodDataSet,
    LciamethodsLCIAMethodDataSetAdministrativeInformation,
    LciamethodsLCIAMethodDataSetLCIAMethodInformation,
)
from .utils import default_timestamp, ensure_model, ensure_multilang


class TidasLCIAMethod(TidasEntity[Lciamethods]):
    schema_name = "tidas_lciamethods.json"

    def __init__(
        self,
        initial_data: dict[str, Any] | Lciamethods | None = None,
        *,
        validate_on_init: bool = False,
    ) -> None:
        super().__init__(Lciamethods, initial_data, validate_on_init=validate_on_init)

    @property
    def lcia_method_data_set(self) -> LciamethodsLCIAMethodDataSet:
        return cast(LciamethodsLCIAMethodDataSet, getattr(self.model, "lcia_method_data_set"))

    @lcia_method_data_set.setter
    def lcia_method_data_set(self, value: LciamethodsLCIAMethodDataSet | Mapping[str, Any]) -> None:
        TidasEntity.__setattr__(self, "lcia_method_data_set", value)

    def ensure_defaults(self) -> None:
        dataset = ensure_model(self, "lcia_method_data_set", LciamethodsLCIAMethodDataSet)
        if not getattr(dataset, "xmlns", None):
            dataset.xmlns = "http://lca.jrc.it/ILCD/LCIAMethod"
        if not getattr(dataset, "xmlns_common", None):
            dataset.xmlns_common = "http://lca.jrc.it/ILCD/Common"
        if not getattr(dataset, "xmlns_xsi", None):
            dataset.xmlns_xsi = "http://www.w3.org/2001/XMLSchema-instance"
        if not getattr(dataset, "version", None):
            dataset.version = "1.1"
        if not getattr(dataset, "xsi_schema_location", None):
            dataset.xsi_schema_location = (
                "http://lca.jrc.it/ILCD/LCIAMethod ../../schemas/ILCD_LCIAMethodDataSet.xsd"
            )

        method_info = ensure_model(
            dataset,
            "lcia_method_information",
            LciamethodsLCIAMethodDataSetLCIAMethodInformation,
        )
        data_info = ensure_model(
            method_info,
            "data_set_information",
            LCIAMethodDataSetLCIAMethodInformationDataSetInformation,
        )
        if not getattr(data_info, "common_uuid", None):
            data_info.common_uuid = str(uuid4())
        ensure_multilang(data_info, "common_name")
        ensure_multilang(data_info, "common_synonyms")
        ensure_multilang(data_info, "common_general_comment")

        admin = ensure_model(
            dataset,
            "administrative_information",
            LciamethodsLCIAMethodDataSetAdministrativeInformation,
        )
        data_entry = ensure_model(
            admin,
            "data_entry_by",
            LCIAMethodDataSetAdministrativeInformationDataEntryBy,
        )
        if getattr(data_entry, "common_time_stamp", None) is None:
            data_entry.common_time_stamp = default_timestamp()
        ensure_model(
            admin,
            "publication_and_ownership",
            LCIAMethodDataSetAdministrativeInformationPublicationAndOwnership,
        )
