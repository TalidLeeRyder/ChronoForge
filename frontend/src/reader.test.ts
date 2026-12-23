// @vitest-environment jsdom
import { expect, test } from "vitest";
import { citedMarkdown, reference } from "./reader";
import type { Chunk } from "./api";

const sources: Chunk[] = [5, 7, 9].map((page, i) => ({
  page,
  id: String(i),
  paper: i === 1 ? "P" : "D",
  title: 'a" onclick="alert(1)" <img src=x>',
  bbox: [],
  text: "evidence",
  meta: {},
}));

test("resolve only in-range references, including adjacent markers and ranges", () => {
  const result = document.createElement("div");
  result.innerHTML = citedMarkdown("**结果** [1][3]、[1]–[2] [0] [4]", sources);
  expect(
    Array.from(
      result.querySelectorAll("button"),
      (button) => button.dataset.cite,
    ),
  ).toEqual(["0", "2", "0", "1"]);
  expect(result.textContent?.trim()).toBe("结果 [1][3]、[1]–[2] [0] [4]");
  expect(result.querySelector("img, [onclick]")).toBeNull();
  expect(reference(sources, 2)).toMatchObject({
    paper: "D",
    page: 9,
    citation: { index: 2 },
  });
});

test("preserve code, links and messages with no sources", () => {
  expect(
    citedMarkdown("`[1]` and [2](https://example.org/)\n\n    [3]", sources),
  ).not.toContain("<button");
  expect(
    citedMarkdown("[1] <button data-cite=0>click</button>", []),
  ).not.toContain("<button");
});
