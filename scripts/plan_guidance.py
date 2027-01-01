"""项目专项建议。提示只供复核，不进入校验结果或状态机。"""
import re

from guidance import Card, match

CARDS = (
    Card("清理边界", (("夹具", "临时数据", "测试数据"), ("清理", "删除", "回收")),
         "预置另一会话记录，清理后逐字段比对。"),
    Card("写入归属", (("回执", "待核对", "写入恢复", "重复提交"),),
         "丢弃响应并刷新，用他人同目标与历史记录排除误认，核对发包次数。"),
    Card("并发竞争", (("并发", "抢座", "锁等待", "旧值竞争"),),
         "验证目标阻塞关系或请求重叠，用独立连接核对终态。"),
    Card("统计口径", (("统计视图", "统计指标", "统计 SQL", "聚合查询", "学习时长", "利用率",
                     "v_room_capacity", "v_user_study_stats", "v_daily_room_stats"),),
         "手算空组、重复关联与跨日样本，从明细独立对账。"),
    Card("初始化兼容", (("init.sql", "触发器", "全新初始化", "生成器", "04_views.sql"),),
         "区分存量升级与空库导入，标明推算和实测。"),
    Card("跨源一致", (("余座", "分页", "多接口", "跨页同步", "跨页面", "旧响应"),),
         "构造总数不变但成员替换和旧响应晚到，逐项比对身份。"),
    Card("视口遮挡", (("移动端", "窄屏", "弹窗", "抽屉", "吸附栏", "响应式布局"),),
         "用短视口与长文案检查遮挡、点击命中和焦点归还。"),
)


def hints(fields, state):
    if not fields or state not in {"PLAN_REVIEW", "ACCEPTANCE"}:
        return []
    # 先保留目标相关的建议，避免例行清理步骤挤掉核心场景。
    def scope(*keys):
        body = "\n".join(fields.get(key, "") for key in keys)
        return re.sub(r"(?m)(?:^|[，。；,;]|^\d+\.)\s*(?:禁止|不涉及|不做|不修改|不新增)[^，。；,;\n]*", "\n", body)

    focus = scope("建设目标", "预期成果")
    hits = match(focus, CARDS)
    rest = tuple(card for card in CARDS if card not in hits)
    hits += match(focus + "\n" + scope("实施方案", "顺序步骤"), rest)
    if not hits:
        return []
    rows = [f"专项建议 · {card.name}  {card.probe}" for card in hits[:2]]
    if len(hits) > 2:
        rows[-1] += "  另查 " + "、".join(card.name for card in hits[2:])
    rows[-1] += "  见 docs/risk-guidance.md"
    return rows
