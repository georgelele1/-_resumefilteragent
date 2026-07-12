from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DocumentBlock:
    id: int
    type: str
    text: str
    level: int | None = None
    page: int | None = None
    style: str | None = None
    bbox: list[float] | None = None


@dataclass
class ExtractedDocument:
    text: str
    blocks: list[DocumentBlock] = field(default_factory=list)
    extraction_method: str = "plain_text"
    warnings: list[str] = field(default_factory=list)
    token_usage: dict[str, int] = field(default_factory=dict)


def extract_document(path: Path, vision_mode: str | None = None) -> ExtractedDocument:
    suffix = path.suffix.lower()
    mode = (vision_mode or os.getenv("OCR_MODE", "auto")).lower()
    if mode not in {"agent", "auto", "always", "off"}:
        raise ValueError("OCR_MODE 仅支持 agent、auto、always 或 off。")
    if mode == "agent":
        try:
            from .langchain_agent.document_agent import extract_document_with_agent

            return extract_document_with_agent(path)
        except Exception as exc:
            document = extract_document(path, vision_mode="auto")
            document.extraction_method = f"agent_fallback->{document.extraction_method}"
            document.warnings.append(f"智能体路由不可用，已确定性降级: {exc}")
            return document
    if suffix in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8", errors="ignore")
        blocks = [
            DocumentBlock(i, "paragraph", line.strip())
            for i, line in enumerate(text.splitlines())
            if line.strip()
        ]
        return ExtractedDocument(text=text, blocks=blocks)
    if suffix == ".pdf":
        layout = _extract_pdf_layout(path)
        if mode == "always" or (mode == "auto" and _needs_vision(layout)):
            try:
                from .vision_extractor import VisionResumeExtractor

                return VisionResumeExtractor().extract_pdf(path)
            except Exception as exc:
                if mode == "always":
                    raise
                layout.warnings.append(f"视觉 OCR 不可用，保留本地提取结果: {exc}")
        return layout
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        if mode == "off":
            raise RuntimeError("图片简历必须启用视觉 OCR。")
        from .vision_extractor import VisionResumeExtractor

        return VisionResumeExtractor().extract_image(path)
    raise ValueError(f"暂不支持的简历格式: {suffix}")


def extract_text(path: Path) -> str:
    """Backward-compatible text-only API."""
    return extract_document(path).text


def _extract_docx(path: Path) -> ExtractedDocument:
    pandoc = _find_pandoc()
    if pandoc:
        try:
            result = subprocess.run(
                [pandoc, str(path), "-f", "docx", "-t", "json"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            blocks = _pandoc_blocks(json.loads(result.stdout).get("blocks", []))
            return ExtractedDocument(
                text="\n".join(block.text for block in blocks if block.text),
                blocks=blocks,
                extraction_method="pandoc_ast",
            )
        except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
            warning = f"Pandoc 解析失败，已回退到 DOCX 样式解析: {exc}"
        else:
            warning = ""
    else:
        warning = "未检测到 Pandoc，已使用 DOCX 样式解析；安装 Pandoc 后会自动启用 AST。"

    try:
        import docx
    except ImportError as exc:
        raise RuntimeError("解析 DOCX 需要安装 python-docx。") from exc

    document = docx.Document(str(path))
    blocks: list[DocumentBlock] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style else None
        level = _heading_level(style)
        block_type = "heading" if level else ("list_item" if style and "List" in style else "paragraph")
        blocks.append(DocumentBlock(len(blocks), block_type, text, level=level, style=style))
    return ExtractedDocument(
        text="\n".join(block.text for block in blocks),
        blocks=blocks,
        extraction_method="python_docx_styles",
        warnings=[warning] if warning else [],
    )


def _pandoc_blocks(nodes: list[dict[str, Any]]) -> list[DocumentBlock]:
    result: list[DocumentBlock] = []

    def inline_text(value: Any) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            return "".join(inline_text(item) for item in value)
        if not isinstance(value, dict):
            return ""
        kind, content = value.get("t"), value.get("c")
        if kind in {"Space", "SoftBreak", "LineBreak"}:
            return " " if kind == "Space" else "\n"
        if kind in {"Str", "Code", "Math"}:
            return inline_text(content[-1] if isinstance(content, list) else content)
        return inline_text(content)

    def visit(items: list[Any], list_item: bool = False) -> None:
        for node in items:
            if not isinstance(node, dict):
                continue
            kind, content = node.get("t"), node.get("c")
            if kind == "Header":
                text = inline_text(content[2]).strip()
                result.append(DocumentBlock(len(result), "heading", text, level=int(content[0])))
            elif kind in {"Para", "Plain"}:
                text = inline_text(content).strip()
                if text:
                    result.append(DocumentBlock(len(result), "list_item" if list_item else "paragraph", text))
            elif kind in {"BulletList", "OrderedList"}:
                lists = content if kind == "BulletList" else content[1]
                for child in lists:
                    visit(child, list_item=True)
            elif kind == "BlockQuote":
                visit(content)
            elif kind == "Div":
                visit(content[1])
            elif kind == "Table":
                text = inline_text(content).strip()
                if text:
                    result.append(DocumentBlock(len(result), "table", text))

    visit(nodes)
    return result


def _extract_pdf_layout(path: Path) -> ExtractedDocument:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("PDF 版面解析需要安装 pdfplumber。") from exc

    blocks: list[DocumentBlock] = []
    with pdfplumber.open(path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(use_text_flow=True, keep_blank_chars=False)
            lines: list[list[dict[str, Any]]] = []
            for word in words:
                if not lines or abs(float(word["top"]) - float(lines[-1][0]["top"])) > 3:
                    lines.append([word])
                else:
                    lines[-1].append(word)
            for line in lines:
                line.sort(key=lambda word: float(word["x0"]))
                text = " ".join(str(word["text"]) for word in line).strip()
                if not text:
                    continue
                bbox = [
                    min(float(word["x0"]) for word in line),
                    min(float(word["top"]) for word in line),
                    max(float(word["x1"]) for word in line),
                    max(float(word["bottom"]) for word in line),
                ]
                blocks.append(DocumentBlock(len(blocks), "text_line", text, page=page_number, bbox=bbox))
    return ExtractedDocument(
        text="\n".join(block.text for block in blocks),
        blocks=blocks,
        extraction_method="pdfplumber_layout",
    )


def _needs_vision(document: ExtractedDocument) -> bool:
    compact = "".join(document.text.split())
    replacement_ratio = compact.count("�") / max(1, len(compact))
    return len(compact) < 80 or replacement_ratio > 0.03


def _heading_level(style: str | None) -> int | None:
    if not style:
        return None
    digits = "".join(character for character in style if character.isdigit())
    return int(digits) if "heading" in style.lower() and digits else None


def _find_pandoc() -> str | None:
    found = shutil.which("pandoc")
    if found:
        return found
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Pandoc" / "pandoc.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Pandoc" / "pandoc.exe",
    ]
    return str(next((path for path in candidates if path.is_file()), "")) or None
