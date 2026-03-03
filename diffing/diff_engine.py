"""
Diff Engine - Stateless Change Tracking

This module computes diffs between user's working files and defaults.
This is how we achieve stateless operation without a database.

Key design decision:
- NO database tracking user changes
- NO chat history storage
- Diff is recomputed on every session start

Why this works:
- Diffs are fast (even for large XML trees)
- Gives LLM context about what user has changed
- Session is independent - closing/reopening chat restarts from file state

This scales well because diff is O(n) in file size, not database complexity.
"""

import subprocess
import logging

def diff_directories(default_dir, input_file_dir):
    """
    Compute unified diff between default and input directories.
    
    Uses Unix 'diff' command to compute what's changed. This gives the LLM
    context about the current session state without needing a database.
    
    The diff shows:
    - What fields have been modified
    - What values they were changed to
    - What files were affected
    
    Example diff output:
    --- defaults/sensors.xml
    +++ input_files/sensors.xml
    @@ -5,7 +5,7 @@
    -    <MAX_POWER>5000</MAX_POWER>
    +    <MAX_POWER>7500</MAX_POWER>
    
    This tells the LLM "user increased MAX_POWER from 5000 to 7500"
    
    Args:
        default_dir: Path to baseline/default XML files
        input_file_dir: Path to user's working XML files
    
    Returns:
        str: Unified diff output, or empty string if diff fails
    """
    logging.info("Computing diff from default configuration")

    # Build diff command
    # -r: recursive (compare directories)
    # -u: unified diff format (readable, shows context)
    # -N: treat absent files as empty (handles new/deleted files)
    cmd = ["diff", "-ruN", default_dir, input_file_dir]

    try:
        # Run diff command
        # Note: diff returns exit code 1 when files differ, which is normal
        result = subprocess.run(
            cmd,
            capture_output=True,  # Capture stdout and stderr
            text=True,            # Return strings, not bytes
            check=False           # Don't raise exception on non-zero exit
        )
    except Exception as e:
        # If diff command fails entirely (e.g., diff not found), log and return empty
        logging.error(f"Diff execution failed: {e}")
        return ""

    logging.info("Diff computation finished")
    
    # Return the diff output
    # stdout contains the actual diff
    return result.stdout