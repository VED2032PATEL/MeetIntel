"""Text-only extraction. Office relationships are read as data; no embedded object is executed."""

import posixpath
import re
import zipfile
from pathlib import PurePosixPath
from defusedxml import ElementTree as ET
import pymupdf
from app.services.transcription.errors import TranscriptionError


class InvalidDocument(TranscriptionError):
    pass


def local(tag):
    return tag.rsplit("}", 1)[-1]


def nodes(element, tag):
    return (e for e in element.iter() if local(e.tag) == tag)


def office_check(z, ext):
    names = set()
    total = 0
    for part in z.infolist():
        name = part.filename
        total += part.file_size
        if (
            len(names) >= 10000
            or total > 128 * 1024**2
            or part.file_size > 24 * 1024**2
            or part.file_size > 1024 * max(part.compress_size, 1)
            or part.flag_bits & 1
            or name.startswith("/")
            or "\\" in name
            or ":" in name
            or ".." in PurePosixPath(name).parts
            or name.casefold() in names
        ):
            raise InvalidDocument("Unsafe or encrypted Office archive.")
        names.add(name.casefold())
        if name.lower().endswith((".bin", ".exe", ".vba")):
            raise InvalidDocument(
                "Embedded programs or macro-enabled documents are unsupported."
            )
    if z.testzip():
        raise InvalidDocument("Damaged Office archive.")
    root = "ppt/presentation.xml" if ext == "pptx" else "word/document.xml"
    if root not in z.namelist() or "[Content_Types].xml" not in z.namelist():
        raise InvalidDocument("The Office package does not match its extension.")
    mime = {
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    }[ext]
    if not any(
        e.get("PartName") == "/" + root and e.get("ContentType") == mime
        for e in parse(z, "[Content_Types].xml")
    ):
        raise InvalidDocument(
            "Office main content type does not match the selected format."
        )
    if b"macroenabled" in z.read("[Content_Types].xml").lower():
        raise InvalidDocument("Macro-enabled documents are unsupported.")
    for name in z.namelist():
        if name.endswith((".xml", ".rels")):
            parse(z, name)


def parse(z, name):
    return ET.fromstring(z.read(name), forbid_dtd=True)


def relations(z, name):
    parent, base = posixpath.split(name)
    rel = posixpath.join(parent, "_rels", base + ".rels")
    if rel not in z.namelist():
        return {}
    return {
        e.get("Id"): (
            e.get("Type", "").split("/")[-1],
            posixpath.normpath(posixpath.join(parent, e.get("Target", ""))).lstrip("/"),
        )
        for e in parse(z, rel)
        if e.get("TargetMode", "Internal") == "Internal"
    }


def paragraph(p):
    return "".join(
        e.text or "" if local(e.tag) == "t" else " "
        for e in p.iter()
        if local(e.tag) in {"t", "br", "tab"}
    ).strip()


def elements(root, notes=False):
    tag = local(root.tag)
    if tag == "tbl":
        rows = [
            " | ".join(
                " ".join(paragraph(p) for p in nodes(c, "p")) for c in nodes(r, "tc")
            )
            for r in nodes(root, "tr")
        ]
        yield "table", "\n".join(rows)
    elif tag == "p":
        value = paragraph(root)
        if value:
            styles = [
                str(v).lower() for e in nodes(root, "pStyle") for v in e.attrib.values()
            ]
            kind = (
                "heading"
                if any(s.startswith(("heading", "title")) for s in styles)
                else "paragraph"
            )
            if any(
                local(e.tag) in {"numPr", "buChar", "buAutoNum"} for e in root.iter()
            ):
                kind = "list"
            yield "notes" if notes else kind, value
    elif tag == "sp":
        title = any(e.get("type") in {"title", "ctrTitle"} for e in nodes(root, "ph"))
        for child in root:
            for k, v in elements(child, notes):
                yield ("heading" if title and not notes else k), v
    else:
        for child in root:
            yield from elements(child, notes)


def inspect(path, ext):
    try:
        if ext == "pdf":
            with pymupdf.open(path) as pdf:
                if (
                    not pdf.is_pdf
                    or pdf.is_encrypted
                    or (pdf.metadata or {}).get("encryption")
                    or pdf.is_repaired
                    or not 0 < len(pdf) <= 10000
                ):
                    raise InvalidDocument(
                        "PDF must be intact, unencrypted and contain 1–10,000 pages."
                    )
                return len(pdf)
        elif ext in {"docx", "pptx"}:
            with zipfile.ZipFile(path) as z:
                office_check(z, ext)
                if ext == "pptx":
                    main = "ppt/presentation.xml"
                    ids = list(nodes(parse(z, main), "sldId"))
                    if not 0 < len(ids) <= 10000:
                        raise InvalidDocument(
                            "Presentation has no slides or exceeds the slide limit."
                        )
                    links = relations(z, main)
                    for item in ids:
                        rid = next(
                            v for k, v in item.attrib.items() if k.endswith("}id")
                        )
                        kind, target = links[rid]
                        if kind != "slide" or target not in z.namelist():
                            raise InvalidDocument(
                                "Missing or invalid slide relationship."
                            )
                    return len(ids)
                elif not list(nodes(parse(z, "word/document.xml"), "body")):
                    raise InvalidDocument("Missing Word document body.")
        else:
            value = path.read_bytes().decode("utf-8-sig")
            if not value.strip() or any(
                ord(c) < 32 and c not in "\r\n\t\f" for c in value
            ):
                raise InvalidDocument("Expected nonempty UTF-8 text.")
        return sum(1 for _ in extract(path, ext))
    except InvalidDocument:
        raise
    except Exception:
        raise InvalidDocument(
            "Corrupt, encrypted or unsupported document. Convert legacy PPT to PPTX."
        ) from None


