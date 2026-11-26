from sqlalchemy import select, text

from core.records import get, insert, need, update
from domain.pieces_model import pieces
from domain.promise_tickets_model import promise_tickets
from domain.seal_groups_model import (
    seal_differences, seal_epoch, seal_group_members, seal_groups, seal_suggestions)
from domain.seal_similarity import score_piece

# 与承诺票签发共用同一把业务锁，保证合组、判异、签票串行落账、按新状态复核。
GROUP_LOCK = 108813


def _lock(conn):
    conn.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': GROUP_LOCK})


def _ensure_epoch(conn):
    row = conn.execute(select(seal_epoch.c.epoch).where(seal_epoch.c.id == 1)).first()
    if row is None:
        conn.execute(seal_epoch.insert().values(id=1, epoch=0))
        return 0
    return row[0]


def _bump_epoch(conn):
    _ensure_epoch(conn)
    conn.execute(seal_epoch.update().where(seal_epoch.c.id == 1).values(epoch=seal_epoch.c.epoch + 1))
    return conn.execute(select(seal_epoch.c.epoch).where(seal_epoch.c.id == 1)).scalar_one()


def _group_map(conn, lock=False):
    """返回 piece -> (group_code, version)。"""
    query = select(seal_group_members.c.piece, seal_group_members.c.seal_group, seal_groups.c.version) \
        .select_from(seal_group_members.join(seal_groups, seal_groups.c.code == seal_group_members.c.seal_group))
    if lock:
        query = query.with_for_update()
    return {row.piece: (row.seal_group, row.version) for row in conn.execute(query)}


def _group_of(group_map, piece):
    return group_map.get(piece, (None, None))[0]


def _group_pieces(group_map, group_code):
    return sorted(piece for piece, (group, _) in group_map.items() if group == group_code)


def _active_ticket(conn, piece_codes):
    """一组饰件里的现行承诺票（同组共用一张）。"""
    if not piece_codes:
        return None
    rows = conn.execute(select(promise_tickets).where(
        promise_tickets.c.piece.in_(piece_codes), promise_tickets.c.state == '现行')).mappings().all()
    return next((dict(row) for row in rows), None)


def _difference_codes(conn):
    rows = conn.execute(select(seal_differences.c.left_piece, seal_differences.c.right_piece)).mappings().all()
    return {frozenset((row.left_piece, row.right_piece)) for row in rows}


def _invalidate_suggestions(conn, piece_codes, state, keep=None):
    """把涉及这些封签的待确认建议置为失效/终态。合组后旧建议一律不再有效。"""
    query = seal_suggestions.update().where(
        seal_suggestions.c.state == '待确认',
        (seal_suggestions.c.piece.in_(piece_codes)) | (seal_suggestions.c.other_piece.in_(piece_codes)))
    if keep:
        query = query.where(seal_suggestions.c.code != keep)
    conn.execute(query.values(state=state))


def recommend(conn, user, data):
    _lock(conn)
    epoch = _ensure_epoch(conn)
    target = get(conn, pieces, data.piece, lock=True)
    group_map = _group_map(conn, lock=True)
    target_group = _group_of(group_map, target['code'])
    # 目标所在组的全部成员：组内任一成员与候选判异，整组都应排除该候选。
    target_members = set(_group_pieces(group_map, target_group)) if target_group else {target['code']}
    blocked = _difference_codes(conn)
    candidates = [dict(row) for row in conn.execute(select(pieces).with_for_update()).mappings().all()]
    scored = []
    for other in candidates:
        if other['code'] in target_members:
            continue
        other_group = _group_of(group_map, other['code'])
        if target_group and other_group == target_group:
            continue
        if any(frozenset((member, other['code'])) in blocked for member in target_members):
            continue
        if data.other_piece and other['code'] != data.other_piece:
            continue
        score, reasons = score_piece(target, other)
        scored.append({'piece': target['code'], 'other_piece': other['code'],
                       'other_seal': other['seal'], 'score': score, 'reasons': reasons,
                       'other_group': other_group})
    scored.sort(key=lambda item: (-item['score'], item['other_piece']))
    return {'piece': target['code'], 'group': target_group, 'epoch': epoch,
            'recommendations': scored}


def _check_epoch(conn, expected):
    """后落账一方按新状态复核：建议生成后结构若已变化，代次对不上即退回。"""
    current = _ensure_epoch(conn)
    need(current == expected,
         f'封签组状态已变化（结构代次 {expected} → {current}），请按新组重算建议')


def _consume_suggestion(conn, data, state):
    if not data.suggestion:
        return
    row = conn.execute(select(seal_suggestions).where(seal_suggestions.c.code == data.suggestion)
                       .with_for_update()).mappings().first()
    need(row is not None, '引用的建议不存在')
    row = dict(row)
    pair = {row['piece'], row['other_piece']}
    need(pair == {data.left_piece, data.right_piece}, '建议对应的封签与本次操作不一致')
    need(row['state'] == '待确认', '该建议已失效，须按新组重算')
    conn.execute(seal_suggestions.update().where(seal_suggestions.c.code == data.suggestion).values(state=state))


