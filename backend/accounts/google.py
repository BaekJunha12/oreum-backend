"""구글 로그인 — 프론트가 받은 구글 ID 토큰(credential)을 확인하고 우리 사용자와 이어 줘요.

흐름: 프론트 구글 버튼 → 구글이 credential(JWT) 발급 → POST /api/auth/google → 여기서 확인 → { token, user }
구글 쪽 설정과 환경 변수는 README "구글 로그인" 을 보세요.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from google.auth import exceptions as google_exceptions
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from .models import UserIdentity

GOOGLE = 'google'
_request = google_requests.Request()  # 구글 공개키를 받아 오는 HTTP 도구 (공개키는 google-auth 가 알아서 받아요)


class InvalidGoogleToken(Exception):
    """위조 · 만료 · 다른 앱용 토큰이거나, 구글이 확인하지 않은 이메일."""


def verify_credential(credential):
    """서명 · 만료 · 발급자(iss) · 대상(aud = 우리 클라이언트 ID)을 확인하고 토큰 내용을 돌려줘요."""
    try:
        info = id_token.verify_oauth2_token(
            credential,
            _request,
            settings.GOOGLE_CLIENT_ID,
            clock_skew_in_seconds=10,  # 서버 시계가 조금 어긋나도 막 발급된 토큰을 받아 줘요
        )
    except (ValueError, google_exceptions.GoogleAuthError) as exc:  # 서명 · 만료 · aud 는 ValueError, iss 는 GoogleAuthError
        raise InvalidGoogleToken('구글 로그인 정보를 확인하지 못했어요. 다시 시도해 주세요') from exc
    if not info.get('email') or not info.get('email_verified'):
        raise InvalidGoogleToken('구글에서 확인되지 않은 이메일이에요')
    return info


def user_from_google(info):
    """구글 계정(sub)에 이어진 사용자를 찾고, 없으면 같은 이메일 사용자에 잇거나 새로 만들어요."""
    User = get_user_model()
    sub, email = info['sub'], info['email'].lower()
    link = UserIdentity.objects.select_related('user').filter(provider=GOOGLE, provider_user_id=sub).first()
    if link:
        return link.user
    try:
        with transaction.atomic():
            user = User.objects.filter(email=email).first()  # 이메일로 먼저 가입한 사람이면 그 계정에 이어요
            if user is None:
                picture = info.get('picture') or None
                user = User.objects.create_user(
                    email,  # 비밀번호 없이 만들어요 (구글 로그인 전용)
                    name=(info.get('name') or email.split('@')[0])[:50],  # users.name 은 50자까지
                    profile_image_url=picture if picture and len(picture) <= 500 else None,
                )
            UserIdentity.objects.create(user=user, provider=GOOGLE, provider_user_id=sub)
    except IntegrityError:
        # 같은 구글 계정으로 거의 동시에 두 번 눌러 연결이 먼저 생긴 경우: 이미 생긴 연결을 써요
        link = UserIdentity.objects.select_related('user').filter(provider=GOOGLE, provider_user_id=sub).first()
        if link is None:
            raise
        return link.user
    return user
