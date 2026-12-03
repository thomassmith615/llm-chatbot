"""
Record sessions with the real model, for a demo that does not run one.

Each scenario in the scenarios file is a short conversation. It runs against
a fresh copy of defaults/, through the same handle_request and apply_approved
the interactive session uses, with the model running locally through Ollama.
Everything is kept: what the model was given, its reasoning, its reply, the
operations read from it, what validation refused, the summary put to the
user, the elements each selector matched (with their line numbers), and the
diff each approved turn made. Approval is scripted: each turn is approved
unless the scenario says "approve": false.

Nothing in the output is written by hand. A scenario whose run goes wrong is
recorded as it went; choosing what to show is the demo's job.

    python record_demo.py demo/scenarios.json demo/sessions.json
"""

import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

import requests
from lxml import etree

import main
from discovery.field_matcher import load_field_index
from llm.ollama_client import MODEL_NAME, OLLAMA_BASE_URL

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.path.join(HERE, "defaults")
FIELD_CSV = os.path.join(HERE, "output", "fields.csv")

# interactive_session retries a clarifying question when the user's reply
# contains one of these. The recorder does not, so a scenario that relied on
# it would not be what the chat does.
CONFIRMATION_WORDS = ["yes", "yeah", "yep", "correct", "right", "exactly", "that's right"]


def targets(input_dir, op):
    """Each element the operation's selector matches: name, line in the file, value now."""
    tree = etree.parse(os.path.join(input_dir, op["file"]))
    found = []
    for node in tree.xpath(op["selector"]["path"]):
        field = node.find(op["field"]) if hasattr(node, "find") else None
        if field is None:
            continue
        found.append({
            "name": main.object_label(node, tree),
            "line": field.sourceline,
            "now": (field.text or "").strip(),
        })
    return found


def read_files(directory):
    """Every XML file in a directory, by name, as lines."""
    files = {}
    for name in sorted(os.listdir(directory)):
        if name.endswith(".xml"):
            with open(os.path.join(directory, name), encoding="utf-8") as f:
                files[name] = f.read().splitlines()
    return files


def file_diffs(before, after):
    """Unified diffs of every file that differs between two read_files results."""
    diffs = []
    for name in sorted(before):
        if before[name] != after[name]:
            diffs.append({
                "file": name,
                "lines": list(difflib.unified_diff(before[name], after[name], f"a/{name}", f"b/{name}", n=2, lineterm="")),
            })
    return diffs


def run_scenario(scenario, field_index):
    titles = {f["tag"]: f["title"] for f in field_index}
    home = os.getcwd()
    with tempfile.TemporaryDirectory() as work:
        # The chat runs from its own folder with ./input_files and ./defaults, and
        # those paths reach the model in the diff of what has changed so far. The
        # recording does the same in a scratch folder, so the prompt it records is
        # the one the chat sends (and names no folder on the recording machine).
        # Contents are copied without the fixtures' old timestamps: a temp-folder
        # cleaner took copies dated months back for stale files mid-run.
        for name in ("defaults", "input_files"):
            shutil.copytree(DEFAULT_DIR, os.path.join(work, name), copy_function=shutil.copyfile)
        os.chdir(work)
        try:
            return _run_turns(scenario, titles, "./input_files", "./defaults")
        finally:
            os.chdir(home)


def _run_turns(scenario, titles, input_dir, default_dir):
    history = []
    context = main.get_context(input_dir, default_dir)
    turns = []

    for step in scenario["turns"]:
        say = step["say"]
        if any(word in say.lower() for word in CONFIRMATION_WORDS):
            raise ValueError(f"'{say}' would trigger the chat's confirmation retry")

        history.append({"role": "user", "content": say})
        trace = {}
        operations, reply, _ = main.handle_request(say, history, context, FIELD_CSV, input_dir, trace=trace)
        history.append({"role": "assistant", "content": reply})

        modify_ops = [op for op in operations or [] if op.get("op") == "modify_field"]
        turn = {"say": say, "reply": reply, **trace, "proposal": [], "applied": [], "diff": []}
        before = read_files(input_dir)
        for op in modify_ops:
            turn["proposal"].append({
                "file": op["file"],
                "selector": op["selector"]["path"],
                "field": op["field"],
                "title": titles.get(op["field"], op["field"]),
                "value": str(op["value"]),
                "targets": targets(input_dir, op),
            })

        if modify_ops and step.get("approve", True):
            turn["applied"] = main.apply_approved(modify_ops, input_dir)
            turn["diff"] = file_diffs(before, read_files(input_dir))
            context = main.get_context(input_dir, default_dir)
            history.append({"role": "system", "content": f"Changes applied: {', '.join(turn['applied'])}"})
        elif modify_ops:
            history.append({"role": "system", "content": "User cancelled the changes"})
        turns.append(turn)
        print(f"  {say[:60]!r} -> {reply.splitlines()[0][:80]!r}", flush=True)

    return {**scenario, "turns": turns, "diff": file_diffs(read_files(default_dir), read_files(input_dir))}


def ollama_version():
    try:
        return requests.get(f"{OLLAMA_BASE_URL}/api/version", timeout=5).json().get("version")
    except Exception:
        return None


def gpu_name():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip().splitlines()[0] if out.returncode == 0 and out.stdout.strip() else None
    except Exception:
        return None


def record(scenarios_path, out_path):
    with open(scenarios_path, encoding="utf-8") as f:
        scenarios = json.load(f)
    field_index = load_field_index(FIELD_CSV)

    files = {}
    for name in sorted(os.listdir(DEFAULT_DIR)):
        with open(os.path.join(DEFAULT_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()

    sessions = []
    for scenario in scenarios:
        print(scenario["id"], flush=True)
        sessions.append(run_scenario(scenario, field_index))

    out = {
        "recorded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": MODEL_NAME,
        "ollama": ollama_version(),
        "gpu": gpu_name(),
        "fields": len(field_index),
        "files": files,
        "sessions": sessions,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python record_demo.py <scenarios.json> <out.json>")
    main.setup_logging()
    record(sys.argv[1], sys.argv[2])
