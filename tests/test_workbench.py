import asyncio
import functools
import json
import operator
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from chronoforge.api.app import create_app
from chronoforge.config import ModelConfig
from chronoforge.graph.research import merge
from chronoforge.literature.evidence import validate
from chronoforge.literature.retrieve import windows
from chronoforge.models import Q01
from chronoforge.models_stream import ModelAdapter
from chronoforge.storage.db import Store
from chronoforge.storage.tables import metadata


def client(db):
    return TestClient(
        create_app(db), headers={"X-Forge": "1"}, base_url="http://testserver/api/v1/"
    )


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("CF_INVITE", "test-invitation")
    monkeypatch.delenv("CF_EMBED_DIR", raising=False)
    monkeypatch.setenv("CF_RERANK_DIR", str(tmp_path / "missing"))
    db = Store(os.getenv("CF_TEST_DB") or "sqlite:///" + str(tmp_path / "db"), tmp_path)
    metadata.create_all(db.engine)
    return db


def register(c):
    data = {
        "name": "u" + uuid4().hex[:12],
        "password": uuid4().hex,
        "invite": "test-invitation",
    }
    result = c.post("auth/register", json=data)
    assert result.status_code == 200, result.text
    p = c.post("projects", json={"title": "时序研究"}).json()["id"]
    s = c.post(f"projects/{p}/sessions", json={"title": "新会话"}).json()["id"]
    return p, s, data


def ask(c, s, q=Q01, key="first", **extras):
    return c.post(
        f"sessions/{s}/runs",
        json={"question": q, **extras},
        headers={"Idempotency-Key": key},
    )


def wait(c, rid, status="succeeded"):
    for _ in range(180):
        r = c.get("runs/" + rid).json()
        if r["status"] not in ["running", "queued"]:
            break
        time.sleep(0.05)
    assert r["status"] == status, r
    return r


def test_run_scope_and_sse(db):
    with client(db) as c:
        assert c.get("projects").status_code == 401
        p, s, _ = register(c)
        a = ask(c, s)
        assert a.status_code == 202, a.text
        rid = a.json()["run_id"]
        assert ask(c, s).json()["run_id"] == rid
        assert ask(c, s, "另一题").status_code == 409
        r = wait(c, rid)
        assert "0.375" in r["answer"]
        events = c.get(f"runs/{rid}/events?after=0", headers={"Last-Event-ID": "2"})
        ids = [int(t[4:]) for t in events.text.splitlines() if t.startswith("id: ")]
        assert ids == list(range(3, r["last_seq"] + 1))
        fork = c.post(f"sessions/{s}/branch").json()["id"]
        assert len(c.get("sessions/" + fork).json()["messages"]) == 2
        c.patch("sessions/" + s, json={"title": "保留"})
        assert c.post(f"sessions/{s}/suggest-title").json()["title"] == "保留"
        register(c)
        for path in [
            "sessions/" + s,
            "runs/" + rid,
            "runs/" + rid + "/events",
            "projects/" + p + "/memories",
        ]:
            assert c.get(path).status_code == 404


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_restart_approval(db, decision):
    with client(db) as c:
        p, s, creds = register(c)
        rid = ask(c, s, remember="固定按时间切分").json()["run_id"]
        wait(c, rid, "waiting_approval")
        assert ask(c, s, key="second").status_code == 409
    with client(db) as c:
        assert c.post("auth/login", json=creds).status_code == 200
        for _ in range(2):
            assert (
                c.post(
                    f"approvals/{rid}/decision", json={"decision": decision}
                ).status_code
                == 202
            )
        wait(c, rid)
        mem = c.get(f"projects/{p}/memories").json()
        assert len(mem) == int(decision == "approved")
        if mem:
            sid = c.post(f"projects/{p}/sessions", json={"title": "后续"}).json()["id"]
            assert (
                "固定按时间切分"
                in wait(c, ask(c, sid, "回顾研究").json()["run_id"])["answer"]
            )
            path = "memories/" + mem[0]["id"]
            payload = {"expected_revision": 1, "state": "revoked"}
            assert c.patch(path, json=payload).status_code == 200
            assert c.patch(path, json=payload).status_code == 409
            versions = c.get(path + "/versions").json()
            assert [v["snapshot"]["state"] for v in versions] == [
                "superseded",
                "revoked",
            ]
            assert (
                "固定按时间切分"
                not in wait(c, ask(c, sid, "当前决定", key="follow").json()["run_id"])[
                    "answer"
                ]
            )


