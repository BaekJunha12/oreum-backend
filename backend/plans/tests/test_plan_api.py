"""B-04 GET · PUT /api/plan — 시작하기 · 루트 화면의 일정 (프론트 main2/src/data/planStore.ts)."""
from datetime import datetime, timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from handoffs.tests.test_api import new_card
from plans.models import Checkpoint, CheckpointTask
from projects.models import Project
from projects.services import current_project, is_leader
from projects.testing import add_to, api_as, make_project, make_user

URL = '/api/plan'


def front_plan(**change):
    """프론트 DEFAULT_PLAN 과 같은 모양 (id 는 프론트가 만든 임시 값)."""
    plan = {
        'unit': 'day',
        'date': '2026-12-03',
        'time': '18:00',
        'roles': [
            {'id': 'design', 'label': '디자인', 'people': 1, 'role': 'design'},
            {'id': 'front', 'label': '프론트', 'people': 2, 'role': 'front'},
            {'id': 'back', 'label': '백', 'people': 1, 'role': 'back'},
        ],
        'checkpoints': [{'id': f'c{i}', 'name': name} for i, name in enumerate(['로그인', '메인 피드', '마이페이지', '알림'], start=1)],
    }
    plan.update(change)
    return plan


def names(*items):
    return [{'id': f'c{i}', 'name': name} for i, name in enumerate(items)]


