"""只向预定义学术接口发送检索词，不接受任意 URL。"""

import asyncio

import httpx
from defusedxml.ElementTree import fromstring


def record(title, link, arxiv_id=None):
    if not isinstance(link, str) or not link.startswith(("https://", "http://")):
        raise ValueError("非网页链接")
    return {"title": " ".join(str(title).split()), "url": link, "arxiv_id": arxiv_id}


async def search(source, q, client):
    try:
        configs = {
            "arxiv": (
                "https://export.arxiv.org/api/query",
                {"search_query": "all:" + q, "max_results": 5},
            ),
            "openalex": (
                "https://api.openalex.org/works",
                {"search": q, "per_page": 5},
            ),
            "crossref": ("https://api.crossref.org/works", {"query": q, "rows": 5}),
            "semantic": (
                "https://api.semanticscholar.org/graph/v1/paper/search",
                {"query": q, "limit": 5, "fields": "title,url,externalIds"},
            ),
            "dblp": (
                "https://dblp.org/search/publ/api",
                {"q": q, "format": "json", "h": 5},
            ),
            "openreview": (
                "https://api2.openreview.net/notes/search",
                {"term": q, "limit": 5},
            ),
        }
        url, params = configs[source]
        r = await client.get(url, params=params)
        if r.status_code == 429:
            return {"source": source, "items": [], "status": "rate_limited"}
        if "text/html" in r.headers.get("content-type", ""):
            return {"source": source, "items": [], "status": "web_challenge"}
        r.raise_for_status()
        if source == "arxiv":
            items = [
                record(
                    n.findtext("{*}title"),
                    n.findtext("{*}id").replace("http:", "https:"),
                    n.findtext("{*}id").split("/")[-1],
                )
                for n in fromstring(r.content).findall("{*}entry")
            ]
        else:
            d = r.json()
            if source == "openalex":
                items = [record(x["title"], x["id"]) for x in d["results"]]
            if source == "semantic":
                items = [
                    record(x["title"], x["url"], x.get("externalIds", {}).get("ArXiv"))
                    for x in d["data"]
                ]
            if source == "crossref":
                items = [
                    record(x.get("title", [""])[0], x["URL"])
                    for x in d["message"]["items"]
                ]
            if source == "dblp":
                items = [
                    record(x["info"]["title"], x["info"]["url"])
                    for x in d["result"]["hits"].get("hit", [])
                ]
            if source == "openreview":
                items = [
                    record(
                        x["content"]["title"]["value"],
                        "https://openreview.net/forum?id=" + x["id"],
                    )
                    for x in d["notes"]
                ]
        return {"source": source, "items": items, "status": "ok"}
    except Exception as error:  # noqa: BLE001 — 隔离单个外部来源的协议和响应异常
        return {"source": source, "items": [], "status": type(error).__name__}


async def search_many(q, sources):
    async with httpx.AsyncClient(timeout=8) as client:
        return await asyncio.gather(
            *(search(src, q, client) for src in dict.fromkeys(sources))
        )
