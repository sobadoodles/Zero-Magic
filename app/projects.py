"""Project labels and immutable, explicit deletion previews. Single-worker app."""
import hashlib
import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app import storage
from app.auth import require_user
from app.model_limit import reserve_model_call
from app.schemas import NonBlankText

router=APIRouter(prefix='/api/v1/projects', tags=['Projects'], dependencies=[Depends(require_user)])
COLORS={'indigo','blue','teal','green','amber','orange','pink','purple'}
PRIORITIES={'low','medium','high'}


def project_date(value):
    """Start/deadline accept an ISO date (or datetime); blank clears them.
    A malformed value is a 422 rather than a silently dropped field."""
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ValueError('Dates must use ISO format, such as 2026-12-12.')
    return value


class ProjectInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name: NonBlankText=Field(max_length=80)
    color: str='indigo'
    # Project overview metadata (Week 7): the bento cards show progress, a
    # deadline pill and a priority. All optional so existing projects keep
    # working; reads fill defaults for records saved before these fields.
    description: str=Field(default='', max_length=400)
    start_date: str|None=None
    due_date: str|None=None
    priority: str=Field(default='medium', pattern='^(low|medium|high)$')

    @field_validator('start_date','due_date', mode='before')
    @classmethod
    def _dates(cls, value):
        return project_date(value)

    @model_validator(mode='after')
    def _ordered_dates(self):
        if self.start_date and self.due_date and self.start_date > self.due_date:
            raise ValueError('The start date must be on or before the project deadline.')
        return self

class DeleteApproval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    approve: bool
    confirm_name: str=Field(max_length=80)


def validate_project(project_id, user=None):
    """Reference check for cards/briefs. With ``user``, a project on a board the
    caller cannot see is 404, so a cross-board project id cannot be linked."""
    if project_id is None:
        return
    if project_id not in storage.projects:
        raise HTTPException(404,'Project not found. Refresh and select an existing project.')
    if user is not None:
        from app.team_boards import ensure_record_access
        with storage.transaction() as db:
            ensure_record_access(db, storage.projects[project_id], user, "Project")


def project_for(ident, user=None):
    """Fetch a project; with ``user`` also enforce board membership (404, not 403)."""
    validate_project(str(ident))
    project = storage.projects[str(ident)]
    if user is not None:
        from app.team_boards import ensure_record_access
        with storage.transaction() as db:
            ensure_record_access(db, project, user, "Project")
    return project


def can_manage(project,user):
    if not user['is_admin'] and project['owner_id']!=user['id']:
        raise HTTPException(403,'Only the project creator or workspace owner can edit or delete it.')


def check_input(payload,exclude=None):
    if payload.color not in COLORS:
        raise HTTPException(422,'Choose one of the available project colors.')
    if any(p['id']!=exclude and p['name'].casefold()==payload.name.casefold() for p in storage.projects.values()):
        raise HTTPException(409,'A project with that name already exists. Choose a distinct name.')


