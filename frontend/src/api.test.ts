// @vitest-environment jsdom
import { test, expect } from "vitest";
import { markdown } from "./api";
test("render safe markdown", () => {
  const html = markdown(
    "**fact** <script>alert(1)</script> [go](javascript:alert(1)) ![x](https://example.com/p)",
  );
  expect(html).toContain("<strong>fact</strong>");
  expect(html).not.toMatch(/<script|<img|href="javascript/i);
});
