"""年度报告领域服务：汇总各模块数据生成年度保护报告。

民俗节庆的完成事项不再直接引用“已确认”的节庆安排，而是由年报经办人
关联统筹逐场核销过的办结凭证。未办结、未核销、取消或改期的场次只能待核，
服务端不会把省事的整体确认当成已举办。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    FESTIVAL_VOUCHER_MODULE,
    aggregate_annual_data,
    find_voucher,
    festival_pending_reason,
    festival_voucher_detail,
    year_of,
)


def _voucher_numbers(values: dict[str, Any]) -> list[str]:
    raw = values.get("凭证编号") or values.get("节庆凭证") or values.get("vouchers")
    if isinstance(raw, str):
        parts = [part.strip() for part in raw.replace("；", ",").replace("、", ",").split(",")]
        return [part for part in parts if part]
    if isinstance(raw, (list, tuple)):
        return [str(item).strip() for item in raw if str(item).strip()]
    return []


class AnnualReportService(BaseModuleService):
    MODULE = "annual_report"
    ENTITY = "年报档案"
    OPERATION_TERM = "提交年报"
    ACTION_HOLD = None
    EDIT_MODULES = ("annual_report", FESTIVAL_VOUCHER_MODULE)
    LIST_FIELDS = [
        "报告年度", "完成事项", "资金使用", "下年计划", "节庆完成事项",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["报告年度", "完成事项", "资金使用"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "提交年报": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "关联节庆凭证": "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        year = str(values.get("报告年度") or "")
        values["节庆完成事项"] = ""
        if year:
            # 聚合数据作为年报参考
            try:
                summary = aggregate_annual_data(year)
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[系统聚合：{summary['total_confirmed_records']}条已确认记录，"
                                       f"濒危项目{summary['endangered_items']}个，"
                                       f"资金总额{summary['total_funding']:.0f}元]").strip()
            except Exception:
                pass
        return super()._create_entry(values)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action in ("关联节庆凭证", "关联节庆办结凭证"):
            return self._link_festival_vouchers(entry_id, values or {})
        return super()._run_action(entry_id, action, values)

    def _link_festival_vouchers(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        report = store.find(self.MODULE, entry_id)
        if report is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        year = str(report.get("报告年度") or "").strip()
        if not year:
            return None, "年报缺少报告年度，无法关联节庆办结凭证"

        numbers = _voucher_numbers(values)
        if not numbers:
            return None, "请提供要关联的节庆办结凭证编号"

        vouchers = []
        already = []
        reasons = []
        for number in numbers:
            voucher = find_voucher(number)
            reason = festival_pending_reason(voucher, year)
            if reason:
                reasons.append(f"{number}：{reason}")
                continue
            linked_report = str(voucher.get("关联年报") or "")
            if linked_report and linked_report != self._report_key(report):
                reasons.append(
                    f"{number}：已被年报「{linked_report}」关联，同一场次只能计入一份年报"
                )
                continue
            if str(number) in str(report.get("节庆完成事项") or "").split(","):
                already.append(str(number))
                continue
            vouchers.append(voucher)

        if reasons:
            return None, "；".join(reasons)
        if not vouchers:
            return report, f"凭证{'、'.join(already)}已在本年报关联，无需重复添加"

        # 已经关联过的不重复累计；本次只追加新凭证。
        existing = [n for n in str(report.get("节庆完成事项") or "").split(",") if n]
        merged = existing + [v["凭证编号"] for v in vouchers if v["凭证编号"] not in existing]
        report["节庆完成事项"] = ",".join(merged)
        for voucher in vouchers:
            voucher["关联年报"] = self._report_key(report)
        report["status"] = "待确认"
        report["pending"] = True
        return report, (
            f"已关联{len(vouchers)}张节庆办结凭证作为{year}年度完成事项依据："
            f"{'、'.join(v['凭证编号'] for v in vouchers)}"
        )

    @staticmethod
    def _report_key(report: dict[str, Any]) -> str:
        return str(report.get("登记编号") or f"ANNU-{report.get('id')}")

    def festival_candidates(self, year: str) -> list[dict[str, Any]]:
        """年报工作台：列出本年节庆各场的办结凭证，并标注待核原因。

        未提交办结的场次没有凭证，同样列出来标注待核，避免被整体确认蒙混过关。
        """
        vouchers = store.rows(FESTIVAL_VOUCHER_MODULE)
        candidates = []
        covered = set()
        for voucher in vouchers:
            reason = festival_pending_reason(voucher, year)
            detail = festival_voucher_detail(voucher)
            detail["是否可关联"] = reason is None
            detail["待核原因"] = reason or ""
            candidates.append(detail)
            covered.add((str(voucher.get("登记编号")), str(voucher.get("场次"))))

        # 还没有任何办结凭证的场次：只能待核。
        for entry in store.rows("festival"):
            application = str(entry.get("登记编号") or "").strip()
            session = str(entry.get("场次") or "").strip() or f"第{entry.get('id')}场"
            if (application, session) in covered:
                continue
            entry_year = str(entry.get("所属年度") or year_of(entry.get("举办日期")))
            if entry_year and str(year or "") and entry_year != str(year):
                continue
            candidates.append({
                "凭证编号": "",
                "节庆名称": entry.get("节庆名称"),
                "登记编号": application,
                "场次": session,
                "举办日期": entry.get("举办日期", ""),
                "办理结果": entry.get("办理结果", ""),
                "所属年度": entry_year,
                "核验状态": "待核",
                "版本号": 0,
                "上一凭证": "",
                "是否有效": False,
                "关联年报": "",
                "备注说明": entry.get("备注说明", ""),
                "是否可关联": False,
                "待核原因": "待核：该场次尚未办结，没有办结凭证",
            })
        return candidates
