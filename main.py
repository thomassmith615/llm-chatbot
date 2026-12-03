
"""
Simulator Input Assistant - Conversational Interface

Key design principles:
- Let the LLM handle ambiguity resolution (it's good at this!)
- No hardcoded slot filling (doesn't scale to millions of fields)
- Conversation history provides context
- LLM generates correct XPath selectors for "all", "both", etc.
"""

import json
import os
import logging
import requests
from lxml import etree
from discovery.state_view import describe_state
from logging_config import setup_logging

from discovery.xml_object_index import index_objects
from discovery.field_matcher import build_field_context
from diffing.diff_engine import diff_directories
from llm.ollama_client import generate_operations, OLLAMA_BASE_URL, MODEL_NAME, OLLAMA_TIMEOUT
from llm.intent_parser import parse_llm_output
from operations.operation_resolver import resolve_operations
from operations.operation_applier import apply_operations

# Maximum conversation turns to keep in context
MAX_HISTORY_TURNS = 10


def get_context(input_dir, default_dir):
    """
    Build session context from current file state.
    
    Returns:
        dict: Contains 'diffs' and 'objects'
    """
    # Compute what's changed from defaults
    diffs = diff_directories(default_dir, input_dir)
    
    # Index all objects in XML files
    objects = []
    for root, _, files in os.walk(input_dir):
        for f in files:
            if f.endswith(".xml"):
                xml_path = os.path.join(root, f)
                for obj in index_objects(xml_path):
                    obj["file"] = os.path.relpath(xml_path, input_dir)
                    objects.append(obj)
    
    return {"diffs": diffs, "objects": objects}


def format_conversation_history(history):
    """
    Format conversation history for LLM context.
    
    Args:
        history: List of {role, content} dicts
    
    Returns:
        str: Formatted conversation history
    """
    if not history:
        return "[No previous conversation]"
    
    lines = ["[Conversation so far:]"]
    for turn in history[-MAX_HISTORY_TURNS:]:  # Keep last N turns only
        role = turn["role"].capitalize()
        content = turn["content"]
        lines.append(f"{role}: {content}")
    
    return "\n".join(lines)


def object_label(node, tree):
    """
    What the user calls the element an XPath matched: its own NAME, or for a
    block inside a named object, that object's name and the block's tag
    ("PremiumWidget EXTRUDER_SETTINGS"), never a positional path.
    """
    name = node.findtext("NAME")
    if name:
        return name
    for ancestor in node.iterancestors():
        owner = ancestor.findtext("NAME")
        if owner:
            return f"{owner} {node.tag}"
    return tree.getpath(node)


def matched_names(input_dir, file_name, selector_path, field_tag):
    """
    Names of the objects an XPath will actually change, read from the file.

    The summary is what the user approves, so it is computed by running the
    selector rather than guessed: the earlier heuristic counted every object
    whose tag appeared anywhere in the XPath, so //MACHINE[NAME='Packager_C1']
    was described as changing all four machines.
    """
    tree = etree.parse(os.path.join(input_dir, file_name))
    return [
        object_label(node, tree)
        for node in tree.xpath(selector_path)
        if hasattr(node, "find") and node.find(field_tag) is not None
    ]


def current_values(input_dir, file_name, selector_path, field_tag):
    """The field's value now on each object the XPath matches, by name."""
    tree = etree.parse(os.path.join(input_dir, file_name))
    return {
        object_label(node, tree): (node.findtext(field_tag) or "").strip()
        for node in tree.xpath(selector_path)
        if hasattr(node, "find") and node.find(field_tag) is not None
    }


