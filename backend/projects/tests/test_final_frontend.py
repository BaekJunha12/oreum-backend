"""최종 프론트 맞추기 — 직접 추가한 역할의 프론트 id 기억 · 역할 찾기 · "이 루트로 출발하기"(started)."""
from django.test import TestCase

from projects import services
from projects.models import Project, ProjectRole
from projects.payloads import role_payload
from projects.testing import make_project, make_user


def row(label, key=None, people=1, id=None):
    return {'id': id or key, 'role_key': key, 'label': label, 'headcount': people}


BASE = [row('디자인', 'design'), row('FE', 'front'), row('BE', 'back')]


class AddedRoleIdTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()

    def save(self, roles):
        return services.update_plan_settings(self.leader, self.project, roles=roles)

    def test_added_role_keeps_the_front_end_id(self):
        self.save([*BASE, row('기획', id='r1abc')])
        role = self.project.roles.get(label='기획')
        self.assertEqual(role.client_key, 'r1abc')
        self.assertEqual(role_payload(role)['id'], 'r1abc')  # GET /plan 도 같은 id 로 돌려줘요

    def test_same_front_end_id_is_the_same_role_even_after_rename(self):
        self.save([*BASE, row('기획', id='r1abc')])
        pk = self.project.roles.get(label='기획').pk
        self.save([*BASE, row('PM', id='r1abc', people=2)])
        role = self.project.roles.get(pk=pk)
        self.assertEqual((role.label, role.headcount, role.client_key), ('PM', 2, 'r1abc'))
        self.assertEqual(self.project.roles.count(), 4)

    def test_base_roles_and_server_ids_are_not_stored_as_front_end_ids(self):
        self.save([*BASE, row('QA', id='r9')])
        qa = self.project.roles.get(label='QA')
        self.save([*BASE, row('QA', id=str(qa.pk))])  # 새로고침 뒤에는 서버 id 로 올 수도 있어요
        self.assertEqual(set(self.project.roles.exclude(label='QA').values_list('client_key', flat=True)), {None})
        self.assertEqual(self.project.roles.get(label='QA').client_key, 'r9')

    def test_old_role_without_front_end_id_learns_it(self):
        ProjectRole.objects.create(project=self.project, label='기획', sort_order=9)
        self.save([*BASE, row('기획', id='r2xyz')])
        self.assertEqual(self.project.roles.get(label='기획').client_key, 'r2xyz')


class FindRoleTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()
        services.update_plan_settings(self.leader, self.project, roles=[*BASE, row('기획', id='r1abc')])
        self.plan_role = self.project.roles.get(label='기획')

    def test_finds_by_base_key_front_end_id_and_server_id(self):
        self.assertEqual(services.find_role(self.project, 'design').role_key, 'design')
        self.assertEqual(services.find_role(self.project, 'r1abc'), self.plan_role)
        self.assertEqual(services.find_role(self.project, str(self.plan_role.pk)), self.plan_role)

    def test_unknown_or_other_projects_role_is_none(self):
        other, _ = make_project(leader=make_user('l2@example.com'), name='다른 원정대')
        other_role = other.roles.first()
        self.assertIsNone(services.find_role(self.project, 'r-nope'))
        self.assertIsNone(services.find_role(self.project, str(other_role.pk)))
        self.assertIsNone(services.find_role(self.project, ''))

    def test_role_ref_is_what_the_front_end_uses(self):
        self.assertEqual(services.role_ref(self.project.roles.get(role_key='front')), 'front')
        self.assertEqual(services.role_ref(self.plan_role), 'r1abc')
        refs = services.roles_by_ref(self.project)
        self.assertIs(refs['r1abc'], refs[str(self.plan_role.pk)])


class StartedTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()

    def start(self, value):
        services.update_plan_settings(self.leader, self.project, started=value)
        self.project.refresh_from_db()

    def test_start_then_go_back(self):
        self.assertEqual(self.project.status, Project.PLANNING)
        self.start(True)
        self.assertEqual(self.project.status, Project.CLIMBING)
        self.assertIsNotNone(self.project.started_at)
        self.start(False)
        self.assertEqual((self.project.status, self.project.started_at), (Project.PLANNING, None))

    def test_none_keeps_it_and_starting_twice_keeps_the_first_time(self):
        self.start(True)
        first = self.project.started_at
        self.start(None)
        self.start(True)
        self.assertEqual(self.project.started_at, first)

    def test_completed_project_is_not_changed(self):
        Project.objects.filter(pk=self.project.pk).update(status=Project.COMPLETED)
        self.start(False)
        self.assertEqual(self.project.status, Project.COMPLETED)
