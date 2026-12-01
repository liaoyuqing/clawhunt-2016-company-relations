"""企业关系表与标注接口（工单 2016）。

模块划分：
    pairing        无序对归一
    visibility     可见性分档与数据范围
    services       标注/查询/软删的业务实现
    events         商机成交结项事件处理（按 deal_id 幂等）
    audit          审计快照与落库
"""

__version__ = "1.0.0"
