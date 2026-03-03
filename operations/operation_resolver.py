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
from operations.operation_schema import validate_operation

def resolve_operations(ops):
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
        
        # For now, we just pass through the operation unchanged
        # Future: could transform or enhance the operation here
        resolved.append(op)

    logging.info(f"Resolved {len(resolved)} operations")
    return resolved