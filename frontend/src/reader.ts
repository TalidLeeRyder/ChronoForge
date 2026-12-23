import { markdown, type Chunk, type Paper } from "./api";

export type Reading = {
  paper: string;
  title: string;
  page: number;
  citation?: { sources: Chunk[]; index: number };
};

export function paperStart(paper: Paper): Reading {
  return { paper: paper.id, title: paper.title, page: 1 };
}

export function reference(sources: Chunk[], index: number): Reading {
  const { paper, title, page } = sources[index];
  return { paper, title, page, citation: { sources, index } };
}

// Only annotate plain text after sanitization. A marker is local to this answer.
export function citedMarkdown(text: string, sources: Chunk[]) {
  const html = markdown(text);
  if (!sources.length) return html;
  const template = document.createElement("template");
  template.innerHTML = html;
  const walker = document.createTreeWalker(
    template.content,
    NodeFilter.SHOW_TEXT,
  );
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  for (const node of nodes) {
    if (node.parentElement?.closest("a,code,pre,kbd,button")) continue;
    const parts = document.createDocumentFragment();
    let start = 0;
    for (const match of node.data.matchAll(/\[([1-9]\d*)\]/g)) {
      const index = Number(match[1]) - 1;
      const source = sources[index];
      if (!source) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.cite = String(index);
      button.textContent = match[0];
      button.title = source.title + " · 第 " + source.page + " 页";
      button.setAttribute(
        "aria-label",
        "引用 " + match[1] + "，" + button.title,
      );
      parts.append(node.data.slice(start, match.index), button);
      start = match.index + match[0].length;
    }
    if (start) {
      parts.append(node.data.slice(start));
      node.replaceWith(parts);
    }
  }
  return template.innerHTML;
}