def generate_summary(operations, field_index, context, input_dir=None):
    """
    Convert operations to natural language using field titles.
    Shows WHICH objects will be affected, not just XPath.

    With input_dir, the objects are found by evaluating each selector against
    its file; operations reaching here have already been validated.
    """
    if not operations:
        return "No changes to make."
    
    # Check if LLM is asking a question
    if len(operations) == 1 and operations[0].get("op") == "clarify":
        return operations[0].get("question", "Could you provide more details?")
    
    # Handle empty dict from LLM confusion
    if len(operations) == 1 and not operations[0]:
        return "I'm not sure how to help with that. Could you rephrase?"
    
    # Build field lookup
    field_lookup = {f["tag"]: f["title"] for f in field_index}
    
    parts = []
    for op in operations:
        # Skip malformed operations
        if "op" not in op:
            continue
            
        if op["op"] == "modify_field":
            field_tag = op.get("field", "")
            field_title = field_lookup.get(field_tag, field_tag)
            
            # Figure out which objects will be affected by this XPath
            selector_path = op.get("selector", {}).get("path", "")
            file_name = op.get("file", "")
            
            if input_dir is not None:
                matching_objects = matched_names(input_dir, file_name, selector_path, field_tag)
            else:
                # Without the files, fall back to the object index: an object
                # whose tag appears in the XPath. Approximate, and only used
                # where no input directory is known.
                matching_objects = []
                for obj in context["objects"]:
                    if obj.get("file") == file_name:
                        if obj.get("tag") in selector_path or selector_path == f"//{obj.get('tag')}":
                            if obj.get("name"):
                                matching_objects.append(obj["name"])
            
            # What each target is now, so a relative change can be checked at a
            # glance: "Extruder_A2 (now 220)". Shown only when it differs.
            now = current_values(input_dir, file_name, selector_path, field_tag) if input_dir is not None else {}
            if now and any(value != str(op.get("value")) for value in now.values()):
                matching_objects = [f"{name} (now {now[name]})" if name in now else name for name in matching_objects]

            # Build description
            if matching_objects:
                if len(matching_objects) == 1:
                    desc = f"Set {field_title} to {op['value']} for {matching_objects[0]} in {file_name}"
                else:
                    objects_str = ", ".join(matching_objects)
                    desc = f"Set {field_title} to {op['value']} for {len(matching_objects)} objects ({objects_str}) in {file_name}"
            else:
                # Fallback if we can't determine objects
                desc = f"Set {field_title} to {op['value']} in {file_name} (XPath: {selector_path})"
            
            parts.append(desc)
    
    if not parts:
        return "I'm not sure how to help with that. Could you rephrase?"
    
    if len(parts) == 1:
        # Only the leading "Set" is lowered. Lowering the whole sentence showed
        # the value DEBUG as "debug" and Extruder_A1 as "extruder_a1", which is
        # not what would be written.
        return f"I'll {parts[0][:1].lower()}{parts[0][1:]}."
    else:
        return "I'll make these changes:\n  " + "\n  ".join(parts)


def generate_explanation(user_prompt, context, field_index):
    """
    Generate natural language explanation of the configuration.
    
    For read queries, we don't need operations - just explanation.
    We can send MORE context since we're not constrained by operation format.
    
    Args:
        user_prompt: User's question
        context: Full session context (objects, diffs)
        field_index: Field catalog for friendly names
    
    Returns:
        str: Natural language explanation
    """
    # Build comprehensive context for explanation
    objects_by_file = {}
    for obj in context["objects"]:
        file = obj.get("file", "unknown")
        if file not in objects_by_file:
            objects_by_file[file] = []
        objects_by_file[file].append(obj)
    
    # Summarize what exists
    object_summary = []
    for file, objs in objects_by_file.items():
        obj_names = [obj.get("name", "unnamed") for obj in objs if obj.get("name")]
        if obj_names:
            object_summary.append(f"{file}: {', '.join(obj_names)}")
    
    # Analyze diffs if they exist
    has_changes = context["diffs"] and len(context["diffs"]) > 100
    
    if has_changes:
        # Build story about changes
        diff_summary = f"""
Your configuration has been modified from defaults. Changes:
{context['diffs'][:2000]}

Objects in your configuration:
{chr(10).join(object_summary)}
"""
    else:
        # Describe baseline configuration
        diff_summary = f"""
Your configuration is at baseline (no modifications from defaults).

Objects in your configuration:
{chr(10).join(object_summary)}
"""
    
    # Simple prompt for explanation
    explanation_prompt = f"""You are helping explain a manufacturing simulation configuration.

User's question: {user_prompt}

Configuration overview:
{diff_summary}

Based on the objects and any changes shown above, provide a clear, natural explanation answering the user's question. Focus on:
- What the simulation models (manufacturing processes, production lines, machines)
- What objects exist and their purpose
- If there are changes from defaults, explain what was modified and why that might matter
- High-level capabilities the user can modify

Respond in friendly, conversational prose. No JSON, no operations - just explanation."""

    # Call Ollama for explanation
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={
                "model": MODEL_NAME,
                "prompt": explanation_prompt,
                "stream": False
            },
            timeout=OLLAMA_TIMEOUT
        )
        result = response.json()
        return result.get("response", "I couldn't generate an explanation.")
    except Exception as e:
        logging.error(f"Failed to generate explanation: {e}")
        return f"I had trouble generating an explanation. Error: {e}"


