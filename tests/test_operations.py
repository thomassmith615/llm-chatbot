"""
Offline tests for everything between the model's output and the XML on disk.

No Ollama is needed: the operations are written here the way the model
returns them, and applied to copies of the bundled fixtures.
"""

import os
import shutil

import pytest
from lxml import etree

from llm.intent_parser import parse_llm_output
from operations.operation_applier import apply_operations
from operations.operation_resolver import resolve_operations

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "input_files")


@pytest.fixture
def workdir(tmp_path):
    work = tmp_path / "input_files"
    shutil.copytree(FIXTURES, work)
    (tmp_path / "outside.xml").write_text("<ROOT><LOG_LEVEL>INFO</LOG_LEVEL></ROOT>")
    return str(work)


def extruder_temperature(value):
    return {
        "op": "modify_field",
        "file": "machines.xml",
        "selector": {"path": "//MACHINE[TYPE='EXTRUDER']"},
        "field": "TEMPERATURE_SETPOINT",
        "value": value,
    }


def test_a_valid_edit_changes_every_matching_element_and_nothing_else(workdir):
    path = os.path.join(workdir, "machines.xml")
    before = etree.parse(path)
    others = [m.findtext("TEMPERATURE_SETPOINT") for m in before.xpath("//MACHINE[TYPE!='EXTRUDER']")]

    ops = resolve_operations([extruder_temperature(250)], workdir)
    apply_operations(path, ops)

    after = etree.parse(path)
    extruders = after.xpath("//MACHINE[TYPE='EXTRUDER']")
    assert len(extruders) == 2
    assert all(m.findtext("TEMPERATURE_SETPOINT") == "250" for m in extruders)
    assert [m.findtext("TEMPERATURE_SETPOINT") for m in after.xpath("//MACHINE[TYPE!='EXTRUDER']")] == others


@pytest.mark.parametrize(
    "file_name",
    ["../outside.xml", os.path.abspath(os.sep + "outside.xml"), "missing.xml"],
)
def test_a_file_outside_the_working_directory_or_missing_is_refused(workdir, file_name):
    op = {**extruder_temperature(250), "file": file_name}
    with pytest.raises(ValueError):
        resolve_operations([op], workdir)


@pytest.mark.parametrize(
    "change, message",
    [
        ({"selector": {"path": "//MACHINE["}}, "Invalid XPath"),
        ({"selector": {"path": "//NO_SUCH_ELEMENT"}}, "matches nothing"),
        ({"field": "NO_SUCH_FIELD"}, "has a NO_SUCH_FIELD field"),
    ],
)
def test_an_edit_that_cannot_apply_is_refused_before_anything_is_written(workdir, change, message):
    path = os.path.join(workdir, "machines.xml")
    original = open(path, encoding="utf-8").read()

    with pytest.raises(ValueError, match=message):
        resolve_operations([{**extruder_temperature(250), **change}], workdir)

    assert open(path, encoding="utf-8").read() == original


def test_one_bad_operation_rejects_the_whole_batch(workdir):
    good = extruder_temperature(250)
    bad = {**extruder_temperature(250), "field": "NO_SUCH_FIELD"}
    with pytest.raises(ValueError):
        resolve_operations([good, bad], workdir)


def test_an_incomplete_operation_is_refused(workdir):
    with pytest.raises(ValueError, match="missing"):
        resolve_operations([{"op": "modify_field", "file": "machines.xml"}], workdir)


def test_malformed_model_output_is_normalised_to_a_list():
    assert parse_llm_output('{"op": "modify_field", "file": "a.xml"}') == [
        {"op": "modify_field", "file": "a.xml"}
    ]
    with pytest.raises(RuntimeError):
        parse_llm_output("not json")


def _context(workdir):
    import main

    return main.get_context(workdir, os.path.join(os.path.dirname(__file__), "..", "defaults"))


FIELDS = os.path.join(os.path.dirname(__file__), "..", "output", "fields.csv")


def test_a_model_reply_missing_a_value_is_reported_not_crashed_on(workdir, monkeypatch):
    # Seen with a real model: an operation without "value" used to raise a
    # KeyError inside the summary and end the session.
    import main

    reply = '[{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE"}, "field": "LOG_LEVEL"}]'
    monkeypatch.setattr(main, "generate_operations", lambda **_: reply)

    operations, text, _ = main.handle_request("set the log level", [], _context(workdir), FIELDS, workdir)

    assert operations is None
    assert "Nothing was changed" in text


