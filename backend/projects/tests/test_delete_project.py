"""DELETE /api/projects/<id> — 원정대 지우기 (리더만). 프론트 사이드바의 "원정 삭제"가 불러요."""
from django.test import TestCase

from handoffs.models import CardEvent, HandoffCard
from handoffs.tests.test_api import new_card
from notifications.models import Notification
from plans.models import Checkpoint
from projects.models import Project, ProjectInvitation, ProjectMember, ProjectRole
from projects.testing import add_to, api_as, make_project
from rooms.models import Room, RoomMessage


class DeleteProjectTests(TestCase):
    def setUp(self):
        self.old, self.leader = make_project(name='예전 원정대')
        self.project, _ = make_project(leader=self.leader, name='캠퍼스 앱')  # 나중에 만든 것 = 지금 원정대
        Checkpoint.objects.create(project=self.project, seq=1, name='로그인')
        self.front = add_to(self.project, 'front@example.com', 'front', name='front').user
        self.leader_api = api_as(self.leader)
        self.front_api = api_as(self.front)

    def fill_with_team_work(self):
        """카드(기록 · 알림) · 방 대화 · 초대까지 — 지울 때 같이 사라져야 하는 것들."""
        res = self.front_api.post('/api/requests', new_card(), format='json')
        self.assertEqual(res.status_code, 201, res.content)
        res = self.leader_api.post('/api/rooms/all/messages', {'id': 'm1', 'text': '안녕하세요', 'role': 'design'}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        res = self.leader_api.post(f'/api/projects/{self.project.pk}/invitations', {}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(Notification.objects.exists())

    def test_leader_deletes_the_project_and_everything_in_it(self):
        self.fill_with_team_work()
        res = self.leader_api.delete(f'/api/projects/{self.project.pk}')
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Project.objects.filter(pk=self.project.pk).exists())
        for model in (HandoffCard, CardEvent, Notification, RoomMessage, ProjectInvitation):
            self.assertFalse(model.objects.exists(), model.__name__)
        self.assertFalse(Room.objects.filter(project_id=self.project.pk).exists())
        self.assertFalse(ProjectRole.objects.filter(project_id=self.project.pk).exists())
        self.assertFalse(ProjectMember.objects.filter(project_id=self.project.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.old.pk).exists())  # 다른 원정대는 그대로

    def test_current_project_moves_to_the_one_left(self):
        self.leader_api.delete(f'/api/projects/{self.project.pk}')
        projects = self.leader_api.get('/api/projects').json()
        self.assertEqual([(p['id'], p['current']) for p in projects], [(str(self.old.pk), True)])

    def test_member_who_is_not_the_leader_cannot_delete(self):
        self.fill_with_team_work()
        res = self.front_api.delete(f'/api/projects/{self.project.pk}')
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()['code'], 'leader_only')
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertEqual(HandoffCard.objects.count(), 1)

    def test_someone_elses_or_unknown_project_is_404(self):
        self.assertEqual(self.front_api.delete(f'/api/projects/{self.old.pk}').status_code, 404)
        self.assertEqual(self.leader_api.delete('/api/projects/99999').status_code, 404)
        self.assertTrue(Project.objects.filter(pk=self.old.pk).exists())