def pdf(title):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 40), title)
        page.insert_text((40, 100), "References")
        page.insert_text((40, 140), "[1] unread source")
        return doc.tobytes()


def test_papers_and_context(db):
    with client(db) as c:
        p, s, _ = register(c)
        base = f"projects/{p}/"
        ids = []
        for text in ["forecasting window alpha", "forecasting baseline beta"]:
            files = {"file": ("test.pdf", pdf(text))}
            path = base + "papers/stage"
            pid = c.post(path, files=files).json()["id"]
            assert c.post(path, files=files).json()["id"] == pid
            assert ask(c, s, "forecasting", paper_ids=[pid]).status_code == 404
            for _ in range(2):
                response = c.post(f"papers/{pid}/publish")
                assert response.status_code == 200, response.text
            assert c.get(f"papers/{pid}/references").json()[0]["id"].startswith("bib_")
            ids.append(pid)
        for _ in range(2):
            assert (
                c.post(
                    base + "context-docs",
                    files={"file": ("memo.md", b"forecasting private note")},
                ).status_code
                == 200
            )
        assert len(c.get(base + "context-docs").json()) == 1
        assert (
            c.get(base + "context-docs/search?q=forecasting").json()[0][
                "paper_evidence"
            ]
            is False
        )
        r = wait(c, ask(c, s, "forecasting", paper_ids=ids).json()["run_id"])
        assert {b["paper"] for b in r["sources"]} == set(ids)
        assert all("private" not in b["text"] for b in r["sources"])
        assert "private" in r["answer"]
        token = c.post(f"sessions/{s}/prepare-delete").json()
        assert c.request("DELETE", f"sessions/{s}", json=token).status_code == 200
        assert c.get("sessions/" + s).status_code == 404
        assert len(c.get(base + "papers").json()) == 2


def test_stream_interleave_and_truncation():
    parts = []
    for idx, value in [(1, '{"q":'), (0, '{"x":'), (0, "1}"), (1, "2}")]:
        piece = {"index": idx, "function": {"arguments": value}}
        if value.startswith("{"):
            piece.update(id=str(idx))
            piece["function"]["name"] = "find"
        parts.append(
            "data: "
            + json.dumps({"choices": [{"delta": {"tool_calls": [piece]}}]})
            + "\n"
        )

    async def run(end):
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, text="".join(parts) + end)
        )
        adapter = ModelAdapter(
            ModelConfig("test", "unused", "https://example.invalid"), transport
        )
        return [v async for k, v in adapter.astream([]) if k == "call"]

    calls = asyncio.run(run("data: [DONE]\n"))
    assert [x["function"]["arguments"] for x in calls] == ['{"x":1}', '{"q":2}']
    with pytest.raises(ConnectionError):
        asyncio.run(run(""))


def test_merge_and_token_windows():
    branches = [{"paper": p, "round": 0, "ids": [p]} for p in "abc"]
    assert merge(branches) == merge(branches[::-1])
    ids = list(range(1250))
    assert functools.reduce(operator.iadd, windows(ids, 490), []) == ids
    with pytest.raises(ValueError):
        list(windows(ids, 20))


def test_uploaded_papers_end_to_end(db):
    files = {a: Path(f"artifacts/lab/{a}.pdf") for a in "DP"}
    if not all(f.exists() for f in files.values()):
        pytest.skip("请先运行 python -m evals.fetch")
    with client(db) as c:
        p, s, _ = register(c)
        ids = {}
        for alias, f in files.items():
            pid = c.post(
                f"projects/{p}/papers/stage", files={"file": (f.name, f.read_bytes())}
            ).json()["id"]
            assert c.post(f"papers/{pid}/publish").status_code == 200
            ids[alias] = pid
        for line in Path("evals/cases.jsonl").read_text().splitlines():
            case = json.loads(line)
            expected = case["expected"]
            scope = [ids[a] for a in case["available"]]
            response = ask(
                c,
                s,
                case["question"],
                case["id"],
                paper_ids=[ids[a] for a in case["papers"]],
                allowed_papers=scope,
            )
            result = wait(c, response.json()["run_id"])
            d = result["details"]
            assert d["answer_status"] == expected["status"], (case["id"], d)
            assert len(d["facts"]) == len(expected["facts"])
            for fact in expected["facts"]:
                assert any(fact.items() <= f.items() for f in d["facts"]), case["id"]
            assert all(source["paper"] in scope for source in result["sources"])
            if case["id"] == "Q12":
                assert "缺少论文 D" in result["answer"]
                assert not any(
                    e["payload"].get("paper") == ids["D"] for e in result["events"]
                )


