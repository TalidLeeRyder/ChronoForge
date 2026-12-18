<script setup lang="ts">
import { ref } from "vue";
import {
  ArrowRight,
  LockKeyhole,
  UserRound,
  Ticket,
  ChartSpline,
} from "lucide-vue-next";
import { api, error, report } from "./api";
import Brand from "./Brand.vue";
const emit = defineEmits(["ready"]);
const signup = ref(false),
  name = ref(""),
  password = ref(""),
  invite = ref(""),
  busy = ref(false);
async function login() {
  busy.value = true;
  error.value = "";
  try {
    emit(
      "ready",
      await api(signup.value ? "/auth/register" : "/auth/login", {
        name: name.value,
        password: password.value,
        invite: invite.value,
      }),
    );
  } catch (e) {
    report(e);
  } finally {
    busy.value = false;
  }
}
function curve(i: number) {
  return Array.from({ length: 241 }, (_, j) => {
    const x = j * 4,
      t = x / 960;
    const a =
      65 * Math.exp(-((t - 0.29) ** 2) / 0.014) +
      86 * Math.exp(-((t - 0.72) ** 2) / 0.03);
    const y =
      128 +
      i * 5.7 -
      a * (1 + Math.cos((x + i * 4) / 62)) * 0.65 +
      12 * Math.sin(x / 17 + i * 0.08) +
      9 * Math.sin(x / 9 + i * 0.04);
    return (j ? "L" : "M") + x + " " + y.toFixed(1);
  }).join(" ");
}
</script>
<template>
  <main class="login">
    <section class="cover">
      <Brand />
      <div class="cover-copy">
        <p class="eyebrow">TIME SERIES RESEARCH</p>
        <h1>让研究结论<br />有据可查<span>。</span></h1>
        <p>从论文原文到项目决策，保留每一次研究的依据。</p>
      </div>
      <svg
        class="waves"
        viewBox="0 -60 960 470"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          v-for="i in 43"
          :key="i"
          :d="curve(i)"
          fill="none"
          :stroke="i === 15 ? '#ffcd76' : '#6ac4ae'"
          :stroke-width="i === 15 ? 3 : 1.3"
          :opacity="i === 15 ? 1 : 0.66 - i * 0.012"
        />
      </svg>
      <div class="cover-caption">
        <ChartSpline /> CHRONOFORGE <b>/</b> 时序研究工作台
      </div>
    </section>
    <section class="signin">
      <form @submit.prevent="login">
        <p class="eyebrow">WORKSPACE</p>
        <h2>{{ signup ? "创建研究账号" : "登录工作台" }}</h2>
        <p class="muted">
          {{ signup ? "使用本地服务的邀请码注册" : "继续你的时序研究" }}
        </p>
        <label
          >用户名
          <div class="field">
            <UserRound /><input
              autofocus
              required
              v-model="name"
              autocomplete="username"
              placeholder="输入用户名"
              minlength="2"
            /></div
        ></label>
        <label
          >密码
          <div class="field">
            <LockKeyhole /><input
              required
              v-model="password"
              type="password"
              :autocomplete="signup ? 'new-password' : 'current-password'"
              placeholder="至少 8 位"
              minlength="8"
            /></div
        ></label>
        <label v-if="signup"
          >邀请码
          <div class="field">
            <Ticket /><input
              required
              v-model="invite"
              type="password"
              placeholder="服务端 CF_INVITE"
            /></div
        ></label>
        <p class="danger" v-if="error">{{ error }}</p>
        <button class="primary" :disabled="busy">
          {{ busy ? "正在连接…" : signup ? "创建并进入" : "登录" }}
          <ArrowRight />
        </button>
        <button
          type="button"
          class="link"
          @click="
            signup = !signup;
            error = '';
          "
        >
          {{ signup ? "已有账号，返回登录" : "首次使用？凭邀请码注册" }}
        </button>
      </form>
    </section>
  </main>
</template>
