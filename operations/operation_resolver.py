"""
Operation Resolver

This module validates and prepares operations before execution.
It's a checkpoint between LLM generation and XML modification.

Current implementation is simple (just validation), but could be extended to:
- Resolve field aliases
- Expand macros
- Optimize operation sequences
- Check for conflicts
- Validate against schema
"""

import logging
import os

from lxml import etree

from operations.operation_schema import validate_operation


def check_target(op, input_dir):
    """
    Check that an operation's file and XPath are safe to apply.

    The file name comes from the model. Joined onto input_dir unchecked,
    "../defaults/machines.xml" would edit the baseline, and an absolute path
    anything at all; so the resolved path must stay inside input_dir and
    exist. The XPath is compiled here so a malformed selector is refused
    before any file is opened for writing.

    Raises:
        ValueError: If the file is outside input_dir, missing, or the XPath
        does not compile
    """
    root = os.path.realpath(input_dir)
    target = os.path.realpath(os.path.join(root, op["file"]))

    if os.path.commonpath([root, target]) != root:
        raise ValueError(f"File '{op['file']}' is outside {input_dir}")
    if not os.path.isfile(target):
        raise ValueError(f"File '{op['file']}' does not exist in {input_dir}")

    try:
        etree.XPath(op["selector"]["path"])
    except etree.XPathSyntaxError as e:
        raise ValueError(f"Invalid XPath '{op['selector']['path']}': {e}") from e

    # The same checks the applier makes, made before anything is written, so a
    # request that would fail part way through is refused whole instead.
    nodes = etree.parse(target).xpath(op["selector"]["path"])
    if not isinstance(nodes, list) or not nodes:
        raise ValueError(f"XPath '{op['selector']['path']}' matches nothing in {op['file']}")
    if not any(getattr(node, "find", None) and node.find(op["field"]) is not None for node in nodes):
        raise ValueError(f"No element matched by '{op['selector']['path']}' has a {op['field']} field")


def resolve_operations(ops, input_dir=None):
    """
    Validate and resolve a list of operations.
    
    This is called after parsing LLM output and before applying operations.
    It ensures all operations are valid before we touch any XML files.
    
    Current implementation:
    - Validates each operation against schema
    - Returns operations unchanged if valid
    
    Future enhancements:
    - Resolve symbolic references (e.g., "all radars" → specific XPaths)
    - Expand operation macros (e.g., "reset to default" → multiple modify ops)
    - Check for operation conflicts (e.g., two ops modifying same field)
    - Optimize operation order for dependencies
    
    Args:
        ops: List of operation dicts from LLM
    
    Returns:
        list: Validated/resolved operations
    
    Raises:
        ValueError: If any operation is invalid
    """
    logging.info("Resolving operations")

    resolved = []
    
    # Validate each operation
    for op in ops:
        # This will raise ValueError if operation is invalid
        validate_operation(op)
        if input_dir is not None and op["op"] == "modify_field":
            check_target(op, input_dir)

        # For now, we just pass through the operation unchanged
        # Future: could transform or enhance the operation here
        resolved.append(op)

    logging.info(f"Resolved {len(resolved)} operations")
    return resolved