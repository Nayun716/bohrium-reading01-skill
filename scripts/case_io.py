#!/usr/bin/env python3
"""Case-contract helpers shared by extraction and validation (stdlib only)."""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUSES = {"success", "partial", "cannot_determine", "refused"}
META_KEYS = {
    "$schema", "$id", "$ref", "$anchor", "$comment", "$defs", "definitions", "title", "description", "type", "required",
    "additionalProperties", "unevaluatedProperties", "properties", "patternProperties", "propertyNames", "items",
    "unevaluatedItems", "prefixItems", "contains", "allOf", "anyOf", "oneOf", "not", "examples", "default",
    "deprecated", "readOnly", "writeOnly", "enum", "const", "minLength", "maxLength", "pattern", "minimum",
    "maximum", "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems", "minProperties", "maxProperties",
}
WRAPPER_KEYS = META_KEYS | {"fields"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: str | os.PathLike[str]) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: str | os.PathLike[str], value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(target)


def case_identifier(case: dict[str, Any]) -> Any:
    for key in ("case_id", "caseId", "input_id", "id"):
        if key in case:
            return case[key]
    return None


def _specs_from_list(items: list[Any]) -> dict[str, Any]:
    specs: dict[str, Any] = {}
    for item in items:
        if isinstance(item, str):
            specs[item] = {"type": "string"}
        elif isinstance(item, dict):
            name = next((item[k] for k in ("name", "key", "field", "id") if isinstance(item.get(k), str)), None)
            if name:
                specs[name] = item
    return specs


def contract_document(case: dict[str, Any]) -> Any:
    contract = case.get("output_contract", {})
    if isinstance(contract, str):
        try:
            return json.loads(contract)
        except json.JSONDecodeError:
            return {}
    return contract


def effective_field_schema(spec: Any, root_spec: Any = None) -> dict[str, Any]:
    """Resolve local references and deterministic allOf branches for field handling.

    Validation still uses the original schema. This helper only provides a safe
    shape for placeholders and conservative parser mappings; ambiguous union
    branches are not treated as universally required output fields.
    """
    if not isinstance(spec, dict):
        return {}
    root = root_spec if isinstance(root_spec, dict) else spec
    seen: set[str] = set()
    def resolve(value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            return {}
        reference = value.get("$ref")
        if isinstance(reference, str) and reference.startswith("#/") and reference not in seen:
            target: Any = root
            try:
                for token in reference[2:].split("/"):
                    target = target[token.replace("~1", "/").replace("~0", "~")]
            except (KeyError, TypeError):
                target = None
            if isinstance(target, dict):
                seen.add(reference)
                merged = resolve(target)
                seen.remove(reference)
                merged.update({key: item for key, item in value.items() if key != "$ref"})
                value = merged
        if not isinstance(value, dict):
            return {}
        merged = dict(value)
        for branch in value.get("allOf", []):
            if isinstance(branch, dict):
                resolved = resolve(branch)
                for key, item in resolved.items():
                    if key == "properties" and isinstance(item, dict):
                        properties = dict(merged.get("properties", {})) if isinstance(merged.get("properties"), dict) else {}
                        properties.update(item)
                        merged["properties"] = properties
                    elif key == "required" and isinstance(item, list):
                        merged["required"] = list(dict.fromkeys([
                            *(merged.get("required", []) if isinstance(merged.get("required"), list) else []),
                            *(entry for entry in item if isinstance(entry, str)),
                        ]))
                    elif key not in merged:
                        merged[key] = item
        return merged
    return resolve(spec)


def _schema_properties(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    effective = effective_field_schema(schema, root)
    return dict(effective.get("properties", {})) if isinstance(effective.get("properties"), dict) else {}


def contract_specs(case: dict[str, Any]) -> dict[str, Any]:
    """Return field specs without assuming one particular contract notation."""
    contract = contract_document(case)
    if isinstance(contract, list):
        return _specs_from_list(contract)
    if not isinstance(contract, dict):
        return {}
    # A direct field dictionary may itself contain properties, fields, $schema,
    # type, or required. Require an explicit schema marker before expanding a
    # properties wrapper; properties alone is deliberately treated as a field.
    schema_marker = (
        isinstance(contract.get("$schema"), str)
        or isinstance(contract.get("$id"), str)
        or isinstance(contract.get("$ref"), str)
        or isinstance(contract.get("type"), str)
        or isinstance(contract.get("title"), str)
        or isinstance(contract.get("description"), str)
        or any(key in contract for key in ("$defs", "definitions", "allOf", "anyOf", "oneOf"))
        or isinstance(contract.get("required"), list)
    )
    if schema_marker:
        if isinstance(contract.get("fields"), list) and set(contract).issubset(WRAPPER_KEYS):
            return _specs_from_list(contract["fields"])
        if isinstance(contract.get("fields"), dict) and set(contract).issubset(WRAPPER_KEYS):
            return dict(contract["fields"])
        effective = effective_field_schema(contract, contract)
        specs = _schema_properties(contract, contract)
        for name in effective.get("required", []):
            if isinstance(name, str):
                specs.setdefault(name, {})
        if specs or isinstance(effective.get("properties"), dict) or set(contract).issubset(META_KEYS):
            return specs
        return {}
    if isinstance(contract.get("fields"), list) and set(contract).issubset(WRAPPER_KEYS):
        return _specs_from_list(contract["fields"])
    if isinstance(contract.get("fields"), dict) and set(contract).issubset(WRAPPER_KEYS):
        return dict(contract["fields"])
    return dict(contract)


def empty_for_spec(spec: Any, root_spec: Any = None) -> Any:
    effective = effective_field_schema(spec, root_spec)
    if not effective:
        return ""
    kind = effective.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), None)
    if kind == "array":
        return []
    if kind == "object":
        return {}
    if kind == "boolean":
        return False
    if kind in {"number", "integer"}:
        return None
    if kind == "null":
        return None
    return ""