def pdf_text(page):
    from statistics import median

    blocks = page.get_text(
        "dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES, sort=True
    )["blocks"]
    lines = [line for b in blocks for line in b.get("lines", [])]
    body = median([s["size"] for line in lines for s in line["spans"]] or [11])
    ordered = []
    boxes = []
    if page.get_drawings():
        for table in page.find_tables().tables:
            rows = table.extract()
            if len(rows) < 2:
                continue
            box = pymupdf.Rect(table.bbox)
            boxes.append(box)
            ordered.append(
                (
                    box.y0,
                    box.x0,
                    "table",
                    "\n".join(" | ".join(cell or "" for cell in row) for row in rows),
                )
            )
    for block in blocks:
        group = []
        kind = None
        position = None
        for line in block.get("lines", []):
            bounds = pymupdf.Rect(line["bbox"])
            if any(bounds in box for box in boxes):
                continue
            spans = line["spans"]
            value = "".join(s["text"] for s in spans).strip()
            if not value:
                continue
            label = (
                "heading"
                if max(s["size"] for s in spans) > body * 1.18
                else "paragraph"
            )
            if re.match(r"^([•*–-]|\d+[.)])\s+", value):
                label = "list"
            if group and (label != kind or label == "list"):
                ordered.append((*position, kind, " ".join(group)))
                group = []
            if not group:
                position = (bounds.y0, bounds.x0)
            kind = label
            group.append(value)
        if group:
            ordered.append((*position, kind, " ".join(group)))
    return [(kind, value) for _, _, kind, value in sorted(ordered)]


def extract(path, ext, ocr=False, tessdata=None):
    if ext == "pdf":
        with pymupdf.open(path) as pdf:
            for i, page in enumerate(pdf, 1):
                warning = []
                output = pdf_text(page)
                if page.get_images() or page.get_drawings():
                    warning.append("Visual content was not interpreted.")
                if not output and ocr:
                    try:
                        if page.rect.width * page.rect.height > 12_000_000:
                            raise ValueError("Page too large for OCR")
                        assets = (
                            tessdata
                            if tessdata and (tessdata / "eng.traineddata").is_file()
                            else None
                        )
                        language = (
                            "eng+hin"
                            if assets and (assets / "hin.traineddata").is_file()
                            else "eng"
                        )
                        tp = page.get_textpage_ocr(
                            language=language,
                            tessdata=str(assets) if assets else None,
                            dpi=150,
                            full=True,
                        )
                        output = [("ocr", page.get_text(textpage=tp).strip())]
                    except Exception:
                        warning.append(
                            "Local OCR unavailable. Configure Tesseract English language data."
                        )
                if not any(v for _, v in output):
                    warning.append("No extractable text. This page may require OCR.")
                yield i, "page", output, warning
    elif ext == "pptx":
        with zipfile.ZipFile(path) as z:
            main = "ppt/presentation.xml"
            rels = relations(z, main)
            for i, item in enumerate(nodes(parse(z, main), "sldId"), 1):
                rid = next(v for k, v in item.attrib.items() if k.endswith("}id"))
                kind, slide = rels[rid]
                if kind != "slide":
                    raise InvalidDocument("Invalid slide relationship.")
                root = parse(z, slide)
                output = list(elements(root))
                for typ, name in relations(z, slide).values():
                    if typ == "notesSlide":
                        output.extend(elements(parse(z, name), True))
                warning = (
                    ["Visual content was not interpreted."]
                    if any(
                        local(e.tag) in {"pic", "graphicFrame", "cxnSp"}
                        for e in root.iter()
                    )
                    else []
                )
                yield i, "slide", output, warning
    else:
        if ext == "docx":
            with zipfile.ZipFile(path) as z:
                root = parse(z, "word/document.xml")
                entries = list(elements(root))
                visual = any(
                    local(e.tag) in {"drawing", "pict", "object"} for e in root.iter()
                )
        else:
            entries = []
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if line:
                    kind = (
                        "heading"
                        if ext == "md" and line.startswith("#")
                        else "list"
                        if re.match(r"^([-*]|\d+\.)\s", line)
                        else "paragraph"
                    )
                    entries.append((kind, line))
            visual = False
        page = []
        size = 0
        number = 1
        for kind, value in entries:
            for start in range(0, len(value), 6000):
                piece = value[start : start + 6000]
                if page and size + len(piece) > 6000:
                    yield (
                        number,
                        "page",
                        page,
                        ["Logical text page; original pagination unavailable."],
                    )
                    number += 1
                    page = []
                    size = 0
                page.append((kind, piece))
                size += len(piece)
        yield (
            number,
            "page",
            page,
            ["Logical text page; original pagination unavailable."]
            + (["Visual content was not interpreted."] if visual else []),
        )
