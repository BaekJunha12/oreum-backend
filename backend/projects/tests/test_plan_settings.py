"""A-10 update_plan_settings — 시작하기의 마감 · 일정 단위 · 역할 목록 고치기."""
from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from handoffs.models import HandoffCard
from plans.models import Checkpoint, CheckpointTask
from projects import services
from projects.errors import Conflict, Forbidden, ProjectError
from projects.models import InvitationRole, ProjectMemberRole
from projects.testing import add_to, make_project


def row(label, key=None, people=1, id=None):
    return {'id': id or (key or f'r-{label}'), 'role_key': key, 'label': label, 'headcount': people}


def defaults(**people):
    """프론트 기본 목록 (id 가 'design' 같은 임시 값)."""
    return [row('디자인', 'design', people.get('design', 1)), row('프론트', 'front', people.get('front', 1)), row('백', 'back', people.get('back', 1))]


class UpdatePlanSettingsTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()

    def update(self, **kw):
        return services.update_plan_settings(self.leader, self.project, **kw)

    def roles(self):
        return list(self.project.roles.values_list('label', 'role_key', 'headcount'))

    def pks(self):
        return {r.label: r.pk for r in self.project.roles.all()}

    # ───── 마감 · 단위 · 루트 표시 ─────

    def test_deadline_unit_and_signature(self):
        when = timezone.now() + timedelta(days=30)
        self.update(deadline_at=when, schedule_unit='hour', route_source_signature='text:3:42')
        self.project.refresh_from_db()
        self.assertEqual((self.project.deadline_at, self.project.schedule_unit, self.project.route_source_signature), (when, 'hour', 'text:3:42'))

    def test_what_is_not_given_stays_and_none_clears_the_signature(self):
        before = self.project.deadline_at
        self.update(route_source_signature='file:1:a.pdf')
        self.update()  # 아무것도 안 줌
        self.project.refresh_from_db()
        self.assertEqual((self.project.deadline_at, self.project.route_source_signature), (before, 'file:1:a.pdf'))
        self.update(route_source_signature=None)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.route_source_signature)

    def test_the_same_values_write_nothing(self):
        kw = {'deadline_at': self.project.deadline_at, 'schedule_unit': 'day', 'roles': defaults(), 'route_source_signature': None}
        self.update(**kw)
        with CaptureQueriesContext(connection) as queries:
            for _ in range(3):
                self.update(**kw)
        writes = [q['sql'] for q in queries.captured_queries if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
        self.assertEqual(writes, [])

    # ───── 역할 ─────

    def test_front_end_default_ids_match_by_role_key(self):
        before = self.pks()
        self.update(roles=defaults(design=2, front=3, back=2))
        self.assertEqual(self.pks(), before)
        self.assertEqual([h for _, _, h in self.roles()], [2, 3, 2])

    def test_add_remove_and_reorder(self):
        self.update(roles=[row('프론트', 'front'), row('기획', id='r1ab', people=2), row('디자인', 'design')])
        self.assertEqual(self.roles(), [('프론트', 'front', 1), ('기획', None, 2), ('디자인', 'design', 1)])

    def test_rename_by_server_id_keeps_the_row(self):
        before = self.pks()
        rows = defaults()
        rows[1] = row('프론트엔드', 'front', id=str(before['프론트']))
        self.update(roles=rows)
        self.assertEqual(self.pks()['프론트엔드'], before['프론트'])
        self.assertNotIn('프론트', self.pks())

    def test_renaming_a_default_role_keeps_the_row_and_its_member(self):
        member = add_to(self.project, 'front@example.com', 'front')
        before = self.pks()['프론트']
        rows = defaults()
        rows[1] = row('프론트엔드', 'front')  # id 는 프론트의 임시 값 'front'
        self.update(roles=rows)
        self.assertEqual(self.pks()['프론트엔드'], before)
        self.assertEqual(services.role_keys(member), ['front'])

    def test_a_temporary_front_id_does_not_make_the_role_twice(self):
        rows = defaults() + [row('기획', id='r1ab')]
        self.update(roles=rows)
        first = self.pks()['기획']
        self.update(roles=rows)  # 프론트는 응답을 안 받아서 같은 임시 id 가 다시 와요
        self.assertEqual((self.pks()['기획'], self.project.roles.count()), (first, 4))

    def test_swapping_names_does_not_break_the_unique_rule(self):
        self.update(roles=defaults() + [row('기획', id='a'), row('QA', id='b')])
        ids = self.pks()
        self.update(roles=defaults() + [row('QA', id=str(ids['기획'])), row('기획', id=str(ids['QA']))])
        after = self.pks()
        self.assertEqual((after['QA'], after['기획']), (ids['기획'], ids['QA']))

    def test_removing_a_role_removes_its_member_and_invitation_links(self):
        member = add_to(self.project, 'back@example.com', 'back')
        back = self.project.roles.get(role_key='back')
        services.create_invitation(self.leader, self.project, roles=[back])
        self.update(roles=defaults()[:2])
        self.assertFalse(ProjectMemberRole.objects.filter(member=member).exists())
        self.assertFalse(InvitationRole.objects.filter(role_id=back.pk).exists())
        self.assertEqual(services.role_keys(member), [])

    def test_a_role_with_tasks_cannot_be_removed_and_nothing_changes(self):
        checkpoint = Checkpoint.objects.create(project=self.project, seq=1, name='로그인')
        back = self.project.roles.get(role_key='back')
        CheckpointTask.objects.create(checkpoint=checkpoint, role=back, title='API 명세', origin='plan', state='selected')
        before = self.project.deadline_at
        with self.assertRaises(Conflict) as caught:
            self.update(deadline_at=before + timedelta(days=1), roles=defaults()[:2])
        self.assertEqual(caught.exception.detail.code, 'role_in_use')
        self.project.refresh_from_db()
        self.assertEqual((self.project.deadline_at, self.project.roles.count()), (before, 3))

    def test_a_role_used_by_a_handoff_card_cannot_be_removed(self):
        self.update(roles=defaults() + [row('기획', id='r1ab')])
        planning, front = self.project.roles.get(label='기획'), self.project.roles.get(role_key='front')
        HandoffCard.objects.create(id='card-1', project=self.project, title='시안', from_role=planning, to_role=front, origin='request', due_label='내일', created_by=self.leader)
        with self.assertRaises(Conflict) as caught:
            self.update(roles=defaults())
        self.assertEqual(caught.exception.detail.code, 'role_in_use')
        self.assertEqual(self.project.roles.count(), 4)

    def test_duplicate_labels_or_keys_are_rejected(self):
        for rows in (defaults() + [row('QA', id='q1'), row('qa', id='q2')], defaults() + [row('디자인', id='x')], defaults() + [row('디자인2', 'design')]):
            with self.assertRaises(ProjectError):
                self.update(roles=rows)
        self.assertEqual(self.project.roles.count(), 3)

    def test_only_the_leader(self):
        member = add_to(self.project, 'front@example.com', 'front')
        with self.assertRaises(Forbidden):
            services.update_plan_settings(member.user, self.project, schedule_unit='hour')
