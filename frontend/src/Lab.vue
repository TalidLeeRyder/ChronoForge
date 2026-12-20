<script setup lang="ts">
import MenuButton from "./MenuButton.vue";
import { ref, onMounted, onUnmounted } from "vue";
import { api, upload, root, report, statuses, type Project } from "./api";
const props = defineProps<{ project: Project }>();
const base = "/projects/" + props.project.id;
const lab = ref<any>(),
  tasks = ref<any[]>([]),
  account = ref<any>(),
  busy = ref(false),
  notice = ref("");
const config = ref({
  method: "forecast",
  repair: "median",
  window: 3,
  horizon: 2,
  season: 1,
  threshold: 0,
  min_blocks: 5,
  budget: 2,
});
const labels = {
  window: "均值窗口",
  horizon: "预测步数",
  season: "季节周期",
  threshold: "改进阈值",
  min_blocks: "最少配对块",
  budget: "最多轮数",
};
const states: Record<string, string> = {
  ...statuses,
  approved: "已批准",
  rejected: "已拒绝",
  supported: "支持假设",
  refuted: "反驳假设",
  inconclusive: "证据不足",
  external: "外部预测",
  diagnose: "数据诊断",
  publish: "论文发布",
  reindex: "向量索引",
  score: "对照实验",
  import: "独立评分",
};
let timer: number | undefined,
  disposed = false;
