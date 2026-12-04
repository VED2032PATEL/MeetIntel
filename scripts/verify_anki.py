"""Import and reimport MeetIntel exports into a disposable real Anki collection."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anki-python", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))
    from app.services.exports.productivity import deck_export

    deck = SimpleNamespace(
        uid="public-verification-deck",
        name="MeetIntel verification",
        id=1,
        tags=["science"],
    )
    card = SimpleNamespace(
        uid="public-water-card",
        front="Water freezing point at standard pressure?",
        back="0 °C",
        details={
            "sources": [dict(title="Water study note", document_id=1, page_number=1)]
        },
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        for idx, answer in enumerate(["0 °C", "0 °C · शून्य"]):
            card.back = answer
            card.details["modified"] = 1700000000 + idx
            (out / f"{idx}.apkg").write_bytes(deck_export(deck, [card], "apkg").body)
        code = """
from pathlib import Path
from anki.collection import Collection
from anki.import_export_pb2 import ImportAnkiPackageRequest,ImportAnkiPackageOptions,IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_ALWAYS
col=Collection(str(Path('review.anki2').resolve()))
try:
    for path in ['0.apkg','1.apkg']:
        col.import_anki_package(ImportAnkiPackageRequest(package_path=str(Path(path).resolve()),
            options=ImportAnkiPackageOptions(update_notes=IMPORT_ANKI_PACKAGE_UPDATE_CONDITION_ALWAYS)))
        assert col.card_count()==1
    note=col.get_note(col.find_notes('deck:"MeetIntel verification"')[0])
    assert note['Answer']=='0 °C · शून्य', repr(note['Answer'])
    print('Verified one card after two imports, updated Unicode answer and stable note identity.')
finally:col.close()
"""
        subprocess.run(
            [str(args.anki_python.resolve()), "-c", code], cwd=out, check=True
        )


if __name__ == "__main__":
    main()
