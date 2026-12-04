"""民俗节庆逐场办结与年度报告关联的端到端测试。"""
from __future__ import annotations

import os
import tempfile

import pytest

os.environ["WORKBENCH_DB"] = ":memory:"


@pytest.fixture(autouse=True)
def reset_store():
    from app.store import store
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    os.environ["WORKBENCH_DB"] = tmp.name
    store.path = type(store.path)(tmp.name)
    store.__init__()
    yield
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


@pytest.fixture
def client(reset_store):
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient
    return TestClient(fastapi_app)


def _festival(client, name, date, session, application, place="活动地点"):
    resp = client.post("/api/festival", json={"values": {
        "节庆名称": name, "举办地点": place, "时间安排": date,
        "参与项目": "非遗展示", "场次": session, "登记编号": application,
    }})
    assert resp.json()["ok"] is True
    return resp.json()["entry"]["id"]


def _confirm(client, fid):
    resp = client.post(f"/api/festival/{fid}/actions", json={"action": "安排节庆"})
    assert resp.json()["ok"] is True, resp.json()


def _close(client, fid, result, date=None, action="提交办结"):
    values = {"办理结果": result}
    if date:
        values["举办日期"] = date
    resp = client.post(f"/api/festival/{fid}/actions",
                       json={"action": action, "values": values})
    return resp.json()


def _verify(client, fid):
    resp = client.post(f"/api/festival/{fid}/actions", json={"action": "逐场确认"})
    return resp.json()


def test_arrangement_confirmation_is_not_actual_holding(client):
    fid = _festival(client, "端午龙舟", "2026-06-01", "第一场", "FEST-A")
    _confirm(client, fid)
    entry = client.get(f"/api/festival/{fid}").json()
    # 确认安排后场次进入待办理，不等于已经举办。
    assert entry["确认状态"] == "已确认"
    assert entry["status"] == "待办理"
    assert entry["办理状态"] == "待办理"
    assert entry["办理结果"] == ""


def test_each_session_closed_independently(client):
    fid1 = _festival(client, "端午龙舟", "2026-06-01", "第一场", "FEST-B")
    fid2 = _festival(client, "端午龙舟", "2026-06-08", "第二场", "FEST-B")
    _confirm(client, fid1)
    _confirm(client, fid2)

    assert _close(client, fid1, "实际举办", "2026-06-01")["ok"] is True
    # 第二场尚未办结
    entry2 = client.get(f"/api/festival/{fid2}").json()
    assert entry2["办理状态"] == "待办理"
    assert entry2["status"] == "待办理"

    assert _close(client, fid2, "实际举办", "2026-06-08")["ok"] is True
    progress = client.get("/api/business/festival-progress/FEST-B").json()
    assert progress["total"] == 2
    assert progress["closed"] == 2


def test_cancelled_session_not_counted_as_held(client):
    fid = _festival(client, "庙会", "2026-05-01", "第一场", "FEST-C")
    _confirm(client, fid)
    result = _close(client, fid, "取消")
    assert result["ok"] is True
    entry = client.get(f"/api/festival/{fid}").json()
    assert entry["办理结果"] == "取消"
    assert entry["办理状态"] == "已办结"

    assert _verify(client, fid)["ok"] is True
    # 取消场次即使已核销，也不能作为年报举办完成事项。
    report = client.post("/api/annual_report", json={"values": {
        "报告年度": "2026", "完成事项": "民俗活动", "资金使用": "0"}}).json()["entry"]
    resp = client.post(f"/api/annual_report/{report['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": entry["办结凭证号"]}})
    assert resp.json()["ok"] is False
    assert "未实际举办" in resp.json()["message"]


def test_move_to_next_year_cannot_belong_to_two_reports(client):
    fid = _festival(client, "灯会", "2026-12-20", "第一场", "FEST-D")
    _confirm(client, fid)
    assert _close(client, fid, "实际举办", "2026-12-20")["ok"] is True
    entry = client.get(f"/api/festival/{fid}").json()
    old_voucher = entry["办结凭证号"]
    assert _verify(client, fid)["ok"] is True

    report26 = client.post("/api/annual_report", json={"values": {
        "报告年度": "2026", "完成事项": "灯会", "资金使用": "0"}}).json()["entry"]
    resp = client.post(f"/api/annual_report/{report26['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": old_voucher}})
    assert resp.json()["ok"] is True

    # 更正举办日期到下一年：原凭证保留可查但失效，原年报撤下该场次。
    result = _close(client, fid, "改期", "2027-01-10", action="更正举办日期")
    assert result["ok"] is True, result
    new_voucher = result["entry"]["办结凭证号"]
    assert new_voucher != old_voucher
    assert result["entry"]["所属年度"] == "2027"

    report26_after = client.get(f"/api/annual_report/{report26['id']}").json()
    assert old_voucher not in (report26_after["节庆完成事项"] or "")

    progress = client.get("/api/business/festival-progress/FEST-D").json()
    history = progress["sessions"][0]["凭证历史"]
    assert any(v["凭证编号"] == old_voucher and not v["是否有效"] for v in history)

    # 改期到 2027 的场次尚未实际举办，两个年度都不能计为完成事项。
    assert _verify(client, fid)["ok"] is True
    resp = client.post(f"/api/annual_report/{report26['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": new_voucher}})
    assert resp.json()["ok"] is False
    assert "未实际举办" in resp.json()["message"]

    # 2027 年实际举办后再次更正，新凭证属于 2027，可以报进 2027 年报。
    result = _close(client, fid, "实际举办", "2027-01-10", action="更正举办日期")
    assert result["ok"] is True, result
    held_2027 = result["entry"]["办结凭证号"]
    assert _verify(client, fid)["ok"] is True
    report27 = client.post("/api/annual_report", json={"values": {
        "报告年度": "2027", "完成事项": "灯会", "资金使用": "0"}}).json()["entry"]
    resp = client.post(f"/api/annual_report/{report27['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": held_2027}})
    assert resp.json()["ok"] is True
    # 同一场次仍然没有同时计入 2026。
    report26_final = client.get(f"/api/annual_report/{report26['id']}").json()
    assert old_voucher not in (report26_final["节庆完成事项"] or "")