async function refresh() {
  clearTimeout(timer);
  try {
    tasks.value = await api(base + "/tasks");
    lab.value = await api(base + "/lab");
    account.value = await api("/account");
  } catch (e) {
    report(e);
  }
  if (!disposed && tasks.value.some((t) => active(t)))
    timer = window.setTimeout(refresh, 3500);
}
function active(t: any) {
  return ["queued", "running"].includes(t.status);
}
onMounted(refresh);
onUnmounted(() => {
  disposed = true;
  clearTimeout(timer);
});
async function submit(path: string, body: any = {}) {
  if (busy.value) return;
  busy.value = true;
  notice.value = "";
  try {
    const result =
      body instanceof File ? await upload(path, body) : await api(path, body);
    notice.value = result.duplicate
      ? "该协议已有计划，请查看下方记录"
      : result.task_id
        ? "任务已提交"
        : "已更新";
    await refresh();
  } catch (e) {
    report(e);
  } finally {
    busy.value = false;
  }
}
function pick(event: Event, path: string) {
  const input = event.target as HTMLInputElement;
  if (input.files?.[0]) submit(path, input.files[0]);
  input.value = "";
}
function demo() {
  const csv =
    "time,value\n" +
    Array.from(
      { length: 240 },
      (_, i) => i + "," + (i + Math.sin(i) * 0.5).toFixed(2),
    ).join("\n");
  submit(base + "/datasets", new File([csv], "趋势示例.csv"));
}
function plot(sample: any[]) {
  const vals = sample.map((x) => x[1]).filter((x) => x != null);
  const min = Math.min(...vals),
    range = Math.max(...vals) - min || 1;
  return sample.map(([time, v, bad], i) => ({
    time,
    v,
    bad,
    x: 5 + (790 * i) / Math.max(1, sample.length - 1),
    y: v === null ? 88 : 85 - (75 * (v - min)) / range,
  }));
}
function num(x: number | null) {
  return x == null ? "不可用" : Number(x.toPrecision(5));
}
function results(id: string): any[] {
  return lab.value.experiments.filter((e: any) => e.plan === id);
}
</script>
<template>
  <section class="page lab" v-if="lab">
    <div class="between">
      <div>
        <h1>时序实验</h1>
      </div>
      <small v-if="account"
        >今日用量 {{ account.used }} / {{ account.requests }} 次 · 预留
        {{ account.reserved }} / {{ account.tokens }} tokens</small
      >
    </div>
    <section class="card">
      <h3>导入时间序列</h3>
      <p>
        CSV 需包含 time、value，可加 series_id。最多 5 万行，5
        MiB。请按时间升序排列。
      </p>
      <div class="actions">
        <label class="primary"
          >上传 CSV<input
            hidden
            type="file"
            accept=".csv"
            @change="pick($event, base + '/datasets')" /></label
        ><button :disabled="busy" @click="demo">使用趋势示例</button>
      </div>
      <p v-if="!lab.worker">未配置 Redis，后台任务将等待 Worker 启动。</p>
      <p role="status" v-if="notice">{{ notice }}</p>
    </section>
    <details class="card" :open="tasks.some(active)" v-if="tasks.length">
      <summary>后台任务 · {{ tasks.filter(active).length }} 项进行中</summary>
      <div class="row" v-for="t in tasks" :key="t.id">
        <span>{{ states[t.kind] }} · {{ t.id.slice(0, 6) }}</span
        ><span>{{ states[t.status] }} {{ t.error || t.result?.warning }}</span>
        <button
          v-if="t.status !== 'succeeded'"
          @click="
            submit('/tasks/' + t.id + (active(t) ? '/cancel' : '/recover'))
          "
        >
          {{ active(t) ? "取消" : "恢复" }}
        </button>
        <a :href="root + '/tasks/' + t.id" target="_blank">事件</a>
      </div>
    </details>
    <section class="card" v-for="d in lab.datasets" :key="d.id">
      <h3>{{ d.name }}</h3>
      <template v-if="d.profile">
        <details v-for="(s, i) in d.profile" :key="s.series" :open="i === 0">
          <summary>
            {{ s.series }} · {{ s.n }} 点 · 缺失 {{ s.missing }} · 重复
            {{ s.duplicates }} · 异常 {{ s.peaks }} · 间隔不一致 {{ s.gaps }}
          </summary>
          <svg
            viewBox="0 0 800 95"
            preserveAspectRatio="none"
            width="100%"
            role="img"
            aria-label="序列采样图"
          >
            <path
              vector-effect="non-scaling-stroke"
              stroke="#24776f"
              stroke-width="1.4"
              fill="none"
              :d="
                plot(s.sample)
                  .map((x, i, a) =>
                    x.v == null
                      ? ''
                      : (a[i - 1]?.v == null ? 'M' : 'L') + x.x + ',' + x.y,
                  )
                  .join(' ')
              "
            />
            <circle
              v-for="pt in plot(s.sample)"
              :key="pt.x"
              :cx="pt.x"
              :cy="pt.y"
              :r="pt.bad ? 4 : 2"
              :fill="pt.bad ? '#c44e25' : '#24776f'"
            >
              <title>{{ pt.time }} · {{ pt.v ?? "缺失" }}</title>
            </circle>
          </svg>
          <small
            >采样预览 · 橙色标记异常或缺失 · 异常行区间（从 0 开始）
            {{ s.spans.length ? JSON.stringify(s.spans) : "无" }}</small
          >
        </details>
        <p>
          按时间切分为训练 60%、验证 20%、封存 20%。以验证集 MAE 降幅为主指标。
        </p>
        <div class="actions">
          <div class="setting">
            实验方法
            <MenuButton
              label="实验方法"
              v-model="config.method"
              :items="[
                { value: 'forecast', label: '预测对照' },
                { value: 'hampel', label: 'Hampel 清洗' },
                { value: 'mad', label: 'MAD 清洗' },
                { value: 'iqr', label: 'IQR 清洗' },
              ]"
            />
          </div>
          <div v-if="config.method !== 'forecast'" class="setting">
            修复
            <MenuButton
              label="修复方法"
              v-model="config.repair"
              :items="[
                { value: 'median', label: '局部中位数' },
                { value: 'linear', label: '线性插值' },
                { value: 'kalman', label: '卡尔曼估计' },
              ]"
            />
          </div>
        </div>
        <p v-if="config.method !== 'forecast'">
          离线清洗按有效观测注入约 10% 尖峰，评估相对未修复数据的 MAE
          降幅。原始文件保持不变。
        </p>
        <div class="params">
          <label
            v-for="(name, key) in labels"
            :key="key"
            v-show="key !== 'horizon' || config.method === 'forecast'"
            >{{ name }}<input type="number" v-model.number="config[key]"
          /></label>
        </div>
        <button
          class="primary"
          :disabled="busy"
          @click="submit('/datasets/' + d.id + '/plans', config)"
        >
          生成待审计划
        </button>
      </template>
      <p v-else>尚无诊断结果，请查看后台任务。</p>
    </section>
    <article v-for="p in lab.plans" :key="p.id" class="card">
      <small
        >第 {{ p.round }} / {{ p.protocol.budget }} 轮 ·
        {{ states[p.status] }} · {{ p.id.slice(0, 8) }}
        <span v-if="p.parent"> ← 实验 {{ p.parent.slice(0, 8) }}</span></small
      >
      <h3>{{ lab.hypotheses.find((h: any) => h.plan === p.id)?.statement }}</h3>
      <p>
        {{ lab.datasets.find((d: any) => d.id === p.dataset)?.name }} ·
        {{
          p.protocol.method && p.protocol.method !== "forecast"
            ? "离线注入验证"
            : "预测 " + p.protocol.horizon + " 步"
        }}
        · {{ p.protocol.n }} 个验证点 · 至少 {{ p.protocol.min_blocks }} 块 ·
        95% 区间
      </p>
      <div class="actions">
        <template v-if="p.status === 'proposed'"
          ><button
            class="primary"
            :disabled="busy"
            @click="submit('/plans/' + p.id + '/decision?decision=approve')"
          >
            批准并运行</button
          ><button
            @click="submit('/plans/' + p.id + '/decision?decision=reject')"
          >
            拒绝
          </button></template
        >
        <a
          v-for="f in p.protocol.method && p.protocol.method !== 'forecast'
            ? ['json', 'md']
            : ['json', 'md', 'csv']"
          :key="f"
          :href="root + '/plans/' + p.id + '/handoff?format=' + f"
          :download="'plan-' + p.id + '.' + f"
          >{{ f === "csv" ? "预测模板" : "协议 " + f }}</a
        >
        <label
          v-if="
            p.status === 'approved' &&
            (!p.protocol.method || p.protocol.method === 'forecast')
          "
          class="secondary"
          >导入预测<input
            type="file"
            hidden
            accept=".csv"
            @change="pick($event, '/plans/' + p.id + '/upload-predictions')"
        /></label>
      </div>
      <section v-for="e in results(p.id)" :key="e.id">
        <h3>
          {{ states[e.report.status] }} ·
          <a :href="root + '/experiments/' + e.id + '/results'" target="_blank"
            >实验 {{ e.id.slice(0, 8) }}</a
          >
        </h3>
        <p v-if="e.report.detection">
          精确率 {{ num(e.report.detection.precision) }} · 召回率
          {{ num(e.report.detection.recall) }} · F1
          {{ num(e.report.detection.f1) }} · 误报 {{ e.report.detection.fp }} ·
          漏报 {{ e.report.detection.fn }}
        </p>
        <p v-if="e.report.reason">
          {{ e.report.reason }} {{ e.report.stop }} · {{ e.report.blocks }} 块
          <span v-if="e.report.interval">
            · MAE 降幅区间 {{ e.report.interval.map(num).join(" ~ ") }}</span
          >
        </p>
        <div
          v-for="r in Object.values(e.records) as any[]"
          :key="r.metric_id"
          class="row"
        >
          <b>{{ r.method }}</b><small
            >最高误差 {{ e.report.diagnostics?.[r.method]?.worst_step }}</small
          ><span v-for="m in ['mae', 'mse', 'rmse', 'mase']" :key="m"
            >{{ m.toUpperCase() }} {{ num(r.metrics.all[m]) }}</span
          >
          <a
            :href="root + '/experiments/' + e.id + '/residuals/' + r.method"
            target="_blank"
            >残差 · {{ r.metric_id.slice(0, 8) }}</a
          >
        </div>
      </section>
    </article>
  </section>
</template>
<style scoped>
.lab summary,
.lab label {
  cursor: pointer;
}
.lab small,
.lab p {
  color: var(--dim);
  line-height: 1.7;
}
.setting {
  display: flex;
  align-items: center;
  gap: 10px;
}
.params {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(105px, 1fr));
  gap: 12px;
  margin: 18px 0;
}
.params input {
  display: block;
  width: 100%;
  margin-top: 6px;
}
.lab .actions,
.lab .row {
  gap: 14px;
}
.lab .primary {
  padding: 10px 15px;
  border-radius: 10px;
}
.lab svg[role="img"] {
  width: 100%;
  height: clamp(90px, 12vw, 140px);
  display: block;
  margin-bottom: 10px;
  margin-top: 14px;
  background: #f4f9f7;
  border-radius: 10px;
}
</style>