def initial_result(case: dict[str, Any]) -> dict[str, Any]:
    root_schema = contract_document(case)
    result = {name: empty_for_spec(spec, root_schema) for name, spec in contract_specs(case).items()}
    result.update({
        "case_id": case_identifier(case),
        "status": "partial",
        "status_reason": "Initialized before extraction; task-specific fields still require review.",
        "input": {},
        "document": {},
        "sources": [],
        "uncertainty": [],
        "conflicts": [],
        "field_notes": {},
        "change_records": [{"step": "initialize", "detail": "Created an honest partial result before parsing.", "time": utc_now()}],
        "metrics": {},
    })
    return result


def add_change(result: dict[str, Any], step: str, detail: str) -> None:
    result.setdefault("change_records", []).append({"step": step, "detail": detail, "time": utc_now()})


def add_uncertainty(result: dict[str, Any], what: str, why: str, **location: Any) -> None:
    item = {"what": what, "why": why}
    item.update({key: value for key, value in location.items() if value is not None})
    result.setdefault("uncertainty", []).append(item)


def is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def value_spec_errors(name: str, value: Any, spec: Any, root_spec: Any = None,
                      _seen_refs: frozenset[str] = frozenset()) -> list[str]:
    """Validate contract constraints, including nested items and local $ref."""
    if not isinstance(spec, dict):
        return []
    if root_spec is None:
        root_spec = spec
    reference = spec.get("$ref")
    if reference is not None:
        if not isinstance(reference, str) or not reference.startswith("#/"):
            return [f"{name} has unsupported non-local $ref; resolve or review it explicitly."]
        if reference in _seen_refs:
            return [f"{name} has a cyclic $ref requiring explicit review: {reference}"]
        target = root_spec
        try:
            for token in reference[2:].split("/"):
                token = token.replace("~1", "/").replace("~0", "~")
                target = target[token]
        except (KeyError, TypeError):
            return [f"{name} has an unresolvable local $ref: {reference}"]
        if not isinstance(target, dict):
            return [f"{name} local $ref does not identify a schema object: {reference}"]
        merged = dict(target)
        merged.update({key: item for key, item in spec.items() if key != "$ref"})
        return value_spec_errors(name, value, merged, root_spec, _seen_refs | {reference})
    errors: list[str] = []
    kind = spec.get("type")
    kinds = kind if isinstance(kind, list) else [kind] if isinstance(kind, str) else []
    def matches(value: Any, candidate: str) -> bool:
        if candidate == "string": return isinstance(value, str)
        if candidate == "array": return isinstance(value, list)
        if candidate == "object": return isinstance(value, dict)
        if candidate == "boolean": return isinstance(value, bool)
        if candidate == "number": return isinstance(value, (int, float)) and not isinstance(value, bool)
        if candidate == "integer": return isinstance(value, int) and not isinstance(value, bool)
        if candidate == "null": return value is None
        return True
    if kinds and not any(matches(value, candidate) for candidate in kinds):
        return [f"{name} does not match contract type {kinds}."]
    if "enum" in spec and value not in spec["enum"]:
        errors.append(f"{name} is not in the contract enum.")
    if "const" in spec and value != spec["const"]:
        errors.append(f"{name} does not match the contract const.")
    if isinstance(value, str):
        if "minLength" in spec and len(value) < spec["minLength"]: errors.append(f"{name} is shorter than minLength.")
        if "maxLength" in spec and len(value) > spec["maxLength"]: errors.append(f"{name} exceeds maxLength.")
        if "pattern" in spec:
            import re
            try:
                if re.search(spec["pattern"], value) is None: errors.append(f"{name} does not match contract pattern.")
            except re.error:
                errors.append(f"{name} has an invalid contract pattern.")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in spec and value < spec["minimum"]: errors.append(f"{name} is below minimum.")
        if "maximum" in spec and value > spec["maximum"]: errors.append(f"{name} exceeds maximum.")
    if isinstance(value, list):
        if "minItems" in spec and len(value) < spec["minItems"]: errors.append(f"{name} has fewer than minItems.")
        if "maxItems" in spec and len(value) > spec["maxItems"]: errors.append(f"{name} exceeds maxItems.")
        if isinstance(spec.get("items"), dict):
            for index, item in enumerate(value):
                errors.extend(value_spec_errors(f"{name}[{index}]", item, spec["items"], root_spec, _seen_refs))
    if isinstance(value, dict):
        properties = spec.get("properties", {}) if isinstance(spec.get("properties", {}), dict) else {}
        for required in spec.get("required", []):
            if required not in value: errors.append(f"{name} lacks required property {required}.")
        for key, item in value.items():
            if key in properties:
                errors.extend(value_spec_errors(f"{name}.{key}", item, properties[key], root_spec, _seen_refs))
            elif spec.get("additionalProperties") is False:
                errors.append(f"{name} has disallowed additional property {key}.")
    for sub_spec in spec.get("allOf", []):
        errors.extend(value_spec_errors(name, value, sub_spec, root_spec, _seen_refs))
    for combinator in ("anyOf", "oneOf"):
        if isinstance(spec.get(combinator), list) and spec[combinator]:
            matches_count = sum(not value_spec_errors(name, value, sub_spec, root_spec, _seen_refs) for sub_spec in spec[combinator])
            if (combinator == "anyOf" and matches_count == 0) or (combinator == "oneOf" and matches_count != 1):
                errors.append(f"{name} does not satisfy {combinator}.")
    return errors


