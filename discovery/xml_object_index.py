"""
XML Object Indexer

This module discovers "objects" in XML files by looking for elements
that have NAME or TYPE tags. These represent the semantic entities that
users care about (sensors, models, systems, etc.).

The index helps the LLM understand:
- What objects exist (e.g., "RadarA", "RadarB")
- What types they are (e.g., "ACTIVE_RADAR", "PASSIVE_RADAR")
- Where they are (file path, XPath)

This powers natural language targeting like "increase power for all radars"
without the user needing to know exact names.
"""

import logging
from lxml import etree

def index_objects(xml_path):
    """
    Index all meaningful objects in an XML file.
    
    An "object" is any XML element that has either:
    - A NAME child element (e.g., <SENSOR><NAME>RadarA</NAME>...)
    - A TYPE child element (e.g., <SENSOR><TYPE>ACTIVE_RADAR</TYPE>...)
    
    This heuristic works well for configuration files where objects
    are self-describing entities with names/types.
    
    Example XML:
    <SENSORS>
      <SENSOR>
        <NAME>RadarA</NAME>
        <TYPE>ACTIVE_RADAR</TYPE>
        ...
      </SENSOR>
    </SENSORS>
    
    Would index:
    {
      "tag": "SENSOR",
      "name": "RadarA", 
      "type": "ACTIVE_RADAR",
      "xpath": "/SENSORS/SENSOR[1]"
    }
    
    Args:
        xml_path: Path to XML file to index
    
    Returns:
        list: List of object dicts with keys 'tag', 'name', 'type', 'xpath'
    """
    logging.debug(f"Indexing objects in {xml_path}")
    index = []

    # Parse XML file
    tree = etree.parse(xml_path)

    # Iterate through all elements in the XML tree
    for elem in tree.iter():
        # Look for NAME and TYPE child elements
        name = elem.findtext("NAME")
        obj_type = elem.findtext("TYPE")

        # If element has NAME or TYPE, consider it an "object"
        if name or obj_type:
            index.append({
                "tag": elem.tag,              # XML element name (e.g., "SENSOR")
                "name": name,                  # Object name (e.g., "RadarA")
                "type": obj_type,              # Object type (e.g., "ACTIVE_RADAR")
                "xpath": tree.getpath(elem)    # XPath to this element
            })

    logging.debug(f"Indexed {len(index)} objects")
    return index