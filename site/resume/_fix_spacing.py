import re
import shutil
from pathlib import Path

import fitz

SRC = Path(r"C:\Users\chris\Desktop\Christopher Maldonado - Resume.pdf")
EMPLOYMENT = Path(r"C:\Users\chris\Desktop\Employment\Christopher Maldonado Resume.pdf")
EDITED = Path(r"C:\Users\chris\Desktop\Christopher Maldonado - Resume.EDITED.pdf")

# Pull the shorter email line back together, then nudge the whole phone line
# right so it stays centered with the line below.
X_NUDGE = 7.86
# Drop the page content so the white band under Education shrinks to ~0.55in.
Y_SHIFT = 42.0

LINKS = [
    ("contact@chrismaldonado.net", "mailto:contact@chrismaldonado.net"),
    ("lab.chrismaldonado.net", "https://lab.chrismaldonado.net"),
    ("github.com/Chrismmaldonado/homelabconfigs", "https://github.com/Chrismmaldonado/homelabconfigs"),
    ("LinkedIn", "https://www.linkedin.com/in/christopher-maldonado-86317228b/"),
]


def shift_tm(match: re.Match) -> str:
    x = float(match.group(1))
    y = float(match.group(2))
    if abs(y - 713.5) < 0.2:
        x += X_NUDGE
    y -= Y_SHIFT
    return f"1 0 0 1 {x:.2f} {y:.2f} Tm"


def shift_rule(match: re.Match) -> str:
    x, y, w, h = (float(match.group(i)) for i in range(1, 5))
    if h > 50:
        return match.group(0)
    return f"{x:.2f} {y - Y_SHIFT:.2f} {w:.2f} {h:.5f} re".replace(".00000", "")


def main() -> None:
    doc = fitz.open(SRC)
    raw = doc.xref_stream(4).decode("latin1")
    old = "(contact@chrismaldonado.net)-1578(  )"
    new = "(contact@chrismaldonado.net)4(  )"
    if raw.count(old) != 1:
        raise SystemExit(f"email kerning not found ({raw.count(old)})")
    raw = raw.replace(old, new, 1)
    raw = re.sub(r"1 0 0 1 ([0-9.]+) ([0-9.]+) Tm", shift_tm, raw)
    raw = re.sub(
        r"([0-9.]+) ([0-9.]+) ([0-9.]+) ([0-9.]+) re",
        shift_rule,
        raw,
    )
    doc.update_stream(4, raw.encode("latin1"))
    page = doc[0]
    for annot in list(page.annots() or []):
        if annot.type[0] == fitz.PDF_ANNOT_LINK:
            page.delete_annot(annot)
    for needle, uri in LINKS:
        hits = page.search_for(needle)
        if not hits:
            raise SystemExit(f"missing {needle}")
        for rect in hits:
            page.insert_link(
                {
                    "kind": fitz.LINK_URI,
                    "from": fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1),
                    "uri": uri,
                }
            )
    for annot in page.annots() or []:
        if annot.type[0] == fitz.PDF_ANNOT_LINK:
            annot.set_border(width=0)
            annot.update()

    tmp = SRC.with_name("_resume-space-tmp.pdf")
    doc.save(tmp, garbage=0, deflate=True)
    doc.close()

    check = fitz.open(tmp)
    page = check[0]
    email = page.search_for("contact@chrismaldonado.net")[0]
    city = page.search_for("Radcliffe, IA")[0]
    gap = city.x0 - email.x1
    print(f"email-to-city gap pt: {gap:.1f}")
    bottoms = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") == 0:
            bottoms.append(block["bbox"][3])
    print(f"bottom gap pt: {page.rect.height - max(bottoms):.1f}")
    print("links", [link.get("uri") for link in page.get_links()])
    preview = Path(r"C:\Users\chris\Desktop\Employment\_resume-preview")
    preview.mkdir(exist_ok=True)
    page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=fitz.Rect(80, 40, 540, 130)).save(
        str(preview / "spacing-header.png")
    )
    page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=fitz.Rect(0, 620, 612, 792)).save(
        str(preview / "spacing-bottom.png")
    )
    check.close()

    for dest in (SRC, EMPLOYMENT, EDITED):
        shutil.copy2(tmp, dest)
        print("wrote", dest.name)
    tmp.unlink()


if __name__ == "__main__":
    main()