def person_id(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def summary(project):
    """Project plus the derived facts the overview bento cards need: card
    progress, brief count and the distinct assignees (so the UI can stack
    avatars without a second request). Records saved before Week 7 carry no
    overview metadata; defaults are filled on read, never migrated in place."""
    cards=[c for c in storage.cards.values() if c.get('project_id')==project['id']]
    members={}
    for card in cards:
        ident=person_id((card.get('assignee') or {}).get('identifier'))
        person=storage.people.get(ident) if ident is not None else None
        if person and person['id'] not in members:
            members[person['id']]={'id':person['id'],'name':person['name'],
                                   'avatar_color':person.get('avatar_color','')}
    return {'description':'','start_date':None,'due_date':None,'priority':'medium',
            **project,
            'card_count':len(cards),
            'done_count':sum(c.get('stage')=='Done' for c in cards),
            'brief_count':sum(d.get('project_id')==project['id'] for d in storage.prds.values()),
            'member_preview':sorted(members.values(),key=lambda p:p['name'].casefold())[:5]}

@router.get('')
@storage.synchronized
def list_projects(user=Depends(require_user)):
    """Only the caller's current board's projects, matching the visible cards."""
    from app.team_boards import content_board_id, record_board_id
    with storage.transaction() as db:
        board_id = content_board_id(db, user)
        return [summary(p) for p in sorted(storage.projects.values(), key=lambda p: p['name'].casefold())
                if record_board_id(db, p) == board_id]

@router.post('',status_code=201)
@storage.synchronized
def create_project(payload:ProjectInput,user=Depends(require_user)):
    from app.team_boards import board_for_write
    check_input(payload)
    if len(storage.projects)>=100:raise HTTPException(409,'This local workspace supports up to 100 projects.')
    ident=str(uuid4());now=datetime.now(timezone.utc).isoformat()
    project={'id':ident,**payload.model_dump(),'owner_id':user['id'],'board_id':board_for_write(user),'created_at':now,'updated_at':now}
    storage.projects[ident]=project
    return summary(project)

@router.put('/{project_id}')
@storage.synchronized
def edit_project(project_id:UUID,payload:ProjectInput,user=Depends(require_user)):
    project=project_for(project_id,user);can_manage(project,user);check_input(payload,project['id'])
    project.update(payload.model_dump());project['updated_at']=datetime.now(timezone.utc).isoformat()
    return summary(project)


def deletion_snapshot(project_id):
    project=project_for(project_id)
    selected=[c for c in storage.cards.values() if c.get('project_id')==project_id]
    ids={c['id'] for c in selected}
    docs=[d for d in storage.prds.values() if d.get('project_id')==project_id]
    doc_ids={d['id'] for d in docs}
    blocked=[c['id'] for c in storage.cards.values() if c['id'] not in ids and (
        ids.intersection(c.get('depends_on',[])) or c.get('source_prd_id') in doc_ids)]
    if blocked:
        raise HTTPException(409,'Other-project or ungrouped cards reference this project. Resolve those links before deletion: '+', '.join(f'#{i}' for i in blocked))
    return {'project':deepcopy(project),'cards':deepcopy(selected),'briefs':deepcopy(docs),
            'comments':deepcopy([c for c in storage.comments.values() if c['card_id'] in ids])}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _refuse_foreign_cards(snapshot, user):
    """Project deletion must not be a side door to someone else's cards (BUG-8).

    The project owner may delete their own project, but a card created by another
    member is theirs: move it out first, or ask a board leader.
    """
    from app.services.card_access import can_destroy_card
    blocked = [c['id'] for c in snapshot['cards'] if not can_destroy_card(c, user)]
    if blocked:
        raise HTTPException(
            409, 'This project holds cards created by other members ('
                 + ', '.join(f'#{i}' for i in blocked[:10])
                 + '). Move them out, or ask a board leader, before deleting the project.')


def purge_proposals(card_ids,brief_ids,project_id,keep=None):
    for key,record in list(storage.proposals.items()):
        if key==keep:continue
        data=record.get('data',{});result=record.get('result') or {}
        related=(project_id is not None and data.get('project_id')==project_id) or data.get('prd',{}).get('id') in brief_ids
        related=related or any(c.get('id') in card_ids or c.get('source_prd_id') in brief_ids for c in result.get('cards',[]))
        related=related or any(c.get('id') in card_ids for c in data.get('cards',[]))
        related=related or any(a.get('card_id') in card_ids for a in data.get('assignments',[]))
        if related:del storage.proposals[key]

@router.post('/{project_id}/deletion-preview')
@storage.synchronized
def preview_deletion(project_id:UUID,user=Depends(require_user)):
    ident=str(project_id);project=project_for(ident,user);can_manage(project,user)
    snap=deletion_snapshot(ident);now=time.time()
    _refuse_foreign_cards(snap,user)
    for key,p in list(storage.proposals.items()):
        if p['expires']<now:del storage.proposals[key]
    if len(storage.proposals)>=200:raise HTTPException(429,'Too many pending previews. Try again later.')
    token=str(uuid4())
    data={'project_id':ident,'project':summary(project),
          'cards':[{'id':c['id'],'title':c['title']} for c in snap['cards']],
          'briefs':[{'id':d['id'],'title':d['title']} for d in snap['briefs']],
          'comment_count':len(snap['comments'])}
    storage.proposals[token]={'id':token,'kind':'delete_project','user_id':user['id'],'owner':'project-deletion',
        'status':'pending','expires':now+600,'data':data,'baseline':digest(snap),'result':None}
    return {'id':token,'expires_in_seconds':600,**data}

@router.post('/deletions/{token}/confirm')
@storage.synchronized
def confirm_deletion(token:UUID,payload:DeleteApproval,user=Depends(require_user)):
    record=storage.proposals.get(str(token))
    if not record or record.get('kind')!='delete_project' or record['user_id']!=user['id']:
        raise HTTPException(404,'Deletion preview not found for this account.')
    if not payload.approve or payload.confirm_name!=record['data']['project']['name']:
        raise HTTPException(422,'Type the exact project name and explicitly approve deletion.')
    if record['status']=='confirmed':return record['result']
    if record['status']!='pending':raise HTTPException(409,'This deletion preview is no longer pending.')
    if record['expires']<time.time():raise HTTPException(410,'Deletion preview expired. Review a fresh preview.')
    ident=record['data']['project_id'];can_manage(project_for(ident,user),user)
    snap=deletion_snapshot(ident)
    _refuse_foreign_cards(snap,user)
    if digest(snap)!=record['baseline']:raise HTTPException(409,'This project changed. Review a fresh deletion preview.')
    ids={c['id'] for c in snap['cards']};docs={d['id'] for d in snap['briefs']}
    for key in ids:del storage.cards[key]
    for key in docs:del storage.prds[key]
    for key,c in list(storage.comments.items()):
        if c['card_id'] in ids:del storage.comments[key]
    del storage.projects[ident]
    # Scoped skill overrides for a deleted project cannot outlive the project.
    with storage.transaction() as db:
        db.execute("DELETE FROM member_profiles WHERE scope='project' AND scope_id=?", (ident,))
    purge_proposals(ids,docs,ident,keep=record['id'])
    result={'status':'deleted','project_id':ident,'deleted_card_ids':sorted(ids),'deleted_brief_ids':sorted(docs),
            'deleted_comments':len(snap['comments']),'message':f'Deleted project {snap["project"]["name"]}, {len(ids)} cards, {len(docs)} briefs and {len(snap["comments"])} comments.'}
    # Keep an idempotent receipt, not deleted task/document text.
    record['data']={'project_id':ident,'project':{'name':snap['project']['name']}}
    record['status']='confirmed';record['result']=result
    return result

@router.post('/deletions/{token}/cancel')
@storage.synchronized
def cancel_deletion(token:UUID,user=Depends(require_user)):
    record=storage.proposals.get(str(token))
    if not record or record.get('kind')!='delete_project' or record['user_id']!=user['id']:
        raise HTTPException(404,'Deletion preview not found for this account.')
    if record['status']=='confirmed':raise HTTPException(409,'Deletion already completed; cancellation is not an undo.')
    del storage.proposals[str(token)]
    return {'status':'cancelled'}


class ProjectAskInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question: NonBlankText=Field(max_length=2000)
    mode: str=Field(default='keyword', pattern='^(keyword|semantic)$')
    limit: int=Field(default=5, ge=1, le=8, strict=True)


@router.post('/{project_id}/ask')
def ask_project(project_id:UUID, payload:ProjectAskInput, user=Depends(require_user)):
    """Alias of /api/v1/boards/{id}/ask (a board is a project here): the same strict
    grounded answer contract from knowledge.perform_ask, scoped to this project's
    ready documents plus workspace-wide ones. Unknown project -> 404; provider failure
    -> 503; never a guess. Charged to the caller's per-minute model budget."""
    ident = project_for(str(project_id),user)['id']
    reserve_model_call(user["id"], "projects/ask")
    from app import knowledge
    return {'question':payload.question, 'project':{'id':ident,'name':storage.projects[ident]['name']},
            'mode':payload.mode, **knowledge.perform_ask(payload.question, ident, payload.mode, payload.limit)}


@router.get('/{project_id}/activity')
def project_activity(project_id:UUID, limit:int=Query(default=60, ge=1, le=200), user=Depends(require_user)):
    """Append-only activity stream for one project: created / moved /
    commented / assigned / unassigned, newest first. History begins the day
    card_events shipped — earlier work is honestly absent, not reconstructed."""
    ident = project_for(str(project_id),user)['id']
    with storage.lock, storage.connection() as db:
        rows = db.execute(
            "SELECT id, card_id, kind, actor_user_id, actor_name, text, created_at FROM card_events "
            "WHERE project_id=? ORDER BY created_at DESC, id DESC LIMIT ?", (ident, limit)).fetchall()
    return {"project": {"id": ident, "name": storage.projects[ident]["name"]},
            "events": [dict(row) for row in rows]}
