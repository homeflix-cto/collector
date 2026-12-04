#!/usr/bin/env python3
"""
링맥(RingMac) 기기 최신값 수집 → Table API `ringmac_devices` 저장   [공개 저장소용 · 로그 비식별 버전]
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
이 저장소는 공개(public)라서 GitHub Actions 로그를 누구나 볼 수 있다. 그래서 이 버전은 로그에 아래를 절대 찍지 않는다.
  - Table API 주소(Secret): 오류 메시지에서도 '<TABLE_API>' 로 가린다.
  - 기기별 측정값(심박·체온 등) : 건수만 출력한다.
  - 기기 ID : 앞 2자 + *** + 뒤 4자 로 가려서 출력한다.
  - 링맥 서버 주소를 Secret 으로 따로 지정한 경우 그 주소도 가린다(기본 dev 주소는 공개 값이라 그대로 표시).
저장되는 데이터 내용(테이블 필드)은 원본(비공개 저장소 버전)과 같다. 데이터는 Table API 쪽에만 저장되고 이 저장소에는 없다.

- 업스트림 : GET {RINGMAC_API_BASE}/{RINGMAC_API_VERSION}/devices   (기본 https://api.dev.ringmac.com/v3 · dev 서버)
             읽기 전용 호출만 한다(등록·수정·삭제·restart 호출 없음).
- 로그인(B안, 선택) : RINGMAC_USERNAME · RINGMAC_PASSWORD · RINGMAC_COGNITO_POOL_ID 가 모두 있으면 링맥 운영자 계정(AWS Cognito SRP, pycognito 라이브러리)으로
             로그인해 'Authorization: Bearer <액세스 토큰>' 으로 조회한다 → 시계(watch) 기기·보정 혈압 등 로그인해야 보이는 값을 받을 수 있다.
             토큰은 15분 만료라 약 14분마다 다시 받고, 401 이면 1회 다시 로그인한다. 하나라도 없거나 로그인에 실패하면 예전처럼 익명 조회로 계속한다.
             ※ 로그인에 실패한 회차(익명 조회)에는 '목록에 없는 기기 비활성 처리'를 건너뛴다(로그인해야 보이던 시계가 잠깐 꺼짐으로 바뀌는 것을 막기 위해).
             ※ 비밀번호 오류 등 '다시 해도 소용없는' 실패는 이 실행에서는 재시도하지 않는다(Cognito 계정 잠금 방지).
             ※ 사용자명·비밀번호·풀 ID·토큰은 로그에 절대 찍지 않는다(오류 문구에서도 가림).
- 저장     : tables/ringmac_devices (device_id 기준 upsert). 화면은 이 테이블만 읽는다.
- 반복 수집 : RUN_MINUTES>0 이면 INTERVAL_SEC(기본 300초 = 5분)마다 반복한다. 0 이면 1회만 실행하고 끝낸다.
             매 회 `tables/ringmac_sync`(name='ringmac' 1행)에 '마지막 실행·마지막 성공·오류'를 기록한다.
             한 회가 실패해도 다음 회에 다시 시도하고, 연속 MAX_FAILS 회 실패하면 종료(실패 표시)한다.
- 건드리지 않는 필드 : company_id · room_label · memo (화면에서 사람이 입력). 읽지도 덮어쓰지도 않는다.
- 업스트림 목록에서 사라진 기기는 삭제하지 않고 active=false 로만 바꾼다(다시 나타나면 true).
- 값 처리 : 0·255 는 기기 대체값이라 버림 / 범위 밖 값 버림 / 체온은 0.1℃ 정수 ÷10.
- 링맥 제공값 전부 저장 : 혈압, ota_note, tz_offset_min 은 그대로, 기기 1건의 응답 원본 JSON 은 raw_json 에 저장.
- 바뀐 값이 없는 기기는 쓰지 않는다. 업스트림 응답이 비어 있으면 그 회는 아무것도 바꾸지 않고 실패로 친다.
- DRY_RUN=1 : 1회만 실행. 업스트림만 읽고 저장 계획(건수)만 출력. Table API 는 읽기만 하고 생존 신호도 쓰지 않는다.
- 측정 이력 : 기기의 측정 시각이 저장된 값과 달라졌을 때(새 측정) tables/ringmac_history 에 1건씩 추가한다(같은 측정은 한 번만).
             혈압(bp)도 같은 방식으로 쌓는다(169차): value=수축기, value_min=이완기, raw_value·raw_value_min=보정 전 값. 화면 '혈압 추이'가 이 이력을 읽는다.
             5분 간격 수집이면 5분 사이의 중간 측정은 놓칠 수 있다(최신값만 보이기 때문).
- 환경변수 : AURAP_TABLE_API_BASE(필수·Secret), RINGMAC_API_BASE, RINGMAC_API_VERSION,
             RINGMAC_USERNAME, RINGMAC_PASSWORD, RINGMAC_COGNITO_POOL_ID(로그인용 Secret 3종), RINGMAC_COGNITO_CLIENT_ID(선택·기본값 내장), RINGMAC_COGNITO_REGION(선택·풀 ID 에서 자동), DRY_RUN, RUN_MINUTES(기본 0), INTERVAL_SEC(기본 300, 최소 30),
             HISTORY_METRICS(기본 hr,hrv,spo2,temp,battery,signal,bp — 쉼표로 일부만 지정, 'none' 이면 이력 저장 끔.
             변수를 직접 지정해 둔 경우 혈압 이력을 쌓으려면 목록에 bp 를 넣어야 한다)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

import requests

DEFAULT_RM_BASE = 'https://api.dev.ringmac.com'
TABLE_API_BASE = os.environ.get('AURAP_TABLE_API_BASE', '').strip().rstrip('/')
RM_BASE = (os.environ.get('RINGMAC_API_BASE') or DEFAULT_RM_BASE).strip().rstrip('/')
RM_VER = (os.environ.get('RINGMAC_API_VERSION') or 'v3').strip().strip('/')
DRY_RUN = os.environ.get('DRY_RUN', '0').strip() == '1'

# 링맥 운영자 로그인(Cognito) — 모두 Secret. 하나라도 비면 로그인을 건너뛰고 익명 조회.
RM_USER = (os.environ.get('RINGMAC_USERNAME') or '').strip()
RM_PASS = (os.environ.get('RINGMAC_PASSWORD') or '').strip('\r\n')
COGNITO_POOL_ID = (os.environ.get('RINGMAC_COGNITO_POOL_ID') or '').strip()
COGNITO_CLIENT_ID = (os.environ.get('RINGMAC_COGNITO_CLIENT_ID') or '45lbl0c6cffh4dic7kq9oheutb').strip()     # 링맥 문서의 공개 클라이언트 ID
COGNITO_REGION = (os.environ.get('RINGMAC_COGNITO_REGION') or '').strip() or (
    COGNITO_POOL_ID.split('_')[0] if '_' in COGNITO_POOL_ID else 'ap-northeast-3')
LOGIN_WANTED = bool(RM_USER and RM_PASS and COGNITO_POOL_ID)


def _env_int(name, default):
    try:
        return int(float((os.environ.get(name) or '').strip() or default))
    except (TypeError, ValueError):
        return default


RUN_MINUTES = 0 if DRY_RUN else max(0, _env_int('RUN_MINUTES', 0))
INTERVAL_SEC = max(30, _env_int('INTERVAL_SEC', 300))
MAX_FAILS = max(6, 600 // INTERVAL_SEC)     # 연속 실패 허용 횟수(5분 간격이면 6회 ≈ 30분)


# ── 로그 비식별 ─────────────────────────────────────────────────────────────
def _secret_parts():
    """로그에서 가릴 문자열 목록(긴 것부터)."""
    parts = []
    for base, label in ((TABLE_API_BASE, '<TABLE_API>'), (RM_BASE if RM_BASE != DEFAULT_RM_BASE else '', '<RINGMAC_API>')):
        if not base:
            continue
        parts.append((base, label))
        try:
            u = urlparse(base)
            if u.netloc:
                parts.append((u.netloc, label + '_HOST'))
            if u.hostname and u.hostname != u.netloc:
                parts.append((u.hostname, label + '_HOST'))
            path = (u.path or '').rstrip('/')
            if len(path) > 1:
                parts.append((path, label + '_PATH'))
        except Exception:
            pass
    # 로그인 정보(4자 미만은 오탐이 많아 제외 — 실제 비밀번호는 12자 이상)
    for val, label in ((RM_PASS, '<PW>'), (RM_USER, '<USER>'), (COGNITO_POOL_ID, '<POOL>')):
        if val and len(val) >= 4:
            parts.append((val, label))
    if RM_USER and '@' in RM_USER and len(RM_USER.split('@')[0]) >= 3:
        parts.append((RM_USER.split('@')[0], '<USER>'))
    parts.sort(key=lambda p: -len(p[0]))
    return parts


_SECRET_PARTS = _secret_parts()
_JWT_RE = re.compile(r'eyJ[A-Za-z0-9_\-]{5,}(?:\.[A-Za-z0-9_\-]+){1,2}')
_BEARER_RE = re.compile(r'(?i)bearer\s+[A-Za-z0-9_\-\.=]+')


def _redact(text):
    s = str(text)
    for needle, label in _SECRET_PARTS:
        s = s.replace(needle, label)
    s = _JWT_RE.sub('<TOKEN>', s)
    s = _BEARER_RE.sub('Bearer <TOKEN>', s)
    return s


def _mask(did):
    """기기 ID 가리기: 'ta7608-b580' → 'ta***b580'"""
    s = str(did or '')
    if len(s) <= 6:
        return '***'
    return '%s***%s' % (s[:2], s[-4:])


# ── 측정 이력 설정 ──────────────────────────────────────────────────────────
HISTORY_TABLE = 'tables/ringmac_history'
# 측정 종류 → (값 필드, 측정 시각 필드, 이력 행에 함께 넣을 필드, 이력 저장 실패 시 기기 행 갱신에서 뺄 필드)
HIST_GROUPS = {
    'hr':      {'value': 'hr',      'at': 'hr_at',      'extra': {},                           'drop': ('hr', 'hr_at')},
    'hrv':     {'value': 'hrv',     'at': 'hrv_at',     'extra': {},                           'drop': ('hrv', 'hrv_at')},
    'spo2':    {'value': 'spo2',    'at': 'spo2_at',    'extra': {'value_min': 'spo2_min'},   'drop': ('spo2', 'spo2_min', 'spo2_at')},
    'temp':    {'value': 'temp_c',  'at': 'temp_at',    'extra': {},                           'drop': ('temp_c', 'temp_at')},
    'battery': {'value': 'battery', 'at': 'battery_at', 'extra': {'unit': 'battery_unit'},    'drop': ('battery', 'battery_unit', 'battery_at')},
    'signal':  {'value': 'signal',  'at': 'signal_at',  'extra': {},                           'drop': ('signal', 'signal_at')},
    # 169차: 혈압 추이용. value=수축기, value_min=이완기, raw_value·raw_value_min=보정 전 값(링맥 제공값 그대로, 판정·등급 없음)
    'bp':      {'value': 'bp',      'at': 'bp_at',      'extra': {'value_min': 'bp_min', 'raw_value': 'bp_raw', 'raw_value_min': 'bp_raw_min'},
                'drop': ('bp', 'bp_min', 'bp_raw', 'bp_raw_min', 'bp_at')},
}


def _history_metrics():
    raw = (os.environ.get('HISTORY_METRICS') or '').strip().lower()
    if raw == 'none':
        return []
    if not raw:
        return list(HIST_GROUPS.keys())
    return [n for n in (x.strip() for x in raw.split(',')) if n in HIST_GROUPS]


HISTORY_METRICS = _history_metrics()

TABLE = 'tables/ringmac_devices'
SYNC_TABLE = 'tables/ringmac_sync'
SYNC_NAME = 'ringmac'
KST = timezone(timedelta(hours=9))

# 화면에서 사람이 입력하는 필드 — 수집 스크립트는 절대 쓰지 않는다
MANUAL_FIELDS = ('company_id', 'room_label', 'memo')


def now_kst_iso():
    return datetime.now(KST).isoformat(timespec='seconds')


# ── HTTP ────────────────────────────────────────────────────────────────────
def _request(method, url, retries=3, **kwargs):
    """429·5xx·네트워크 오류는 재시도. 4xx 는 그대로 돌려줌. (POST 는 호출하는 쪽에서 retries=1 로 중복 생성 방지)
    오류 메시지에는 주소를 가려서 담는다(공개 로그 보호)."""
    kwargs.setdefault('timeout', 30)
    last_err = ''
    for attempt in range(1, retries + 1):
        try:
            r = requests.request(method, url, **kwargs)
            if r.status_code == 429 or r.status_code >= 500:
                last_err = 'HTTP %s' % r.status_code
                if attempt < retries:
                    time.sleep(3 * attempt)
                    continue
            return r
        except requests.RequestException as e:
            last_err = _redact(e)
            if attempt < retries:
                time.sleep(3 * attempt)
    raise RuntimeError('%s %s 실패: %s' % (method, _redact(url), _redact(last_err)))


# ── 링맥 로그인(Cognito SRP, 선택) ──────────────────────────────────────────────
# 다시 해도 소용없는 실패(자격 증명·계정 상태 문제). 이 실행에서는 더 시도하지 않는다(반복 시도하면 Cognito 가 계정을 잠글 수 있음).
_FATAL_AUTH = ('NotAuthorizedException', 'ForceChangePasswordException', 'UserNotFoundException', 'UserNotConfirmedException',
               'PasswordResetRequiredException', 'ResourceNotFoundException', 'InvalidParameterException',
               'InvalidPasswordException', 'ValueError', 'ModuleNotFoundError', 'ImportError')
AUTH = {'token': None, 'exp': 0.0, 'dead': False, 'retry_at': 0.0, 'announced': False, 'last_authed': False}


def _cognito_login():
    """pycognito 로 SRP 로그인 → (액세스 토큰, 유효 초). 라이브러리는 로그인을 쓸 때만 불러온다(익명 모드에서는 불필요)."""
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    from pycognito.aws_srp import AWSSRP
    client = boto3.client('cognito-idp', region_name=COGNITO_REGION, config=Config(signature_version=UNSIGNED))   # 사용자 로그인은 AWS 키가 필요 없다
    # 주의: pycognito 는 pool_region 과 client 를 '동시에' 주면 ValueError 를 낸다 → 지역은 위 boto3 client 에만 지정한다.
    aws = AWSSRP(username=RM_USER, password=RM_PASS, pool_id=COGNITO_POOL_ID, client_id=COGNITO_CLIENT_ID, client=client)
    tokens = aws.authenticate_user()
    res = tokens.get('AuthenticationResult') if isinstance(tokens, dict) else None
    res = res or {}
    tok = res.get('AccessToken')
    if not tok:
        raise RuntimeError('AccessToken 없음')
    try:
        ttl = int(res.get('ExpiresIn') or 900)
    except (TypeError, ValueError):
        ttl = 900
    return tok, ttl


def get_token(force=False):
    """유효한 액세스 토큰(없으면 None → 익명 조회). 로그인 설정이 없으면 항상 None."""
    if not LOGIN_WANTED or AUTH['dead']:
        return None
    now = time.time()
    if not force and AUTH['token'] and now < AUTH['exp']:
        return AUTH['token']
    if now < AUTH['retry_at']:
        return None
    AUTH['token'] = None
    try:
        tok, ttl = _cognito_login()
    except Exception as e:
        resp = getattr(e, 'response', None)
        code = ''
        if isinstance(resp, dict):
            code = str((resp.get('Error') or {}).get('Code') or '')
        code = code or type(e).__name__
        if code in _FATAL_AUTH:
            AUTH['dead'] = True
            hint = ''
            if code == 'ForceChangePasswordException':
                hint = ' — 임시 비밀번호 상태입니다. 링맥 대시보드에서 새 비밀번호를 먼저 설정하세요'
            elif code == 'NotAuthorizedException':
                hint = ' — 사용자명·비밀번호 확인(Secret)'
            elif code in ('ResourceNotFoundException', 'InvalidParameterException'):
                hint = ' — 사용자 풀 ID·지역 확인(Secret)'
            if not hint and not isinstance(resp, dict):
                hint = ' — %s' % _redact(e)[:100]      # 라이브러리 사용 오류 등 원인 파악용(비밀 값은 _redact 로 가림)
            print('  [WARN] 링맥 로그인 실패(%s)%s → 이 실행은 익명 조회로 계속(재시도 안 함)' % (_redact(code)[:60], hint))
        else:
            AUTH['retry_at'] = now + 600
            print('  [WARN] 링맥 로그인 일시 실패(%s) → 10분 뒤 다시 시도, 그동안 익명 조회' % _redact(code)[:60])
        return None
    AUTH['token'] = tok
    AUTH['exp'] = now + max(60, min(ttl - 60, 840))
    if not AUTH['announced']:
        print('  [OK] 링맥 로그인 성공(토큰 약 %d분마다 자동 갱신)' % max(1, min(ttl - 60, 840) // 60))
        AUTH['announced'] = True
    return tok


# ── 업스트림 ────────────────────────────────────────────────────────────────
def fetch_upstream():
    url = '%s/%s/devices' % (RM_BASE, RM_VER)
    base_headers = {'Accept': 'application/json'}
    r = None
    AUTH['last_authed'] = False
    tok = get_token()
    for attempt in (1, 2):
        if not tok:
            break
        r = _request('GET', url, headers=dict(base_headers, Authorization='Bearer ' + tok))
        if r.status_code == 200:
            AUTH['last_authed'] = True
            break
        if r.status_code in (401, 403) and attempt == 1:
            print('  [WARN] 링맥이 토큰을 거부함(HTTP %s) → 다시 로그인' % r.status_code)
            tok = get_token(force=True)
            continue
        print('  [WARN] 로그인 조회 HTTP %s → 이번 회는 익명 조회로 대신함' % r.status_code)
        break
    if not AUTH['last_authed']:
        r = _request('GET', url, headers=base_headers)           # 익명 조회(로그인 안 쓰거나 실패했을 때)
    if r.status_code != 200:
        raise RuntimeError('링맥 목록 조회 HTTP %s: %s' % (r.status_code, _redact(r.text[:200])))
    j = r.json()
    devices = j.get('devices') if isinstance(j, dict) else j
    if not isinstance(devices, list):
        raise RuntimeError('링맥 응답 형식 이상(목록 아님)')
    return [d for d in devices if isinstance(d, dict) and d.get('device_id')]


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _valid(v, lo, hi):
    """0·255(기기 대체값)와 범위 밖 값은 None"""
    n = _num(v)
    if n is None or n in (0.0, 255.0) or n < lo or n > hi:
        return None
    return n


def _int_or_float(n):
    if n is None:
        return None
    return int(n) if float(n).is_integer() else round(n, 1)


def build_fields(d, collected_at):
    """업스트림 기기 1개 → ringmac_devices 필드(수동 입력 필드 제외)"""
    latest = d.get('latest') if isinstance(d.get('latest'), dict) else {}

    def rec(name):
        x = latest.get(name)
        return x if isinstance(x, dict) else {}

    kind = str(d.get('kind') or 'unknown')
    hr, hrv, spo2, temp, bat, sig = rec('hr'), rec('hrv'), rec('spo2'), rec('temperature'), rec('battery'), rec('signal')

    hr_v = _valid(hr.get('value'), 20, 250)
    hrv_v = _valid(hrv.get('value'), 1, 500)
    spo2_v = _valid(spo2.get('value'), 50, 100)
    spo2_min = _valid(spo2.get('value_min'), 50, 100)
    temp_raw = _valid(temp.get('value'), 200, 450)          # 0.1℃ 정수(365 = 36.5℃)
    temp_v = round(temp_raw / 10.0, 1) if temp_raw is not None else None

    unit = str(bat.get('unit') or ('mV' if kind == 'gateway' else 'percent'))
    if unit == 'mV':
        bat_v = _valid(bat.get('value'), 2500, 5000)
    else:
        unit = 'percent'
        bat_v = _valid(bat.get('value'), 1, 100)

    sig_n = _num(sig.get('value'))
    sig_v = sig_n if (sig_n is not None and 0 <= sig_n <= 31) else None      # LTE CSQ 0..31 (0 은 유효값)

    def at(rec_, value):
        return str(rec_.get('last_measured_at')) if (value is not None and rec_.get('last_measured_at')) else None

    demo = _num(d.get('demo_since'))

    # 링맥이 준 값 그대로(범위·대체값 필터 없음, 변환 없음)
    bp = rec('bp')
    bp_at = str(bp.get('last_measured_at')) if bp.get('last_measured_at') else None
    ota = d.get('ota_note')
    tz = _num(d.get('tz_offset_min'))
    try:
        raw_json = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    except (TypeError, ValueError):
        raw_json = None
    return {
        'device_id': str(d.get('device_id')),
        'display_name': str(d.get('display_name') or d.get('device_id')),
        'kind': kind,
        'gateway': str(d.get('gateway')) if d.get('gateway') else None,
        'fw': str(d.get('fw')) if d.get('fw') else None,
        'active': True,
        'demo_since': int(demo) if demo is not None else None,
        'last_sync_at': str(d.get('last_sync_at')) if d.get('last_sync_at') else None,
        'hr': _int_or_float(hr_v), 'hr_at': at(hr, hr_v),
        'hrv': _int_or_float(hrv_v), 'hrv_at': at(hrv, hrv_v),
        'spo2': _int_or_float(spo2_v), 'spo2_min': _int_or_float(spo2_min), 'spo2_at': at(spo2, spo2_v),
        'temp_c': temp_v, 'temp_at': at(temp, temp_v),
        'battery': _int_or_float(bat_v), 'battery_unit': unit if bat_v is not None else None, 'battery_at': at(bat, bat_v),
        'signal': _int_or_float(sig_v), 'signal_at': at(sig, sig_v),
        'bp': _int_or_float(_num(bp.get('value'))), 'bp_min': _int_or_float(_num(bp.get('value_min'))),
        'bp_raw': _int_or_float(_num(bp.get('raw_value'))), 'bp_raw_min': _int_or_float(_num(bp.get('raw_value_min'))), 'bp_at': bp_at,
        'ota_note': str(ota) if ota not in (None, '') else None,
        'tz_offset_min': _int_or_float(tz),
        'raw_json': raw_json,
        'collected_at': collected_at,
    }


# ── Table API ───────────────────────────────────────────────────────────────
def fetch_existing():
    rows, page = [], 1
    while True:
        r = _request('GET', '%s/%s' % (TABLE_API_BASE, TABLE), params={'limit': 500, 'page': page})
        if r.status_code != 200:
            raise RuntimeError('ringmac_devices 조회 HTTP %s: %s' % (r.status_code, _redact(r.text[:200])))
        j = r.json()
        data = j.get('data') or []
        rows.extend(data)
        if len(data) < 500 or len(rows) >= (j.get('total') or 0):
            break
        page += 1
    by_id, dup = {}, 0
    for row in rows:
        did = row.get('device_id')
        if not did:
            continue
        if did in by_id:
            dup += 1
            continue
        by_id[did] = row
    if dup:
        print('  [WARN] device_id 중복 행 %d개 발견 → 첫 행만 갱신(나머지는 건드리지 않음)' % dup)
    return by_id


def _same(a, b):
    empty = (None, '')
    if a in empty and b in empty:
        return True
    try:
        return a == b or (_num(a) is not None and _num(b) is not None and abs(_num(a) - _num(b)) < 1e-9)
    except Exception:
        return a == b


def changed_fields(row, fields):
    """저장된 행과 다른 필드만. collected_at 만 다른 경우는 변경으로 치지 않음."""
    return {k: v for k, v in fields.items() if k != 'collected_at' and not _same(row.get(k), v)}


def table_post(body):
    r = _request('POST', '%s/%s' % (TABLE_API_BASE, TABLE), retries=1, json=body)
    return r.status_code in (200, 201), r.status_code


def table_patch(rec_id, body):
    r = _request('PATCH', '%s/%s/%s' % (TABLE_API_BASE, TABLE, rec_id), json=body)
    return r.status_code in (200, 201, 204), r.status_code


# ── 측정 이력 (tables/ringmac_history) ────────────────────────────────────────
def kst_date(measured_at, fallback):
    """측정 시각(ISO, 보통 UTC) → 한국시간(KST) 날짜 'YYYY-MM-DD'. 해석 못 하면 수집 시각의 날짜."""
    s = str(measured_at or '').strip()
    try:
        t = datetime.fromisoformat(s.replace('Z', '+00:00'))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t.astimezone(KST).strftime('%Y-%m-%d')
    except Exception:
        return str(fallback or '')[:10]


def new_measurements(fields, row, collected_at):
    """이번 회에 도착한 새 측정 목록 [(종류, 이력 행)]. row=None(처음 보는 기기)이면 값이 있는 항목 전부.
    '새 측정' = 측정 시각이 있고 값이 있으며, 저장된 기기 행의 측정 시각과 다른 것."""
    out = []
    for metric in HISTORY_METRICS:
        g = HIST_GROUPS[metric]
        at, value = fields.get(g['at']), fields.get(g['value'])
        if at is None or value is None:
            continue
        if metric == 'bp':                      # 혈압 0 이하는 '값 없음' 대체값일 수 있어 추이에 넣지 않음(기기 행에는 그대로 저장)
            bpn = _num(value)
            if bpn is None or bpn <= 0:
                continue
        if row is not None and _same(row.get(g['at']), at):
            continue
        body = {
            'device_id': fields['device_id'], 'kind': fields['kind'], 'gateway': fields['gateway'],
            'metric': metric, 'value': value,
            'measured_at': str(at), 'measured_date': kst_date(at, collected_at),
            'collected_at': collected_at,
        }
        for dst, src in g['extra'].items():
            if fields.get(src) is not None:
                body[dst] = fields[src]
        out.append((metric, body))
    return out


def history_post(body):
    """이력 1건 추가. 중복 생성을 막으려고 재시도 없이 1회만 보낸다(실패하면 호출한 쪽이 다음 회로 미룸)."""
    try:
        r = _request('POST', '%s/%s' % (TABLE_API_BASE, HISTORY_TABLE), retries=1, json=body)
        return r.status_code in (200, 201)
    except Exception as e:
        print('    [WARN] 이력 저장 예외: %s' % _redact(e)[:150])
        return False


# ── 수집 생존 신호 (tables/ringmac_sync, name='ringmac' 1행) ───────────────────
def _hb_find():
    r = _request('GET', '%s/%s' % (TABLE_API_BASE, SYNC_TABLE), params={'limit': 100})
    if r.status_code != 200:
        return None
    for row in (r.json().get('data') or []):
        if row.get('name') == SYNC_NAME and row.get('id'):
            return row['id']
    return None


def heartbeat(state, body):
    """생존 신호 기록. 실패해도 수집을 멈추지 않는다. DRY_RUN 에서는 쓰지 않는다."""
    if DRY_RUN:
        return
    try:
        for _ in range(2):
            if not state.get('hb_id'):
                state['hb_id'] = _hb_find()
            if state.get('hb_id'):
                r = _request('PATCH', '%s/%s/%s' % (TABLE_API_BASE, SYNC_TABLE, state['hb_id']), json=body)
                if r.status_code in (200, 201, 204):
                    return
                if r.status_code == 404:
                    state['hb_id'] = None
                    continue
                print('  [WARN] 생존 신호 갱신 HTTP %s' % r.status_code)
                return
            r = _request('POST', '%s/%s' % (TABLE_API_BASE, SYNC_TABLE), retries=1, json=dict(body, name=SYNC_NAME))
            if r.status_code in (200, 201):
                try:
                    state['hb_id'] = r.json().get('id')
                except Exception:
                    state['hb_id'] = None
                return
            print('  [WARN] 생존 신호 생성 HTTP %s' % r.status_code)
            return
    except Exception as e:
        print('  [WARN] 생존 신호 기록 실패(수집은 계속): %s' % _redact(e)[:150])


# ── 1회 수집 ────────────────────────────────────────────────────────────────
def run_once(collected_at):
    """링맥 → ringmac_devices 한 번 반영. 실패하면 RuntimeError. 반환: 통계 dict"""
    upstream = fetch_upstream()
    if not upstream:
        raise RuntimeError('링맥 기기 목록이 비어 있음(기존 데이터는 비활성 처리하지 않고 건너뜀)')
    existing = fetch_existing()                      # 못 읽으면 예외 → 중복 생성 방지를 위해 이번 회 중단

    seen = set()
    st = {'total': len(upstream), 'gateways': 0, 'new': 0, 'upd': 0, 'same': 0, 'off': 0, 'fail': 0, 'kinds': {},
          'hist': 0, 'hist_fail': 0}

    for d in upstream:
        fields = build_fields(d, collected_at)
        did = fields['device_id']
        seen.add(did)
        st['kinds'][fields['kind']] = st['kinds'].get(fields['kind'], 0) + 1
        if fields['kind'] == 'gateway':
            st['gateways'] += 1
        row = existing.get(did)

        if row is None:                                # 처음 보는 기기 → 자동 등록
            st['new'] += 1
            print('    [NEW] %s (%s)' % (_mask(did), fields['kind']))
            if DRY_RUN:
                if HISTORY_METRICS:
                    st['hist'] += len(new_measurements(fields, None, collected_at))
                continue
            ok, code = table_post(fields)
            if not ok:
                st['fail'] += 1
                st['new'] -= 1
                print('    [FAIL] 생성 실패 %s → HTTP %s' % (_mask(did), code))
            elif HISTORY_METRICS:
                # 기기 행이 만들어진 뒤에만 이력을 쓴다(만들기 실패 시 다음 회에 새 기기로 다시 처리되므로 중복 방지)
                for metric, body in new_measurements(fields, None, collected_at):
                    if history_post(body):
                        st['hist'] += 1
                    else:
                        st['hist_fail'] += 1
                        print('    [FAIL] 이력 저장 실패 %s %s' % (_mask(did), metric))
            continue

        # 새 측정이 도착했으면 이력에 먼저 기록. 실패한 항목은 기기 행에도 반영하지 않아 다음 회에 다시 새 측정으로 잡힘
        if HISTORY_METRICS:
            items = new_measurements(fields, row, collected_at)
            if items and DRY_RUN:
                st['hist'] += len(items)
            elif items:
                fields = dict(fields)
                for metric, body in items:
                    if history_post(body):
                        st['hist'] += 1
                    else:
                        st['hist_fail'] += 1
                        for k in HIST_GROUPS[metric]['drop']:
                            fields.pop(k, None)
                        print('    [FAIL] 이력 저장 실패 %s %s → 기기 행 갱신도 미룸(다음 회 재시도)' % (_mask(did), metric))

        diff = changed_fields(row, fields)
        if not diff:
            st['same'] += 1
            continue
        st['upd'] += 1
        diff['collected_at'] = collected_at
        if DRY_RUN:
            continue
        ok, code = table_patch(row.get('id'), diff)
        if not ok:
            st['fail'] += 1
            st['upd'] -= 1
            print('    [FAIL] 갱신 실패 %s → HTTP %s' % (_mask(did), code))

    # 업스트림에서 사라진 기기 → 삭제하지 않고 비활성만
    # 로그인을 쓰는 설정인데 이번 회가 익명 조회였다면, 로그인해야 보이는 기기(시계 등)가 목록에 없는 것이므로 비활성 처리를 건너뛴다.
    skip_off = LOGIN_WANTED and not AUTH['last_authed']
    if skip_off:
        print('    [SKIP] 익명 조회 회차 → 목록에 없는 기기 비활성 처리를 건너뜀')
    st['auth'] = bool(AUTH['last_authed'])
    for did, row in existing.items():
        if skip_off or did in seen or row.get('active') is False:
            continue
        st['off'] += 1
        print('    [OFF] %s → 업스트림 목록에 없음%s' % (_mask(did), '(비활성 예정)' if DRY_RUN else '(비활성 처리)'))
        if DRY_RUN:
            continue
        ok, code = table_patch(row.get('id'), {'active': False, 'collected_at': collected_at})
        if not ok:
            st['fail'] += 1
            st['off'] -= 1
            print('    [FAIL] 비활성 실패 %s → HTTP %s' % (_mask(did), code))
    return st


# ── 메인 ────────────────────────────────────────────────────────────────────
def main():
    loop = RUN_MINUTES > 0
    print('=' * 60)
    print('  ▶ 스크립트: sync_ringmac.py  (링맥 최신값 → ringmac_devices, 공개 로그 비식별 버전)')
    print('  시작 시각  : %s KST' % now_kst_iso())
    print('  업스트림   : %s  (읽기 전용 호출)' % ('%s/%s/devices' % (RM_BASE, RM_VER) if RM_BASE == DEFAULT_RM_BASE else '(Secret 으로 지정됨 — 비공개)'))
    print('  링맥 로그인: %s' % ('사용(Secret 3종 확인됨 — 값은 출력하지 않음)' if LOGIN_WANTED else '건너뜀(RINGMAC_USERNAME·RINGMAC_PASSWORD·RINGMAC_COGNITO_POOL_ID 중 비어 있음) → 익명 조회'))
    print('  DRY_RUN    : %s' % ('✅ ON  — 1회만, 저장 없이 계획만 출력' if DRY_RUN else '❌ OFF — Table API 에 저장'))
    print('  실행 방식  : %s' % ('반복 — %d분 동안 %d초 간격' % (RUN_MINUTES, INTERVAL_SEC) if loop else '1회 실행'))
    print('  측정 이력  : %s' % (', '.join(HISTORY_METRICS) + ' → tables/ringmac_history' if HISTORY_METRICS else '끔(HISTORY_METRICS=none)'))
    print('  로그 보호  : Table API 주소·측정값·로그인 정보 미출력, 기기 ID 마스킹')
    print('=' * 60)

    if not TABLE_API_BASE:
        print('[ERR] AURAP_TABLE_API_BASE 가 비어 있습니다(Secrets 확인). 중단합니다.')
        sys.exit(1)

    started = time.time()
    deadline = started + RUN_MINUTES * 60 if loop else None
    run_until = (datetime.now(KST) + timedelta(minutes=RUN_MINUTES)).isoformat(timespec='seconds') if loop else ''
    state = {'hb_id': None}
    cycle = fails = new_total = 0
    last_st = None

    while True:
        cycle += 1
        t0 = time.time()
        collected_at = now_kst_iso()
        err = ''
        st = None
        try:
            st = run_once(collected_at)
            last_st = st
            new_total += st['new']
            if st['fail'] or st['hist_fail']:
                err = '일부 저장 실패 %d건(이력 %d건)' % (st['fail'] + st['hist_fail'], st['hist_fail'])
            print('  [%s] #%d 기기 %d대(게이트웨이 %d) · 신규 %d / 갱신 %d / 변경 없음 %d / 비활성 %d / 실패 %d · 이력 %s%d건 · %s' % (
                collected_at[11:19], cycle, st['total'], st['gateways'], st['new'], st['upd'], st['same'], st['off'], st['fail'],
                '(예정) ' if DRY_RUN else '+', st['hist'], '로그인 조회' if st.get('auth') else '익명 조회'))
        except Exception as e:
            err = _redact(e)[:200]
            print('  [%s] #%d [ERR] %s' % (collected_at[11:19], cycle, err))

        fails = fails + 1 if err else 0
        hb = {'last_run_at': collected_at, 'last_error': err, 'interval_sec': INTERVAL_SEC if loop else 0, 'run_until': run_until}
        if st is not None:
            hb.update({'device_count': st['total'], 'gateway_count': st['gateways'], 'new_total': new_total})
        if not err:
            hb['last_ok_at'] = collected_at
        heartbeat(state, hb)

        if not loop:
            break
        if fails >= MAX_FAILS:
            print('[ERR] 연속 %d회 실패 → 종료합니다(다음 예약 실행이 이어받음).' % fails)
            sys.exit(1)
        wait = max(1.0, t0 + INTERVAL_SEC - time.time())
        if time.time() + wait >= deadline:
            break
        time.sleep(wait)

    print('\n' + '=' * 60)
    print('  ✅ 링맥 수집 종료%s — 총 %d회 실행, 새로 등록된 기기 %d대' % ('  [DRY_RUN — 저장 없음]' if DRY_RUN else '', cycle, new_total))
    if last_st:
        print('  마지막 회: 기기 %d대 %s' % (last_st['total'], ', '.join('%s %d' % (k, n) for k, n in sorted(last_st['kinds'].items()))))
    print('=' * 60)
    if not loop and fails:
        sys.exit(1)


if __name__ == '__main__':
    main()
