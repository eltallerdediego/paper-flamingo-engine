from __future__ import annotations

from pathlib import Path

import pytest


def make_pdf(path: Path, lines: list[str]) -> Path:
    """Write a minimal one-page PDF with Helvetica text, one string per line. Synthetic data only."""
    esc = [s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for s in lines]
    stream = "BT /F1 9 Tf 11 TL 40 760 Td " + " ".join(f"({s}) Tj T*" for s in esc) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))
    return path


SAMPLE_LINES = ["SAMPLE BANK STATEMENT"] + [f"01/{d:02d} Coffee shop number {d} 4.50 100.00" for d in range(1, 31)]


@pytest.fixture
def text_pdf(tmp_path: Path) -> Path:
    return make_pdf(tmp_path / "sample.pdf", SAMPLE_LINES)


@pytest.fixture
def short_pdf(tmp_path: Path) -> Path:
    return make_pdf(tmp_path / "scan.pdf", ["too little text"])
