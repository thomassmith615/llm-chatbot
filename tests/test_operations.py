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
