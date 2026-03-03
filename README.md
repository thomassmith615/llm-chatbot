### Example Session

```
You: show more outputs for radarYou: show more outputs for radar```

## Usage

### Example Session

```
You: show more outputs for radar# Simulator Input Assistant

An LLM-powered chat interface for modifying complex XML simulation configuration files using natural language.

## Ultimate Goal

Enable non-technical users to modify complex simulation configurations through natural conversation, without needing to:
- Understand XML syntax
- Know field names or file structure  
- Remember configuration locations
- Write code or scripts

Users interact with a chatbot that understands requests like:
- "increase radar sensitivity for long range targets"
- "show me more debug outputs"
- "set the backup system to use RadarB"

The system translates these to precise XML modifications automatically.

## Key Constraints & Design Decisions

### 1. **Stateless Architecture**
- **NO database** tracking user changes or chat history
- **NO persistent session storage**
- Diff computed fresh each session by comparing files to defaults
- Closing/reopening chat restarts from current file state
- Rationale: Simplifies deployment, eliminates sync issues, naturally handles concurrent users

### 2. **Scalability to Millions of Fields**
- Must handle **100,000+ XML files** with **1,000,000+ unique field names**
- Cannot send all fields to LLM (would exceed context limits)
- Solution: Intelligent field matching
  - Extract keywords from user prompt
  - Score/rank fields by relevance
  - Send only top 50-100 fields to LLM
  - Reduces context from gigabytes to kilobytes
- Future: Vector embeddings for semantic search

### 3. **User Abstraction Layer**
- Users NEVER see raw XML field names (e.g., "MAX_POWER")
- All interaction uses friendly names from fields.csv (e.g., "Max Power")
- fields.csv is the **single source of truth** for user-facing terminology
- LLM translates between user language and XML tags
- Rationale: Decouples UI from XML implementation, enables non-technical users

### 4. **Multi-User Support**
- Same backend serves multiple users concurrently
- Users identified by: [username, input_file_path, request_prompt]
- Each request is independent - no shared state between users
- Rationale: Stateless design naturally supports multi-tenancy

### 5. **Session Management**
- Session scope: From opening chat to closing it
- On session start:
  - Load user's input files
  - Diff against selected defaults
  - Build object/field index
- During session:
  - Context refreshes after each change
  - No memory of previous conversations
- On session end:
  - Nothing persisted (changes already in files)
- Rationale: File state IS the source of truth

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         User                                │
│              (Natural language prompts)                     │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                   main.py (Chat Loop)                       │
│  - Accept prompts                                           │
│  - Show proposed changes                                    │
│  - Confirm before applying                                  │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│              Context Building (get_context)                 │
│  - Diff input vs defaults  ───────────┐                     │
│  - Index XML objects       ───────┐   │                     │
│  - Match relevant fields   ───┐   │   │                     │
└───────────────────────────────┼───┼───┼─────────────────────┘
                                │   │   │
                 ┌──────────────┘   │   │
                 │  ┌───────────────┘   │
                 │  │  ┌────────────────┘
                 ▼  ▼  ▼
┌─────────────────────────────────────────────────────────────┐
│                    LLM (Ollama)                             │
│  Input:                                                     │
│    - User prompt                                            │
│    - Relevant fields (titles + descriptions)                │
│    - Available objects (sensors, models, etc.)              │
│    - Current diff state                                     │
│  Output:                                                    │
│    - Operations (JSON)  OR                                  │
│    - Clarifying question                                    │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│           Operation Pipeline                                │
│  1. Parse JSON       (intent_parser.py)                     │
│  2. Validate         (operation_resolver.py)                │
│  3. Apply to XML     (operation_applier.py)                 │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                  XML Files (Modified)                       │
│  - input_files/<file.xml>                                   │
└─────────────────────────────────────────────────────────────┘
```

## Project Structure

```
sim-input-assistant/
├── main.py                      # Interactive chat interface
├── logging_config.py            # Logging setup
├── requirements.txt             # Python dependencies
│
├── llm/                         # LLM interaction
│   ├── ollama_client.py         # Ollama API client
│   └── intent_parser.py         # Parse LLM JSON responses
│
├── discovery/                   # Context building
│   ├── field_matcher.py         # Intelligent field search (scalability!)
│   └── xml_object_index.py      # Index objects in XML files
│
├── diffing/                     # Stateless change tracking
│   └── diff_engine.py           # Compute file diffs
│
├── operations/                  # Operation execution
│   ├── operation_schema.py      # Define allowed operations
│   ├── operation_resolver.py    # Validate operations
│   └── operation_applier.py     # Modify XML files
│
├── output/                      # Generated artifacts
│   └── fields.csv               # Field catalog (user maintains)
│
├── defaults/                    # Baseline configurations
│   ├── sensors.xml
│   ├── models.xml
│   └── systems.xml
│
└── input_files/                # User's working files
    ├── <file.xml>
```

## Setup

### Prerequisites
- Python 3.9+
- Ollama (running locally)

### Installation

1. **Install Python dependencies:**
```bash
pip install -r requirements.txt
```

2. **Install and start Ollama:**
```bash
# Install Ollama (see https://ollama.ai)
ollama serve

# Pull a model (in another terminal)
ollama pull llama3
```

3. **Prepare your files:**
   - Place baseline XML files in `defaults/`
   - Copy to `input_files/` for editing
   - Ensure `output/fields.csv` exists with your field catalog

4. **Run the assistant:**
```bash
python main.py
```