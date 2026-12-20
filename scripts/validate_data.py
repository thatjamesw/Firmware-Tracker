"""Offline checks for the tracker data shared by scans, management and CI."""

import json
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

DATA_FILE = Path(__file__).resolve().parents[1] / "data/devices.json"
SCHEMA_FILE = DATA_FILE.with_name("devices.schema.json")
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def valid_timestamp(value):
    # jsonschema's optional RFC 3339 package isn't installed on the runners.
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FORMATS)


def validate_payload_schema(payload: dict) -> None:
    VALIDATOR.validate(payload)
