"""在 8766 隔离环境创建临时账号，只删除该账号的测试会话。"""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

url = "http://127.0.0.1:8766"

with sync_playwright() as pw:
    engine = pw.webkit if os.getenv("CF_BROWSER") == "webkit" else pw.chromium
    browser = engine.launch()
    page = browser.new_page(viewport={"width": 1357, "height": 701})
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", errors.append)

    def post(path, **body):
        response = page.request.post(
            url + "/api/v1/" + path, headers={"X-Forge": "1"}, data=body
        )
        assert response.ok, response.status
        return response.json()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def item(name):
        return page.get_by_role("menuitem", name=name, exact=True)

    def in_viewport(locator):
        expect(locator).to_be_visible()
        assert locator.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return r.left >= 0 && r.top >= 0 && r.right <= innerWidth &&
                r.bottom <= innerHeight && el.scrollWidth <= el.clientWidth + 1;
        }""")

    def delete(trigger, cancel=False):
        trigger.click()
        item("删除会话").click()
        dialog = page.get_by_role("dialog")
        in_viewport(dialog)
        button("取消" if cancel else "删除会话").click()
        expect(dialog).to_have_count(0)

    try:
        post(
            "auth/register",
            name="ui" + uuid4().hex[:6],
            password=uuid4().hex,
            invite=os.environ["CF_INVITE"],
        )
        project = post("projects", title="时序预测")["id"]
        post("projects", title="新项目")
        for i in range(12):
            post(f"projects/{project}/sessions", title=f"预测任务 {i:02}")
        page.goto(url)
        sidebar = page.locator("aside")
        handle = page.get_by_role("separator", name="调整侧栏宽度")
        rows = sidebar.locator(".room-row")
        heading = page.locator(".session-heading")
        expect(rows).to_have_count(12)
        assert page.locator(".recents").evaluate("el => el.clientHeight >= 8*36")
        handle.hover()
        page.mouse.down()
        page.mouse.move(357, 350, steps=10)
        page.mouse.up()
        expect(sidebar).to_have_css("width", "358px")
        button("收起侧栏").click()
        page.reload()
        button("展开侧栏").click()
        expect(sidebar).to_have_css("width", "358px")
        handle.press("Home")
        expect(sidebar).to_have_css("width", "220px")
        in_viewport(page.locator(".side-top"))
        handle.dblclick()
        expect(sidebar).to_have_css("width", "268px")

        button("新建会话").click()
        page.locator("textarea").fill("未发送的草稿")
        button("新建会话").click()
        expect(page.locator("textarea")).to_have_value("")
        expect(rows).to_have_count(12)
        rows.last.locator(".room-more").click()
        in_viewport(page.get_by_role("menu"))
        page.keyboard.press("End")
        expect(item("删除会话")).to_be_focused()
        page.keyboard.press("Escape")
        expect(rows.last.locator(".room-more")).to_be_focused()
        button("搜索会话").click()
        search = page.get_by_role("searchbox")
        search.fill("预测任务 06")
        expect(rows).to_have_count(1)
        rows.first.locator(".room-link").click()
        search.press("Escape")
        heading.click()
        item("重命名").click()
        page.get_by_label("会话名称").fill("比较 DLinear 和 PatchTST")
        button("保存").click()
        expect(heading).to_have_text("比较 DLinear 和 PatchTST")
        heading.click()
        item("归档").click()
        expect(rows).to_have_count(11)
        button("查看归档").click()
        rows.first.locator(".room-link").click()
        button("取消归档").click()
        expect(rows).to_have_count(0)
        button("返回近期会话").click()
        expect(rows).to_have_count(12)
        heading.click()
        item("创建分支").click()
        expect(heading).to_contain_text("· 分支")
        delete(heading, cancel=True)
        expect(rows).to_have_count(13)
        delete(rows.last.locator(".room-more"))
        expect(heading).to_contain_text("· 分支")
        delete(heading)
        expect(rows).to_have_count(11)
        page.reload()
        expect(rows).to_have_count(11)
        expect(heading).to_be_visible()
        expect(rows.filter(has_text="· 分支")).to_have_count(0)

        page.set_viewport_size({"width": 390, "height": 844})
        button("展开侧栏").click()
        button("选择项目").click()
        in_viewport(page.get_by_role("menu"))
        page.get_by_role("menuitemradio", name="新项目").click()
        expect(sidebar).to_be_hidden()
        button("核对一项指标").click()
        page.locator(".send").click()
        expect(page.locator(".assistant")).to_contain_text("0.375")
        page.set_viewport_size({"width": 320, "height": 568})
        in_viewport(page.locator("header"))
        button("展开侧栏").click()
        delete(rows.first.locator(".room-more"))
        expect(page.locator(".ideas")).to_be_visible()
        page.reload()
        button("展开侧栏").click()
        expect(sidebar).to_contain_text("还没有会话")
        button("收起侧栏").click()
        page.locator(".more").click()
        in_viewport(page.locator(".popup"))
        button("研究模式").click()
        in_viewport(page.get_by_role("menu"))
        assert not errors, errors
        print(engine.name, "sidebar browser OK")
    except Exception:
        page.screenshot(path=f"artifacts/lab/cf-sidebar-{engine.name}-failure.png")
        raise
    finally:
        browser.close()
