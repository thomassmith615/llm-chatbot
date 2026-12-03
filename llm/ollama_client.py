"""
Ollama LLM Client

This module handles communication with the Ollama LLM service.
Ollama must be running locally (ollama serve) for this to work.

The LLM's job is to:
1. Understand natural language requests about XML configuration
2. Map user-friendly field names to XML tags
3. Generate structured operations (JSON)
4. Ask clarifying questions when needed

Key design decision: The LLM sees field TITLES (e.g., "Max Power") but must
output field TAGS (e.g., "MAX_POWER") in operations.
"""

import json
import logging
import os
import requests

# Ollama configuration
# Override with OLLAMA_BASE_URL and OLLAMA_MODEL rather than editing the file
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_URL = f"{OLLAMA_BASE_URL}/api/generate"  # Generation endpoint
MODEL_NAME = os.environ.get("OLLAMA_MODEL", "llama3:latest")  # Must match 'ollama list'
# Seconds to wait for an answer. A first request also loads the model.
OLLAMA_TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "180"))

def generate_operations(user_prompt, diff_context, field_context, object_index, conversation_history="", state_view="", trace=None):
    """
    Call Ollama LLM to generate XML modification operations.

    Args:
        user_prompt: Current user request
        diff_context: Diff between input files and defaults
        field_context: Relevant fields formatted for LLM
        object_index: List of objects found in XML files
        conversation_history: Previous conversation turns for context (CRITICAL for "both", "yes", etc.)
        state_view: Every named object and its current values (discovery.state_view)
        trace: Optional dict, filled with exactly what was sent and what came
            back: both prompts, the reply, the model's reasoning, token counts
            and time. Used to record sessions (record_demo.py).

    Returns:
        str: Raw JSON response from LLM
    """
    logging.info(f"Generating operations for prompt: '{user_prompt}'")
    
    # CRITICAL: Log conversation history to verify it's being passed
    if conversation_history and conversation_history != "[No previous conversation]":
        logging.info(f"Conversation history has {len(conversation_history.split(chr(10)))} lines")
        logging.debug(f"Full conversation history:\n{conversation_history}")
    else:
        logging.warning("No conversation history available - LLM won't understand 'both', 'yes', etc.")
    
    # Limit object index to avoid huge prompts
    # For 100k+ objects, we only send a sample to keep prompt manageable
    object_summary = object_index[:100] if len(object_index) > 100 else object_index
    
    # The prompt is written for any XML configuration, not one domain: the
    # files' own values and the field catalog carry everything specific.
    system_prompt = """You edit XML configuration files for a user who describes changes in plain language.

You are given:
- CURRENT VALUES: every named object, its file and element tag, and its fields as they are now.
- FIELDS: the catalog of field tags with readable titles and descriptions.

How to work out a request:
1. Find the targets. The user may name objects directly, or describe them through
   other objects ("whatever feeds Line B", "the machines in the north building").
   Follow those links through CURRENT VALUES, across files, until you have exact names.
2. Find the field by meaning, not by wording. "Heat" or "how hot it runs" is a
   temperature setpoint; "metrics", "logging", "speed" map to the field whose title
   or description says so. Prefer the field on the object being targeted: a
   machine's own setting, not a recipe's, unless the user talks about recipes.
3. Work out the value. A relative change ("15 degrees cooler", "double it") is
   computed from the CURRENT VALUES of each target, so different targets may get
   different values. Keep the format of the existing value.
4. Check the field exists on each target: it must appear on that object's line in
   CURRENT VALUES. A field inside a block, like TEMPERATURE inside
   EXTRUDER_SETTINGS={...}, is reached by putting the block in the XPath:
   //RECIPE[NAME='X']/EXTRUDER_SETTINGS with field TEMPERATURE.
5. Write one operation per file and field, with an XPath that matches exactly the
   targets, by name: //MACHINE[NAME='A' or NAME='B'].

Operation format (field is the XML tag, never the title):
{"op": "modify_field", "file": "machines.xml", "selector": {"path": "//MACHINE[NAME='Extruder_A2']"}, "field": "TEMPERATURE_SETPOINT", "value": "205"}

When different targets need different values, write one operation per target.

Ask one short question instead, as [{"op": "clarify", "question": "..."}], only when
the request could reasonably mean two different changes, or names something that
does not exist. Never invent names, files or fields.

Reply with a JSON object: {"operations": [ ... ]}"""

    # User context provides specific information about this request
    user_context = f"""CURRENT VALUES:
{state_view or json.dumps(object_summary, indent=2)}

{field_context}

Changed from the defaults so far:
{diff_context[:1500] if diff_context else "Nothing yet"}

Conversation so far:
{conversation_history}

Request: {user_prompt}"""

    # Build Ollama API request
    payload = {
        "model": MODEL_NAME,
        "system": system_prompt,
        "prompt": user_context,
        "stream": False,  # We want complete response, not streaming
        "format": "json",  # Constrains the reply to JSON
        # Deterministic: the same request on the same files gets the same edit.
        # Ollama's default window is a few thousand tokens and it drops the start of
        # a longer prompt, which is where the current values are. Sized to fit them.
        "options": {"temperature": 0, "num_ctx": int(os.environ.get("OLLAMA_NUM_CTX", "16384"))},
        # Reason first, then answer: following a link across files and doing the
        # arithmetic for a relative change is where a small model slips.
        "think": os.environ.get("OLLAMA_THINK", "true").lower() != "false",
    }

    try:
        logging.info(f"Calling Ollama at {OLLAMA_URL} with model {MODEL_NAME}")
        
        # Make HTTP POST request to Ollama
        response = requests.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
        
        logging.debug(f"Response status: {response.status_code}")
        
        # Handle 404 error - usually means model doesn't exist
        if response.status_code == 404:
            raise RuntimeError(
                f"Ollama returned 404. Check:\n"
                f"  1. Is Ollama running? (ollama serve)\n"
                f"  2. Is the model pulled? (ollama pull {MODEL_NAME})\n"
                f"  3. Correct endpoint? Currently using: {OLLAMA_URL}\n"
                f"  4. Try: curl {OLLAMA_BASE_URL}/api/tags"
            )
        
        # Raise exception for any HTTP error
        response.raise_for_status()
        
        # Extract the generated text from Ollama's response
        result = response.json()
        llm_output = result.get("response", "")

        if trace is not None:
            trace.update(
                model=MODEL_NAME,
                system=system_prompt,
                prompt=user_context,
                response=llm_output,
                thinking=result.get("thinking") or "",
                prompt_tokens=result.get("prompt_eval_count"),
                output_tokens=result.get("eval_count"),
                seconds=round(result.get("total_duration", 0) / 1e9, 2),
            )

        logging.debug(f"LLM raw output: {llm_output}")
        return llm_output
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Ollama request failed: {e}")
        raise RuntimeError(f"LLM service unavailable: {e}")
    except Exception as e:
        logging.error(f"Unexpected error calling Ollama: {e}")
        raise
