from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, Table

from core.db import metadata


# 合组的组头：一个组共用一张现行承诺票。首次合组时才建行。
seal_groups = Table('seal_groups', metadata,
    Column('code', String(64), primary_key=True),
    Column('version', Integer, nullable=False, server_default='1'),
    Column('note', String(160), nullable=True),
    CheckConstraint('version >= 1'),
)


# 全局结构代次：任何合组/判异落账后 +1，建议据此做乐观并发复核。
seal_epoch = Table('seal_epoch', metadata,
    Column('id', Integer, primary_key=True, autoincrement=True),
    Column('epoch', Integer, nullable=False, server_default='0'),
    CheckConstraint('id = 1'),
)


# 组内成员：每个封签（饰件）至多属于一个组；未合过组的饰件不在此表。
seal_group_members = Table('seal_group_members', metadata,
    Column('piece', String(64), ForeignKey('pieces.code'), primary_key=True),
    Column('seal_group', String(64), ForeignKey('seal_groups.code'), nullable=False, index=True),
)


# 判异台账：仅记录跨组（或未合组）两封签之间的“不同件”结论。
seal_differences = Table('seal_differences', metadata,
    Column('code', String(64), primary_key=True),
    Column('left_piece', String(64), ForeignKey('pieces.code'), nullable=False),
    Column('right_piece', String(64), ForeignKey('pieces.code'), nullable=False),
    CheckConstraint('left_piece <> right_piece'),
)


# 合组建议：合组或判异使组结构变化后，旧建议置失效，须按新组重算。
seal_suggestions = Table('seal_suggestions', metadata,
    Column('code', String(64), primary_key=True),
    Column('piece', String(64), ForeignKey('pieces.code'), nullable=False, index=True),
    Column('other_piece', String(64), ForeignKey('pieces.code'), nullable=False),
    Column('score', String(16), nullable=False),
    Column('reasons', String(400), nullable=False),
    # 建议生成时双方各自所在的组（无组为 NULL），以及全局结构代次，用于并发复核。
    Column('piece_group', String(64), ForeignKey('seal_groups.code'), nullable=True),
    Column('other_group', String(64), ForeignKey('seal_groups.code'), nullable=True),
    Column('epoch', Integer, nullable=False),
    Column('state', String(16), nullable=False, server_default='待确认'),
    CheckConstraint("state in ('待确认','已失效','已合组','已判异')"),
    CheckConstraint('piece <> other_piece'),
)