def _located_record_errors(index: int, source: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    page = source.get("page")
    if page is not None and (not isinstance(page, int) or isinstance(page, bool) or page < 1):
        errors.append(f"sources[{index}].page must be a positive integer when present.")
    for key in ("block_id", "artifact", "field", "source_path", "path", "path_pattern"):
        if key in source and source[key] is not None and (not isinstance(source[key], str) or not source[key].strip()):
            errors.append(f"sources[{index}].{key} must be a non-empty string when present.")
    bbox = source.get("bbox")
    if bbox is not None and (
        not isinstance(bbox, list) or len(bbox) != 4
        or any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) for value in bbox)
    ):
        errors.append(f"sources[{index}].bbox must contain four finite numbers.")
    return errors


def validate_result(case: dict[str, Any], result: Any) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(result, dict):
        return ["result.json must contain a JSON object."], warnings
    specs = contract_specs(case)
    root_schema = contract_document(case)
    field_notes = result.get("field_notes", {}) if isinstance(result.get("field_notes", {}), dict) else {}
    for name, spec in specs.items():
        if name not in result:
            errors.append(f"Missing output_contract field: {name}")
            continue
        value = result[name]
        if result.get("status") == "success" and is_empty(value):
            if name == "uncertainty" and value == []:
                pass  # No unresolved uncertainty is a valid successful state.
            elif field_notes.get(name):
                warnings.append(f"Empty contract field {name} has an explicit field note; confirm that absence is valid.")
            else:
                errors.append(f"Successful result has an unexplained empty contract field: {name}")
        # Type safety applies to partial results too. None remains the explicit
        # uninitialized placeholder for numeric/nullable fields; other empty
        # values must still have the contract's declared JSON type.
        if value is not None:
            errors.extend(value_spec_errors(name, value, spec, root_schema))
    if "case_id" not in result:
        errors.append("Missing case_id.")
    elif case_identifier(case) is not None and result["case_id"] != case_identifier(case):
        errors.append("case_id does not match case.json.")
    if result.get("status") not in STATUSES:
        errors.append(f"status must be one of {sorted(STATUSES)}.")
    for name in ("sources", "uncertainty", "change_records"):
        if name not in result:
            errors.append(f"Missing required runtime field: {name}")
        elif not isinstance(result[name], list):
            errors.append(f"{name} must be an array.")
    if not result.get("status_reason"):
        warnings.append("status_reason should explain completion and remaining limits.")
    sources = result.get("sources") if isinstance(result.get("sources"), list) else []
    if result.get("status") == "success" and not sources:
        errors.append("A successful evidence-grounded result must contain sources.")
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"sources[{index}] must be an object.")
            continue
        errors.extend(_located_record_errors(index, source))
        if not any(source.get(key) not in (None, "") for key in ("page", "block_id", "artifact", "field", "source_path", "path", "path_pattern")):
            errors.append(f"sources[{index}] lacks a non-empty page, block, artifact, field, source_path, path, or path_pattern locator.")
        if "quote" in source and not isinstance(source["quote"], str):
            errors.append(f"sources[{index}].quote must be a string.")
    uncertainties = result.get("uncertainty") if isinstance(result.get("uncertainty"), list) else []
    for index, item in enumerate(uncertainties):
        if not isinstance(item, dict):
            errors.append(f"uncertainty[{index}] must be an object.")
        elif not isinstance(item.get("what"), str) or not item["what"].strip() or not isinstance(item.get("why"), str) or not item["why"].strip():
            errors.append(f"uncertainty[{index}] requires non-empty what and why strings.")
    changes = result.get("change_records") if isinstance(result.get("change_records"), list) else []
    for index, item in enumerate(changes):
        if not isinstance(item, dict):
            errors.append(f"change_records[{index}] must be an object.")
            continue
        if not isinstance(item.get("step"), str) or not item["step"].strip() or not isinstance(item.get("detail"), str) or not item["detail"].strip():
            errors.append(f"change_records[{index}] requires non-empty step and detail strings.")
        timestamp = item.get("time")
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) if isinstance(timestamp, str) else None
        except ValueError:
            parsed = None
        if parsed is None or parsed.utcoffset() is None:
            errors.append(f"change_records[{index}].time must be a timezone-aware ISO timestamp.")
    if not result.get("change_records"):
        warnings.append("change_records is empty; record extraction and manual review steps.")
    return errors, warnings