def handle_request(user_input, history, context, field_csv, input_dir, trace=None):
    """
    Process user request - either explanation or modification.

    With trace, a dict, the request is recorded as it runs: how much context
    the model was given, and for each attempt what went out, what came back,
    the operations read from it and why validation refused them, if it did.

    Returns:
        tuple: (operations_or_none, response_text, field_index)
    """
    logging.info(f"Processing: '{user_input}'")

    # Check if this is a read-only query
    if is_read_query(user_input):
        if trace is not None:
            trace["kind"] = "explanation"
        logging.info("Detected read query - generating explanation")
        # Load field index for friendly names in explanation
        from discovery.field_matcher import load_field_index
        field_index = load_field_index(field_csv)
        
        # Generate explanation instead of operations
        explanation = generate_explanation(user_input, context, field_index)
        
        # Return None for operations since this is read-only
        return None, explanation, field_index
    
    # Normal modification flow
    # A catalog of up to a hundred or so fields goes in whole: picking fields by
    # keyword missed requests that describe a field instead of naming it.
    field_context, field_index = build_field_context(
        user_input, field_csv, max_context_fields=120
    )
    
    conversation_context = format_conversation_history(history)
    logging.debug(f"Conversation context being sent to LLM:\n{conversation_context}")
    
    # A slow or stopped model is an ordinary failure, not a reason to end the
    # session with a traceback.
    state_view = describe_state(input_dir)

    if trace is not None:
        trace.update(
            kind="edit",
            context={
                "objects": len(context["objects"]),
                "fields": len(field_index),
                "state_lines": len(state_view.splitlines()),
                "changed_so_far": bool(context["diffs"]),
            },
            attempts=[],
        )

    def ask(history_text, call):
        return generate_operations(
            user_prompt=user_input,
            diff_context=context["diffs"],
            field_context=field_context,
            object_index=context["objects"][:20],
            conversation_history=history_text,
            state_view=state_view,
            trace=call,
        )

    # Validated before the summary is built from them: a proposal the model got
    # wrong (no value, a field that does not exist, a file outside input_files)
    # is never offered for approval. The model is told what failed and gets one
    # more try; only a proposal that passes reaches the user.
    rejection = None
    for attempt in range(2):
        history_text = conversation_context
        if rejection:
            history_text += (
                f"\nAssistant (rejected by validation, not shown to the user): {json.dumps(operations)}"
                f"\nValidator: {rejection}. Correct the operations; use only fields that object has."
            )
        call = {} if trace is not None else None
        if call is not None:
            trace["attempts"].append(call)
        try:
            llm_response = ask(history_text, call)
        except RuntimeError as e:
            logging.error(f"Model request failed: {e}")
            return None, f"The model did not answer ({e}). Nothing was changed.", field_index

        try:
            operations = parse_llm_output(llm_response)
        except Exception as e:
            logging.error(f"Failed to parse LLM output: {e}")
            return None, f"Sorry, I had trouble understanding. Error: {e}", field_index

        if call is not None:
            call["operations"] = operations

        if not operations:
            return None, "I'm not sure what to do. Could you clarify?", field_index

        modify_ops = [op for op in operations if op.get("op") == "modify_field"]
        if not modify_ops:
            break
        try:
            resolve_operations(modify_ops, input_dir)
            rejection = None
            break
        except ValueError as e:
            logging.warning(f"Rejected operations (attempt {attempt + 1}): {e}")
            rejection = str(e)
            if call is not None:
                call["rejected"] = rejection

    if rejection:
        return None, f"I can't apply that: {rejection}. Nothing was changed.", field_index

    summary = generate_summary(operations, field_index, context, input_dir)
    
    return operations, summary, field_index


def apply_approved(modify_ops, input_dir):
    """
    Write approved operations to their files, one at a time.

    Returns:
        list: One line per operation saying whether it was applied
    """
    results = []
    for op in modify_ops:
        xml_path = os.path.join(input_dir, op["file"])
        try:
            apply_operations(xml_path, [op])
            results.append(f"✅ Applied to {op['file']}")
            logging.info(f"Applied {op['op']} to {op['file']}")
        except Exception as e:
            results.append(f"❌ Failed on {op['file']}: {e}")
            logging.error(f"Failed to apply operation: {e}")
    return results


