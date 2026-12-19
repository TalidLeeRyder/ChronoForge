from chronoforge.literature.evidence import validate
from chronoforge.literature.reading import read


def test_overview():
    texts = [
        "SHoTClean: constraints for time series",
        "Time series cleaning. " * 30,
        "1 Introduction",
        "Research motivation. " * 30,
        "2 Method",
        "We propose a new algorithm. " * 20,
        "6 Experiments",
        "Our evaluation shows improvements. " * 10,
        "7 Conclusion",
        "Our approach has limitations. " * 10,
    ]
    docs = [
        dict(text=t, page=i // 2 + 1, id=str(i), paper="p", kind="text", meta={})
        for i, t in enumerate(texts)
    ]
    docs.append(dict(docs[0], kind="bibliography", id="bad"))
    q = "这是一篇什么样的论文？"
    hits, _, n = read(q, docs, None, 0)
    sources, _, missing = validate(q, {"p": hits}, ["p"])
    assert n == 5 and not missing
    assert {"0", "1", "3", "5", "7", "9"} <= {b["id"] for b in sources}
    assert not any(b["id"] == "bad" for b in sources)
