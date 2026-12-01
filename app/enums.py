"""枚举：关系类型、来源、角色与访问面。"""

from __future__ import annotations

import enum


class RelationType(str, enum.Enum):
    COMPETITOR = "competitor"
    CONFLICT_OF_INTEREST = "conflict_of_interest"
    COOPERATED = "cooperated"


class RelationSource(str, enum.Enum):
    STAFF_MARKED = "staff_marked"
    DEAL_RECORD = "deal_record"
    IMPORT = "import"


class Role(str, enum.Enum):
    OPP_MANAGER = "opp_manager"
    OPS_SUPERVISOR = "ops_supervisor"
    EXECUTIVE = "executive"
    MEMBER_MANAGER = "member_manager"


READ_ALL_ROLES = frozenset({Role.OPP_MANAGER, Role.OPS_SUPERVISOR, Role.EXECUTIVE})


class Surface(str, enum.Enum):
    WORKBENCH = "workbench"
    MEMBER_PORTAL = "member_portal"
