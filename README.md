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

A recorded session against the bundled fixture, with `qwen3.5:4b` through local
Ollama:

```
You: set Temperature Setpoint to 250 for both extruders
Assistant: I'll set Temperature Setpoint to 250 for 2 objects (Extruder_A1, Extruder_A2) in machines.xml.
Apply these changes? (yes/no): yes
  ✅ Applied to machines.xml
```

```diff
--- a/input_files/machines.xml
+++ b/input_files/machines.xml
@@ -5,7 +5,7 @@
     <TYPE>EXTRUDER</TYPE>
-    <TEMPERATURE_SETPOINT>220</TEMPERATURE_SETPOINT>
+    <TEMPERATURE_SETPOINT>250</TEMPERATURE_SETPOINT>
@@ -27,7 +27,7 @@
     <TYPE>EXTRUDER</TYPE>
-    <TEMPERATURE_SETPOINT>220</TEMPERATURE_SETPOINT>
+    <TEMPERATURE_SETPOINT>250</TEMPERATURE_SETPOINT>
```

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
ollama pull llama3                 # or set OLLAMA_MODEL to one you have
python main.py
```

`OLLAMA_MODEL` (default `llama3:latest`), `OLLAMA_BASE_URL` (default
`http://localhost:11434`) and `OLLAMA_TIMEOUT` in seconds (default 180; the
first request also loads the model) are read from the environment. Type `reset`
to clear the conversation and `quit` to leave.

## How it works

```
Prompt
  │
  ▼
Context builder
  ├── diff of input_files/ against defaults/    (what has already changed)
  ├── object index                              (named entities in the XML)
  └── field matcher                             (the ~50 catalog fields most relevant to the prompt)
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
Summary from the real XPath matches  →  yes / no  →  lxml applies the edit
```

**No session store.** The diff between `input_files/` and `defaults/` is the
state, so reopening the chat picks up where the files are.

**Users speak in field titles.** `output/fields.csv` maps XML tags to readable
names ("Temperature Setpoint" for `TEMPERATURE_SETPOINT`). The model translates
between them; the user never needs an XPath.

**The model proposes; code decides.** Interpreting "both extruders" is left to
the model, but nothing it returns is trusted: the file, selector and field are
checked against the files on disk, and the summary you approve is computed by
running the selector, not by asking the model what it meant.

## Verification

On Windows 10 with Python 3.12 through uv, branch `rc/portfolio-prep`:

| Check | Result |
| --- | --- |
| `python -m pytest tests` (no model needed) | 14 passed |
| Live sessions against `qwen3.5:4b` (above) | approved edit with the diff shown; clarifying question; decline left the tree unchanged; an invalid XPath refused |

The tests cover a valid edit changing exactly the matching elements, refusal of
files outside `input_files/`, malformed or empty selectors, missing fields and
incomplete operations, a batch with one bad operation, a model reply missing
its value, an unavailable model, and the wording of the approval summary.

## Extending to a new domain

1. Put the baseline XML in `defaults/` and working copies in `input_files/`.
2. Generate a starting catalog with
   `python -c "from discovery.xml_field_scanner import scan_xml_fields; scan_xml_fields('input_files', 'output/fields.csv')"`.
3. Edit `output/fields.csv` to give fields readable titles and descriptions.

## Limitations

- Only `modify_field` is implemented. The other operation names in
  `operations/operation_schema.py` are accepted by the schema but not by the
  applier.
- Quality depends on the model. The 4B model used for the examples sometimes
  answers "I'm not sure how to help" to a clear request, or writes an XPath with
  the wrong case; validation catches the second, not the first.
- Field matching is keyword scoring; "turn up the heat" will not find
  `TEMPERATURE_SETPOINT`.
- Read-only questions ("what is configured?") are answered in free text by the
  model, not from structured data.
- Tested only with the bundled fixture; behaviour on very large catalogs is a
  design intent, not a measured result.
- lxml rewrites the file it edits, which normalises formatting such as a
  missing final newline.
