import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from plans.services import leader_roles
from projects.services import current_membership, role_keys, roles_of
from projects.testing import api_as, make_user


def route_body(roles):
    return {'deadline': {'date': '2026-12-03', 'time': '18:00', 'unit': 'day'}, 'roles': roles, 'source': {'type': 'text', 'text': '로그인과 피드'}}


class NewProjectLeaderRoleTests(TestCase):
    """B 가 원정대를 만들어 주면 리더에게 역할이 있어야 역할 방에 말할 수 있어요."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(MEDIA_ROOT=tmp.name)
        override.enable()
        self.addCleanup(override.disable)
        self.user = make_user('new@example.com', '새 사용자')
        self.client = api_as(self.user)

    def labels(self):
        return [r.label for r in roles_of(current_membership(self.user))]

    def test_upload_gives_the_leader_design(self):
        res = self.client.post('/api/files/plan', {'file': SimpleUploadedFile('기획안.md', b'# plan')}, format='multipart')
        self.assertEqual(res.status_code, 201, res.json())
        self.assertEqual(role_keys(current_membership(self.user)), ['design'])
        self.assertEqual(self.client.get('/api/auth/me').json()['role'], 'design')  # 프론트가 아는 역할과 같아요

    def test_recommend_gives_design_when_the_roles_have_it(self):
        roles = [{'label': '프론트', 'people': 1, 'role': 'front'}, {'label': '디자인', 'people': 1, 'role': 'design'}]
        self.assertEqual(self.client.post('/api/route/recommend', route_body(roles), format='json').status_code, 200)
        self.assertEqual(role_keys(current_membership(self.user)), ['design'])

    def test_without_design_the_first_basic_role(self):
        roles = [{'label': '기획', 'people': 1}, {'label': '백', 'people': 1, 'role': 'back'}, {'label': '프론트', 'people': 1, 'role': 'front'}]
        self.client.post('/api/route/recommend', route_body(roles), format='json')
        self.assertEqual(role_keys(current_membership(self.user)), ['back'])
        self.assertEqual(self.client.get('/api/auth/me').json()['role'], 'back')

    def test_only_custom_roles_the_first_one(self):
        self.client.post('/api/route/recommend', route_body([{'label': '기획', 'people': 1}, {'label': 'QA', 'people': 1}]), format='json')
        self.assertEqual(self.labels(), ['기획'])

    def test_no_roles_at_all(self):
        self.assertEqual(leader_roles([]), [])

    def test_existing_project_roles_are_left_alone(self):
        self.client.post('/api/route/recommend', route_body([{'label': '백', 'people': 1, 'role': 'back'}]), format='json')
        self.client.post('/api/files/plan', {'file': SimpleUploadedFile('a.md', b'x')}, format='multipart')  # 이미 있는 원정대
        self.assertEqual(role_keys(current_membership(self.user)), ['back'])
