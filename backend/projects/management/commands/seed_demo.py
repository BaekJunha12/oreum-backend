"""python manage.py seed_demo — 프론트 예시 화면과 같은 사람 · 원정대를 DB 에 넣어요.

프론트를 서버에 붙였을 때 바로 로그인해 볼 수 있게 하는 개발용 명령이에요. 여러 번 실행해도 한 벌만 생겨요.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from plans.services import sync_checkpoints
from projects.models import Project, ProjectRole
from projects.services import create_invitation, create_project, join_project, update_plan_settings
from workspaces.models import Workspace
from workspaces.services import create_workspace

PASSWORD = 'oreum-demo-1234'
# (이메일, 이름, 역할) — 프론트 main2/src/data 의 예시 사람들. 첫 사람이 리더예요.
PEOPLE = [
    ('hyeseung@example.com', '김혜승', 'design'),
    ('seoyeon@example.com', '박서연', 'design'),
    ('minjun@example.com', '이민준', 'front'),
    ('jiwoo@example.com', '최지우', 'front'),
    ('hayun@example.com', '정하윤', 'back'),
]
ROLES = [
    {'role_key': 'design', 'label': '디자인', 'headcount': 2},
    {'role_key': 'front', 'label': 'FE', 'headcount': 2},  # 최종 프론트의 기본 역할 이름 (디자인 · FE · BE)
    {'role_key': 'back', 'label': 'BE', 'headcount': 2},  # 한 자리는 비워 두고 초대 링크를 만들어 둬요
]
WORKSPACE, PROJECT = 'A11y Team', '캠퍼스 앱'
DEADLINE_DAYS = 14  # 마감 = 오늘부터 2주 뒤 18:00 (시연할 때 항상 "n일 남음"으로 보이게)
# 프론트 예시와 같은 루트 (베이스 캠프 다음 구간들). 예시 프로젝트는 이미 "출발함" 상태예요
ROUTE = ['로그인', '메인 피드', '마이페이지', '알림']


class Command(BaseCommand):
    help = '프론트 예시와 같은 사용자 · 팀 스페이스 · 원정대를 만들어요 (개발용)'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='DEBUG 가 꺼진 서버에서도 실행')

    @transaction.atomic
    def handle(self, *args, force=False, **options):
        if not settings.DEBUG and not force:
            raise CommandError('개발용 명령이에요. 배포 서버에서 정말 실행하려면 --force 를 붙여 주세요.')

        User = get_user_model()
        users = []
        for email, name, _ in PEOPLE:
            user = User.objects.filter(email=email).first() or User.objects.create_user(email, PASSWORD, name=name)
            users.append(user)

        leader = users[0]
        project = Project.objects.filter(name=PROJECT, workspace__name=WORKSPACE).first()
        if project:
            self.stdout.write(self.style.WARNING(f'이미 있어요: {WORKSPACE} / {PROJECT} (그대로 둠)'))
        else:
            workspace = Workspace.objects.filter(name=WORKSPACE, memberships__user=leader).first() or create_workspace(leader, WORKSPACE)
            deadline = (timezone.localtime() + timedelta(days=DEADLINE_DAYS)).replace(hour=18, minute=0, second=0, microsecond=0)
            project = create_project(leader, name=PROJECT, deadline_at=deadline, workspace=workspace, roles=ROLES, my_roles=[PEOPLE[0][2]])
            for user, (_, _, role_key) in zip(users[1:], PEOPLE[1:]):
                join_project(user, project, ProjectRole.objects.filter(project=project, role_key=role_key))
            sync_checkpoints(project, ROUTE)
            update_plan_settings(leader, project, started=True)
            back = ProjectRole.objects.get(project=project, role_key='back')
            invitation = create_invitation(leader, project, roles=[back])
            self.stdout.write(self.style.SUCCESS(f'만들었어요: {WORKSPACE} / {PROJECT} (마감 {deadline:%m/%d} 18:00, 루트 {len(ROUTE)}구간, 출발함)'))
            self.stdout.write(f'  백 자리 초대 토큰: {invitation.token}')

        self.stdout.write('\n로그인 (비밀번호는 모두 ' + PASSWORD + ')')
        for email, name, role_key in PEOPLE:
            self.stdout.write(f'  {email:<24} {name}  {role_key}')
