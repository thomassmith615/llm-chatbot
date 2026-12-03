"""
Recording sessions for the demo, with the model replaced by fixed replies.

What is checked is that the record says what happened: every attempt with
the operations read from it and the reason validation gave, the elements a
selector reached and their lines, and the diff each approved turn made.
"""

import json

import pytest

import main
import record_demo

LINE_B = '{"operations": [{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE[NAME=\'Extruder_A2\']"}, "field": "TEMPERATURE_SETPOINT", "value": "205"}]}'
WRONG_FIELD = '{"operations": [{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE[NAME=\'Extruder_A2\']"}, "field": "TEMPERATURE", "value": "205"}]}'
QUESTION = '{"operations": [{"op": "clarify", "question": "Which line?"}]}'


def fake_model(monkeypatch, replies):
    replies = iter(replies)

    def model(trace=None, **kwargs):
        reply = next(replies)
        if trace is not None:
            trace.update(response=reply, thinking="Line B feeds from Extruder_A2.", seconds=1.5)
        return reply

    monkeypatch.setattr(main, "generate_operations", model)


def test_a_rejected_attempt_and_its_repair_are_both_recorded(monkeypatch):
    fake_model(monkeypatch, [WRONG_FIELD, LINE_B])

    session = record_demo.run_scenario(
        {"id": "t", "title": "t", "turns": [{"say": "cool line B's extruder by 15"}]},
        record_demo.load_field_index(record_demo.FIELD_CSV),
    )

    turn = session["turns"][0]
    assert turn["kind"] == "edit"
    assert turn["context"]["fields"] > 0
    first, second = turn["attempts"]
    assert "TEMPERATURE field" in first["rejected"]
    assert first["operations"][0]["field"] == "TEMPERATURE"
    assert "rejected" not in second
    assert second["thinking"] == "Line B feeds from Extruder_A2."


def test_the_targets_and_the_turns_diff_are_read_from_the_files(monkeypatch):
    fake_model(monkeypatch, [LINE_B])

    session = record_demo.run_scenario(
        {"id": "t", "title": "t", "turns": [{"say": "cool line B's extruder by 15"}]},
        record_demo.load_field_index(record_demo.FIELD_CSV),
    )

    turn = session["turns"][0]
    proposal = turn["proposal"][0]
    assert proposal["title"] == "Temperature Setpoint"
    assert proposal["targets"] == [{"name": "Extruder_A2", "line": 30, "now": "220"}]
    assert turn["applied"] == ["✅ Applied to machines.xml"]
    changed = [line for line in turn["diff"][0]["lines"] if line[:1] in "+-" and line[:3] not in ("+++", "---")]
    assert changed == [
        "-    <TEMPERATURE_SETPOINT>220</TEMPERATURE_SETPOINT>",
        "+    <TEMPERATURE_SETPOINT>205</TEMPERATURE_SETPOINT>",
    ]
    assert session["diff"] == turn["diff"]


def test_a_question_changes_nothing_and_the_answer_is_remembered(monkeypatch):
    seen = []
    replies = iter([QUESTION, LINE_B])

    def model(trace=None, **kwargs):
        seen.append(kwargs["conversation_history"])
        return next(replies)

    monkeypatch.setattr(main, "generate_operations", model)
    session = record_demo.run_scenario(
        {"id": "t", "title": "t", "turns": [{"say": "cool it down"}, {"say": "line B, by 15"}]},
        record_demo.load_field_index(record_demo.FIELD_CSV),
    )

    asked, answered = session["turns"]
    assert asked["reply"] == "Which line?"
    assert asked["proposal"] == [] and asked["diff"] == []
    assert "Which line?" in seen[1]
    assert answered["applied"] == ["✅ Applied to machines.xml"]


def test_a_reply_that_would_trigger_the_chats_confirmation_retry_is_refused():
    with pytest.raises(ValueError):
        record_demo.run_scenario({"id": "t", "title": "t", "turns": [{"say": "yes, that one"}]}, [])


def test_the_record_is_plain_json(monkeypatch, tmp_path):
    fake_model(monkeypatch, [LINE_B])
    scenarios = tmp_path / "scenarios.json"
    scenarios.write_text(json.dumps([{"id": "t", "title": "t", "turns": [{"say": "cool line B's extruder by 15"}]}]))
    monkeypatch.setattr(record_demo, "ollama_version", lambda: None)
    monkeypatch.setattr(record_demo, "gpu_name", lambda: None)

    out = tmp_path / "sessions.json"
    record_demo.record(str(scenarios), str(out))

    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data["files"]) == {"machine_models.xml", "machines.xml", "production_lines.xml", "recipes.xml"}
    assert data["sessions"][0]["turns"][0]["proposal"][0]["value"] == "205"
