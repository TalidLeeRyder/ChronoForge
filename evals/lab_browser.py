"""仅用于 8766 隔离环境，使用新账号验证预测、对话和清洗。"""

import os
from uuid import uuid4

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    p = browser.new_page(viewport={"width": 1360, "height": 840})
    p.on("pageerror", lambda e: print("pageerror", e))
    p.on(
        "console",
        lambda m: print("console", m.text[:160]) if m.type == "error" else None,
    )
    p.set_default_timeout(15000)

    def click(label):
        p.get_by_text(label, exact=True).first.click()

    def snap(name):
        p.screenshot(path="artifacts/lab/cf-" + name + ".png")

    try:
        p.goto("http://127.0.0.1:8766")
        click("首次使用？凭邀请码注册")
        snap("login")
        for i, v in enumerate(
            ["demo" + uuid4().hex[:6], uuid4().hex, os.environ["CF_INVITE"]]
        ):
            p.locator("input").nth(i).fill(v)
        click("创建并进入")
        p.locator(".dialog input").first.fill("长序列预测方法对比")
        p.locator(".dialog input[type=checkbox]").check()
        p.locator(".dialog .primary").click()
        p.wait_for_selector(".ideas")
        click("时序实验")
        click("使用趋势示例")
        click("生成待审计划")
        click("批准并运行")
        p.get_by_text("反驳假设", exact=False).first.wait_for()
        click("拒绝")
        p.get_by_text("已拒绝", exact=False).first.wait_for()
        for w in [1360, 390]:
            p.set_viewport_size({"width": w, "height": 844})
            assert p.locator(".lab").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            assert p.get_by_label("序列采样图").evaluate(
                "e=>e.clientWidth>=230 && e.clientHeight>=85"
            )
            snap(f"lab-{w}")
        p.set_viewport_size({"width": 1360, "height": 840})
        click("科研对话")
        p.locator(".more").click()
        p.get_by_role("button", name="研究模式", exact=True).click()
        p.get_by_role("menuitemradio", name="自主研究").click()
        p.get_by_label("本轮自动检索项目记忆并建议更新").check()
        p.get_by_role("button", name="研究数据").click()
        p.get_by_role("menuitemradio", name="趋势示例.csv").click()
        click("完成")
        p.locator("textarea").fill("请用 Hampel 生成清洗实验方案")
        p.locator("textarea").press("Enter")
        click("保存为待审清洗计划")
        p.get_by_text("查看并审批计划", exact=False).first.click()
        click("批准并运行")
        p.get_by_text("精确率", exact=False).first.wait_for()
        snap("cleaning")
        print("lab browser OK")
    finally:
        browser.close()
