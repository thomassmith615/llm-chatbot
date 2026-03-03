"""
Logging Configuration

Simple logging setup for the simulator input assistant.

Logs everything to console with timestamps and log levels.
Use DEBUG level to see detailed operation flow.

For production:
- Add file logging
- Add log rotation
- Use different levels for different modules
- Add structured logging (JSON)
"""

import logging

def setup_logging():
    """
    Configure logging for the application.
    
    Sets up:
    - Log level: DEBUG (shows all messages)
    - Format: timestamp [level] message
    - Output: console (stdout)
    
    Log levels used in the codebase:
    - DEBUG: Detailed operation flow, LLM responses, XPath queries
    - INFO: High-level operations (loading files, applying operations)
    - WARNING: Recoverable issues (malformed LLM output, missing objects)
    - ERROR: Failures (XML parsing errors, operation failures)
    """
    logging.basicConfig(
        level=logging.ERROR,  # Show all log messages
        format="%(asctime)s [%(levelname)s] %(message)s"  # Timestamp + level + message
    )