def test_no_private_or_wrong_metric():
    cell = {
        "text": "DLinear",
        "kind": "cell",
        "id": "1",
        "paper": "D",
        "page": 5,
        "meta": {
            "model": "DLinear",
            "horizon": 96,
            "field": "MSE",
            "table": 2,
            "value": 0.375,
            "alias": "D",
        },
    }
    for q, b in [
        (Q01, dict(cell, paper_evidence=False)),
        (Q01.replace("ETTh1", "ETTh2"), cell),
        (Q01.replace("DLinear", "PatchTST/42"), cell),
        ("一般问题", dict(cell, paper_evidence=False)),
    ]:
        sources, facts, gaps = validate(q, {"D": [b]}, ["D"])
        assert gaps and not facts and not sources


def test_doc_formats_and_limits(db):
    from io import BytesIO
    from zipfile import ZipFile

    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<doc><p><t>forecast advisor</t></p></doc>")
    with client(db) as c:
        p, _s, _ = register(c)
        path = f"projects/{p}/context-docs"

        def upload(name, data):
            return c.post(path, files={"file": (name, data)})

        for name, data in [
            ("memo.docx", buf.getvalue()),
            ("memo.pdf", pdf("forecast private")),
            ("memo.txt", b"forecast note"),
        ]:
            assert upload(name, data).status_code == 200
            assert upload(name, data).status_code == 200
        assert len(c.get(path).json()) == 3
        assert upload("bad.docx", b"bad").status_code == 422
        assert upload("big.md", b"x" * (20 * 1024**2 + 1)).status_code == 413
        assert (
            c.post(path, headers={"Origin": "https://other.invalid"}).status_code == 403
        )


def test_history_preserves_pairs():
    from chronoforge.runtime.context import compact, skill

    user = {"role": "user", "content": "question"}
    records = [
        user,
        {"role": "assistant", "tool_calls": [{"id": "a"}]},
        {"role": "tool", "tool_call_id": "a", "content": "value"},
    ]
    assert compact(records, "question", counter=len) == records
    assert not compact(records[:-1], "question", counter=len)
    assert not compact(records, "question", counter=len, limit=1)
    assert len(skill("literature-compare")[1]) == 64


def test_interrupted_before_first_checkpoint(db, monkeypatch):
    with client(db) as c:
        _, s, creds = register(c)
        monkeypatch.setattr(c.app.state.dispatcher, "submit", lambda rid: None)
        rid = ask(c, s).json()["run_id"]
    with client(db) as c:
        assert c.post("auth/login", json=creds).status_code == 200
        assert c.get("runs/" + rid).json()["status"] == "interrupted"
        assert c.post(f"runs/{rid}/recover").status_code == 202
        assert "0.375" in wait(c, rid)["answer"]
        assert len(c.get(f"sessions/{s}").json()["messages"]) == 2
        assert c.post(f"runs/{rid}/recover").status_code == 409


def test_no_sample_when_scope_denied(db):
    with client(db) as c:
        _, s, _ = register(c)
        result = wait(c, ask(c, s, sample_scope=[]).json()["run_id"])
        assert result["details"]["answer_status"] == "blocked"
        assert "0.375" not in result["answer"]
        assert not any(e["type"] == "tool.started" for e in result["events"])


def test_external_sources_keep_partial_results():
    from chronoforge.literature.sources import search

    def reply(request):
        if "dblp" in request.url.host:
            return httpx.Response(
                202, text="verify", headers={"content-type": "text/html"}
            )
        if "semantic" in request.url.host:
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={"results": [{"id": "https://openalex.org/W1", "title": "DLinear"}]},
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            return await asyncio.gather(
                *(
                    search(src, "DLinear", http)
                    for src in ["dblp", "semantic", "openalex"]
                )
            )

    assert [v["status"] for v in asyncio.run(go())] == [
        "web_challenge",
        "rate_limited",
        "ok",
    ]


