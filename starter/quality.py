from lib.types import BatchAction, RuleResult, RuleSpec

_ACTION_SEVERITY: dict[BatchAction, int] = {
    "PASS": 0,
    "WARN": 1,
    "QUARANTINE": 2,
    "HOLD": 3,
}


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    """
    unique_bad_ids = sorted(set(bad_ids))

    if eligible_count < 0 or len(unique_bad_ids) > eligible_count:
        raise ValueError(
            f"Số ID lỗi phân biệt ({len(unique_bad_ids)}) vượt quá số đơn vị đủ điều kiện ({eligible_count})."
        )

    if eligible_count == 0:
        action: BatchAction = "WARN" if rule.severity == "WARN" else "HOLD"
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=0,
            bad_ids=unique_bad_ids,
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action=action,
        )

    passed_count = eligible_count - len(unique_bad_ids)
    pass_rate = passed_count / eligible_count

    # Nhân chéo để tránh sai số dấu phẩy động tại đúng điểm biên
    if passed_count * 100 >= rule.threshold * eligible_count:
        outcome = "PASS"
        action = "PASS"
    else:
        outcome = "FAIL"
        action = rule.action

    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=unique_bad_ids,
        pass_rate=pass_rate,
        outcome=outcome,
        severity=rule.severity,
        action=action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự PASS -> WARN -> QUARANTINE -> HOLD.
    """
    if not results:
        return "PASS"

    return max(
        (res.action for res in results),
        key=lambda act: _ACTION_SEVERITY[act],
    )