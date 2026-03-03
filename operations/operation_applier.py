"""
Operation Applier - XML Modification Engine

Applies operations to XML files. Now handles multiple matches from XPath.
"""

import logging
from lxml import etree

def apply_modify_field(tree, selector, field, value):
    """
    Modify a field value in XML element(s).
    
    This finds ALL elements matching the XPath and modifies each one.
    """
    # Execute XPath selector
    nodes = tree.xpath(selector["path"])
    
    if not nodes:
        raise RuntimeError(f"XPath selector '{selector['path']}' returned no results")

    # Modify ALL matching nodes (not just first one!)
    modified_count = 0
    for node in nodes:
        elem = node.find(field)

        if elem is None:
            logging.warning(f"Field '{field}' not found in {tree.getpath(node)}, skipping")
            continue

        logging.debug(f"Setting {field} = {value} in {tree.getpath(node)}")
        elem.text = str(value)
        modified_count += 1
    
    if modified_count == 0:
        raise RuntimeError(f"Field '{field}' not found in any matching elements")
    
    logging.info(f"Modified {modified_count} element(s)")

def apply_operations(xml_path, operations):
    """Apply operations to XML file."""
    logging.info(f"Applying operations to {xml_path}")

    tree = etree.parse(xml_path)

    for op in operations:
        logging.debug(f"Applying op: {op['op']}")

        if op["op"] == "modify_field":
            apply_modify_field(
                tree,
                op["selector"],
                op["field"],
                op["value"]
            )
        else:
            raise NotImplementedError(op["op"])

    tree.write(
        xml_path,
        pretty_print=True,
        encoding="utf-8",
        xml_declaration=True
    )

    logging.info("XML write complete")