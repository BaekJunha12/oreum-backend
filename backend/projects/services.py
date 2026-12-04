"""원정대 규칙. 다른 앱(기획안 · 카드 · 방 · 알림)도 원정대 표를 직접 고치지 말고 이 함수들을 불러요.

자주 쓸 것
    current_project(user)          지금 원정대 (프론트가 원정대 id 를 보내지 않아서 서버가 정함)
    membership(user, project)      원정대원 행 (없으면 None)
    role_keys(member)              맡은 기본 역할 ['design', ...]
    create_project(user, ...)      원정대 만들기 (만든 사람 = 리더)
    set_member_roles(user, member, roles)   원정대원 역할 바꾸기 (리더 · 본인)
    delete_project(user, project)  원정대 지우기 (리더)
    update_plan_settings(user, project, ...)   마감 · 일정 단위 · 역할 목록 · 루트 표시 고치기 (리더)
    find_role(project, ref)        프론트가 보낸 역할 id('design' · 'r1abc' · '12') → 역할
    role_ref(role)                 프론트로 내보낼 역할 id (기본 역할은 'design', 추가한 역할은 프론트가 만든 id)
"""
from django.db import transaction
from django.db.models import ProtectedError, RestrictedError
from django.utils import timezone

from workspaces.services import add_member, is_member, personal_workspace

from .errors import Conflict, Forbidden, Gone, NotFound, ProjectError
from .models import InvitationRole, Project, ProjectInvitation, ProjectMember, ProjectMemberRole, ProjectRole

KEEP = object()  # update_plan_settings 에서 "그대로 둠" (None 은 "비움" 이라 따로 둬요)

DEFAULT_ROLES = [
    {'role_key': ProjectRole.DESIGN, 'label': '디자인', 'headcount': 1},
    {'role_key': ProjectRole.FRONT, 'label': '프론트', 'headcount': 1},
    {'role_key': ProjectRole.BACK, 'label': '백', 'headcount': 1},
]


# ───────── 읽기 ─────────

def memberships_of(user):
    """내 원정대원 행들. 가장 최근에 들어간 것부터."""
    return ProjectMember.objects.filter(user=user).select_related('project').order_by('-joined_at', '-id')


def current_membership(user):
    """지금 원정대의 내 원정대원 행.

    프론트(main2)는 GET /plan · /requests 처럼 원정대 id 없이 불러요. 그래서 서버가
    "가장 최근에 들어간 원정대"를 지금 원정대로 봐요. 원정대 고르기 화면이 생기면 여기만 바꾸면 돼요.
    """
    return memberships_of(user).first()


def current_project(user):
    m = current_membership(user)
    return m.project if m else None


def membership(user, project):
    return ProjectMember.objects.filter(user=user, project=project).first()


def is_leader(user, project):
    return ProjectMember.objects.filter(user=user, project=project, is_leader=True).exists()


def roles_of(member):
    """원정대원이 맡은 역할 (보여 줄 순서대로)."""
    return ProjectRole.objects.filter(member_links__member=member).order_by('sort_order', 'id')


def role_keys(member):
    """맡은 기본 역할 키만 ['design', 'front'] (직접 추가한 역할은 빠짐)."""
    return [r.role_key for r in roles_of(member) if r.role_key]


def primary_role_key(user):
    """로그인 응답의 user.role — 지금 원정대에서 맡은 첫 기본 역할. 없으면 None."""
    m = current_membership(user)
    keys = role_keys(m) if m else []
    return keys[0] if keys else None


BASE_ROLE_KEYS = {k for k, _ in ProjectRole.ROLE_KEYS}


def role_ref(role):
    """프론트가 역할을 가리키는 id — 기본 역할은 'design' · 'front' · 'back', 추가한 역할은 프론트가 만든 id(없으면 서버 id)."""
    return role.role_key or role.client_key or str(role.pk)


def find_role(project, ref):
    """프론트가 보낸 역할 id → 이 원정대의 역할 (없으면 None). 'design' 같은 키 · 프론트 id · 서버 id 모두 받아요."""
    ref = str(ref or '').strip()
    if not ref:
        return None
    roles = ProjectRole.objects.filter(project=project)
    if ref in BASE_ROLE_KEYS:
        return roles.filter(role_key=ref).first()
    return roles.filter(client_key=ref).first() or (roles.filter(pk=int(ref)).first() if ref.isdigit() else None)


