from fastapi import APIRouter, Depends

from core.auth import actor, allow
from core.audit import record
from core.db import transaction
from domain import seal_groups_service as service
from domain.seal_groups_schemas import MarkDifferent, MergeGroups, Recommend, SaveSuggestion

router = APIRouter()


@router.get('/seal_groups')
def overview(user=Depends(actor)):
    with transaction() as conn:
        return service.overview(conn, user)


@router.post('/seal_groups/recommend')
def recommend(data: Recommend, user=Depends(actor)):
    allow(user, ('operator', 'reviewer', 'viewer'))
    with transaction() as conn:
        output = service.recommend(conn, user, data)
        record(conn, user, 'seal_groups.recommend')
        return output


@router.post('/seal_groups/save-suggestion')
def save_suggestion(data: SaveSuggestion, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.save_suggestion(conn, user, data)
        record(conn, user, 'seal_groups.save_suggestion')
        return output


@router.post('/seal_groups/merge-groups')
def merge_groups(data: MergeGroups, user=Depends(actor)):
    # 合组由班长（复核员）确认。
    allow(user, ('reviewer',))
    with transaction() as conn:
        output = service.merge_groups(conn, user, data)
        record(conn, user, 'seal_groups.merge_groups')
        return output


@router.post('/seal_groups/mark-different')
def mark_different(data: MarkDifferent, user=Depends(actor)):
    allow(user, ('reviewer',))
    with transaction() as conn:
        output = service.mark_different(conn, user, data)
        record(conn, user, 'seal_groups.mark_different')
        return output
