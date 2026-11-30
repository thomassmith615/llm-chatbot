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

def generate_operations(user_prompt, diff_context, field_context, object_index, conversation_history=""):
    """
    Call Ollama LLM to generate XML modification operations.
    
    Args:
        user_prompt: Current user request
        diff_context: Diff between input files and defaults
        field_context: Relevant fields formatted for LLM
        object_index: List of objects found in XML files
        conversation_history: Previous conversation turns for context (CRITICAL for "both", "yes", etc.)
    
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
    
    # System prompt defines the LLM's role and output format
    # This is where we teach the LLM how to be a configuration assistant
    system_prompt = """You are a helpful assistant for modifying simulation configuration files.

Your job: Generate operations to fulfill user requests. Only ask questions if TRULY ambiguous.

IMPORTANT: Be action-oriented. If you can reasonably interpret the request, DO IT. Don't ask for confirmation.

Examples of when to JUST DO IT (no questions):
- "increase logging for both systems" → Generate ops for ALL systems
- "set radar power to 7500" → If there's only one radar, modify it. If multiple, modify ALL.
- "enable debug output" → Find DEBUG_OUTPUT fields and set to true
- "both" or "all" in conversation → Look at history, figure out what "both" means, generate ops

Examples of when to ASK:
- User says "increase power" but there are 50+ different power fields and no context
- User references an object that doesn't exist ("increase RadarC power" but only RadarA/B exist)
- Truly unclear intent ("make it better" - better how?)

CRITICAL: Users refer to fields by their human-readable titles (e.g., "Max Power", "Log Level").
You must use the exact XML field tag in your operations (these are provided in the field context).

CRITICAL - Handling "all", "both", "everything":
- When user says "both" or "all", generate XPath that matches multiple elements
- Use predicates carefully: "//SYSTEM" matches ALL systems, "//SYSTEM[NAME='MainSystem']" matches ONE
- Examples:
  * "increase logging for all systems" → //SYSTEM (no predicate, matches all)
  * "increase logging for both systems" → //SYSTEM (matches both MainSystem and BackupSystem)
  * "both radars" → //SENSOR[contains(TYPE, 'RADAR')] (matches all radar types)
  * "change MainSystem only" → //SYSTEM[NAME='MainSystem'] (specific match)
- Look at the object index to see what exists, then craft XPath to match what user wants

Available operations:
- modify_field: Change a field value (use XML tag for "field", not the title)
- add_field: Add a new field
- remove_field: Remove a field

OUTPUT FORMAT:

Option 1 - You understand the request (PREFERRED):
Return a JSON array of operations using XML field tags:
[
  {"op": "modify_field", "file": "systems.xml", "selector": {"path": "//SYSTEM"}, "field": "LOG_LEVEL", "value": "DEBUG"}
]

Option 2 - Request is TRULY ambiguous (USE SPARINGLY):
Return a JSON array with a single "clarify" operation:
[
  {"op": "clarify", "question": "Which specific sensor - there are 47 sensors named Sensor_001 through Sensor_047?"}
]

Guidelines:
- DEFAULT TO ACTION. Only clarify if you genuinely can't figure it out.
- Use XPath selectors with contains() for flexible matching
- When user says "both" or "all", look at conversation history and object index
- When asking questions, use field TITLES (user-facing names)
- In operations, use field TAGS (XML element names)
- Return empty array [] only if request makes absolutely no sense

CRITICAL: Response must be a JSON array starting with [ and ending with ]"""

    # User context provides specific information about this request
    user_context = f"""
Conversation history (IMPORTANT - use this to understand what "both", "yes", "that" refer to):
{conversation_history}

Current request: {user_prompt}

Available objects to modify:
{json.dumps(object_summary, indent=2)}

{field_context}

Current file state:
{diff_context[:500] if diff_context else "No modifications yet"}

IMPORTANT RULES:
1. DEFAULT TO ACTION - generate operations unless truly ambiguous
2. If user says "yes", "correct", "that's right" - they're confirming. Generate operations NOW.
3. If user says "both" or "all" - look at conversation history and object index, then generate operations for all matching items.
4. If user says "increase logging" and there are systems in the object index - just do it for all systems. Don't ask which ones.
5. Only ask clarifying questions if you genuinely cannot determine intent.

Generate operations (PREFERRED) or ask ONE clarifying question (RARE)."""

    # Build Ollama API request
    payload = {
        "model": MODEL_NAME,
        "prompt": f"{system_prompt}\n\n{user_context}\n\nIMPORTANT: Your response must start with [ and end with ]. Do not wrap it in any other JSON structure.",
        "stream": False,  # We want complete response, not streaming
        "format": "json"  # Hint to Ollama that we expect JSON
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
        
        logging.debug(f"LLM raw output: {llm_output}")
        return llm_output
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Ollama request failed: {e}")
        raise RuntimeError(f"LLM service unavailable: {e}")
    except Exception as e:
        logging.error(f"Unexpected error calling Ollama: {e}")
        raise