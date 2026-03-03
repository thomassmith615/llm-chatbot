import os
import csv
import logging
from lxml import etree
from collections import defaultdict

def scan_xml_fields(xml_root_dir, output_csv):
    logging.info(f"Scanning XML fields under: {xml_root_dir}")

    field_counts = defaultdict(int)

    for root, _, files in os.walk(xml_root_dir):
        for file in files:
            if not file.endswith(".xml"):
                continue

            path = os.path.join(root, file)
            logging.debug(f"Parsing XML: {path}")

            try:
                tree = etree.parse(path)
            except Exception as e:
                logging.error(f"Failed to parse {path}: {e}")
                continue

            for elem in tree.iter():
                if isinstance(elem.tag, str):
                    field_counts[elem.tag] += 1

    os.makedirs(os.path.dirname(output_csv), exist_ok=True)

    with open(output_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["FIELD_TAG", "TITLE", "DESCRIPTION"])

        for tag, count in sorted(field_counts.items()):
            title = tag.replace("_", " ").title()
            desc = (
                "Auto-discovered simulator input field. "
                f"Observed {count} occurrences across input files."
            )
            writer.writerow([tag, title, desc])

    logging.info(f"Wrote {len(field_counts)} fields to {output_csv}")
