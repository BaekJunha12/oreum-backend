"""기획안 · 루트 API. 모양은 프론트 main2/src/api/types.ts 그대로예요.

    GET  /api/plan             일정 불러오기 → Plan (원정대원, 원정대가 없으면 { started: false })
    PUT  /api/plan             일정 통째로 저장 Plan → Plan (리더만, 원정대가 없으면 새로 만듦)
    POST /api/files/plan     기획안 파일 올리기 (multipart, 칸 이름 file) → PlanFile (리더만)
    POST /api/route/recommend  AI 추천 루트 { deadline, roles, source } → { checkpoints } (리더만, 저장은 안 함)
"""
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.services import current_project

from . import services
from .payloads import plan_file_payload, plan_payload
from .serializers import PlanInput, RouteRecommendInput


class PlanView(APIView):
    def get(self, request):
        project = current_project(request.user)
        # 원정대가 아직 없으면 기본 일정 + 아직 출발 전 → 프론트는 시작하기부터 보여 줘요
        return Response(plan_payload(project) if project else {'started': False})

    def put(self, request):
        s = PlanInput(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        project = services.save_plan(
            request.user, schedule_unit=d['unit'], deadline_at=d['deadline_at'], roles=d['roles'],
            checkpoint_names=[c['name'] for c in d['checkpoints']], signature=d.get('generatedFrom'),
            started=d.get('started'),
        )
        return Response(plan_payload(project))


class PlanFileUpload(APIView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get('file')
        if upload is None:
            raise ValidationError('기획안 파일을 골라 주세요')
        doc = services.save_plan_file(request.user, upload)
        return Response(plan_file_payload(doc), status=status.HTTP_201_CREATED)


class RouteRecommend(APIView):
    def post(self, request):
        s = RouteRecommendInput(data=request.data)
        s.is_valid(raise_exception=True)
        return Response({'checkpoints': services.recommend_route(request.user, **s.validated_data)})
