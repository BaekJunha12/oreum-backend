"""기획안 API 가 받는 모양 (프론트 main2/src/api/types.ts)."""
import re
from datetime import datetime

from django.utils import timezone
from rest_framework import serializers

from projects.views import RoleInput  # 프론트 PlanRole { id, label, people, role? } — A 가 이미 같은 모양으로 받고 있어요

from .models import MAX_CHECKPOINTS, PlanDocument

LINK = re.compile(r'^https?://\S+\.\S+$')  # 프론트 StartPage 의 링크 확인과 같아요


def validate_roles(roles):
    """역할 이름은 겹치면 안 되고, 디자인 · 프론트 · 백은 한 번씩만 (A 의 CreateProjectInput.validate_roles 와 같은 규칙)."""
    labels = [r['label'] for r in roles]
    keys = [r['role'] for r in roles if r.get('role')]
    if len(set(labels)) != len(labels):
        raise serializers.ValidationError('역할 이름이 겹쳐요')
    if len(set(keys)) != len(keys):
        raise serializers.ValidationError('디자인 · 프론트 · 백은 한 번씩만 넣을 수 있어요')
    return roles


class DeadlineInput(serializers.Serializer):
    """프론트 { date: 'YYYY-MM-DD', time: 'HH:MM', unit: 'day' | 'hour' }."""

    date = serializers.DateField()
    time = serializers.TimeField()
    unit = serializers.ChoiceField(choices=['day', 'hour'])


class PlanSourceInput(serializers.Serializer):
    """프론트 PlanSource: 파일 { type, name, fileId? } · 링크 { type, url } · 직접 입력 { type, text }."""

    type = serializers.ChoiceField(choices=[k for k, _ in PlanDocument.SOURCE_TYPES])
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    fileId = serializers.CharField(max_length=20, required=False, allow_blank=True)
    url = serializers.CharField(max_length=700, required=False, allow_blank=True)
    text = serializers.CharField(required=False, allow_blank=True)

    def validate(self, data):
        if data['type'] == PlanDocument.LINK:
            data['url'] = data.get('url', '').strip()
            if not LINK.match(data['url']):
                raise serializers.ValidationError('기획안 링크는 https:// 로 시작하는 주소로 넣어 주세요')
        elif data['type'] == PlanDocument.TEXT:
            data['text'] = data.get('text', '').strip()
            if not data['text']:
                raise serializers.ValidationError('기획 내용을 적어 주세요')
        return data


class RouteRecommendInput(serializers.Serializer):
    deadline = DeadlineInput()
    roles = RoleInput(many=True)
    source = PlanSourceInput()

    def validate_roles(self, roles):
        return validate_roles(roles)


class PlanRoleInput(RoleInput):
    # 저장된 역할은 서버 id, 화면에서 방금 만든 역할은 'design' · 'r1ab' 같은 임시 id 로 와요
    id = serializers.CharField(max_length=64, required=False, allow_blank=True)


class PlanCheckpointInput(serializers.Serializer):
    """프론트 { id, name }. id 는 안 봐요 (구간은 순서로 알아봄). 이름을 고치는 중이면 비어 있을 수 있어요."""

    name = serializers.CharField(max_length=100, allow_blank=True, trim_whitespace=False)


class PlanInput(serializers.Serializer):
    """PUT /plan 의 프론트 Plan 전체."""

    unit = serializers.ChoiceField(choices=['day', 'hour'])
    date = serializers.CharField(max_length=10, allow_blank=True)
    time = serializers.CharField(max_length=8, allow_blank=True)
    roles = PlanRoleInput(many=True)
    checkpoints = PlanCheckpointInput(many=True)
    generatedFrom = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)
    # 최종 프론트: "이 루트로 출발하기"를 눌렀는지 (없으면 그대로) · 시간 단위로 넣은 "몇 시간 안에" (마감 date · time 에 이미 반영돼 저장은 안 해요)
    started = serializers.BooleanField(required=False, allow_null=True)
    hours = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=24 * 14)

    def validate_roles(self, roles):
        return validate_roles(roles)

    def validate_checkpoints(self, checkpoints):
        if len(checkpoints) > MAX_CHECKPOINTS:
            raise serializers.ValidationError(f'체크포인트는 최대 {MAX_CHECKPOINTS}개예요')
        return checkpoints

    def validate(self, data):
        # 날짜 · 시각 칸을 비웠거나 연도를 치는 중(0002년)이면 deadline_at = None → 저장해 둔 마감을 그대로 둬요
        data['deadline_at'] = None
        if data['date'] and data['time']:
            try:
                deadline = datetime.strptime(f"{data['date']} {data['time'][:5]}", '%Y-%m-%d %H:%M')
            except ValueError:
                raise serializers.ValidationError('마감 날짜와 시각을 확인해 주세요')
            if deadline.year >= 2000:
                data['deadline_at'] = timezone.make_aware(deadline)
        return data