def merge_groups(conn, user, data):
    _lock(conn)
    _check_epoch(conn, data.expected_epoch)
    left = get(conn, pieces, data.left_piece, lock=True)
    right = get(conn, pieces, data.right_piece, lock=True)
    group_map = _group_map(conn, lock=True)
    left_group, right_group = _group_of(group_map, data.left_piece), _group_of(group_map, data.right_piece)
    need(left_group != right_group or left_group is None, '两个封签已在同一组，无需重复合组')
    # 两组间存在任意一对已判异 → 退回。
    blocked = _difference_codes(conn)
    left_members = _group_pieces(group_map, left_group) if left_group else [data.left_piece]
    right_members = _group_pieces(group_map, right_group) if right_group else [data.right_piece]
    cross_different = next((pair for pair in blocked if pair & set(left_members) and pair & set(right_members)), None)
    if cross_different is not None:
        d0, d1 = sorted(cross_different)
        need(False, f'两组间已有判异结论（{d0} / {d1}），禁止合组')
    # 两组各有现行票 → 退回（同组只能共用一张现行票）。
    left_ticket = _active_ticket(conn, left_members)
    right_ticket = _active_ticket(conn, right_members)
    if left_ticket and right_ticket:
        need(False, f'两组各有现行票（{left_ticket["code"]} / {right_ticket["code"]}），须先修订或归档后再合组')

    if left_group is None and right_group is None:
        target_group = data.code
        insert(conn, seal_groups, code=target_group, version=1,
               note=f'{left["seal"]} 与 {right["seal"]} 合组')
        for piece in (data.left_piece, data.right_piece):
            conn.execute(seal_group_members.insert().values(piece=piece, seal_group=target_group))
    else:
        target_group = left_group or right_group
        donor = right_group if left_group else left_group
        standalone = data.right_piece if left_group else data.left_piece
        if donor is not None:
            # 组 + 组：整组并入目标组，删除空出来的旧组。
            conn.execute(seal_group_members.update().where(seal_group_members.c.seal_group == donor)
                         .values(seal_group=target_group))
            conn.execute(seal_groups.delete().where(seal_groups.c.code == donor))
        else:
            # 组 + 独立封签：把独立封签加入目标组。
            conn.execute(seal_group_members.insert().values(piece=standalone, seal_group=target_group))
        group = get(conn, seal_groups, target_group, lock=True)
        update(conn, seal_groups, target_group, version=group['version'] + 1,
               note=(group['note'] or '') + f'；并入 {donor or standalone}')
    _consume_suggestion(conn, data, '已合组')
    affected = sorted(set(left_members + right_members))
    # 旧建议失效，按新组重算。
    _invalidate_suggestions(conn, affected, '已失效')
    epoch = _bump_epoch(conn)
    final = get(conn, seal_groups, target_group)
    return {'group': target_group, 'version': final['version'], 'epoch': epoch,
            'members': _group_pieces(_group_map(conn), target_group),
            'shared_ticket': (_active_ticket(conn, affected) or {}).get('code')}


def mark_different(conn, user, data):
    _lock(conn)
    _check_epoch(conn, data.expected_epoch)
    get(conn, pieces, data.left_piece, lock=True)
    get(conn, pieces, data.right_piece, lock=True)
    group_map = _group_map(conn, lock=True)
    left_group, right_group = _group_of(group_map, data.left_piece), _group_of(group_map, data.right_piece)
    # 同组的两袋不能再判异。
    need(not (left_group and left_group == right_group),
         '同组两袋不能再判异；如需区分请先拆分（当前流程不支持拆组）')
    pair = frozenset((data.left_piece, data.right_piece))
    need(pair not in _difference_codes(conn), '这对封签已判为不同件，不能重复登记')
    output = insert(conn, seal_differences, code=data.code,
                    left_piece=data.left_piece, right_piece=data.right_piece)
    _consume_suggestion(conn, data, '已判异')
    _invalidate_suggestions(conn, [data.left_piece, data.right_piece], '已失效', keep=data.suggestion)
    output['epoch'] = _bump_epoch(conn)
    return output


def overview(conn, user=None):
    """台账视图：每个组的成员、共用现行票、版本，以及组间判异对。"""
    group_map = _group_map(conn)
    groups = {}
    for piece, (group_code, version) in group_map.items():
        bucket = groups.setdefault(group_code, {'group': group_code, 'version': version, 'members': []})
        bucket['members'].append(piece)
    for bucket in groups.values():
        bucket['members'].sort()
        ticket = _active_ticket(conn, bucket['members'])
        bucket['shared_ticket'] = ticket['code'] if ticket else None
    differences = [dict(row) for row in conn.execute(
        select(seal_differences).order_by(seal_differences.c.code)).mappings().all()]
    suggestions = [dict(row) for row in conn.execute(
        select(seal_suggestions).order_by(seal_suggestions.c.code)).mappings().all()]
    return {'epoch': _ensure_epoch(conn),
            'groups': sorted(groups.values(), key=lambda item: item['group']),
            'differences': differences, 'suggestions': suggestions}


def save_suggestion(conn, user, data):
    """把一次推荐落账为待确认建议，供班长在页面上直接合组/判异并做版本复核。"""
    _lock(conn)
    epoch = _ensure_epoch(conn)
    target = get(conn, pieces, data.piece, lock=True)
    other = get(conn, pieces, data.other_piece, lock=True)
    group_map = _group_map(conn, lock=True)
    target_group, other_group = _group_of(group_map, data.piece), _group_of(group_map, data.other_piece)
    need(not (target_group and target_group == other_group), '同组封签不需要建议')
    target_members = set(_group_pieces(group_map, target_group)) if target_group else {data.piece}
    blocked = _difference_codes(conn)
    need(not any(frozenset((member, data.other_piece)) in blocked for member in target_members),
         '这对封签所在组间已判异')
    score, reasons = score_piece(target, other)
    return insert(conn, seal_suggestions, code=data.code, piece=data.piece, other_piece=data.other_piece,
                  score=str(score), reasons='；'.join(reasons), piece_group=target_group,
                  other_group=other_group, epoch=epoch, state='待确认')
