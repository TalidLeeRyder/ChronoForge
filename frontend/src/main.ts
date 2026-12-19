import { createApp } from "vue";
import { createRouter, createWebHashHistory } from "vue-router";
import App from "./App.vue";
import "./style.css";
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: "/", redirect: "/chat" },
    ...["chat", "papers", "lab", "memory", "project"].map((name) => ({
      path: "/" + name,
      name,
      component: { render: () => null },
    })),
  ],
});
createApp(App).use(router).mount("#app");
