"""民俗节庆领域服务：安排非遗相关民俗节庆活动，并逐场提交办结凭证。

一场节庆安排确认后只代表“可以举办”，不代表已经举办。实际举办、取消和
改期都要通过提交办结落到具体场次：每场保存真实举办日期和办理结果，同时
生成一张待统筹核销的办结凭证。节庆整体确认不再被年报当成举办场次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    FESTIVAL_RESULTS,
    FESTIVAL_VOUCHER_MODULE,
    VOUCHER_PENDING,
    festival_application_no,
    festival_session_label,
    normalize_festival_result,
    year_of,
)

DATE_KEYS = ("举办日期", "实际举办日期", "实际日期", "日期")
RESULT_KEYS = ("办理结果", "实际结果", "结果", "举办结果")


def _first(values: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        text = str(values.get(key) or "").strip()
        if text:
            return text
    return ""


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


class FestivalService(BaseModuleService):
    MODULE = "festival"
    ENTITY = "节庆安排"
    OPERATION_TERM = "安排节庆"
    ACTION_HOLD = None
    EDIT_MODULES = ("festival", FESTIVAL_VOUCHER_MODULE, "annual_report")
    LIST_FIELDS = [
        "节庆名称", "举办地点", "时间安排", "参与项目", "场次", "举办日期",
        "办理状态", "办理结果", "办结凭证号", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["节庆名称", "举办地点", "时间安排"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "待办理", "已办结", "已撤回"]
    ACTION_RULES = {
        "安排节庆": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "提交办结": "已办结",
        "更正举办日期": "已办结",
        "逐场确认": "已办结",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 登记 ----

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 同一节庆的多场安排共用原申请号；没有登记编号时用节庆名称兜底。
        if not str(values.get("登记编号") or "").strip():
            name = str(values.get("节庆名称") or "").strip()
            if name:
                values["登记编号"] = f"FEST-{name}"
        if not str(values.get("场次") or "").strip():
            values["场次"] = "第1场"
        date = _first(values, DATE_KEYS)
        if not date:
            date = str(values.get("时间安排") or "").strip()
        values["举办日期"] = date
        values["办理状态"] = "待办理"
        values["办理结果"] = ""
        values["办结凭证号"] = ""
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry["所属年度"] = year_of(entry.get("举办日期"))
            entry["核验状态"] = VOUCHER_PENDING
        return entry, missing

    # ---- 动作 ----

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        if action in ("提交办结", "办结", "登记办结", "办结登记", "办结凭证"):
            return self._submit_closure(entry_id, values)
        if action in ("更正举办日期", "更正办结", "变更举办日期", "改期更正"):
            return self._correct_closure(entry_id, values)
        if action in ("逐场确认", "核销凭证", "核销", "确认核销", "统筹确认"):
            return self._verify_session(entry_id)

        result = super()._run_action(entry_id, action, values)
        entry = result[0]
        if entry is not None and action == "安排节庆":
            # 安排节庆确认“计划可以执行”，场次转入待办理，仍需逐场办结。
            entry["确认状态"] = "已确认"
            entry["status"] = "待办理"
            entry["pending"] = True
            entry["办理状态"] = "待办理"
            entry.setdefault("办理结果", "")
            entry.setdefault("办结凭证号", "")
            entry.setdefault("举办日期", str(entry.get("时间安排") or ""))
            entry["所属年度"] = year_of(entry.get("举办日期"))
        return result

    def _submit_closure(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("办理状态") == "已办结":
            return None, (
                f"「{festival_session_label(entry)}」已办结（凭证"
                f"{entry.get('办结凭证号')}），如需变更请使用「更正举办日期」"
            )
        if entry.get("status") not in ("已确认", "待办理"):
            return None, f"「{entry.get('节庆名称')}」尚未确认安排，不能提交办结"

        raw_result = _first(values, RESULT_KEYS)
        result = normalize_festival_result(raw_result)
        if result is None:
            result = str(entry.get("办理结果") or "").strip()
        if result not in FESTIVAL_RESULTS:
            return None, "办理结果必须是「实际举办」「取消」或「改期」"
        date = _first(values, DATE_KEYS)
        if result == "改期" and not date:
            return None, "改期场次必须填写新的举办日期"
        if not date:
            date = str(entry.get("举办日期") or entry.get("时间安排") or "").strip()
        if result != "取消" and not date:
            return None, f"办理结果「{result}」缺少实际举办日期"

        voucher = self._create_voucher(entry, result, date, values)
        entry["办理结果"] = result
        entry["举办日期"] = date
        entry["所属年度"] = year_of(date)
        entry["办结凭证号"] = voucher["凭证编号"]
        entry["确认状态"] = "已确认"
        entry["办理状态"] = "已办结"
        entry["status"] = "已办结"
        entry["pending"] = False
        entry["abnormal"] = result == "取消"
        entry["核验状态"] = VOUCHER_PENDING
        return entry, (
            f"{festival_session_label(entry)}已办结（{result}），"
            f"生成办结凭证{voucher['凭证编号']}，待统筹逐场核销"
        )

    def _correct_closure(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("办理状态") != "已办结" or not entry.get("办结凭证号"):
            return None, f"「{festival_session_label(entry)}」尚未办结，没有可更正的办结凭证"
        date = _first(values, DATE_KEYS)
        if not date:
            return None, "更正举办日期必须填写新的实际举办日期"
        raw_result = _first(values, RESULT_KEYS)
        result = normalize_festival_result(raw_result) or str(entry.get("办理结果") or "")
        if result not in FESTIVAL_RESULTS:
            return None, "办理结果必须是「实际举办」「取消」或「改期」"

        old_no = str(entry.get("办结凭证号") or "")
        old = self._voucher_by_no(old_no)
        voucher = self._create_voucher(entry, result, date, values, previous=old)

        # 旧凭证保留在凭证表里可查，但标记失效，不能再计入任何年度完成事项。
        if old is not None:
            old["是否有效"] = False
            old["被更正为"] = voucher["凭证编号"]
            old["更正日期"] = date
            # 如果原凭证已经报进某一年年报，把该场次从那份年报里撤下，
            # 避免同一场次变更到下一年后同时成为两个年度的完成事项。
            self._detach_from_reports(old_no)
        entry["办理结果"] = result
        entry["举办日期"] = date
        entry["所属年度"] = year_of(date)
        entry["办结凭证号"] = voucher["凭证编号"]
        entry["办理状态"] = "已办结"
        entry["核验状态"] = VOUCHER_PENDING
        entry["备注说明"] = (
            str(entry.get("备注说明") or "")
            + f"[已更正举办日期，原凭证{old_no}作废，新凭证{voucher['凭证编号']}]"
        ).strip()
        return entry, (
            f"{festival_session_label(entry)}举办日期已更正为{date}，"
            f"原凭证{old_no}保留可查，新凭证{voucher['凭证编号']}待重新核销"
        )

    def _verify_session(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        voucher_no = str(entry.get("办结凭证号") or "")
        if not voucher_no:
            return None, f"「{festival_session_label(entry)}」尚未提交办结，只能待核"
        voucher = self._voucher_by_no(voucher_no)
        if voucher is None:
            return None, f"办结凭证{voucher_no}不存在或已归档"
        if not bool(voucher.get("是否有效")):
            return None, f"办结凭证{voucher_no}已被更正，请核销最新凭证"
        if voucher.get("核验状态") == "核销成功":
            return entry, f"场次{festival_session_label(entry)}已核销，凭证{voucher_no}可供年报关联"
        voucher["核验状态"] = "核销成功"
        voucher["status"] = "核销成功"
        voucher["pending"] = False
        entry["核验状态"] = "核销成功"
        result = voucher.get("办理结果")
        if result == "实际举办":
            return entry, (
                f"{festival_session_label(entry)}实际举办已核销，"
                f"凭证{voucher_no}可供年报关联"
            )
        return entry, (
            f"{festival_session_label(entry)}办理结果「{result}」已核销；"
            f"该场次未实际举办，凭证{voucher_no}只作待核依据"
        )

    # ---- 凭证 ----

    def _voucher_by_no(self, voucher_no: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(FESTIVAL_VOUCHER_MODULE)
             if str(row.get("凭证编号") or "") == voucher_no),
            None,
        )

    def _detach_from_reports(self, voucher_no: str) -> None:
        """从已关联该凭证的年报里撤下该场次，并留下可查的撤回记录。"""
        for report in store.rows("annual_report"):
            linked = [n for n in str(report.get("节庆完成事项") or "").split(",") if n]
            if voucher_no not in linked:
                continue
            remaining = [n for n in linked if n != voucher_no]
            report["节庆完成事项"] = ",".join(remaining)
            report["备注说明"] = (
                str(report.get("备注说明") or "")
                + f"[节庆凭证{voucher_no}已更正并移出本年度完成事项]"
            ).strip()
            if report.get("status") == "已确认":
                report["status"] = "待确认"
                report["pending"] = True

    def _create_voucher(
        self,
        entry: dict[str, Any],
        result: str,
        date: str,
        values: dict[str, Any],
        previous: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = store.rows(FESTIVAL_VOUCHER_MODULE)
        voucher_id = _next_id(rows)
        application = festival_application_no(entry)
        session = festival_session_label(entry)
        previous_no = str((previous or {}).get("凭证编号") or "")
        version = int((previous or {}).get("版本号", 0) or 0) + 1
        voucher = {
            "id": voucher_id,
            "status": VOUCHER_PENDING,
            "pending": True,
            "abnormal": result == "取消",
            "凭证编号": f"FESTV-{voucher_id:04d}",
            "节庆名称": entry.get("节庆名称"),
            "登记编号": application,
            "场次": session,
            "举办日期": date,
            "办理结果": result,
            "所属年度": year_of(date),
            "核验状态": VOUCHER_PENDING,
            "版本号": version,
            "上一凭证": previous_no,
            "是否有效": True,
            "关联年报": "",
            "备注说明": str(values.get("备注说明") or "").strip(),
        }
        rows.append(voucher)
        return voucher
