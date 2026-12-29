import os
import re
import sys
import tempfile
from pathlib import Path

# Isolate all generated files before the package is imported.
os.environ["SMARTCAMPUS_RUNS"] = tempfile.mkdtemp(prefix="smartcampus_test_")
# Empty process values also prevent load_env from importing real billing credentials.
for key in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "BENCHMARK_JUDGE_KEY",
            "OPENROUTER_API_KEY", "GROQ_API_KEY"):
    os.environ[key] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from smartcampus.config import load_settings  # noqa: E402

SLIDES = [
    ("Introduction to Networks", "Lecture 3\nDr. Example"),
    ("Network Layers", "Section divider"),
    ("TCP and UDP", "TCP is a connection-oriented transport protocol that guarantees ordered delivery. "
                    "UDP is connectionless and does not guarantee delivery. Both use port numbers to identify applications. " * 2),
    ("IP addressing", "IP addresses identify hosts. A /24 CIDR block contains 256 addresses, of which 254 are usable hosts. " * 2),
    ("Wireless signals", "Multipath propagation happens when a signal reaches the receiver over several paths, "
                         "causing interference and distortion of the received signal. " * 2),
    ("Storage comparison", "The table compares storage services."),
    ("Thank you", "Questions?"),
]


def make_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    for i, (title, body) in enumerate(SLIDES):
        page = doc.new_page(width=720, height=540)
        page.insert_text((40, 60), title, fontsize=28)
        page.insert_textbox(pymupdf.Rect(40, 90, 680, 300), body, fontsize=12)
        if title == "Storage comparison":
            x0, y0, w, h = 60, 320, 180, 30
            rows = [["Service", "Type", "Use"], ["S3", "object", "files"], ["EBS", "block", "volumes"]]
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    rect = pymupdf.Rect(x0 + c * w, y0 + r * h, x0 + (c + 1) * w, y0 + (r + 1) * h)
                    page.draw_rect(rect, color=(0, 0, 0), width=1)
                    page.insert_textbox(rect + (5, 5, -5, -5), cell, fontsize=11)
        if title == "Wireless signals":
            page.draw_circle((500, 420), 40, color=(0, 0, 1))
            page.draw_line((100, 420), (460, 420), color=(0, 0, 0))
    doc.save(path)
    return path


@pytest.fixture
def pdf_path(tmp_path):
    return make_pdf(tmp_path / "networks.pdf")


@pytest.fixture
def settings():
    # Existing fake writers exercise the original string-array contract.
    s = load_settings({"embedding_model": "hash", "quiz_choice_ids": False, "quiz_prompt_version": "A",
                       "retrieval": {"use_reranker": False, "gate_min_dense_score": 0.05}})
    return s


def slide_ids_in(text: str) -> list[str]:
    return re.findall(r'<slide id="([^"]+)"', text)
