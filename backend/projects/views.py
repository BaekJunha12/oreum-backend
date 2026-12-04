"""원정대 · 초대 API. 프론트에는 아직 화면이 없어서 모양은 임시예요 (화면이 생기면 맞춰요).

    GET  /api/projects                                   내 원정대 목록 (current: 지금 원정대)
    POST /api/projects                                   원정대 만들기 (만든 사람 = 리더)
    GET  /api/projects/<id>                              원정대 상세 (원정대원, 리더에게는 초대 대기 목록)
    DELETE /api/projects/<id>                            원정대 지우기 (리더)
    PUT  /api/projects/<id>/members/<member_id>/roles    원정대원 역할 바꾸기 (리더 · 본인)
    POST /api/projects/<id>/invitations                  초대 만들기 (리더)
    POST /api/projects/<id>/invitations/<inv_id>/revoke  초대 취소 (리더)
    GET  /api/invitations/<token>                        초대 미리보기 (로그인 전에도)
    POST /api/invitations/<token>/accept                 초대 받기
"""
from django.db import IntegrityError
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from workspaces.models import Workspace

from . import services
from .errors import Conflict, NotFound
from .models import Project, ProjectRole
from .payloads import invitation_payload, invitation_preview, member_payload, project_detail, project_summary


class RoleInput(serializers.Serializer):
    """프론트 PlanRole 과 같은 모양으로 받아요."""

    label = serializers.CharField(max_length=30)
    people = serializers.IntegerField(min_value=0, max_value=20, default=1)
    role = serializers.ChoiceField(choices=[k for k, _ in ProjectRole.ROLE_KEYS], required=False, allow_null=True)


class CreateProjectInput(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    deadlineAt = serializers.DateTimeField()
    scheduleUnit = serializers.ChoiceField(choices=[k for k, _ in Project.UNITS], default=Project.DAY)
    workspaceId = serializers.IntegerField(required=False)
    roles = RoleInput(many=True, required=False)
    myRoles = serializers.ListField(child=serializers.CharField(), required=False, default=list)

    def validate_roles(self, roles):
        labels = [r['label'] for r in roles]
        keys = [r['role'] for r in roles if r.get('role')]
        if len(set(labels)) != len(labels):
            raise serializers.ValidationError('역할 이름이 겹쳐요')
        if len(set(keys)) != len(keys):
            raise serializers.ValidationError('디자인 · 프론트 · 백은 한 번씩만 넣을 수 있어요')
        return roles


class InvitationInput(serializers.Serializer):
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    roleIds = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)


class Projects(APIView):
    def get(self, request):
        current = services.current_membership(request.user)
        rows = []
        for m in services.memberships_of(request.user):
            row = project_summary(m.project, m)
            row['current'] = current is not None and m.pk == current.pk
            rows.append(row)
        return Response(rows)

    def post(self, request):
        s = CreateProjectInput(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        workspace = None
        if 'workspaceId' in d:
            workspace = Workspace.objects.filter(pk=d['workspaceId']).first()
            if workspace is None:
                raise NotFound('팀 스페이스를 찾을 수 없어요')
        roles = None
        if 'roles' in d:
            roles = [{'role_key': r.get('role'), 'label': r['label'], 'headcount': r['people']} for r in d['roles']]
        project = services.create_project(
            request.user, name=d['name'], deadline_at=d['deadlineAt'], schedule_unit=d['scheduleUnit'],
            workspace=workspace, roles=roles, my_roles=d['myRoles'],
        )
        return Response(project_detail(project, request.user), status=status.HTTP_201_CREATED)


class ProjectDetail(APIView):
    def get(self, request, project_id):
        project, _ = services.project_for_member(request.user, project_id)
        return Response(project_detail(project, request.user))

    def delete(self, request, project_id):
        project, _ = services.project_for_member(request.user, project_id)
        services.delete_project(request.user, project)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberRolesInput(serializers.Serializer):
    # 역할 id — 'design' 같은 기본 역할 키 · 프론트가 만든 id('r1abc') · 서버 id('12') 모두 받아요
    roles = serializers.ListField(child=serializers.CharField(), allow_empty=True)


class MemberRoles(APIView):
    def put(self, request, project_id, member_id):
        project, _ = services.project_for_member(request.user, project_id)
        member = project.members.filter(pk=member_id).select_related('project', 'user').first()
        if member is None:
            raise NotFound('원정대원을 찾을 수 없어요', code='member_not_found')
        s = MemberRolesInput(data=request.data)
        s.is_valid(raise_exception=True)
        roles = []
        for ref in s.validated_data['roles']:
            role = services.find_role(project, ref)
            if role is None:
                raise NotFound('역할을 찾을 수 없어요', code='role_not_found')
            roles.append(role)
        services.set_member_roles(request.user, member, roles)
        return Response(member_payload(member))


class Invitations(APIView):
    def post(self, request, project_id):
        project, _ = services.project_for_member(request.user, project_id)
        s = InvitationInput(data=request.data)
        s.is_valid(raise_exception=True)
        role_ids = s.validated_data['roleIds']
        roles = list(ProjectRole.objects.filter(pk__in=role_ids))
        if len(roles) != len(set(role_ids)):
            raise NotFound('역할을 찾을 수 없어요', code='role_not_found')
        invitation = services.create_invitation(request.user, project, email=s.validated_data.get('email') or None, roles=roles)
        return Response(invitation_payload(invitation), status=status.HTTP_201_CREATED)


class RevokeInvitation(APIView):
    def post(self, request, project_id, invitation_id):
        project, _ = services.project_for_member(request.user, project_id)
        invitation = project.invitations.filter(pk=invitation_id).select_related('project', 'invited_by').first()
        if invitation is None:
            raise NotFound('초대를 찾을 수 없어요', code='invitation_not_found')
        return Response(invitation_payload(services.revoke_invitation(request.user, invitation)))


class InvitationByToken(APIView):
    permission_classes = [AllowAny]  # 초대 링크를 열면 로그인 전에도 어느 원정대인지 보여 줘요

    def get(self, request, token):
        return Response(invitation_preview(services.invitation_by_token(token)))


class AcceptInvitation(APIView):
    def post(self, request, token):
        try:
            member = services.accept_invitation(token, request.user)
        except IntegrityError:  # 같은 사람이 동시에 두 번 눌렀을 때
            raise Conflict('이미 처리된 초대예요', code='invitation_used')
        return Response({'project': project_summary(member.project, member), 'member': member_payload(member)})
