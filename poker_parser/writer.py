from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from .models import ParseErrorRecord


class HandWriter:
    def __init__(self, output_path: Path, output_format: str):
        self.output_path = output_path
        self.output_format = output_format
        self._handle = None
        self._first_json_item = True

    def __enter__(self) -> "HandWriter":
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.output_path.open("w", encoding="utf-8", newline="\n")
        if self.output_format == "json":
            self._handle.write("[\n")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._handle is None:
            return
        if self.output_format == "json":
            self._handle.write("\n]\n")
        self._handle.close()
        self._handle = None

    def write(self, hand_object: dict[str, Any]) -> None:
        if self._handle is None:
            raise RuntimeError("writer is not opened")

        payload = json.dumps(
            _to_json_compatible(hand_object),
            ensure_ascii=True,
            separators=(",", ":"),
        )

        if self.output_format == "jsonl":
            self._handle.write(payload)
            self._handle.write("\n")
            return

        if self.output_format == "ohh":
            self._handle.write(payload)
            self._handle.write("\n\n")
            return

        if self.output_format == "json":
            if not self._first_json_item:
                self._handle.write(",\n")
            self._handle.write(payload)
            self._first_json_item = False
            return

        raise ValueError(f"unsupported output format: {self.output_format}")


class ErrorWriter:
    def __init__(self, output_path: Path):
        self.output_path = output_path
        self._handle = None

    def __enter__(self) -> "ErrorWriter":
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.output_path.open("w", encoding="utf-8", newline="\n")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def write(self, error: ParseErrorRecord) -> None:
        if self._handle is None:
            raise RuntimeError("error writer is not opened")
        self._handle.write(
            json.dumps(_to_json_compatible(error.as_dict()), ensure_ascii=True, separators=(",", ":"))
        )
        self._handle.write("\n")


def _to_json_compatible(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _to_json_compatible(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_to_json_compatible(item) for item in value]
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    return value
