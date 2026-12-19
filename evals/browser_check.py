"""仅用于 8766 隔离环境，生成新测试账号和两篇示例论文。"""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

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
        snap("chat")
        p.locator(".channel").click()
        click("在线对话")
        p.get_by_label("附上历史在线问答").check()
        p.locator("textarea").click()
        p.set_viewport_size({"width": 390, "height": 844})
        assert p.locator(".toolbar").evaluate("e=>e.scrollWidth<=e.clientWidth")
        snap("composer")
        p.set_viewport_size({"width": 1360, "height": 840})
        p.locator(".channel").click()
        click("本地检索")
        click("核对一项指标")
        p.locator(".send").click()
        expect(p.locator(".assistant")).to_contain_text("0.375")
        click("论文库")
        for f in ["D", "P"]:
            p.locator("input[type=file]").set_input_files("artifacts/lab/" + f + ".pdf")
            click("确认发布")
            expect(p.locator(".list input:enabled")).to_have_count(
                1 if f == "D" else 2, timeout=90000
            )
        snap("papers")
        for check in p.locator(".list input").all():
            check.check()
        click("选中 2 篇提问")
        p.locator("textarea").fill(
            "分别报告 D 表 2 和 P 表 3 中 DLinear 在 ETTh1 多变量预测 96 步的 MSE，每篇各保留一条来源。"
        )
        p.locator(".more").click()
        click("记录研究决定")
        p.get_by_placeholder("本轮结束后待审批的研究决定").fill(
            "对照两篇论文的默认输入窗口。"
        )
        p.locator(".send").click()
        p.wait_for_selector(".card .primary")
        p.reload()
        click("确认保存")
        expect(p.locator(".assistant")).to_have_count(2)
        expect(p.locator(".assistant").last).to_contain_text("0.375")
        expect(p.locator(".assistant").last.locator(".citation")).to_have_count(2)
        p.locator(".assistant .citation").first.click()
        p.locator(".preview").evaluate("e=>e.decode()")
        snap("result")
        click("研究记忆")
        p.get_by_text("对照两篇论文的默认输入窗口。").wait_for()
        snap("memory")
        p.set_viewport_size({"width": 390, "height": 844})
        p.reload()
        p.wait_for_selector(".page")
        snap("mobile")
        print("browser passed")
    except Exception:
        snap("failure")
        raise
    finally:
        browser.close()
