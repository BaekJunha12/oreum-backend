"""기획안 API 가 돌려주는 모양. 프론트 타입처럼 id 는 글자, 칸 이름은 camelCase 예요."""
import math

from django.utils import timezone

from projects.models import Project
from projects.payloads import role_payload


def plan_payload(project):
    """프론트 Plan { unit, date, time, hours?, roles, checkpoints, generatedFrom?, started }. 구간은 베이스 캠프(seq 0)를 빼고 순서대로."""
    deadline = timezone.localtime(project.deadline_at)
    out = {
        'unit': project.schedule_unit,
        'date': deadline.date().isoformat(),
        'time': f'{deadline:%H:%M}',
        'roles': [role_payload(r) for r in project.roles.all()],
        'checkpoints': [{'id': str(c.pk), 'name': c.name} for c in project.checkpoints.filter(seq__gte=1)],
    }
    if project.route_source_signature:
        out['generatedFrom'] = project.route_source_signature
    # 최종 프론트: false 면 아직 시작하기 중(새 프로젝트) → 시작하기부터, true 면 메인보드부터
    out['started'] = project.status != Project.PLANNING
    if project.schedule_unit == Project.HOUR:
        left = math.ceil((project.deadline_at - timezone.now()).total_seconds() / 3600)
        if left >= 1:
            out['hours'] = min(left, 24 * 14)  # 시간 단위 입력칸에 보일 "남은 시간"
    return out


def plan_file_payload(doc):
    """프론트 PlanFile { id, name, size, type, pages, url? }. 파일은 공개 주소가 없어서 url 은 안 보내요."""
    return {
        'id': str(doc.pk),
        'name': doc.file_name,
        'size': doc.file_size,
        'type': doc.mime_type,
        'pages': doc.page_count,  # 모르면 null
    }
