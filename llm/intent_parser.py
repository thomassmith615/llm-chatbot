"""
LLM Intent Parser

This module parses the LLM's JSON response into structured operations.

The LLM sometimes returns inconsistent formats:
- Correct: [{op: "modify_field", ...}]
- Wrong: {op: [{op: "modify_field", ...}]}  (extra nesting)
- Wrong: {op: "modify_field", ...}  (missing array brackets)

This parser handles all these cases robustly.
"""

import json
import logging

def parse_llm_output(raw_text):
    """
    Parse LLM output into a list of operations.
    
    Handles various malformed JSON structures that LLMs sometimes produce:
    1. Correct array format: [{op: ...}, {op: ...}]
    2. Single operation: {op: "modify_field", ...}
    3. Malformed nesting: {op: [{op: ...}]}
    
    Also handles special "clarify" operations where the LLM asks questions.
    
    Args:
        raw_text: Raw JSON string from LLM
    
    Returns:
        list: List of operation dictionaries
    
    Raises:
        RuntimeError: If JSON is invalid or cannot be parsed into operations
    """
    logging.debug("Parsing LLM output")
    logging.debug(f"Raw LLM output: {raw_text[:500]}")

    # First, try to parse as JSON
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as e:
        logging.error(f"LLM output is not valid JSON: {e}")
        logging.error(f"Raw output was: {raw_text[:200]}")
        raise RuntimeError("Invalid LLM JSON") from e

    # Now handle various output formats
    operations = None
    
    if isinstance(parsed, list):
        # Correct format: [{op: ...}, {op: ...}]
        # This is what we want - just use it directly
        operations = parsed
        
    elif isinstance(parsed, dict):
        # Dictionary - could be several things
        
        # The documented shape: {"operations": [...]}
        if isinstance(parsed.get("operations"), list):
            operations = parsed["operations"]

        # Check if "op" field contains a list (malformed nesting)
        elif "op" in parsed and isinstance(parsed["op"], list):
            # Malformed: {op: [{op: ...}, {op: ...}]} - extract the inner list
            # This happens when LLM wraps the array in an extra object
            logging.warning("LLM returned malformed nested structure, extracting operations")
            operations = parsed["op"]
            
        elif "op" in parsed and isinstance(parsed["op"], str):
            # Single operation: {op: "modify_field", ...}
            # LLM forgot the array brackets - wrap it
            logging.debug("LLM returned single operation, wrapping in list")
            operations = [parsed]
            
        else:
            # Unknown dict structure - try to use it as single op
            # This is a fallback for unexpected formats
            logging.debug("Unknown dict structure, treating as single operation")
            operations = [parsed]
            
    else:
        # Not a list or dict - completely wrong format
        raise RuntimeError(f"LLM output must be a dict or list, got {type(parsed)}")

    # Final validation - make sure we have a list
    if not isinstance(operations, list):
        raise RuntimeError(f"Failed to extract operations list, got {type(operations)}")

    logging.debug(f"Parsed {len(operations)} operation(s) from LLM")
    return operations