def test_unverified_voucher_returns_pending_reason(client):
    fid = _festival(client, "歌会", "2026-08-01", "第一场", "FEST-E")
    _confirm(client, fid)
    assert _close(client, fid, "实际举办", "2026-08-01")["ok"] is True
    entry = client.get(f"/api/festival/{fid}").json()

    report = client.post("/api/annual_report", json={"values": {
        "报告年度": "2026", "完成事项": "歌会", "资金使用": "0"}}).json()["entry"]
    # 未逐场核销，只能待核。
    resp = client.post(f"/api/annual_report/{report['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": entry["办结凭证号"]}})
    assert resp.json()["ok"] is False
    assert "待核" in resp.json()["message"]

    candidates = client.get("/api/business/festival-vouchers/2026").json()
    target = next(v for v in candidates if v["凭证编号"] == entry["办结凭证号"])
    assert target["是否可关联"] is False
    assert "待核" in target["待核原因"]

    assert _verify(client, fid)["ok"] is True
    resp = client.post(f"/api/annual_report/{report['id']}/actions", json={
        "action": "关联节庆凭证", "values": {"凭证编号": entry["办结凭证号"]}})
    assert resp.json()["ok"] is True


def test_progress_recoverable_after_interrupted_closure(client):
    fid1 = _festival(client, "花会", "2026-03-01", "第一场", "FEST-F")
    fid2 = _festival(client, "花会", "2026-03-08", "第二场", "FEST-F")

    # 模拟中断：只确认并办结第一场，第二场没动。
    _confirm(client, fid1)
    _confirm(client, fid2)
    assert _close(client, fid1, "实际举办", "2026-03-01")["ok"] is True

    progress = client.get("/api/business/festival-progress/FEST-F").json()
    first = next(s for s in progress["sessions"] if s["场次"] == "第一场")
    second = next(s for s in progress["sessions"] if s["场次"] == "第二场")
    assert first["办结凭证号"]
    assert second["办结凭证号"] == ""
    assert second["办理状态"] == "待办理"
    assert progress["closed"] == 1
    assert progress["pending"] == 1

    # 续办不会重新计入已确认的场。
    assert _close(client, fid2, "实际举办", "2026-03-08")["ok"] is True
    progress2 = client.get("/api/business/festival-progress/FEST-F").json()
    assert progress2["closed"] == 2
    assert first["办结凭证号"] == progress2["sessions"][0]["办结凭证号"]


def test_duplicate_closure_rejected(client):
    fid = _festival(client, "赛马", "2026-07-01", "第一场", "FEST-G")
    _confirm(client, fid)
    assert _close(client, fid, "实际举办", "2026-07-01")["ok"] is True
    again = _close(client, fid, "实际举办", "2026-07-01")
    assert again["ok"] is False
    assert "更正举办日期" in again["message"]


def test_annual_aggregate_counts_only_verified_held_sessions(client):
    fid = _festival(client, "端午龙舟", "2026-06-01", "第一场", "FEST-H")
    _confirm(client, fid)
    summary = client.get("/api/business/aggregate/2026").json()["module_summary"]["festival"]
    # 整体已确认不算举办。
    assert summary["confirmed"] == 0
    assert summary["held_sessions"] == 0

    assert _close(client, fid, "实际举办", "2026-06-01")["ok"] is True
    summary = client.get("/api/business/aggregate/2026").json()["module_summary"]["festival"]
    # 已办结但未核销仍不算。
    assert summary["confirmed"] == 0

    assert _verify(client, fid)["ok"] is True
    summary = client.get("/api/business/aggregate/2026").json()["module_summary"]["festival"]
    assert summary["confirmed"] == 1
    assert summary["held_sessions"] == 1


def test_workbench_lists_unclosed_sessions_as_pending(client):
    fid = _festival(client, "端午龙舟", "2026-06-01", "第一场", "FEST-I")
    _confirm(client, fid)
    candidates = client.get("/api/business/festival-vouchers/2026").json()
    target = next(c for c in candidates if c["登记编号"] == "FEST-I")
    assert target["是否可关联"] is False
    assert "尚未办结" in target["待核原因"]