def roles_by_ref(project):
    """{ 프론트 역할 id: 역할 } — 카드처럼 한 번에 여러 역할을 찾을 때. 서버 id 로 와도 찾게 같이 넣어요."""
    out = {}
    for role in ProjectRole.objects.filter(project=project):
        out[str(role.pk)] = role
        out[role_ref(role)] = role
    return out


def _client_key(value):
    """프론트가 방금 만든 역할 id('r1abc')만 기억해요. 기본 역할 키 · 서버 id(숫자) · 빈 값은 아니에요."""
    value = str(value or '').strip()
    if not value or value.isdigit() or value in BASE_ROLE_KEYS or len(value) > 64:
        return None
    return value


def project_for_member(user, project_id):
    """원정대원만 볼 수 있어요. 남의 원정대는 있는지도 알려 주지 않고 404."""
    m = ProjectMember.objects.filter(user=user, project_id=project_id).select_related('project').first()
    if m is None:
        raise NotFound('원정대를 찾을 수 없어요')
    return m.project, m


# ───────── 만들기 · 참여 ─────────

def _check_roles_belong(project, roles):
    if any(r.project_id != project.pk for r in roles):
        raise Conflict('다른 원정대의 역할이에요', code='role_not_in_project')


def assign_roles(member, roles):
    """원정대원에게 역할을 더해요 (이미 맡은 역할은 그대로)."""
    _check_roles_belong(member.project, roles)
    have = set(ProjectMemberRole.objects.filter(member=member).values_list('role_id', flat=True))
    ProjectMemberRole.objects.bulk_create([ProjectMemberRole(member=member, role=r) for r in roles if r.pk not in have])


@transaction.atomic
def create_project(user, *, name, deadline_at, workspace=None, schedule_unit=Project.DAY, roles=None, my_roles=()):
    """원정대 만들기. 만든 사람이 리더가 돼요.

    roles     [{'role_key': 'design' | None, 'label': '디자인', 'headcount': 2}, ...] — 없으면 디자인 · 프론트 · 백 1명씩
    my_roles  리더가 맡을 역할의 label 또는 role_key ['design', '기획']
    workspace 없으면 내 첫 팀 스페이스 (하나도 없으면 새로 만듦)
    """
    workspace = workspace or personal_workspace(user)
    if not is_member(user, workspace):
        raise Forbidden('이 팀 스페이스의 멤버가 아니에요')

    project = Project.objects.create(workspace=workspace, name=name, deadline_at=deadline_at, schedule_unit=schedule_unit, created_by=user)
    made = [
        ProjectRole.objects.create(
            project=project, role_key=r.get('role_key'), client_key=_client_key(r.get('id')),
            label=r['label'], headcount=r.get('headcount', 1), sort_order=i,
        )
        for i, r in enumerate(roles if roles is not None else DEFAULT_ROLES)
    ]
    leader = ProjectMember.objects.create(project=project, user=user, is_leader=True)
    wanted = set(my_roles)
    assign_roles(leader, [r for r in made if r.label in wanted or (r.role_key and r.role_key in wanted)])
    return project


@transaction.atomic
def join_project(user, project, roles=()):
    """원정대에 들어가요 (팀 스페이스 멤버도 같이). 이미 원정대원이면 역할만 더해요."""
    add_member(project.workspace, user)
    member, _ = ProjectMember.objects.get_or_create(project=project, user=user)
    assign_roles(member, list(roles))
    return member


@transaction.atomic
def set_member_roles(user, member, roles):
    """원정대원이 맡은 역할을 통째로 바꿔요. 리더는 누구 것이든, 원정대원은 자기 것만.
    이미 만든 원정대에서 역할 없이 들어온 리더(myRoles 를 안 보냈을 때)도 여기서 역할을 정해요."""
    project = member.project
    if member.user_id != user.pk:
        _require_leader(user, project)
    _check_roles_belong(project, roles)
    ProjectMemberRole.objects.filter(member=member).delete()
    ProjectMemberRole.objects.bulk_create([ProjectMemberRole(member=member, role=r) for r in dict.fromkeys(roles)])
    return member


@transaction.atomic
def delete_project(user, project):
    """원정대를 통째로 지워요 (리더만). 일정 · 역할 · 원정대원 · 초대 · 방 · 기획안이 같이 지워져요.
    넘겨주기 카드는 역할을 PROTECT 로 잡고 있어서 먼저 지워요 (카드 기록 · 알림도 같이).
    지운 뒤 '지금 원정대'는 남은 원정대 중 가장 최근에 들어간 것으로 바뀌어요 (current_membership)."""
    _require_leader(user, project)
    project.handoff_cards.all().delete()
    project.delete()


