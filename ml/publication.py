"""模型发布闸门。

发布规则保持为纯函数，便于训练入口、自动重训和测试复用。
"""

PUBLISH_TOLERANCE_PCT = 3.0


def publication_rejection_reason(meta: dict, previous: dict | None) -> str | None:
    """返回拒绝发布原因；通过两道闸门时返回 None。"""
    skill = float(meta["cv_skill_pct"])
    if skill <= 0:
        return (
            f"新版技能分 {skill:+.1f}% 未超过 persistence 基线，"
            "不满足技能分必须大于 0 的发布条件"
        )
    if previous is None:
        return None
    prev_skill = float(previous.get("cv_skill_pct", -999.0))
    if skill < prev_skill - PUBLISH_TOLERANCE_PCT:
        return (
            f"新版技能分 {skill:+.1f}% 较现版 "
            f"{previous['version']}（{prev_skill:+.1f}%）退化超过 "
            f"{PUBLISH_TOLERANCE_PCT} 个百分点，判定训练数据异常，自动回退不上岗"
        )
    return None
