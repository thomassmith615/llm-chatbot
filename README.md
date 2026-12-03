# Natural Language XML Configuration Assistant

A command-line assistant that edits XML configuration files from plain English.
A local model turns a request into structured edit operations; the operations
are validated against the files, described back in plain language, and applied
only when you say yes.

**Status.** A working prototype for one operation, `modify_field`, against any
well-formed XML. It runs entirely on your machine through Ollama. The bundled
fixture is a small manufacturing simulation: four machines, three production
lines, recipes and machine models, with a 64-field catalog.

## Example

A recorded session against the bundled fixture, with `qwen3.5:9b` through local
Ollama. The request never names a field or a machine: Line B's extruder is found
through the line's machine sequence in another file, "the heat" is the machine's
Temperature Setpoint (not the recipe's extruder temperature), and "15 degrees"
is worked out from its current value.

```
You: Line B keeps running hot with the new resin. Drop the heat 15 degrees on whatever extruder feeds it, and turn on metrics for that line.
Assistant: I'll make these changes:
  Set Temperature Setpoint to 205 for Extruder_A2 (now 220) in machines.xml
  Set Enable Metrics to true for LineB (now false) in production_lines.xml
Apply these changes? (yes/no): yes
  ✅ Applied to machines.xml
  ✅ Applied to production_lines.xml
```

```diff
--- a/input_files/machines.xml
+++ b/input_files/machines.xml
@@ -29,3 +29,3 @@
-    <TEMPERATURE_SETPOINT>220</TEMPERATURE_SETPOINT>
+    <TEMPERATURE_SETPOINT>205</TEMPERATURE_SETPOINT>
--- a/input_files/production_lines.xml
+++ b/input_files/production_lines.xml
@@ -36,3 +36,3 @@
-    <ENABLE_METRICS>false</ENABLE_METRICS>
+    <ENABLE_METRICS>true</ENABLE_METRICS>
```

`qwen3.5:4b` makes the same two changes, and both raise the premium recipe's
nested extruder temperature from 240 to 250 for "The premium recipe's extruder
temperature is a little low. Raise it 10."

An ambiguous request gets a question instead of an edit:

```
You: make it better
Assistant: Which configuration aspect should be improved? For example: logging level,
machine performance parameters, production efficiency, monitoring settings?
```

A proposal that cannot apply is refused before you are asked to approve it:

```
Assistant: I can't apply that: XPath '//MACHINE[type='EXTRUDER']' matches nothing in machines.xml. Nothing was changed.
```

## Quick start

Python 3.9 or newer, and [Ollama](https://ollama.com) with a model pulled.

```bash
pip install -r requirements.txt
ollama pull qwen3.5:9b             # or set OLLAMA_MODEL to one you have
python main.py
```

`OLLAMA_MODEL` (default `llama3:latest`), `OLLAMA_BASE_URL` (default
`http://localhost:11434`), `OLLAMA_TIMEOUT` in seconds (default 180; the first
request also loads the model), `OLLAMA_NUM_CTX` (default 16384) and
`OLLAMA_THINK` (default true) are read from the environment. An 8 GB graphics
card runs `qwen3.5:9b`. Type `reset`
to clear the conversation and `quit` to leave.

## How it works

```
Prompt
  │
  ▼
Context builder
  ├── diff of input_files/ against defaults/    (what has already changed)
  ├── current values                            (every named object and its fields, links included)
  └── field catalog                             (titles and descriptions; whole up to ~120 fields)
  │
  ▼
Local model (Ollama)  →  JSON operations, or one clarifying question
  │
  ▼
Validation, before anything is shown for approval
  ├── shape: modify_field has file, selector, field and value
  ├── file: resolves inside input_files/ and exists
  └── XPath: compiles, matches something, and reaches the field
  │
  ▼
  └── a rejected proposal goes back to the model once, with the reason
  │
  ▼
Summary from the real XPath matches, with each target's value now  →  yes / no  →  lxml applies the edit
```

**No session store.** The diff between `input_files/` and `defaults/` is the
state, so reopening the chat picks up where the files are.

**Users speak in field titles.** `output/fields.csv` maps XML tags to readable
names ("Temperature Setpoint" for `TEMPERATURE_SETPOINT`). The model translates
between them; the user never needs an XPath.

**The model sees the data, not just the names.** Each named object goes in
with its current values, so a line's machine sequence links it to its machines
and a relative change can be computed. Ollama's default context window is a few
thousand tokens and silently drops the start of a longer prompt, so the window
is set explicitly.

**The model proposes; code decides.** Interpreting "both extruders" is left to
the model, but nothing it returns is trusted: the file, selector and field are
checked against the files on disk, and the summary you approve is computed by
running the selector, not by asking the model what it meant.

## Verification

On Windows 10 with Python 3.12 through uv, branch `rc/portfolio-prep`:

| Check | Result |
| --- | --- |
| `python -m pytest tests` (no model needed) | 18 passed |
| Live session against `qwen3.5:9b` (above) | cross-file, relative edit approved, diff shown |
| Same two requests against `qwen3.5:4b` and `qwen3.5:9b` | correct operations from both models |

The tests cover a valid edit changing exactly the matching elements, refusal of
files outside `input_files/`, malformed or empty selectors, missing fields and
incomplete operations, a batch with one bad operation, a model reply missing
its value, an unavailable model, and the wording of the approval summary.

## Recording sessions

`record_demo.py` runs scripted conversations through the same request and
apply path as the chat, each against a fresh copy of `defaults/`, and saves
everything about them: the prompt, the model's reasoning and reply, the
operations, anything validation refused, the elements each selector matched
with their line numbers, and the diff each approved turn made. Approval is
scripted. Nothing in the output is written by hand.

```bash
OLLAMA_MODEL=qwen3.5:9b python record_demo.py demo/scenarios.json demo/sessions.json
```

`demo/sessions.json` holds the eight conversations in `demo/scenarios.json`,
recorded with `qwen3.5:9b`. Seven did what was asked. One did not: asked to
push Extruder_A1 to 320 degrees, the model set it without noticing that the
EXT_3000's rated maximum in `machine_models.xml` is 300. The editor checks that
an edit can apply, not that its value is sensible.

## Extending to a new domain

1. Put the baseline XML in `defaults/` and working copies in `input_files/`.
2. Generate a starting catalog with
   `python -c "from discovery.xml_field_scanner import scan_xml_fields; scan_xml_fields('input_files', 'output/fields.csv')"`.
3. Edit `output/fields.csv` to give fields readable titles and descriptions.

## Limitations

- Only `modify_field` is implemented. The other operation names in
  `operations/operation_schema.py` are accepted by the schema but not by the
  applier.
- Quality depends on the model. A small model can still ask a question it
  could have answered, or propose a wrong field; validation catches the second.
- The current-values view is capped at about 16,000 characters. Past that, a
  very large catalog falls back to names only, and cross-file requests suffer.
- Read-only questions ("what is configured?") are answered in free text by the
  model, not from structured data.
- Tested only with the bundled fixture; behaviour on very large catalogs is a
  design intent, not a measured result.
- lxml rewrites the file it edits, which normalises formatting such as a
  missing final newline.