# ───────── 일정 · 역할 고치기 (A-10, 시작하기 화면의 PUT /plan 이 불러요) ─────────

@transaction.atomic
def update_plan_settings(user, project, *, deadline_at=None, schedule_unit=None, roles=None, route_source_signature=KEEP, started=None):
    """시작하기에서 정한 값 고치기 (리더만). 0.5초마다 통째로 다시 불러도 바뀐 것만 저장해요.

    deadline_at · schedule_unit · roles 는 None 이면 그대로. route_source_signature 는 안 주면 그대로, None 이면 비움.
    started 는 "이 루트로 출발하기"를 눌렀는지 (True → 출발함 climbing, False → 루트 만드는 중 planning, None → 그대로).
    roles 는 화면 순서의 전체 목록이에요. 목록에 없는 역할은 지우고(맡던 원정대원 · 초대의 연결도 같이),
    각 칸은 [{'id': '12' | 'design' | 'r1ab', 'role_key': 'design' | None, 'label': '디자인', 'headcount': 2}] 모양.
    """
    _require_leader(user, project)
    project = Project.objects.select_for_update().get(pk=project.pk)

    wanted = {'deadline_at': deadline_at, 'schedule_unit': schedule_unit}
    changes = {field: value for field, value in wanted.items() if value is not None and getattr(project, field) != value}
    if route_source_signature is not KEEP and project.route_source_signature != route_source_signature:
        changes['route_source_signature'] = route_source_signature
    if started is True and project.status == Project.PLANNING:
        changes.update(status=Project.CLIMBING, started_at=timezone.now())
    elif started is False and project.status == Project.CLIMBING:
        changes.update(status=Project.PLANNING, started_at=None)
    if changes:
        for field, value in changes.items():
            setattr(project, field, value)
        project.save(update_fields=[*changes, 'updated_at'])

    if roles is not None:
        _sync_roles(project, roles)
    return project


def _match_roles(existing, wanted):
    """화면 목록의 각 칸이 어느 역할인지 → (칸마다 역할 또는 None, 목록에서 빠진 역할들).

    프론트는 저장 응답의 id 를 받아 쓰지 않아서 임시 id('design', 'r1ab')가 계속 올 수 있어요.
    그래서 서버 id · 프론트가 만든 id → 기본 역할 키 → 이름 순서로 맞춰요 (앞 규칙으로 모두 맞춘 뒤에 다음 규칙).
    """
    free = {r.pk: r for r in existing}
    matched = [None] * len(wanted)
    rules = (
        lambda item, r: str(item.get('id') or '') in (str(r.pk), r.client_key or str(r.pk)),
        lambda item, r: bool(item.get('role_key')) and r.role_key == item.get('role_key'),
        lambda item, r: r.label == item['label'],
    )
    for same in rules:
        for i, item in enumerate(wanted):
            if matched[i] is None:
                found = next((r for r in free.values() if same(item, r)), None)
                if found:
                    matched[i] = free.pop(found.pk)
    return matched, list(free.values())


def _sync_roles(project, wanted):
    labels = [item['label'].casefold() for item in wanted]  # MySQL UNIQUE ignores case
    keys = [item['role_key'] for item in wanted if item.get('role_key')]
    if len(set(labels)) != len(labels) or len(set(keys)) != len(keys):
        raise ProjectError('역할 이름이 겹쳐요', code='duplicate_role')

    matched, gone = _match_roles(list(project.roles.all()), wanted)
    if gone:
        try:
            ProjectRole.objects.filter(pk__in=[r.pk for r in gone]).delete()
        except (ProtectedError, RestrictedError):  # 인계 카드(handoff_cards) · 구간 할 일(checkpoint_tasks)이 이 역할을 가리켜요
            raise Conflict('할 일이나 인계 카드가 있는 역할은 지울 수 없어요', code='role_in_use')

    # 이름 · 기본 역할이 바뀌는 칸은 잠깐 비켜 둬요 (서로 이름을 바꿔도 UNIQUE 에 안 걸리게)
    for role, item in zip(matched, wanted):
        if role and (role.label, role.role_key) != (item['label'], item.get('role_key') or None):
            ProjectRole.objects.filter(pk=role.pk).update(label=f'\x01{role.pk}', role_key=None)
    for order, (role, item) in enumerate(zip(matched, wanted)):
        values = {'label': item['label'], 'role_key': item.get('role_key') or None, 'headcount': item.get('headcount', 1), 'sort_order': order}
        key = None if values['role_key'] else _client_key(item.get('id'))  # 추가한 역할만 프론트 id 를 기억해요
        if role is None:
            ProjectRole.objects.create(project=project, client_key=key, **values)
            continue
        if key and not role.client_key:
            values['client_key'] = key
        if any(getattr(role, field) != value for field, value in values.items()):
            ProjectRole.objects.filter(pk=role.pk).update(**values)


