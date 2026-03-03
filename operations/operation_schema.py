"""
Operation Schema - Allowed Operations

This module defines the vocabulary of operations that the LLM can generate.
Think of this as the "instruction set" for XML modifications.

Each operation type has a specific purpose and required fields.
The LLM must generate operations that conform to this schema.

Design philosophy:
- Generic operations that work for any XML structure
- No hardcoded field names or file paths
- Extensible - easy to add new operation types
"""

# Set of allowed operation types
# These are the "verbs" the LLM can use to modify XML
ALLOWED_OPERATIONS = {
    "add_field",       # Add a new field to an element
    "remove_field",    # Remove an existing field
    "modify_field",    # Change the value of an existing field (most common)
    "add_block",       # Add a new XML element/block
    "remove_block",    # Remove an entire XML element/block
    "modify_block",    # Modify attributes of an element
    "rename_object",   # Rename an object (change its NAME field)
    "add_reference",   # Add a reference to another object
    "remove_reference" # Remove a reference
}

def validate_operation(op):
    """
    Validate that an operation conforms to the schema.
    
    All operations must have:
    - "op" field specifying the operation type
    - Operation type must be in ALLOWED_OPERATIONS
    
    Specific operations have additional requirements:
    - modify_field: needs "file", "selector", "field", "value"
    - add_block: needs "file", "selector", "block_content"
    - etc.
    
    This validation happens before we try to execute the operation,
    catching LLM errors early.
    
    Args:
        op: Operation dictionary from LLM
    
    Raises:
        ValueError: If operation is invalid
    """
    # Check that "op" field exists
    if "op" not in op:
        raise ValueError("Operation missing 'op'")

    # Check that operation type is allowed
    if op["op"] not in ALLOWED_OPERATIONS:
        raise ValueError(f"Unsupported operation: {op['op']}")
    
    # Could add more specific validation here:
    # - Check required fields for each operation type
    # - Validate field types (string, int, etc.)
    # - Validate XPath syntax
    # 
    # For now, we keep it simple and let the operation applier
    # handle more specific validation