def interactive_session(input_dir, default_dir, field_csv):
    """
    Run interactive chat loop with conversation memory.
    """
    print("\n" + "="*60)
    print("SIM INPUT ASSISTANT — Interactive Mode")
    print("="*60)
    print("Type 'quit' to exit, 'reset' to clear conversation history\n")
    
    # Session state
    history = []  # Conversation history
    context = get_context(input_dir, default_dir)  # File context
    
    print(f"Loaded {len(context['objects'])} objects from XML files\n")
    
    while True:
        # Get user input
        user_input = input("You: ").strip()
        
        if not user_input:
            continue
        
        # Handle special commands
        if user_input.lower() in ["exit", "quit", "q"]:
            print("Goodbye!")
            break
        
        if user_input.lower() == "reset":
            history = []
            print("Conversation history cleared.\n")
            continue
        
        # Add to history BEFORE processing
        # This way the LLM can see the full conversation including current turn
        history.append({"role": "user", "content": user_input})
        
        # Process request
        operations, response, field_index = handle_request(
            user_input, history, context, field_csv, input_dir
        )
        
        # Show response
        print(f"\nAssistant: {response}\n")
        
        # Add assistant response to history
        history.append({"role": "assistant", "content": response})
        
        # If this was a read-only query (no operations), just loop
        if operations is None:
            continue
        
        # Handle clarifying questions
        if operations and len(operations) == 1 and operations[0].get("op") == "clarify":
            # Check if user just confirmed something with "yes", "correct", etc.
            # If so, the LLM is being too cautious - try one more time with stronger hint
            confirmation_words = ["yes", "yeah", "yep", "correct", "right", "exactly", "that's right"]
            if any(word in user_input.lower() for word in confirmation_words):
                # User confirmed - give LLM stronger instruction
                logging.warning("User confirmed but LLM still asking - forcing resolution")
                
                # Try again with explicit instruction
                force_prompt = f"{user_input}\n\nUSER CONFIRMED. Stop asking questions and generate the operations based on conversation history."
                
                operations, response, field_index = handle_request(
                    force_prompt, history, context, field_csv, input_dir
                )
                
                # If STILL clarifying after user confirmed, something is wrong
                if operations and len(operations) == 1 and operations[0].get("op") == "clarify":
                    print("\nAssistant: I'm having trouble understanding. Let me try a different approach - could you state the full request again?\n")
                    continue
            else:
                # Normal clarifying question - loop back for answer
                continue
        
        # If we have operations, ask for confirmation
        if operations:
            # Filter to actual modification operations
            modify_ops = [op for op in operations if op.get("op") == "modify_field"]

            if not modify_ops:
                continue

            # Already validated as a batch in handle_request, so nobody is asked
            # to approve a change that cannot be applied.

            # Ask for confirmation
            confirm = input("Apply these changes? (yes/no): ").strip().lower()

            if confirm in ["yes", "y"]:
                results = apply_approved(modify_ops, input_dir)

                # Show results
                for result in results:
                    print(f"  {result}")
                
                # Refresh context after changes
                context = get_context(input_dir, default_dir)
                print("\nContext refreshed.\n")
                
                # Add result to history
                history.append({
                    "role": "system",
                    "content": f"Changes applied: {', '.join(results)}"
                })
            else:
                print("Changes cancelled.\n")
                history.append({
                    "role": "system",
                    "content": "User cancelled the changes"
                })


def is_read_query(user_input):
    """
    Detect if this is a read-only query (explanation/info) vs modification.
    
    Args:
        user_input: User's prompt
    
    Returns:
        bool: True if this is asking for information, not modifications
    """
    read_keywords = [
        "what is", "what are", "what's", "how is", "how are", "show me",
        "tell me", "explain", "describe", "list", "display", "view",
        "configured", "setup", "current", "status", "about"
    ]
    
    user_lower = user_input.lower()
    return any(keyword in user_lower for keyword in read_keywords)


def main():
    """
    Entry point for simulator input assistant.
    """
    setup_logging()
    
    # Configuration
    INPUT_DIR = "./input_files"
    DEFAULT_DIR = "./defaults"
    FIELD_CSV = "./output/fields.csv"
    
    # Run interactive session
    interactive_session(INPUT_DIR, DEFAULT_DIR, FIELD_CSV)


if __name__ == "__main__":
    main()