# ───────── 초대 ─────────

def _require_leader(user, project):
    if not is_leader(user, project):
        raise Forbidden('리더만 할 수 있어요', code='leader_only')


@transaction.atomic
def create_invitation(inviter, project, *, email=None, roles=()):
    """초대 만들기 (리더만). email 이 있으면 그 이메일로 로그인한 사람만, 없으면 링크를 가진 누구나 받을 수 있어요."""
    _require_leader(inviter, project)
    roles = list(roles)
    _check_roles_belong(project, roles)
    email = email.lower() if email else None
    if email and ProjectMember.objects.filter(project=project, user__email=email).exists():
        raise Conflict('이미 원정대에 있는 사람이에요', code='already_member')

    invitation = ProjectInvitation.objects.create(project=project, email=email, invited_by=inviter)
    InvitationRole.objects.bulk_create([InvitationRole(invitation=invitation, role=r) for r in roles])
    return invitation


def refresh_status(invitation):
    """기한이 지난 '초대 대기'는 '만료됨'으로 바꿔 둬요 (따로 도는 작업 없이 읽을 때 정리)."""
    if invitation.status == ProjectInvitation.PENDING and invitation.expires_at <= timezone.now():
        invitation.status = ProjectInvitation.EXPIRED
        invitation.save(update_fields=['status'])
    return invitation


def invitation_by_token(token):
    invitation = ProjectInvitation.objects.select_related('project', 'invited_by').filter(token=token).first()
    if invitation is None:
        raise NotFound('초대를 찾을 수 없어요', code='invitation_not_found')
    return refresh_status(invitation)


def invitation_roles(invitation):
    return ProjectRole.objects.filter(pk__in=InvitationRole.objects.filter(invitation=invitation).values('role_id')).order_by('sort_order', 'id')


def accept_invitation(token, user):
    """초대 받기 → 원정대원이 되고 초대에 적힌 역할을 맡아요. 같은 사람이 다시 눌러도 괜찮아요."""
    # 만료 표시는 먼저 저장해 둬요 (아래에서 오류가 나도 되돌려지지 않게)
    found = invitation_by_token(token)
    with transaction.atomic():
        # 두 사람이 동시에 같은 초대를 눌러도 한 명만 받도록 이 행을 잠가요
        invitation = refresh_status(ProjectInvitation.objects.select_for_update().get(pk=found.pk))
        return _accept_locked(invitation, user)


def _accept_locked(invitation, user):
    if invitation.status == ProjectInvitation.ACCEPTED:
        if invitation.accepted_by_id == user.pk:
            return membership(user, invitation.project)  # 두 번 눌러도 같은 결과
        raise Conflict('이미 사용된 초대예요', code='invitation_used')
    if invitation.status == ProjectInvitation.REVOKED:
        raise Gone('취소된 초대예요', code='invitation_revoked')
    if invitation.status == ProjectInvitation.EXPIRED:
        raise Gone('초대가 만료됐어요. 리더에게 다시 요청해 주세요', code='invitation_expired')
    if invitation.email and invitation.email != user.email:
        raise Forbidden(f'이 초대는 {invitation.email} 계정으로 로그인해야 받을 수 있어요', code='invitation_other_email')
    if membership(user, invitation.project):
        raise Conflict('이미 이 원정대에 있어요', code='already_member')  # 초대를 쓰지 않고 남겨 둠

    member = join_project(user, invitation.project, invitation_roles(invitation))
    # 초대 하나 = 한 사람 (ERD 의 accepted_by 가 한 칸). 링크 초대도 한 번 쓰면 끝나요.
    invitation.status = ProjectInvitation.ACCEPTED
    invitation.accepted_by = user
    invitation.save(update_fields=['status', 'accepted_by'])
    return member


@transaction.atomic
def revoke_invitation(user, invitation):
    _require_leader(user, invitation.project)
    if invitation.status != ProjectInvitation.PENDING:
        raise Conflict('초대 대기 중인 초대만 취소할 수 있어요', code='invitation_not_pending')
    invitation.status = ProjectInvitation.REVOKED
    invitation.save(update_fields=['status'])
    return invitation
