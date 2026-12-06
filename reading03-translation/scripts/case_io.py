#!/usr/bin/env python3
"""Case-contract helpers shared by extraction and validation (stdlib only)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUSES = {"success", "partial", "cannot_determine", "refused"}
META_KEYS = {"$schema", "title", "description", "type", "required", "additionalProperties"}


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


def contract_specs(case: dict[str, Any]) -> dict[str, Any]:
    """Return field specs without assuming one particular contract notation."""
    contract = case.get("output_contract", {})
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            return {}
    if isinstance(contract, list):
        return _specs_from_list(contract)
    if not isinstance(contract, dict):
        return {}
    wrapper_keys = META_KEYS | {"properties", "fields"}
    if isinstance(contract.get("properties"), dict) and set(contract).issubset(wrapper_keys):
        return dict(contract["properties"])
    if isinstance(contract.get("fields"), list) and set(contract).issubset(wrapper_keys):
        return _specs_from_list(contract["fields"])
    if isinstance(contract.get("fields"), dict) and set(contract).issubset(wrapper_keys):
        return dict(contract["fields"])
    if isinstance(contract.get("required"), list) and not any(k not in META_KEYS for k in contract):
        return {name: {} for name in contract["required"] if isinstance(name, str)}
    # A direct field dictionary may legitimately contain fields named title,
    # description, properties, fields, $schema, type, or required. Expand
    # wrappers only when every top-level key is schema-shaped metadata.
    schema_shaped = set(contract).issubset(META_KEYS) and (
        "$schema" in contract or isinstance(contract.get("type"), str)
    )
    if schema_shaped:
        return {}
    return dict(contract)


def empty_for_spec(spec: Any) -> Any:
    if not isinstance(spec, dict):
        return ""
    kind = spec.get("type")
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
    result = {name: empty_for_spec(spec) for name, spec in contract_specs(case).items()}
    result.update({
        "case_id": case_identifier(case),
        "status": "partial",
        "status_reason": "Initialized before extraction; task-specific fields still require review.",
        "input": {},
        "document": {},
        "sources": [],
        "uncertainty": [],
        "conflicts": [],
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


def validate_result(case: dict[str, Any], result: Any) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(result, dict):
        return ["result.json must contain a JSON object."], warnings
    specs = contract_specs(case)
    for name in specs:
        if name not in result:
            errors.append(f"Missing output_contract field: {name}")
        elif result.get("status") == "success" and is_empty(result[name]):
            scope = result.get("translation_scope", {})
            excluded_references = name == "references" and isinstance(scope, dict) and scope.get("include_references") is False
            legitimately_empty_collection = name in {"captions", "formulas", "manual_review_list"}
            if not excluded_references and not legitimately_empty_collection:
                errors.append(f"Successful result has an empty contract field: {name}")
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
        elif not any(source.get(key) not in (None, "") for key in ("page", "block_id", "artifact", "field", "source_path")):
            errors.append(f"sources[{index}] lacks a non-empty page, block, artifact, field, or source_path locator.")
        if isinstance(source, dict) and "quote" in source and not isinstance(source["quote"], str):
            errors.append(f"sources[{index}].quote must be a string.")
    if not result.get("change_records"):
        warnings.append("change_records is empty; record extraction and manual review steps.")
    return errors, warnings
