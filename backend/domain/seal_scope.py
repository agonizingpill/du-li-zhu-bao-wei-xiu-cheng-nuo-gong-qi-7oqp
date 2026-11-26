from sqlalchemy import select

from domain.seal_groups_model import seal_group_members


def sibling_pieces(conn, piece_code):
    """返回与该饰件同组合组的全部饰件编号（不含自身）；未合组返回空列表。"""
    row = conn.execute(select(seal_group_members.c.seal_group).where(
        seal_group_members.c.piece == piece_code)).first()
    if row is None:
        return []
    rows = conn.execute(select(seal_group_members.c.piece).where(
        seal_group_members.c.seal_group == row[0],
        seal_group_members.c.piece != piece_code)).all()
    return [item[0] for item in rows]
