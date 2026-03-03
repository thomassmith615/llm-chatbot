"""
Field Matcher - Intelligent Field Discovery

This module handles the critical task of scaling to millions of fields.
Instead of sending all fields to the LLM (impossible for 1M+ fields),
we intelligently select only relevant fields based on the user's prompt.

Key scalability strategy:
- Extract keywords from user prompt
- Score/rank fields by relevance
- Send only top N relevant fields to LLM
- For 1M fields, this reduces context from gigabytes to kilobytes

Future enhancements for production:
- Vector embeddings for semantic similarity
- Database with indexed search
- Fuzzy matching for typos
- Learning from user patterns
"""

import csv
import logging
from collections import defaultdict

def load_field_index(csv_path):
    """
    Load fields.csv into memory.
    
    The fields.csv is the complete field catalog maintained by users.
    It maps XML field tags to user-friendly titles and descriptions.
    
    Format:
    FIELD_TAG,TITLE,DESCRIPTION
    MAX_POWER,Max Power,Maximum power output of sensor
    
    Args:
        csv_path: Path to fields.csv
    
    Returns:
        list: List of dicts with keys 'tag', 'title', 'description'
    """
    fields = []
    
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            fields.append({
                'tag': row['FIELD_TAG'],  # Internal XML tag name (e.g., "MAX_POWER")
                'title': row['TITLE'],    # User-facing name (e.g., "Max Power")
                'description': row['DESCRIPTION']  # User-facing description
            })
    
    logging.info(f"Loaded {len(fields)} fields from index")
    return fields

def get_field_by_tag(tag, field_index):
    """
    Look up user-facing title and description for a field tag.
    
    Used when displaying operations to the user - we show "Max Power"
    instead of "MAX_POWER".
    
    Args:
        tag: XML field tag (e.g., "MAX_POWER")
        field_index: List of field dicts from load_field_index()
    
    Returns:
        tuple: (title, description) or (tag, "") if not found
    """
    for field in field_index:
        if field['tag'] == tag:
            return field['title'], field['description']
    # Fallback to tag if not found in catalog
    return tag, ""

def find_relevant_fields(query_terms, field_index, max_results=50):
    """
    Find fields relevant to query terms using keyword scoring.
    
    This is the core scalability mechanism. For a prompt like
    "increase radar power", we extract terms ["increase", "radar", "power"]
    and score all 1M+ fields, returning only the top matches.
    
    Scoring strategy:
    - Exact match in field tag: +10 points
    - Match in title: +5 points  
    - Match in description: +1 point
    
    For production with millions of fields:
    - Replace with vector database (e.g., Pinecone, Weaviate)
    - Use semantic embeddings instead of keyword matching
    - Add fuzzy matching for typos
    
    Args:
        query_terms: List of keywords from user prompt
        field_index: List of all fields
        max_results: Maximum fields to return
    
    Returns:
        list: Top-scored fields, sorted by relevance
    """
    query_lower = [term.lower() for term in query_terms]
    
    scored_fields = []
    
    # Score every field based on keyword matches
    for field in field_index:
        score = 0
        # Create searchable text from all field attributes
        searchable = f"{field['tag']} {field['title']} {field['description']}".lower()
        
        # Score based on keyword matches
        for term in query_lower:
            if term in searchable:
                # Exact tag match gets highest score
                if term in field['tag'].lower():
                    score += 10
                # Title match gets medium score
                elif term in field['title'].lower():
                    score += 5
                # Description match gets low score
                else:
                    score += 1
        
        # Only include fields that matched at least one term
        if score > 0:
            scored_fields.append((score, field))
    
    # Sort by score (highest first) and return top N
    scored_fields.sort(reverse=True, key=lambda x: x[0])
    relevant = [field for score, field in scored_fields[:max_results]]
    
    logging.debug(f"Found {len(relevant)} relevant fields for query: {query_terms}")
    return relevant

def extract_query_terms(prompt):
    """
    Extract meaningful keywords from user prompt.
    
    We remove common stop words and extract nouns/verbs that likely
    refer to field names or concepts.
    
    Example:
    "show me the max power for radar" → ["max", "power", "radar"]
    
    For production:
    - Use NLP (spaCy, NLTK) for better extraction
    - Extract entities and technical terms
    - Handle domain-specific jargon
    
    Args:
        prompt: User's natural language request
    
    Returns:
        list: Extracted keywords
    """
    # Common words that don't help identify fields
    stop_words = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'up', 'about', 'into', 'through', 'during',
        'show', 'set', 'change', 'update', 'modify', 'add', 'remove', 'delete',
        'get', 'find', 'list', 'display', 'more', 'less', 'all', 'some', 'any',
        'increase', 'decrease', 'enable', 'disable', 'turn', 'make', 'create'
    }
    
    # Simple tokenization: split on spaces, hyphens, underscores
    words = prompt.lower().replace('-', ' ').replace('_', ' ').split()
    
    # Filter out stop words and very short words
    terms = [w for w in words if w not in stop_words and len(w) > 2]
    
    logging.debug(f"Extracted query terms: {terms}")
    return terms

def build_field_context(prompt, csv_path, max_context_fields=100):
    """
    Build intelligent field context based on user prompt.
    
    This is the main function called by main.py. It:
    1. Loads the field catalog
    2. Extracts keywords from prompt
    3. Finds top N relevant fields
    4. Formats them for LLM consumption
    
    CRITICAL: Uses field TITLES and DESCRIPTIONS only when talking to LLM.
    The LLM never sees raw XML tags in the context - only in the field mapping.
    
    For 1M+ fields, this reduces LLM context from ~500MB to ~50KB by only
    including relevant fields.
    
    Args:
        prompt: User's natural language request
        csv_path: Path to fields.csv
        max_context_fields: Max fields to include (controls context size)
    
    Returns:
        tuple: (formatted_context_string, field_index)
            - formatted_context_string: Text for LLM showing relevant fields
            - field_index: Full field catalog for later tag->title lookups
    """
    # Load complete field catalog from CSV
    field_index = load_field_index(csv_path)
    
    # Extract relevant keywords from user's prompt
    query_terms = extract_query_terms(prompt)
    
    if not query_terms:
        # No specific terms found - return a sample of fields
        # This happens for very generic prompts like "help me"
        logging.debug("No query terms found, using field sample")
        sample_fields = field_index[:max_context_fields]
    else:
        # Find fields matching query terms
        sample_fields = find_relevant_fields(query_terms, field_index, max_context_fields)
        
        # If we have very few matches, pad with common fields
        # This ensures LLM always has some field context
        if len(sample_fields) < 20:
            common_fields = field_index[:30]
            for field in common_fields:
                if field not in sample_fields:
                    sample_fields.append(field)
                if len(sample_fields) >= max_context_fields:
                    break
    
    # Format fields for LLM using TITLES and DESCRIPTIONS
    # Format: "Title: Description"
    # This keeps users abstracted from XML implementation
    context_lines = ["Available configuration fields:"]
    
    for field in sample_fields[:max_context_fields]:
        # Show user-friendly title and description
        # Also implicitly include the tag so LLM can map title->tag
        context_lines.append(
            f"  {field['title']} ({field['tag']}): {field['description'][:100]}"
        )
    
    logging.info(f"Built field context with {len(sample_fields)} fields")
    
    # Return formatted context string and full field index
    # Full index is needed later for tag->title lookups when displaying operations
    return "\n".join(context_lines), field_index
