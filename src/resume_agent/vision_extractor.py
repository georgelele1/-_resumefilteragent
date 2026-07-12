from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .extractor import DocumentBlock, ExtractedDocument


class VisionBlock(BaseModel):
    type: Literal["heading", "paragraph", "list_item", "table", "contact", "other"]
    text: str = Field(description="忠实转录的原文，不翻译、不改写")
    level: int | None = Field(default=None, ge=1, le=6)


class VisionPage(BaseModel):
    blocks: list[VisionBlock]


SYSTEM_PROMPT = """你是简历视觉提取智能体。逐字识别页面内容并恢复阅读顺序和语义结构。
要求：
1. 保留中文、英文、数字、日期、邮箱、电话和项目符号的原始内容。
2. 不补充图片中不存在的信息；无法辨认处写 [无法辨认]。
3. 区分标题、段落、列表项、表格和联系方式。
4. 多栏简历按先左栏后右栏、从上到下的阅读顺序输出。
5. 表格用紧凑 Markdown 表格表示。"""


class VisionResumeExtractor:
    def __init__(self, model: str | None = None) -> None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("视觉 OCR 需要设置 OPENAI_API_KEY。")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("视觉 OCR 需要安装 openai>=2.0。") from exc
        self.client = OpenAI(api_key=api_key)
        self.model = model or os.getenv("OCR_MODEL", "gpt-5.4-mini")
        self.max_pdf_pages = int(os.getenv("OCR_MAX_PAGES", "20"))
        self.max_image_pixels = int(os.getenv("OCR_MAX_IMAGE_PIXELS", "20000000"))
        self.max_output_tokens = int(os.getenv("OCR_MAX_OUTPUT_TOKENS", "2000"))
        if self.max_pdf_pages < 1 or self.max_image_pixels < 1 or self.max_output_tokens < 1:
            raise ValueError("OCR 页数、像素数和输出 token 限制必须是正整数。")
        self.token_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def extract_pdf(self, path: Path) -> ExtractedDocument:
        try:
            import pdfplumber
        except ImportError as exc:
            raise RuntimeError("PDF 视觉 OCR 需要安装 pdfplumber。") from exc
        blocks: list[DocumentBlock] = []
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > self.max_pdf_pages:
                raise ValueError(f"PDF 共 {len(pdf.pages)} 页，超过 OCR_MAX_PAGES={self.max_pdf_pages} 的限制。")
            for page_number, page in enumerate(pdf.pages, start=1):
                image = page.to_image(resolution=180, antialias=True).original
                page_result = self._extract_image(image)
                for item in page_result.blocks:
                    blocks.append(DocumentBlock(len(blocks), item.type, item.text.strip(), item.level, page_number))
        return self._document(blocks)

    def extract_image(self, path: Path) -> ExtractedDocument:
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("图片视觉 OCR 需要安装 Pillow。") from exc
        with Image.open(path) as image:
            if image.width * image.height > self.max_image_pixels:
                raise ValueError(
                    f"图片像素数 {image.width * image.height} 超过 "
                    f"OCR_MAX_IMAGE_PIXELS={self.max_image_pixels} 的限制。"
                )
            result = self._extract_image(image.convert("RGB"))
        blocks = [
            DocumentBlock(i, item.type, item.text.strip(), level=item.level, page=1)
            for i, item in enumerate(result.blocks)
        ]
        return self._document(blocks)

    def _extract_image(self, image: object) -> VisionPage:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=90, optimize=True)  # type: ignore[attr-defined]
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        response = self.client.responses.parse(
            model=self.model,
            max_output_tokens=self.max_output_tokens,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "提取这一页简历的全部内容与结构。"},
                        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{encoded}", "detail": "high"},
                    ],
                },
            ],
            text_format=VisionPage,
        )
        if response.output_parsed is None:
            raise RuntimeError("视觉模型未返回可解析的结构化结果。")
        usage = getattr(response, "usage", None)
        if usage is not None:
            for name in ("input_tokens", "output_tokens", "total_tokens"):
                self.token_usage[name] += int(getattr(usage, name, 0) or 0)
        return response.output_parsed

    def _document(self, blocks: list[DocumentBlock]) -> ExtractedDocument:
        blocks = [block for block in blocks if block.text]
        return ExtractedDocument(
            text="\n".join(block.text for block in blocks),
            blocks=blocks,
            extraction_method=f"openai_vision:{self.model}",
            token_usage=dict(self.token_usage),
        )
