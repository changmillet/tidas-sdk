"""
Core abstractions shared by all generated entities.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableSequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import (
    Any,
    ClassVar,
    Generic,
    Literal,
    Protocol,
    Sequence,
    TypeVar,
    cast,
    get_args,
    get_origin,
)

import fastjsonschema  # type: ignore[import-untyped]
from jsonschema import FormatChecker, ValidationError as JsonSchemaValidationError, validators  # type: ignore[import-untyped]
from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError as PydanticValidationError,
    model_validator,
)
from referencing import Registry, Resource

from .cas_number import is_valid_cas_number
from .multilang import MultiLangList, deep_wrap_multilang, validate_multilang_entries
from tidas_sdk.schemas import load_schema, load_schema_store, schema_exists

_FORMAT_CHECKER = FormatChecker()
_RFC3339_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$"
)


@_FORMAT_CHECKER.checks("cas-number")
def _is_jsonschema_cas_number(value: object) -> bool:
    return not isinstance(value, str) or is_valid_cas_number(value)


@_FORMAT_CHECKER.checks("date-time")
def _is_jsonschema_date_time(value: object) -> bool:
    if not isinstance(value, str):
        return True
    if not _RFC3339_DATETIME_RE.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        return False
    return True


class TidasBaseModel(BaseModel):
    """
    Base configuration for every generated Pydantic model.
    """

    model_config = ConfigDict(
        populate_by_name=True,
        validate_assignment=False,
        extra="allow",
        arbitrary_types_allowed=True,
        use_enum_values=True,
    )

    @model_validator(mode="after")
    def _validate_multilang_fields(self) -> "TidasBaseModel":
        for field_name in self.__class__.model_fields:
            try:
                value = getattr(self, field_name)
            except AttributeError:
                continue
            if isinstance(value, MultiLangList):
                validate_multilang_entries(value)
        return self


ModelT = TypeVar("ModelT", bound=TidasBaseModel)

ValidationMode = Literal["pydantic", "jsonschema", "both"]


class FastJsonSchemaValidator(Protocol):
    def __call__(self, data: Any) -> Any:
        """
        Validate data and return the validated payload when it passes.
        """


@dataclass(frozen=True)
class JsonSchemaValidators:
    strict_validator: Any
    fast_validator: FastJsonSchemaValidator | None


def _fast_jsonschema_schema_handler(uri: str) -> dict[str, Any]:
    schema_name = Path(uri.split("#", 1)[0]).name
    if not schema_name:
        raise fastjsonschema.JsonSchemaDefinitionException(
            f"Unsupported empty schema reference: {uri}"
        )
    schema = load_schema(schema_name)
    return _normalize_fast_jsonschema_schema({**schema, "$id": schema_name})


def _normalize_fast_jsonschema_schema(node: Any) -> Any:
    if isinstance(node, dict):
        normalized = {
            key: _normalize_fast_jsonschema_schema(value) for key, value in node.items()
        }
        if normalized.get("then") == {}:
            normalized.pop("then")
        if normalized.get("else") == {}:
            normalized.pop("else")
        return normalized
    if isinstance(node, list):
        return [_normalize_fast_jsonschema_schema(value) for value in node]
    return node


@lru_cache(maxsize=1)
def _fast_jsonschema_handlers() -> dict[str, Any]:
    handlers: dict[str, Any] = {"": _fast_jsonschema_schema_handler}
    for schema_name in load_schema_store():
        if not schema_name.endswith(".json"):
            continue
        normalized_name = Path(schema_name).name
        handlers[normalized_name] = _fast_jsonschema_schema_handler
        handlers[f"./{normalized_name}"] = _fast_jsonschema_schema_handler
    return handlers


def _compile_fast_jsonschema_definition(
    schema_name: str, schema_definition: dict[str, Any]
) -> FastJsonSchemaValidator:
    schema = _normalize_fast_jsonschema_schema(
        {**schema_definition, "$id": schema_name}
    )
    return cast(
        FastJsonSchemaValidator,
        fastjsonschema.compile(
            schema,
            handlers=_fast_jsonschema_handlers(),
            formats={
                "cas-number": _is_jsonschema_cas_number,
                "date-time": _is_jsonschema_date_time,
            },
            use_default=False,
        ),
    )


@lru_cache(maxsize=1)
def _build_cached_schema_registry() -> Registry:
    registry = Registry()
    for uri, schema in load_schema_store().items():
        registry = registry.with_resource(uri, Resource.from_contents(schema))
    return registry


@lru_cache(maxsize=None)
def _get_jsonschema_validator(schema_name: str) -> JsonSchemaValidators:
    schema = load_schema(schema_name)
    validator_cls = validators.validator_for(schema)
    validator_cls.check_schema(schema)
    strict_validator = validator_cls(
        schema,
        registry=_build_cached_schema_registry(),
        format_checker=_FORMAT_CHECKER,
    )
    try:
        fast_validator = _compile_fast_jsonschema_definition(schema_name, schema)
    except Exception:
        fast_validator = None
    return JsonSchemaValidators(strict_validator, fast_validator)


class TidasEntity(Generic[ModelT]):
    """
    Runtime wrapper around generated Pydantic models.
    """

    schema_name: ClassVar[str | None] = None
    _model_cls: type[ModelT]
    _model: ModelT
    _last_pydantic_error: PydanticValidationError | None
    _last_jsonschema_errors: list[str] | None

    def __init__(
        self,
        model_cls: type[ModelT],
        initial_data: Mapping[str, Any] | ModelT | None = None,
        *,
        validate_on_init: bool = False,
    ) -> None:
        object.__setattr__(self, "_model_cls", model_cls)
        payload: Mapping[str, Any]
        if isinstance(initial_data, model_cls):
            object.__setattr__(self, "_model", initial_data)
        else:
            payload = cast(Mapping[str, Any], initial_data or {})
            wrapped = deep_wrap_multilang(deepcopy(payload))
            if validate_on_init:
                model = model_cls.model_validate(wrapped)
            else:
                prepared = self._prepare_partial_payload(model_cls, wrapped)
                model = model_cls.model_construct(**prepared)
            object.__setattr__(self, "_model", model)
        object.__setattr__(self, "_last_pydantic_error", None)
        object.__setattr__(self, "_last_jsonschema_errors", None)
        self.ensure_defaults()

    @property
    def model(self) -> ModelT:
        """
        Expose the underlying Pydantic model for advanced scenarios.
        """
        return self._model

    # -- mutation helpers -----------------------------------------------------------------

    def update(self, data: Mapping[str, Any]) -> None:
        """
        Merge incoming dict-like data into the entity, bypassing validation.
        """
        for key, value in data.items():
            setattr(self, key, deep_wrap_multilang(value))

    def to_json(
        self,
        *,
        by_alias: bool = True,
        exclude_none: bool = True,
        mode: Literal["python", "json"] = "python",
    ) -> dict[str, Any]:
        """
        Convert entity contents to a JSON serialisable dict.
        """
        result = self._model.model_dump(
            by_alias=by_alias,
            exclude_none=exclude_none,
            mode=mode,
        )
        return result

    def to_json_string(self, **kwargs: Any) -> str:
        """
        Convenience helper for writing JSON payloads.
        """
        kwargs.setdefault("mode", "json")
        payload = self.to_json(**kwargs)
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def to_xml(self) -> str:
        """
        Convert entity contents to ILCD XML.
        """
        from tidas_sdk.xml.serializer import dataset_to_xml

        return dataset_to_xml(self.to_json(mode="json"))

    def ensure_defaults(self) -> None:  # pragma: no cover - overridden by subclasses
        """
        Hook for subclasses to set required namespaces or default structures.
        """

    # -- validation -----------------------------------------------------------------------

    def validate(self, *, mode: ValidationMode = "pydantic") -> bool:
        """
        Run validation using either Pydantic, JSON Schema, or both.
        """
        jsonschema_data = self.to_json(by_alias=True, exclude_none=True, mode="json")
        success = True

        if mode in ("pydantic", "both"):
            success = self._validate_with_pydantic(jsonschema_data) and success
        else:
            object.__setattr__(self, "_last_pydantic_error", None)

        if mode in ("jsonschema", "both"):
            success = self._validate_with_jsonschema(jsonschema_data) and success
        else:
            object.__setattr__(self, "_last_jsonschema_errors", None)

        return success

    def last_validation_error(self) -> PydanticValidationError | None:
        """
        Access the cached validation error from the previous run (if any).
        """
        return cast(
            PydanticValidationError | None, getattr(self, "_last_pydantic_error", None)
        )

    def jsonschema_errors(self) -> list[str] | None:
        """
        Access JSON Schema validation errors from the previous run.
        """
        return cast(list[str] | None, getattr(self, "_last_jsonschema_errors", None))

    def _validate_with_pydantic(self, data: Mapping[str, Any]) -> bool:
        try:
            payload = self._payload_for_validation()
            self._model_cls.model_validate(payload)
        except PydanticValidationError as exc:
            object.__setattr__(self, "_last_pydantic_error", exc)
            return False
        object.__setattr__(self, "_last_pydantic_error", None)
        return True

    def _validate_with_jsonschema(self, data: Mapping[str, Any]) -> bool:
        schema_name = self.schema_name
        if not schema_name:
            object.__setattr__(
                self,
                "_last_jsonschema_errors",
                ["Entity does not declare a schema_name for JSON Schema validation."],
            )
            return False

        if not schema_exists(schema_name):
            object.__setattr__(
                self,
                "_last_jsonschema_errors",
                [f"Schema '{schema_name}' not found in packaged resources."],
            )
            return False

        try:
            validator = _get_jsonschema_validator(schema_name)
            if validator.fast_validator is not None:
                try:
                    validator.fast_validator(data)
                    object.__setattr__(self, "_last_jsonschema_errors", [])
                    return True
                except fastjsonschema.JsonSchemaValueException:
                    pass
                except fastjsonschema.JsonSchemaException:
                    pass

            errors = sorted(
                validator.strict_validator.iter_errors(data),
                key=lambda err: list(err.path),
            )
        except Exception as exc:
            object.__setattr__(
                self,
                "_last_jsonschema_errors",
                [f"Schema validation failed to execute: {exc}"],
            )
            return False

        if errors:
            messages = []
            seen: set[tuple[str, str]] = set()
            for error in errors:
                path = self._format_error_path(error)
                fingerprint = (path, error.message)
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
                messages.append(f"{path}: {error.message}")
            object.__setattr__(self, "_last_jsonschema_errors", messages)
            return False

        object.__setattr__(self, "_last_jsonschema_errors", [])
        return True

    @staticmethod
    def _format_error_path(error: JsonSchemaValidationError) -> str:
        path_segments = [str(segment) for segment in error.path]
        return "/".join(path_segments) if path_segments else "<root>"

    @staticmethod
    def _build_schema_registry() -> Registry:
        return _build_cached_schema_registry()

    # -- loading helpers ------------------------------------------------------------------

    @classmethod
    def from_json(
        cls,
        model_cls: type[ModelT],
        data: str | bytes | Path | Mapping[str, Any],
        *,
        validate_on_init: bool = False,
    ) -> "TidasEntity[ModelT]":
        """
        Build an entity from either a mapping or a JSON payload.
        """
        payload: Mapping[str, Any]
        if isinstance(data, (str, bytes, Path)):
            payload = cls._parse_file_or_string(data)
        else:
            payload = data
        return cls(model_cls, payload, validate_on_init=validate_on_init)

    @classmethod
    def from_xml(
        cls,
        model_cls: type[ModelT],
        data: str | bytes | Path,
        *,
        validate_on_init: bool = False,
    ) -> "TidasEntity[ModelT]":
        """
        Build an entity from an ILCD XML payload.
        """
        from tidas_sdk.xml.parser import dataset_from_xml

        payload = dataset_from_xml(data)
        return cls(model_cls, payload, validate_on_init=validate_on_init)

    # -- python protocol ------------------------------------------------------------------

    def __getattr__(self, item: str) -> Any:
        return getattr(self._model, item)

    def __setattr__(self, key: str, value: Any) -> None:
        if key.startswith("_"):
            object.__setattr__(self, key, value)
        else:
            wrapped = deep_wrap_multilang(value)
            setattr(self._model, key, wrapped)

    # -- internal helpers -----------------------------------------------------------------

    @staticmethod
    def _parse_file_or_string(data: str | bytes | Path) -> Mapping[str, Any]:
        if isinstance(data, Path):
            content = data.read_text(encoding="utf-8")
        else:
            content = data.decode("utf-8") if isinstance(data, bytes) else data
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("JSON payload must represent an object.")
        return cast(Mapping[str, Any], parsed)

    def _prepare_partial_payload(
        self,
        model_cls: type[TidasBaseModel],
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        output: dict[str, Any] = {}
        for key, value in payload.items():
            field_name = self._field_name_for_key(model_cls, key)
            output[field_name] = self._maybe_wrap_nested(model_cls, field_name, value)
        return output

    @staticmethod
    def _field_name_for_key(model_cls: type[TidasBaseModel], key: str) -> str:
        fields = model_cls.model_fields
        for name, field in fields.items():
            if field.alias == key:
                return name
        return key

    def _maybe_wrap_nested(
        self,
        model_cls: type[TidasBaseModel],
        field_name: str,
        value: Any,
    ) -> Any:
        fields = model_cls.model_fields
        field = fields.get(field_name)
        if field is None:
            return value
        annotation = field.annotation
        nested_model = self._resolve_nested_model(annotation)
        if nested_model and isinstance(value, Mapping):
            return nested_model.model_construct(
                **self._prepare_partial_payload(nested_model, value)
            )
        if self._is_sequence_of_models(annotation) and isinstance(value, list):
            args = get_args(annotation)
            nested_cls = self._resolve_nested_model(args[0]) if args else None
            if nested_cls is None:
                return value
            return [
                (
                    nested_cls.model_construct(
                        **self._prepare_partial_payload(
                            nested_cls, cast(Mapping[str, Any], item)
                        )
                    )
                    if isinstance(item, Mapping)
                    else item
                )
                for item in value
            ]
        return value

    @staticmethod
    def _resolve_nested_model(annotation: Any) -> type[TidasBaseModel] | None:
        if isinstance(annotation, type) and issubclass(annotation, TidasBaseModel):
            return annotation
        origin = get_origin(annotation)
        if origin in (list, MutableSequence):
            args = get_args(annotation)
            if args:
                return TidasEntity._resolve_nested_model(args[0])
        return None

    @staticmethod
    def _is_sequence_of_models(annotation: Any) -> bool:
        origin = get_origin(annotation)
        if origin not in (list, MutableSequence):
            return False
        args = get_args(annotation)
        if not args:
            return False
        inner = args[0]
        return isinstance(inner, type) and issubclass(inner, TidasBaseModel)

    # -- validation helpers -------------------------------------------------------------

    def _payload_for_validation(self) -> dict[str, Any]:
        return self._collect_runtime_payload(self._model)

    def _collect_runtime_payload(self, model: TidasBaseModel) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        fields = model.model_fields
        fields_set = model.model_fields_set
        for field_name, field in fields.items():
            alias = field.alias or field_name
            try:
                value = getattr(model, field_name)
            except AttributeError:
                continue
            if value is None and field_name not in fields_set:
                continue
            payload[alias] = self._normalize_runtime_value(value)
        return payload

    def _normalize_runtime_value(self, value: Any) -> Any:
        if isinstance(value, MultiLangList):
            return value
        if isinstance(value, TidasBaseModel):
            return self._collect_runtime_payload(value)
        if isinstance(value, Sequence) and not isinstance(
            value, (str, bytes, bytearray)
        ):
            items: list[Any] = []
            for item in value:
                if isinstance(item, MultiLangList):
                    items.append(item)
                    continue
                if isinstance(item, TidasBaseModel):
                    items.append(self._collect_runtime_payload(item))
                else:
                    items.append(item)
            return items
        return value
