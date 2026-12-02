"""Isolated offline Docling PDF worker. Input is a validated local PDF."""

import json
import sys
from pathlib import Path
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
from docling.document_converter import DocumentConverter, PdfFormatOption

source, assets, count, ocr = sys.argv[1:]
options = PdfPipelineOptions(
    artifacts_path=Path(assets),
    enable_remote_services=False,
    allow_external_plugins=False,
    do_ocr=ocr == "1",
    do_table_structure=True,
    accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=2),
)
converter = DocumentConverter(
    allowed_formats=[InputFormat.PDF],
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
)
for number in range(1, int(count) + 1):
    doc = converter.convert(Path(source), page_range=(number, number)).document
    output = []
    warnings = []
    for item, _ in doc.iterate_items():
        label = item.label.value
        if label == "picture":
            warnings.append("Visual content was not interpreted.")
            continue
        text = (
            item.export_to_markdown(doc=doc)
            if label == "table"
            else getattr(item, "text", "")
        )
        if text.strip():
            output.append(
                (
                    {
                        "section_header": "heading",
                        "title": "heading",
                        "list_item": "list",
                    }.get(label, label),
                    text,
                )
            )
    if not output:
        warnings.append("No extractable text.")
    print(json.dumps([number, "page", output, list(set(warnings))]), flush=True)
