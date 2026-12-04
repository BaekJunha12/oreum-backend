"""최종 프론트: 시작하기에서 직접 추가한 역할(기획 · QA)도 카드를 주고받아요. 역할은 프론트가 만든 id('r1abc')로 와요."""
from handoffs.models import HandoffCard
from handoffs.tests.test_api import Base, new_card
from notifications.models import Notification
from projects.services import update_plan_settings
from projects.testing import add_to, api_as

ROLES = [
    {'id': 'design', 'role_key': 'design', 'label': '디자인', 'headcount': 1},
    {'id': 'front', 'role_key': 'front', 'label': 'FE', 'headcount': 1},
    {'id': 'back', 'role_key': 'back', 'label': 'BE', 'headcount': 1},
    {'id': 'r1abc', 'label': '기획', 'headcount': 1},
]


class AddedRoleCardTests(Base):
    def setUp(self):
        super().setUp()
        update_plan_settings(self.leader, self.project, roles=ROLES)  # 리더가 시작하기에서 '기획' 추가
        self.planner = add_to(self.project, 'pm@example.com', name='기획자').user
        self.planner_role = self.project.roles.get(client_key='r1abc')
        self.planner.project_memberships.get().role_links.create(role=self.planner_role)

    def test_card_to_an_added_role_keeps_its_id(self):
        card = self.create(fromRole='r1abc', toRole='front', maker='기획 담당')
        self.assertEqual((card['fromRole'], card['toRole']), ('r1abc', 'front'))
        self.assertEqual(HandoffCard.objects.get().from_role, self.planner_role)
        self.assertEqual(api_as(self.planner).get('/api/requests').json()[0]['fromRole'], 'r1abc')

    def test_card_with_the_server_id_of_the_role_works_too(self):
        card = self.create(fromRole=str(self.planner_role.pk), toRole='front')
        self.assertEqual(card['fromRole'], 'r1abc')  # 내보낼 땐 프론트 id 로

    def test_unknown_role_is_404(self):
        res = self.front_api.post('/api/requests', new_card(fromRole='r-nope'), format='json')
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()['code'], 'role_not_found')

    def test_notification_carries_the_added_role_id(self):
        self.create(fromRole='r1abc', toRole='front')
        n = Notification.objects.filter(user=self.planner).first()
        body = api_as(self.planner).get('/api/notifications').json()
        self.assertIsNotNone(n)
        self.assertEqual({(x['fromRole'], x['toRole']) for x in body}, {('front', 'r1abc')})
