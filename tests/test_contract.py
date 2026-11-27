"""Contract tests: the facts the code and the Alfred workflow must agree on.

These do not test behaviour — there isn't any yet. They pin the seams where the
Python side and the Alfred side can drift apart silently, which is the failure
mode this project is most exposed to: a trigger renamed in Alfred's visual
editor breaks the pipeline with no error anywhere.
"""

from __future__ import annotations

import json
import plistlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / "workflow" / "info.plist"
FACTS = ROOT / "CLAUDE" / "project.json"

# The external triggers the CLI fires to advance the pipeline. Alfred addresses
# these by string; a rename in the visual editor is undetectable at runtime.
REQUIRED_TRIGGERS = {"audio_to_text", "transcript_clean", "type"}

# The workflow variables the user configures in Alfred and the CLI reads.
REQUIRED_VARIABLES = {"temp_location", "cleaning_prompt", "dictate_model_1"}


def _plist() -> dict:
    if not WORKFLOW.exists():
        pytest.skip("workflow/info.plist not present")
    with WORKFLOW.open("rb") as fh:
        return plistlib.load(fh)


def test_workflow_declares_every_external_trigger() -> None:
    """Each trigger the CLI calls must exist in the workflow."""
    plist = _plist()
    found = {
        obj.get("config", {}).get("triggerid")
        for obj in plist.get("objects", [])
        if obj.get("type") == "alfred.workflow.trigger.external"
    }
    missing = REQUIRED_TRIGGERS - found
    assert not missing, f"workflow is missing external trigger(s): {sorted(missing)}"


def test_workflow_declares_every_user_variable() -> None:
    """Each variable the CLI reads must be offered in the workflow configuration."""
    plist = _plist()
    found = {
        entry.get("variable") for entry in plist.get("userconfigurationconfig", [])
    }
    missing = REQUIRED_VARIABLES - found
    assert not missing, f"workflow is missing user variable(s): {sorted(missing)}"


def test_workflow_bundle_id_is_stable() -> None:
    """Alfred keys an installed workflow by bundle ID; changing it orphans it."""
    assert _plist().get("bundleid") == "li.mdd.alfred-dictate"


def test_models_are_configured_not_hardcoded() -> None:
    """Model IDs are facts in project.json, per the project rules."""
    models = json.loads(FACTS.read_text())["models"]
    assert models["transcribe"] == "nova-3-medical"
    assert models["clean"].startswith("claude-")


def test_no_model_id_is_hardcoded_in_source() -> None:
    """A model string in a module bypasses configuration — rule, not style."""
    offenders = [
        path.relative_to(ROOT)
        for path in (ROOT / "src").rglob("*.py")
        if "nova-3" in (text := path.read_text()) or "claude-sonnet" in text
    ]
    assert not offenders, f"hardcoded model ID in: {offenders}"


def test_cli_entrypoint_is_importable_and_returns_an_exit_code() -> None:
    """The entrypoint pyproject advertises must exist and return a status."""
    from alfred_dictate.cli import main

    assert isinstance(main(), int)
