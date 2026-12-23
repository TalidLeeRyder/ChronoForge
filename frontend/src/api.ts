import { ref } from "vue";
import DOMPurify from "dompurify";
import { marked } from "marked";
export const error = ref("");
export const root = "/api/v1";
export type Project = { id: string; title: string; cloud: boolean };
export type Paper = {
  id: string;
  title: string;
  status: string;
  pages: number;
  digest: string;
  index_key: string | null;
  source: string;
  family: string;
};
export type Chunk = {
  paper: string;
  id: string;
  page: number;
  text: string;
  title: string;
  bbox: number[];
  meta: Record<string, string>;
};
export type Msg = {
  id: string;
  role: string;
  content: string;
  sources: Chunk[] | null;
  paper_ids?: string[] | null;
  run?: string;
};
export type Room = {
  id: string;
  title: string;
  archived: boolean;
  messages: Msg[];
  last_run?: { id: string; status: string };
};
export type EventRow = {
  seq: number;
  type: string;
  payload: Record<string, any>;
};
export type Run = {
  run_id: string;
  last_seq: number;
  status: string;
  answer: string;
  approval?: string;
  events: EventRow[];
  details: {
    draft?: { method: string; window: number; repair: string };
    dataset?: string;
    verified?: boolean;
    mode?: string;
    warnings?: string[];
    answer_status?: string;
  };
  sources: Chunk[];
};
export const sample =
  "查 D 论文表 2，DLinear 在 ETTh1 多变量预测 96 步的 MSE 是多少？";
export const modes: Record<string, string> = {
  auto: "自动路由",
  autonomous: "自主研究",
  conversation: "科研对话",
  single_paper_review: "单篇研读",
  cross_paper_synthesis: "跨篇对比",
  experiment_design: "实验设计",
  coding_handoff: "方案交接",
  result_analysis: "结果分析",
};
export const statuses: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  waiting_approval: "等待审批",
  succeeded: "已完成",
  cancelled: "已取消",
  failed: "执行失败",
  interrupted: "已中断",
  published: "已发布",
  staged: "待确认",
  rolled_back: "已撤回",
  proposed: "待确认",
  confirmed: "已确认",
  revoked: "已撤销",
};
export function markdown(text: string) {
  return DOMPurify.sanitize(
    marked.parse(text.replaceAll("<", "&lt;"), { async: false, breaks: true }),
    { FORBID_TAGS: ["img", "iframe", "style", "form", "input"] },
  );
}
export async function api<T = any>(
  path: string,
  body?: unknown,
  method?: string,
  key?: string,
): Promise<T> {
  const form = body instanceof FormData;
  const headers: Record<string, string> = { "X-Forge": "1" };
  if (!form && body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(root + path, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers,
    body: form ? body : JSON.stringify(body),
  });
  const value = await response.json().catch(() => ({}));
  if (!response.ok)
    throw Error(value.detail ?? "请求失败 · " + response.status);
  return value;
}
export function report(e: unknown) {
  error.value = e instanceof Error ? e.message : String(e);
}
export async function upload(path: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api(path, form);
}