class PlanApiTests(TestCase):
    def setUp(self):
        self.project, self.leader = make_project()
        self.client = api_as(self.leader)

    def put(self, plan=None, client=None):
        return (client or self.client).put(URL, plan or front_plan(), format='json')

    def ok(self, plan=None):
        res = self.put(plan)
        self.assertEqual(res.status_code, 200, res.json())
        return res.json()

    def screens(self):
        return list(self.project.checkpoints.filter(seq__gte=1).values_list('seq', 'name'))

    # ───── 불러오기 ─────

    def test_get_gives_the_front_end_plan_shape(self):
        self.ok()
        body = self.client.get(URL).json()
        self.assertEqual(set(body), {'unit', 'date', 'time', 'roles', 'checkpoints', 'started'})
        self.assertFalse(body['started'])  # 아직 "이 루트로 출발하기" 전
        self.assertEqual((body['unit'], body['date'], body['time']), ('day', '2026-12-03', '18:00'))
        front = self.project.roles.get(role_key='front')
        self.assertEqual(body['roles'][1], {'id': str(front.pk), 'serverId': front.pk, 'label': '프론트', 'people': 2, 'role': 'front'})
        self.assertEqual([c['name'] for c in body['checkpoints']], ['로그인', '메인 피드', '마이페이지', '알림'])
        self.assertTrue(all(isinstance(c['id'], str) for c in body['checkpoints']))

    def test_without_a_project_get_is_empty_and_makes_nothing(self):
        client = api_as(make_user('new@example.com', '새 사용자'))
        res = client.get(URL)
        self.assertEqual((res.status_code, res.json()), (200, {'started': False}))  # 프론트는 시작하기부터
        self.assertEqual(Project.objects.count(), 1)

    def test_a_member_can_read_but_not_save(self):
        member = add_to(self.project, 'front@example.com', 'front')
        client = api_as(member.user)
        self.assertEqual(client.get(URL).status_code, 200)
        res = self.put(client=client)
        self.assertEqual((res.status_code, res.json()['code']), (403, 'leader_only'))
        self.assertEqual(self.screens(), [])

    def test_needs_login(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.assertEqual(self.put(client=APIClient()).status_code, 401)

    # ───── 저장 ─────

    def test_put_stores_the_deadline_in_korean_time(self):
        body = self.ok(front_plan(unit='hour', date='2026-12-10', time='09:30'))
        self.assertEqual((body['unit'], body['date'], body['time']), ('hour', '2026-12-10', '09:30'))
        self.project.refresh_from_db()
        self.assertEqual(self.project.deadline_at, timezone.make_aware(datetime(2026, 12, 10, 9, 30)))

    def test_a_blank_or_half_typed_date_keeps_the_deadline(self):
        self.ok()
        for change in ({'date': ''}, {'time': ''}, {'date': '0002-12-03'}):
            body = self.ok(front_plan(**change))
            self.assertEqual((body['date'], body['time']), ('2026-12-03', '18:00'), change)

    def test_a_wrong_date_is_rejected(self):
        for change in ({'date': '2026-13-40'}, {'time': '25:00'}, {'date': 'tomorrow'}):
            res = self.put(front_plan(**change))
            self.assertEqual((res.status_code, res.json()['code']), (400, 'invalid'), change)

    def test_the_same_plan_again_writes_nothing(self):
        plan = front_plan(generatedFrom='file:1:plan.pdf')
        first = self.ok(plan)
        with CaptureQueriesContext(connection) as queries:
            second = self.ok(plan)  # 프론트는 응답의 id 를 안 받아서 같은 임시 id 로 또 보내요
        self.assertEqual(first, second)
        writes = [q['sql'] for q in queries.captured_queries if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
        self.assertEqual(writes, [])

    def test_checkpoints_are_matched_by_order(self):
        self.ok()
        before = dict(self.project.checkpoints.values_list('seq', 'pk'))
        self.ok(front_plan(checkpoints=names('메인 피드', '로그인', '설정')))
        self.assertEqual(self.screens(), [(1, '메인 피드'), (2, '로그인'), (3, '설정')])
        after = dict(self.project.checkpoints.values_list('seq', 'pk'))
        self.assertEqual(after, {seq: before[seq] for seq in (0, 1, 2, 3)})  # 같은 자리는 같은 행, 뒤의 것만 지움
        self.assertTrue(Checkpoint.objects.filter(project=self.project, seq=0).exists())

    def test_an_empty_route_keeps_the_base_camp(self):
        self.ok()
        self.assertEqual(self.ok(front_plan(checkpoints=[]))['checkpoints'], [])
        self.assertEqual(list(self.project.checkpoints.values_list('seq', flat=True)), [0])

    def test_blank_names_while_editing_are_kept(self):
        body = self.ok(front_plan(checkpoints=names('', '로그인 ')))
        self.assertEqual([c['name'] for c in body['checkpoints']], ['', '로그인 '])

    def test_at_most_eight_checkpoints(self):
        self.assertEqual(self.put(front_plan(checkpoints=names(*'12345678'))).status_code, 200)
        res = self.put(front_plan(checkpoints=names(*'123456789')))
        self.assertEqual(res.status_code, 400)
        self.assertIn('최대 8개', res.json()['message'])
        self.assertEqual(len(self.screens()), 8)

    def test_roles_follow_the_screen(self):
        extra = {'id': 'r1ab', 'label': '기획', 'people': 1}
        plan = front_plan(roles=front_plan()['roles'] + [extra])
        self.ok(plan)
        made = self.project.roles.get(label='기획').pk
        self.ok(plan)  # 같은 임시 id 로 또 와도 하나
        self.assertEqual(list(self.project.roles.filter(label='기획').values_list('pk', flat=True)), [made])
        body = self.ok()  # 화면에서 뺌
        self.assertEqual([r['label'] for r in body['roles']], ['디자인', '프론트', '백'])

    def test_bad_roles_are_rejected(self):
        base = front_plan()['roles']
        for roles in (base + [{'id': 'x', 'label': '디자인', 'people': 1}], base + [{'id': 'x', 'label': '기획', 'people': 21}], 'nope'):
            self.assertEqual(self.put(front_plan(roles=roles)).status_code, 400, roles)

    def test_a_role_in_use_cannot_be_removed_and_nothing_is_saved(self):
        self.ok()
        checkpoint = self.project.checkpoints.get(seq=1)
        CheckpointTask.objects.create(checkpoint=checkpoint, role=self.project.roles.get(role_key='back'), title='API 명세', origin='plan', state='selected')
        res = self.put(front_plan(date='2026-12-20', roles=front_plan()['roles'][:2], checkpoints=names('새 이름')))
        self.assertEqual((res.status_code, res.json()['code']), (409, 'role_in_use'))
        body = self.client.get(URL).json()
        self.assertEqual((body['date'], len(body['roles']), len(body['checkpoints'])), ('2026-12-03', 3, 4))

    def test_a_failure_half_way_saves_nothing(self):
        self.ok()
        with mock.patch('plans.services.sync_checkpoints', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.put(front_plan(date='2026-12-20'))
        self.assertEqual(self.client.get(URL).json()['date'], '2026-12-03')

    def test_generated_from_is_stored_returned_and_cleared(self):
        self.assertEqual(self.ok(front_plan(generatedFrom='text:12:-345'))['generatedFrom'], 'text:12:-345')
        self.assertEqual(self.client.get(URL).json()['generatedFrom'], 'text:12:-345')
        self.assertNotIn('generatedFrom', self.ok())
        self.assertNotIn('generatedFrom', self.ok(front_plan(generatedFrom='link:https://example.com/' + 'a' * 300)))

    # ───── 원정대가 아직 없을 때 ─────

    def test_the_first_save_makes_a_project(self):
        user = make_user('new@example.com', '새 사용자')
        client = api_as(user)
        res = self.put(client=client)
        self.assertEqual(res.status_code, 200, res.json())
        project = current_project(user)
        self.assertTrue(is_leader(user, project))
        self.assertEqual(list(project.roles.values_list('role_key', 'headcount')), [('design', 1), ('front', 2), ('back', 1)])
        self.assertEqual(list(project.checkpoints.values_list('seq', flat=True)), [0, 1, 2, 3, 4])
        self.assertEqual(client.get(URL).json(), res.json())

    def test_a_rejected_first_save_makes_nothing(self):
        user = make_user('new@example.com', '새 사용자')
        res = self.put(front_plan(checkpoints=names(*'123456789')), client=api_as(user))
        self.assertEqual(res.status_code, 400)
        self.assertIsNone(current_project(user))

    # ───── 다른 기능과 이어지는지 ─────

    def test_a_card_for_a_saved_checkpoint_keeps_its_number(self):
        self.ok()
        res = self.client.post('/api/requests', new_card(checkpoint=2), format='json')
        self.assertEqual(res.status_code, 201, res.json())
        self.assertEqual(res.json()['checkpoint'], 2)


class FinalFrontendPlanTests(TestCase):
    """최종 프론트: started("이 루트로 출발하기") · hours(시간 단위) · 직접 추가한 역할의 id."""

    setUp = PlanApiTests.setUp
    put = PlanApiTests.put
    ok = PlanApiTests.ok

    def test_started_is_saved_and_comes_back(self):
        self.assertFalse(self.client.get(URL).json()['started'])
        self.ok(front_plan(started=True))
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, 'climbing')
        self.assertTrue(self.client.get(URL).json()['started'])
        self.ok(front_plan())  # started 를 안 보내면 그대로
        self.assertTrue(self.client.get(URL).json()['started'])

    def test_hours_are_accepted_and_remaining_hours_come_back(self):
        soon = timezone.localtime() + timedelta(hours=20)
        body = self.ok(front_plan(unit='hour', hours=20, date=soon.date().isoformat(), time=f'{soon:%H:%M}'))
        self.assertIn(body['hours'], (19, 20, 21))

    def test_added_role_keeps_its_front_end_id(self):
        plan = front_plan()
        plan['roles'].append({'id': 'r1abc', 'label': '기획', 'people': 1})
        body = self.ok(plan)
        added = self.project.roles.get(label='기획')
        self.assertIn({'id': 'r1abc', 'serverId': added.pk, 'label': '기획', 'people': 1}, body['roles'])
        self.assertEqual(self.ok(plan)['roles'], body['roles'])  # 다시 보내도 같은 역할 (새로 안 만듦)
