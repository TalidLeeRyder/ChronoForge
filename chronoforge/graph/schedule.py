"""Expand tool requests into prerequisites and schedule each ready node once."""

from graphlib import TopologicalSorter


def key(name, args):
    return (
        name,
        args.get("paper")
        if name == "read_paper"
        else args.get("method")
        if name == "method_guide"
        else None,
    )


def dependencies(item, agenda):
    name = item["name"]
    if name == "draft_plan":
        return [
            x
            for x in agenda
            if x["name"]
            in (
                "inspect_dataset",
                "constraints",
                "read_results",
                "read_paper",
                "search_memory",
            )
        ] + [
            {
                "name": "method_guide",
                "arguments": {"method": item["arguments"].get("method", "hampel")},
            }
        ]
    if name == "constraints":
        return [{"name": "inspect_dataset", "arguments": {}}]
    return []


def schedule(requests, agenda, completed):
    graph = TopologicalSorter()
    items = {}

    def add(item, root=False):
        k = key(item["name"], item["arguments"])
        if k in completed and not root:
            return k
        if k not in items:
            items[k] = item
            deps = [add(dep) for dep in dependencies(item, agenda)]
            graph.add(k, *(d for d in deps if d not in completed))
        return k

    for item in requests:
        add(item, True)
    return [items[k] for k in graph.static_order()]


def done(observations):
    return {
        key(x["tool"], x["value"]) for x in observations if x["value"].get("hits", 1)
    }