def test_online_history_is_opt_in_and_excludes_private_data(db, monkeypatch):
    from types import SimpleNamespace

    from chronoforge.graph import research
    from chronoforge.runtime import context

    prompts = []

    async def mock_generate(messages, emit):
        prompts.append(json.dumps(messages, ensure_ascii=False))
        return "在线答复", []

    monkeypatch.setattr(research, "generate", mock_generate)
    monkeypatch.setattr(
        context,
        "encoding",
        lambda: SimpleNamespace(encode_ordinary=list, decode="".join),
    )
    with client(db) as c:
        _, local, _ = register(c)
        assert ask(c, local, "private", live=True).status_code == 403
        p = c.post("projects", json={"title": "研究", "cloud": True}).json()["id"]
        s = c.post(f"projects/{p}/sessions", json={"title": "测试"}).json()["id"]
        assert (
            c.post(
                f"projects/{p}/context-docs",
                files={"file": ("test.txt", b"forecast secret")},
            ).status_code
            == 200
        )
        wait(c, ask(c, s, "offline", key="local").json()["run_id"])
        for i in range(3):
            q = f"forecast query{i}"
            r = wait(
                c,
                ask(c, s, q, key=str(i), live=True, include_history=i == 2).json()[
                    "run_id"
                ],
            )
            assert "secret" in r["answer"]
        assert "query0" not in prompts[1] and "query0" in prompts[2]
        assert all("secret" not in m and "offline" not in m for m in prompts)


def test_metric_names_and_table_binding():
    from chronoforge.literature.evidence import targets

    assert targets("核对 DLinear 96 步 MSE") == [("DLinear", 96, "MSE")]
    assert not targets("DLinear 96 步 RMSE")
    cell = {
        "text": "DLinear",
        "kind": "cell",
        "id": "1",
        "paper": "D",
        "page": 5,
        "meta": {
            "model": "DLinear",
            "horizon": 96,
            "field": "MSE",
            "table": 2,
            "value": 0.375,
            "alias": "D",
        },
    }
    _, facts, gaps = validate(
        "D 表 3 和 P 表 2 的 DLinear 96 步 MSE", {"D": [cell]}, ["D"]
    )
    assert gaps and not facts


def test_missing_scope_and_local_intro(db, monkeypatch):
    from chronoforge.graph import research

    async def no_call(*args):
        raise AssertionError("不应请求模型")

    monkeypatch.setattr(research, "generate", no_call)
    with client(db) as c:
        _, s, _ = register(c)
        assert (
            "我是 ChronoForge"
            in wait(c, ask(c, s, "你是谁？").json()["run_id"])["answer"]
        )
        p = c.post("projects", json={"title": "研究", "cloud": True}).json()["id"]
        s = c.post(f"projects/{p}/sessions", json={"title": "测试"}).json()["id"]
        r = wait(
            c,
            ask(c, s, "分别报告 D 表 2 和 P 表 3 中 DLinear 的 MSE", live=True).json()[
                "run_id"
            ],
        )
        assert "本轮没有选择论文" in r["answer"]
        assert r["details"]["answer_status"] == "partial"


def test_expired_key_diagnostic(db, monkeypatch):
    from chronoforge.graph import research

    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            401,
            json={
                "error": {
                    "code": "expired_secret_key",
                    "message": "private-key-fragment",
                }
            },
        )
    )
    monkeypatch.setattr(
        research,
        "ModelAdapter",
        lambda: ModelAdapter(
            ModelConfig("test", "unused", "https://example.invalid"), transport
        ),
    )
    monkeypatch.setattr(research, "prompt_messages", lambda *args: [])
    with client(db) as c:
        register(c)
        p = c.post("projects", json={"title": "研究", "cloud": True}).json()["id"]
        s = c.post(f"projects/{p}/sessions", json={"title": "测试"}).json()["id"]
        r = wait(c, ask(c, s, "你是谁", live=True).json()["run_id"], "failed")
        last = r["events"][-1]["payload"]
        assert last["status"] == 401 and "已过期" in last["hint"]
        assert "private-key-fragment" not in str(r)


@pytest.mark.parametrize(
    "host,limit_field",
    [("api.openai.com", "max_completion_tokens"), ("example.invalid", "max_tokens")],
)
def test_stream_limit_parameter(host, limit_field):
    def reply(request):
        data = json.loads(request.content)
        assert data[limit_field] == 1200
        assert set(data) & {"max_tokens", "max_completion_tokens"} == {limit_field}
        return httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n',
        )

    async def run():
        adapter = ModelAdapter(
            ModelConfig("test", "dummy", "https://" + host + "/v1"),
            httpx.MockTransport(reply),
        )
        return [
            v
            async for k, v in adapter.astream([{"role": "user", "content": "hi"}])
            if k == "text"
        ]

    assert asyncio.run(run()) == ["OK"]
