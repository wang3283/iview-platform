"""Generate presentations with python-pptx."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


def sections_to_slides(sections: List[tuple]) -> List[Dict[str, Any]]:
    """Convert report section tuples into a list of slide contents

    Args:
        sections: list of (title, type, content, order)
    Returns:
        [{title, bullets|body}, ...]
    """
    slides: List[Dict[str, Any]] = []
    for sec_title, _sec_type, content, _order in sections:
        text = (content or "").strip()
        if not text:
            slides.append({"title": sec_title, "bullets": ["(no content)"]})
            continue
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        if len(lines) <= 12 and all(len(ln) < 200 for ln in lines):
            slides.append({"title": sec_title, "bullets": lines[:12]})
        else:
            chunk = text[:1800]
            if len(text) > 1800:
                chunk += "..."
            slides.append({"title": sec_title, "body": chunk})
    return slides


def render_pptx(out_abs: str, title: str,
                slides: List[Dict[str, Any]],
                subtitle: Optional[str] = None) -> None:
    """Render a PPTX file

    Args:
        out_abs: absolute output path
        title: presentation title
        slides: list of content slides
        subtitle: cover subtitle
    """
    from pptx import Presentation
    from pptx.util import Inches

    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = str(title)[:200]
    if len(title_slide.placeholders) > 1:
        title_slide.placeholders[1].text = subtitle or "iView EM data analysis"

    content_layout = prs.slide_layouts[1]
    for item in slides:
        slide = prs.slides.add_slide(content_layout)
        slide.shapes.title.text = str(item.get("title") or "Section")[:120]
        body = slide.placeholders[1].text_frame
        body.clear()
        bullets = item.get("bullets") or []
        body_text = item.get("body")
        if body_text and not bullets:
            body.paragraphs[0].text = str(body_text)[:2000]
            continue
        if not bullets:
            bullets = ["(no content)"]
        for idx, line in enumerate(bullets[:20]):
            para = body.paragraphs[0] if idx == 0 else body.add_paragraph()
            para.text = str(line)[:500]
            para.level = 0

    prs.save(out_abs)
