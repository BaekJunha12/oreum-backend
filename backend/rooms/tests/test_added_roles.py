"""최종 프론트: 직접 추가한 역할도 자기 방(/rooms/<역할 id>)이 있어요."""
from django.test import TestCase

from projects.services import update_plan_settings
from projects.testing import add_to, api_as, make_project
from rooms.models import Room

ROLES = [
    {'id': 'design', 'role_key': 'design', 'label': '디자인', 'headcount': 1},
    {'id': 'front', 'role_key': 'front', 'label': 'FE', 'headcount': 1},
    {'id': 'back', 'role_key': 'back', 'label': 'BE', 'headcount': 1},
    {'id': 'r1abc', 'label': '기획', 'headcount': 1},
]


def msg(i, role):
    return {'id': i, 'room': 'r1abc', 'author': '누구든', 'role': role, 'text': '기획 공유', 'time': '11:00', 'ts': 1763431200000}


class AddedRoleRoomTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()
        update_plan_settings(self.leader, self.project, roles=ROLES)
        role = self.project.roles.get(client_key='r1abc')
        self.planner = add_to(self.project, 'pm@example.com', name='기획자').user
        self.planner.project_memberships.get().role_links.create(role=role)

    def test_added_role_has_its_own_room(self):
        res = api_as(self.planner).post('/api/rooms/r1abc/messages', msg('m1', 'r1abc'), format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((res.json()['room'], res.json()['role']), ('r1abc', 'r1abc'))
        self.assertEqual(Room.objects.get(role__client_key='r1abc').name, '기획 방')
        self.assertEqual([m['id'] for m in api_as(self.leader).get('/api/rooms/r1abc/messages').json()], ['m1'])  # 다른 역할도 읽기

    def test_other_roles_can_only_read(self):
        res = api_as(self.leader).post('/api/rooms/r1abc/messages', msg('m2', 'design'), format='json')
        self.assertEqual(res.json()['code'], 'room_read_only')

    def test_unknown_room_is_404(self):
        res = api_as(self.leader).get('/api/rooms/r-nope/messages')
        self.assertEqual((res.status_code, res.json()['code']), (404, 'room_not_found'))
