"""Day 1 只查人工核对的 ETTh1 多变量实验行。第 3 天再接入 PDF。"""

from typing import Literal

from pydantic import BaseModel


class Evidence(BaseModel):
    paper: Literal["D", "P"]
    page: int
    table: int
    dataset: str = "ETTh1"
    model: str
    horizon: int
    mse: float
    mae: float


ROWS = (
    # https://arxiv.org/pdf/2205.13504v3#page=5
    Evidence(paper="D", page=5, table=2, model="DLinear", horizon=96, mse=0.375, mae=0.399),
    Evidence(paper="D", page=5, table=2, model="DLinear", horizon=720, mse=0.472, mae=0.490),
    # https://arxiv.org/pdf/2211.14730v2#page=7
    Evidence(paper="P", page=7, table=3, model="DLinear", horizon=96, mse=0.375, mae=0.399),
    Evidence(paper="P", page=7, table=3, model="PatchTST/42", horizon=96, mse=0.375, mae=0.399),
    Evidence(paper="P", page=7, table=3, model="PatchTST/64", horizon=96, mse=0.370, mae=0.400),
)


def search_papers(paper_ids: list[str], query: str) -> list[Evidence]:
    """按空格分词，每个关键词都要匹配。例：ETTh1 DLinear 96 MSE。"""
    terms = set(query.casefold().split())
    hits = []
    for row in ROWS:
        keywords = {row.dataset.casefold(), row.model.casefold(), str(row.horizon), "mse", "mae"}
        if row.paper in paper_ids and terms and terms <= keywords:
            hits.append(row)
    return hits
