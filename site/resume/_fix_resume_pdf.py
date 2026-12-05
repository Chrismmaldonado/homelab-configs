import shutil
from pathlib import Path

import fitz

BACKUP = Path(r"C:\Users\chris\Desktop\Christopher Maldonado - Resume.BACKUP-BEFORE-EDIT.pdf")
FINAL = Path(r"C:\Users\chris\Desktop\Christopher Maldonado - Resume.pdf")
EMPLOYMENT = Path(r"C:\Users\chris\Desktop\Employment\Christopher Maldonado Resume.pdf")
EDITED = Path(r"C:\Users\chris\Desktop\Christopher Maldonado - Resume.EDITED.pdf")

OLD_EMAIL_TJ = (
    "[(9228)4(  )-5(|  )-3(ch)-3(ris)-5(m)4(ald)-6(o)-14(n)-4(ad)-7(o)-2(9450)4(@g)-7(m)4(ail.co)-15(m)4(  )-5(|  )-3(Rad)-6(cli)3(f)4(f)-7(e)4(,)-2( I)-3(A)] TJ"
)
# New address is ~15.7pt shorter at 9.96pt. -1578 (thousandths of em) shifts the rest back right.
NEW_EMAIL_TJ = (
    "[(9228)4(  )-5(|  )-3(contact@chrismaldonado.net)-1578(  )-5(|  )-3(Rad)-6(cli)3(f)4(f)-7(e)4(,)-2( I)-3(A)] TJ"
)

OLD_HEADER_URL = (
    "[(ch)-3(ris)-5(to)-4(p)-4(h)-4(e)4(r.is)-6(agee)6(k.)-3(n)-4(e)4(t )-4( | )-3( git)-14(h)-4(u)-4(b)-4(.com/C)4(h)-4(ris)-5(m)4(m)4(a)-14(ld)-3(o)-2(n)-4(ad)-7(o)-2(/h)-4(o)-2(m)4(e)4(lab)-6(con)-6(f)4(igs)-3(  )-5(|  )-3(Lin)-5(ked)-3(In)] TJ"
)
NEW_HEADER_URL = (
    "[(lab.chrismaldonado.net )71( | )-3( git)-14(h)-4(u)-4(b)-4(.com/C)4(h)-4(ris)-5(m)4(m)4(a)-14(ld)-3(o)-2(n)-4(ad)-7(o)-2(/h)-4(o)-2(m)4(e)4(lab)-6(con)-6(f)4(igs)-3(  )-5(|  )-3(Lin)-5(ked)-3(In)] TJ"
)

OLD_PROJECT_URL = (
    "[(|)-5(  ch)14(r)-2(is)7(t)-5(o)4(ph)16(er)-4(.i)5(s)5(ag)7(ee)7(k.n)5(e)9(t)-5(  )9(|)-5(  Ong)8(o)4(in)5(g)] TJ"
)
NEW_PROJECT_URL = (
    "[(|)-5(  lab.chrismaldonado.net)72(  )9(|)-5(  Ong)8(o)4(in)5(g)] TJ"
)


def main() -> None:
    doc = fitz.open(BACKUP)
    raw = doc.xref_stream(4)
    text = raw.decode("latin1")
    for old, new, label in (
        (OLD_EMAIL_TJ, NEW_EMAIL_TJ, "email"),
        (OLD_HEADER_URL, NEW_HEADER_URL, "header url"),
        (OLD_PROJECT_URL, NEW_PROJECT_URL, "project url"),
    ):
        count = text.count(old)
        if count != 1:
            raise SystemExit(f"{label} match count {count}")
        text = text.replace(old, new, 1)
        print("replaced", label)

    doc.update_stream(4, text.encode("latin1"))
    page = doc[0]

    targets = [
        ("contact@chrismaldonado.net", "mailto:contact@chrismaldonado.net"),
        ("lab.chrismaldonado.net", "https://lab.chrismaldonado.net"),
        ("github.com/Chrismmaldonado/homelabconfigs", "https://github.com/Chrismmaldonado/homelabconfigs"),
    ]
    for needle, uri in targets:
        hits = page.search_for(needle)
        print(needle, "hits", len(hits))
        if not hits:
            raise SystemExit(f"missing text {needle}")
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

    # Confirm old strings are gone and color operator is still the original gray.
    stream = doc.xref_stream(4).decode("latin1")
    for banned in ("gmail.com", "isageek", "9450"):
        if banned in stream:
            raise SystemExit(f"still contains {banned}")
    if "0.267 g" not in stream or "contact@chrismaldonado.net" not in stream:
        raise SystemExit("stream missing expected gray or new email")

    tmp = FINAL.with_name("_resume-lock-tmp.pdf")
    doc.save(tmp, garbage=0, deflate=True)
    doc.close()

    check = fitz.open(tmp)
    links = check[0].get_links()
    print("links", [(lnk.get("uri"), lnk.get("from")) for lnk in links])
    body = check[0].get_text()
    print("has contact", "contact@chrismaldonado.net" in body)
    print("has lab", body.count("lab.chrismaldonado.net"))
    print("has gmail", "gmail" in body.lower(), "has isageek", "isageek" in body.lower())
    check.close()

    for dest in (FINAL, EMPLOYMENT, EDITED):
        shutil.copy2(tmp, dest)
        print("wrote", dest, dest.stat().st_size)
    tmp.unlink()
    print("backup untouched", BACKUP.stat().st_size)


if __name__ == "__main__":
    main()
