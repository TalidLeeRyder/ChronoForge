"""仅用于 8766 隔离环境，生成新测试账号和两篇示例论文。"""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as pw:
    engine = pw.webkit if os.getenv("CF_BROWSER") == "webkit" else pw.chromium
    browser = engine.launch()
    p = browser.new_page(viewport={"width": 1360, "height": 840})
    errors = []
    p.on("pageerror", errors.append)
    p.on(
        "console",
        lambda m: print("console", m.text[:160]) if m.type == "error" else None,
    )
    p.set_default_timeout(15000)

    def click(label):
        p.get_by_text(label, exact=True).first.click()

    def snap(name):
        p.screenshot(path="artifacts/lab/cf-" + name + ".png")

    def button(label):
        return p.get_by_role("button", name=label, exact=True)

    def check_page(number):
        expect(p.get_by_label("页码")).to_have_value(str(number))
        marker = p.locator(f'.page[data-page-number="{number}"] .pdf-marker')
        expect(marker).to_be_in_viewport()
        expect(p.locator(".reader .pdf-marker")).to_have_count(1)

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
        # A failed file load must leave the conversation usable and allow retry.
        p.route("**/papers/*/file", lambda route: route.fulfill(status=503), times=1)
        p.locator(".list a").filter(has_text="D.pdf").first.click()
        expect(p.locator(".reader [role=alert]")).to_contain_text("原文加载失败")
        button("重试").click()
        expect(p.locator(".reader .page canvas").first).to_be_visible()
        expect(p.locator(".paper-chip")).to_have_count(1)
        button("关闭论文").click()
        click("论文库")
        for check in p.locator(".list input").all():
            check.check()
        click("选中 2 篇提问")
        expect(p.locator(".reader .file-switch")).to_be_visible()
        expect(p.locator(".paper-chip")).to_have_count(2)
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
        answer = p.locator(".assistant").last
        expect(answer.locator(".citation")).to_have_count(2)
        expect(answer.locator("[data-cite]")).to_have_count(2)
        expect(p.locator(".sent-papers button")).to_have_count(2)
        p.locator(".sent-papers button").filter(has_text="D.pdf").click()
        expect(p.get_by_label("页码")).to_have_value("1")
        expect(p.locator(".paper-chip")).to_have_count(0)
        button("关闭论文").click()
        answer.locator(".citation").filter(has_text="D.pdf").click()
        check_page(5)
        chat, reader = p.locator(".chat"), p.locator(".reader")
        assert abs(chat.bounding_box()["width"] - reader.bounding_box()["width"]) < 2
        expect(p.locator(".paper-chip")).to_have_count(0)
        snap("result")
        button("切换论文").click()
        p.locator(".flyout button").filter(has_text="P.pdf").click()
        check_page(7)
        for title in ("D.pdf", "P.pdf", "D.pdf"):
            answer.locator(".citation").filter(has_text=title).click()
        check_page(5)
        button("下一页").click()
        expect(p.get_by_label("页码")).to_have_value("6")
        button("上一页").click()
        check_page(5)
        button("原文摘录").click()
        expect(reader.locator(".quote p")).to_contain_text("0.375")
        button("原文摘录").click()
        zoom = p.locator(".percent").inner_text()
        button("放大").click()
        expect(p.locator(".percent")).not_to_have_text(zoom)
        button("适应宽度").click()
        expect(p.locator(".percent")).to_have_text(zoom)
        grip = p.locator(".reader-handle")
        grip.hover()
        p.mouse.down()
        p.mouse.move(grip.bounding_box()["x"] - 65, 450, steps=5)
        p.mouse.up()
        assert chat.bounding_box()["width"] < reader.bounding_box()["width"] - 100
        grip.dblclick()
        expect(grip).to_have_attribute("aria-valuenow", "50")
        answer.locator('button[data-cite][title*="P.pdf"]').click()
        check_page(7)
        expect(answer.locator("button[data-cite][aria-current]")).to_have_count(1)
        button("加入提问").click()
        expect(p.locator(".paper-chip")).to_have_count(1)
        p.get_by_label("页码").fill("3")
        p.get_by_label("页码").press("Enter")
        expect(p.get_by_label("页码")).to_have_value("3")
        p.locator(".quote button").first.click()
        check_page(7)
        button("关闭论文").click()
        expect(reader).to_have_count(0)
        p.locator(".paper-chip button").first.click()
        expect(p.get_by_label("页码")).to_have_value("1")
        p.locator("textarea").fill("这是一篇什么样的论文？")
        p.locator(".send").click()
        expect(p.locator(".assistant")).to_have_count(3, timeout=30000)
        expect(answer.locator(".citation")).to_have_count(1)
        answer.locator(".disclose").click()
        assert answer.locator(".locations button").count() > 1
        answer.locator(".locations button").last.click()
        expect(p.locator(".pdf-marker")).to_be_in_viewport()
        snap("long")
        answer.locator(".disclose").click()
        p.set_viewport_size({"width": 1728, "height": 962})
        p.wait_for_function(
            """() => document.querySelector('.pdfViewer .page').clientWidth > 660"""
        )
        expect(p.locator(".pdf-marker")).to_be_in_viewport()
        snap("split")
        p.set_viewport_size({"width": 390, "height": 844})
        expect(button("返回对话")).to_be_visible()
        assert reader.evaluate("e => e.scrollWidth <= e.clientWidth")
        p.wait_for_function("""() => {
            const area = document.querySelector('.pdf-scroll');
            return area.scrollWidth <= area.clientWidth + 1;
        }""")
        expect(p.locator(".pdf-marker")).to_be_in_viewport()
        snap("reader-mobile")
        button("返回对话").click()
        p.locator("textarea").fill("暂存提问")
        answer.locator("[data-cite]").last.click()
        expect(p.locator(".pdf-marker")).to_be_in_viewport()
        button("返回对话").click()
        expect(p.locator("textarea")).to_have_value("暂存提问")
        p.set_viewport_size({"width": 1360, "height": 840})
        button("研究记录").click()
        p.locator(".inspector .evidence").first.click()
        expect(p.locator(".inspector")).to_be_hidden()
        expect(p.locator(".pdf-marker")).to_be_in_viewport()
        expect(p.locator("textarea")).to_have_value("暂存提问")
        click("研究记忆")
        expect(reader).to_have_count(0)
        p.get_by_text("对照两篇论文的默认输入窗口。").wait_for()
        snap("memory")
        p.set_viewport_size({"width": 390, "height": 844})
        p.reload()
        p.wait_for_selector(".page")
        snap("mobile")
        assert not errors, errors
        print(engine.name, "browser passed")
    except Exception:
        snap("failure")
        raise
    finally:
        browser.close()
