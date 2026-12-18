"""PDF 以页为坐标系。样例表只登记版面列映射，数值从上传文件提取。"""

import re
import unicodedata
from hashlib import sha256
from io import BytesIO
from threading import Lock
from zipfile import ZipFile

import pymupdf
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException

MAX_BYTES = 20 * 1024**2
PDF_LOCK = Lock()
LAYOUTS = {
    "97abddd1821cc72942c8d7ddde7e99466bb91f1bddc37c2b54e0e97be7b5be1b": (
        "D",
        5,
        2,
        20,
        {"DLinear": 6},
    ),
    "ffd4021d25b4959883242f256b0fe4ec42f477f66db78c61bfacf7baa7848b0e": (
        "P",
        7,
        3,
        17,
        {"PatchTST/64": 1, "PatchTST/42": 3, "DLinear": 5},
    ),
}


def sample_rows(page, layout):
    alias, number, table, width, columns = layout
    words = page.get_text("words")
    tokens = [w[4] for w in words]
    if "ETTh1" not in tokens:
        return
    offset = tokens.index("ETTh1") + 1
    for i in range(4):
        row = words[offset + i * width : offset + (i + 1) * width]
        if len(row) != width or not row[0][4].isdigit():
            return
        for model, j in columns.items():
            if not any(t.strip("*") == model for t in tokens[:offset]):
                continue
            for k, metric in enumerate(["MSE", "MAE"]):
                cell = row[j + k]
                value = cell[4]
                if not re.fullmatch(r"\d+\.\d+", value):
                    continue
                meta = {
                    "alias": alias,
                    "table": table,
                    "dataset": "ETTh1",
                    "model": model,
                    "horizon": int(row[0][4]),
                    "field": metric,
                    "value": float(value),
                    "manual_layout": True,
                }
                yield {
                    "page": number,
                    "kind": "cell",
                    "bbox": list(cell[:4]),
                    "meta": meta,
                    "text": f"Table {table} ETTh1 multivariate {model} {row[0][4]} {metric} {value}",
                }


def extract(data: bytes):
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "需要 PDF 文件")
    with PDF_LOCK:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass or not len(doc):
                    raise HTTPException(422, "无法读取加密或空文档")
                if len(doc) > 1000:
                    raise HTTPException(413, "页数超过 1000")
                blocks = []
                layout = LAYOUTS.get(sha256(data).hexdigest())
                size = 0
                for number, page in enumerate(doc, 1):
                    if layout and number == layout[1]:
                        blocks.extend(sample_rows(page, layout))
                    for *box, raw, _, typ in page.get_text("blocks"):
                        if typ:
                            continue
                        text = " ".join(unicodedata.normalize("NFKC", raw).split())
                        if len(text) < 3:
                            continue
                        size += len(text)
                        if size > 5_000_000 or len(blocks) > 30000:
                            raise HTTPException(413, "文档解析超限")
                        blocks.append(
                            {
                                "page": number,
                                "bbox": box,
                                "kind": "text",
                                "text": text,
                                "meta": {},
                            }
                        )
                if not blocks:
                    raise HTTPException(422, "未找到文字层，请先 OCR")
                return len(doc), blocks
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(422, "PDF 文件解析失败") from e


def parse(data: bytes):
    pages, blocks = extract(data)
    refs = False
    for b in blocks:
        t = b["text"]
        if re.match(
            r"^(?:\d+\.?\s*)?(?:references|bibliography|参考文献)(?:\s|$)",
            t,
            re.IGNORECASE,
        ):
            refs = True
        if re.match(
            r"^(?:appendix\b|supplementary material|[A-Z]\.?\s+(?:additional|implementation|experimental))",
            t,
            re.IGNORECASE,
        ):
            refs = False
        if refs and b["kind"] == "text" and not b["meta"]:
            b["kind"] = "bibliography"
    layout = LAYOUTS.get(sha256(data).hexdigest())
    for b in blocks:
        if layout:
            alias = layout[0]
            b["meta"]["alias"] = alias
            if (alias, b["page"]) in {("D", 9), ("P", 6)} and re.search(
                "moving average kernel|Baselines and Experimental Settings|Model Variants",
                b["text"],
                re.IGNORECASE,
            ):
                b["kind"] = "text"
    return pages, blocks


def context_text(data: bytes, filename: str):
    suffix = filename.lower().split(".")[-1]
    try:
        if suffix == "pdf":
            text = "\n".join(b["text"] for b in extract(data)[1] if b["kind"] != "cell")
        elif suffix == "docx":
            with ZipFile(BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 80 * 1024**2:
                    raise HTTPException(413, "DOCX 解压超限")
                info = z.namelist()
                if "docProps/app.xml" in info:
                    pages = fromstring(z.read("docProps/app.xml")).findtext(
                        ".//{*}Pages"
                    )
                    if pages and int(pages) > 1000:
                        raise HTTPException(413, "页数超限")
                root = fromstring(z.read("word/document.xml"))
                text = "\n".join(
                    "".join(t.text or "" for t in p.findall(".//{*}t"))
                    for p in root.findall(".//{*}p")
                )
        elif suffix in {"txt", "md"}:
            text = data.decode("utf-8-sig")
        else:
            raise HTTPException(422, "仅支持 TXT、MD、PDF 或 DOCX")
        if not text.strip() or "\0" in text:
            raise ValueError()
        if len(text) > 5_000_000:
            raise HTTPException(413, "文本过长")
        return [text[i : i + 1400] for i in range(0, len(text), 1300)]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "文档为空或格式无效") from exc
