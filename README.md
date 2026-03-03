# Natural Language XML Configuration Assistant

A conversational AI tool for modifying complex XML configuration files through plain English — no XML knowledge required.

Built to solve a real problem: large simulation environments can have hundreds of configuration files with thousands of fields. Operators shouldn't need to know XML paths to change a logging level.

---

## What It Does

You chat with it. It edits XML.

```
You: increase logging for all production lines
Assistant: I'll set Log Level to DEBUG for 3 objects (LineA, LineB, LineC_Overflow) in production_lines.xml.
Apply these changes? (yes/no): yes
  ✅ Applied to production_lines.xml
```

```
You: set extruder temperature to 250 for all machines in Building_North
Assistant: I'll set Temperature Setpoint to 250 for 2 objects (Extruder_A1, Extruder_A2) in machines.xml.
Apply these changes? (yes/no): yes
```

The assistant understands natural references like "both extruders," "all lines in Building_North," and "the packager" — resolving them to exact XPath selectors without hardcoded rules.

---

## Architecture

```
User Prompt
    │
    ▼
Context Builder
    ├── Diff engine (what's changed from defaults)
    ├── Object indexer (what entities exist in XML)
    └── Field matcher (relevant fields for this prompt)
    │
    ▼
Ollama LLM (local)
    │  Input: prompt + relevant fields + object index + diff state
    │  Output: structured JSON operations OR clarifying question
    │
    ▼
Operation Pipeline
    ├── JSON parser (handles malformed LLM output gracefully)
    ├── Schema validator
    └── XPath-based XML applier (modifies all matching nodes)
```

**Key design decisions:**

**Stateless by design.** No database, no session storage. The diff between `input_files/` and `defaults/` *is* the state. Closing and reopening the chat picks up exactly where the files are. This makes it trivially deployable and safe to run concurrently.

**Scales to millions of fields.** Rather than dumping the entire field catalog into the LLM context (impossible at scale), the field matcher extracts keywords from the prompt and scores/ranks fields by relevance, sending only the top ~50 to the LLM. A 1M-field catalog becomes a ~50KB context window.

**LLM handles ambiguity, not code.** There's no slot-filling logic, no hardcoded entity resolution. If you say "both," the LLM reads conversation history, looks at the object index, and generates an XPath like `//LINE` that matches everything. This scales to any domain without rewriting business logic.

**User abstraction layer.** Users interact entirely through human-readable field names ("Log Level," "Temperature Setpoint"). The fields.csv catalog maps these to XML tags. The LLM translates between them — users never see raw XML.

---

## Stack

- **Python 3.9+**
- **Ollama** — local LLM inference (llama3 by default, swappable)
- **lxml** — XPath-based XML parsing and mutation
- **requests** — Ollama API communication

No cloud dependencies. Runs entirely on-premise, which matters for simulation environments with sensitive configuration data.

---

## Project Structure

```
├── main.py                        # Chat loop + session management
├── llm/
│   ├── ollama_client.py           # Ollama API client + prompt construction
│   └── intent_parser.py           # Robust JSON parser (handles malformed LLM output)
├── discovery/
│   ├── field_matcher.py           # Keyword-based field relevance scoring
│   ├── xml_object_index.py        # Indexes named entities across XML files
│   └── xml_field_scanner.py       # Auto-generates fields.csv from XML
├── diffing/
│   └── diff_engine.py             # Stateless change tracking via file diff
├── operations/
│   ├── operation_schema.py        # Allowed operation types
│   ├── operation_resolver.py      # Pre-execution validation
│   └── operation_applier.py       # XPath-based XML mutation (multi-node aware)
├── defaults/                      # Baseline XML files
├── input_files/                   # Working XML files (user edits land here)
└── output/
    └── fields.csv                 # Field catalog: XML tags ↔ human-readable names
```

---

## Setup

**Prerequisites:** Python 3.9+, [Ollama](https://ollama.ai)

```bash
# Install Python dependencies
pip install -r requirements.txt

# Start Ollama and pull a model
ollama serve
ollama pull llama3  # in a separate terminal

# Run
python main.py
```

Place your baseline XML files in `defaults/` and working copies in `input_files/`. The assistant auto-generates `output/fields.csv` on first run, which you can then edit to add friendly names and descriptions.

---

## Extending to a New Domain

The system is domain-agnostic. Swapping in a different XML schema requires:

1. Drop new XML files into `defaults/` and `input_files/`
2. Run the field scanner to generate an initial `fields.csv`
3. Optionally edit `fields.csv` to improve field descriptions

No code changes needed. The LLM prompt, operation schema, and XPath applier all work against any well-formed XML.

---

## Limitations & Future Work

- **Read queries** call Ollama in free-text mode rather than returning structured data — this works but could be more reliable with a dedicated retrieval path
- **Field matching** uses keyword scoring; replacing it with vector embeddings would handle semantic similarity (e.g., "turn up the heat" → `TEMPERATURE_SETPOINT`)
- **Operation set** currently supports `modify_field`; `add_block` and `remove_block` are defined in the schema but not yet implemented in the applier
- **Multi-file operations** from a single prompt work, but the LLM must correctly infer file names from context — explicit file resolution would be more robust
