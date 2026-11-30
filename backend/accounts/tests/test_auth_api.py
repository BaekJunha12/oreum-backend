from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import UserIdentity
from accounts.payloads import FALLBACK_ROLE

User = get_user_model()
PASSWORD = 'climb-the-oreum-2026'


def bearer(client, token):
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')


class LoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('hyeseung@example.com', PASSWORD, name='김혜승')

    def test_login_returns_session_in_front_end_shape(self):
        res = self.client.post('/api/auth/login', {'email': 'hyeseung@example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(set(body), {'token', 'user'})
        self.assertEqual(body['user'], {'id': str(self.user.pk), 'name': '김혜승', 'email': 'hyeseung@example.com', 'role': FALLBACK_ROLE})
        self.assertEqual(body['token'], Token.objects.get(user=self.user).key)

    def test_email_is_case_insensitive(self):
        res = self.client.post('/api/auth/login', {'email': 'HyeSeung@Example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)

    def test_wrong_password_gives_message(self):
        res = self.client.post('/api/auth/login', {'email': 'hyeseung@example.com', 'password': 'nope'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json(), {'message': '이메일 또는 비밀번호가 틀렸어요', 'code': 'invalid_credentials'})

    def test_missing_field_gives_field_message(self):
        res = self.client.post('/api/auth/login', {'email': 'hyeseung@example.com'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertTrue(res.json()['message'].startswith('password: '))
        self.assertIn('password', res.json()['errors'])

    def test_login_works_while_an_admin_session_cookie_exists(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)  # /admin 에 로그인해 둔 브라우저
        res = csrf_client.post('/api/auth/login', {'email': 'hyeseung@example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200)

    def test_same_token_on_second_login(self):
        a = self.client.post('/api/auth/login', {'email': 'hyeseung@example.com', 'password': PASSWORD}, format='json').json()
        b = self.client.post('/api/auth/login', {'email': 'hyeseung@example.com', 'password': PASSWORD}, format='json').json()
        self.assertEqual(a['token'], b['token'])


class TokenTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user('back@example.com', PASSWORD, name='백준하')
        self.token = Token.objects.create(user=self.user).key

    def test_me_with_bearer_token(self):
        bearer(self.client, self.token)
        res = self.client.get('/api/auth/me')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['email'], 'back@example.com')

    def test_no_token_is_401_so_front_end_logs_out(self):
        res = self.client.get('/api/auth/me')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res['WWW-Authenticate'], 'Bearer')
        self.assertEqual(res.json()['message'], '로그인이 필요해요')

    def test_wrong_token_is_401(self):
        bearer(self.client, 'not-a-real-token')
        res = self.client.get('/api/auth/me')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['message'], '로그인이 만료됐어요. 다시 로그인해 주세요')

    def test_drf_token_keyword_is_not_accepted(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token}')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_logout_deletes_token(self):
        bearer(self.client, self.token)
        res = self.client.post('/api/auth/logout')
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_inactive_user_cannot_use_token(self):
        self.user.is_active = False
        self.user.save()
        bearer(self.client, self.token)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)


class RegisterTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_creates_user_and_logs_in(self):
        res = self.client.post('/api/auth/register', {'email': 'New@Example.com', 'password': PASSWORD, 'name': '새 사람'}, format='json')
        self.assertEqual(res.status_code, 201)
        user = User.objects.get(email='new@example.com')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(res.json()['user']['id'], str(user.pk))

    def test_duplicate_email(self):
        User.objects.create_user('dup@example.com', PASSWORD)
        res = self.client.post('/api/auth/register', {'email': 'DUP@example.com', 'password': PASSWORD, 'name': '중복'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['message'], 'email: 이미 가입된 이메일이에요')

    def test_weak_password(self):
        res = self.client.post('/api/auth/register', {'email': 'weak@example.com', 'password': '1234', 'name': '약함'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(email='weak@example.com').exists())


def _google_keys():
    """테스트용 RSA 키 한 쌍 (구글 대신 우리가 서명해요). 만들기가 느려서 한 번만 만들어요."""
    import rsa

    public, private = rsa.newkeys(1024)
    return public.save_pkcs1().decode(), private.save_pkcs1().decode()


GOOGLE_PUBLIC_PEM, GOOGLE_PRIVATE_PEM = _google_keys()
CLIENT_ID = 'test-client.apps.googleusercontent.com'


def google_token(**overrides):
    """구글이 주는 것과 같은 모양의 ID 토큰(JWT, RS256)을 만들어요."""
    import time

    from google.auth import crypt, jwt

    now = int(time.time())
    claims = {
        'iss': 'https://accounts.google.com',
        'aud': CLIENT_ID,
        'sub': 'google-sub-1',
        'email': 'New.User@gmail.com',
        'email_verified': True,
        'name': '구글 사용자',
        'picture': 'https://lh3.googleusercontent.com/a/photo',
        'iat': now,
        'exp': now + 3600,
    }
    claims.update(overrides)
    signer = crypt.RSASigner.from_string(GOOGLE_PRIVATE_PEM, key_id='test-key')
    return jwt.encode(signer, claims).decode()


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
@mock.patch('google.oauth2.id_token._fetch_certs', return_value={'test-key': GOOGLE_PUBLIC_PEM})  # 구글 공개키 대신
class GoogleTests(TestCase):
    def post(self, credential):
        return APIClient().post('/api/auth/google', {'credential': credential}, format='json')

    def test_new_user_gets_session(self, _certs):
        res = self.post(google_token())
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['user']['email'], 'new.user@gmail.com')  # 소문자로 저장
        self.assertEqual(body['user']['name'], '구글 사용자')
        self.assertEqual(body['user']['role'], FALLBACK_ROLE)
        user = User.objects.get(email='new.user@gmail.com')
        self.assertFalse(user.has_usable_password())  # 비밀번호 없는 구글 전용 계정
        self.assertEqual(user.profile_image_url, 'https://lh3.googleusercontent.com/a/photo')
        self.assertTrue(UserIdentity.objects.filter(user=user, provider='google', provider_user_id='google-sub-1').exists())
        self.assertEqual(Token.objects.get(user=user).key, body['token'])

    def test_second_login_reuses_user_and_token(self, _certs):
        first = self.post(google_token()).json()
        second = self.post(google_token(email='changed@gmail.com')).json()  # 구글 이메일이 바뀌어도 sub 로 찾아요
        self.assertEqual(second['user']['id'], first['user']['id'])
        self.assertEqual(second['token'], first['token'])
        self.assertEqual(User.objects.count(), 1)

    def test_links_to_existing_email_account(self, _certs):
        user = User.objects.create_user('new.user@gmail.com', 'oreum-pass-1234', name='이메일 가입')
        res = self.post(google_token())
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['user']['id'], str(user.pk))
        self.assertEqual(res.json()['user']['name'], '이메일 가입')  # 기존 이름은 그대로
        self.assertTrue(UserIdentity.objects.filter(user=user, provider='google').exists())
        login = APIClient().post('/api/auth/login', {'email': 'new.user@gmail.com', 'password': 'oreum-pass-1234'}, format='json')
        self.assertEqual(login.status_code, 200)  # 이메일 로그인도 계속 돼요

    def test_long_name_is_cut_to_fit(self, _certs):
        res = self.post(google_token(name='가' * 80))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(User.objects.get().name), 50)

    def test_rejects_token_for_another_app(self, _certs):
        res = self.post(google_token(aud='someone-else.apps.googleusercontent.com'))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['code'], 'invalid_google_token')
        self.assertFalse(User.objects.exists())

    def test_rejects_expired_token(self, _certs):
        res = self.post(google_token(iat=1_000_000_000, exp=1_000_003_600))
        self.assertEqual(res.status_code, 400)

    def test_rejects_wrong_issuer(self, _certs):
        self.assertEqual(self.post(google_token(iss='https://evil.example.com')).status_code, 400)

    def test_rejects_forged_signature(self, _certs):
        token = google_token()
        head, payload, sig = token.split('.')
        self.assertEqual(self.post(f'{head}.{payload}.{sig[::-1]}').status_code, 400)
        self.assertEqual(self.post('not-a-jwt').status_code, 400)

    def test_rejects_unverified_email(self, _certs):
        res = self.post(google_token(email_verified=False))
        self.assertEqual(res.status_code, 400)
        self.assertIn('확인되지 않은 이메일', res.json()['message'])

    def test_rejects_inactive_user(self, _certs):
        User.objects.create_user('new.user@gmail.com', name='정지', is_active=False)
        self.assertEqual(self.post(google_token()).status_code, 400)

    def test_credential_is_required(self, _certs):
        res = APIClient().post('/api/auth/google', {}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('credential', res.json()['message'])

    @override_settings(GOOGLE_CLIENT_ID='')
    def test_not_configured_yet(self, _certs):
        res = self.post(google_token())
        self.assertEqual(res.status_code, 501)
        self.assertEqual(res.json()['code'], 'not_ready')
        self.assertIn('이메일로 로그인', res.json()['message'])