def test_an_unavailable_model_is_reported_not_crashed_on(workdir, monkeypatch):
    import main

    def unavailable(**_):
        raise RuntimeError("LLM service unavailable: timed out")

    monkeypatch.setattr(main, "generate_operations", unavailable)

    operations, text, _ = main.handle_request("set the log level", [], _context(workdir), FIELDS, workdir)

    assert operations is None
    assert "did not answer" in text

def test_the_summary_shows_values_and_names_exactly_as_they_will_be_written(workdir):
    import main

    op = {
        "op": "modify_field",
        "file": "machines.xml",
        "selector": {"path": "//MACHINE[NAME='Packager_C1']"},
        "field": "LOG_LEVEL",
        "value": "DEBUG",
    }
    fields = [{"tag": "LOG_LEVEL", "title": "Log Level"}]
    context = {"objects": [{"file": "machines.xml", "tag": "MACHINE", "name": "Packager_C1"}]}

    assert main.generate_summary([op], fields, context) == (
        "I'll set Log Level to DEBUG for Packager_C1 in machines.xml."
    )

def test_the_summary_names_only_the_objects_the_selector_matches(workdir):
    # The heuristic this replaced listed every MACHINE for this selector,
    # because the tag appears in the XPath text.
    import main

    op = {
        "op": "modify_field",
        "file": "machines.xml",
        "selector": {"path": "//MACHINE[NAME='Packager_C1']"},
        "field": "LOG_LEVEL",
        "value": "DEBUG",
    }
    fields = [{"tag": "LOG_LEVEL", "title": "Log Level"}]

    summary = main.generate_summary([op], fields, _context(workdir), workdir)

    assert summary == "I'll set Log Level to DEBUG for Packager_C1 in machines.xml."

def test_the_model_sees_every_objects_current_values_and_links(workdir):
    # Cross-file requests ("whatever feeds Line B") depend on this view.
    from discovery.state_view import describe_state

    view = describe_state(workdir)
    assert "LINE LineB:" in view and "MACHINE_SEQUENCE=[Extruder_A2, Packager_C1]" in view
    assert "MACHINE Extruder_A2:" in view and "TEMPERATURE_SETPOINT=220" in view
    assert "EXTRUDER_SETTINGS={TEMPERATURE=240" in view


def test_the_documented_reply_shape_is_read():
    reply = '{"operations": [{"op": "clarify", "question": "Which line?"}]}'
    assert parse_llm_output(reply) == [{"op": "clarify", "question": "Which line?"}]


def test_a_rejected_proposal_gets_one_repair_round_and_the_summary_shows_what_changes(workdir, monkeypatch):
    import main

    replies = iter([
        # First: a field the target does not have, which validation rejects.
        '{"operations": [{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE[NAME=\'Extruder_A2\']"}, "field": "EXTRUDER_SETTINGS", "value": "205"}]}',
        '{"operations": [{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE[NAME=\'Extruder_A2\']"}, "field": "TEMPERATURE_SETPOINT", "value": "205"}]}',
    ])
    seen = []

    def model(**kwargs):
        seen.append(kwargs["conversation_history"])
        return next(replies)

    monkeypatch.setattr(main, "generate_operations", model)
    operations, text, _ = main.handle_request("cool down line B's extruder by 15", [], _context(workdir), FIELDS, workdir)

    assert operations[0]["field"] == "TEMPERATURE_SETPOINT"
    assert "Validator:" in seen[1]
    assert text == "I'll set Temperature Setpoint to 205 for Extruder_A2 (now 220) in machines.xml."


def test_a_block_inside_a_named_object_is_named_by_its_owner(workdir):
    import main

    op = {
        "op": "modify_field",
        "file": "recipes.xml",
        "selector": {"path": "//RECIPE[NAME='PremiumWidget']/EXTRUDER_SETTINGS"},
        "field": "TEMPERATURE",
        "value": "250",
    }
    fields = [{"tag": "TEMPERATURE", "title": "Temperature"}]
    summary = main.generate_summary([op], fields, _context(workdir), workdir)
    assert summary == "I'll set Temperature to 250 for PremiumWidget EXTRUDER_SETTINGS (now 240) in recipes.xml."
