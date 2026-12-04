#!/usr/bin/env python3
"""
링맥(RingMac) 기기 최신값 수집 → aurap Table API `ringmac_devices` 저장
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- 업스트림 : GET {RINGMAC_API_BASE}/{RINGMAC_API_VERSION}/devices   (기본 https://api.dev.ringmac.com/v3, 인증 없음 · dev 서버)
             → 기기별 `latest`(심박·HRV·SpO2·체온·배터리·신호)만 읽음. 읽기 전용 호출만 한다(등록·수정·삭제·restart 호출 없음).
- 저장     : tables/ringmac_devices (device_id 기준 upsert). 화면(ringmac.html)은 이 테이블만 읽는다 — 브라우저는 링맥을 직접 부르지 않음(CORS 차단됨).
- 자동 등록 : 게이트웨이가 설치·활성화되면 링맥 목록에 기기가 자동으로 올라온다 → 이 스크립트가 처음 보는 device_id 를 그대로 새 행으로 만든다(사람이 고르지 않음).
             기관(company_id)은 기기별이 아니라 '게이트웨이'에 한 번 지정하면 그 게이트웨이에 연결된 기기가 따라간다(화면에서 처리, 이 스크립트는 관여하지 않음).
- 반복 수집 : RUN_MINUTES>0 이면 INTERVAL_SEC(기본 60초)마다 반복한다(예: 340분 동안 1분 간격). 0 이면 1회만 실행하고 끝낸다.
             매 회 `tables/ringmac_sync`(name='ringmac' 1행)에 '마지막 실행·마지막 성공·오류'를 기록 → 화면이 수집 멈춤을 알아챈다.
             한 회가 실패해도 다음 회에서 다시 시도하고, 연속 MAX_FAILS 회 실패하면 종료(실패 표시)한다.
- 건드리지 않는 필드 : company_id · room_label · memo (화면에서 슈퍼관리자가 입력). 이 스크립트는 읽지도 덮어쓰지도 않는다.
- 업스트림 목록에서 사라진 기기는 삭제하지 않고 active=false 로만 바꾼다(다시 나타나면 true).
- 값 처리 : 0·255 는 기기 대체값이라 버림 / 범위 밖 값 버림 / 체온은 0.1℃ 정수 ÷10.
- 링맥 제공값 전부 저장(139차) : 혈압(latest.bp 의 value·value_min·raw_value·raw_value_min·측정 시각), ota_note, tz_offset_min 은 변환·판정 없이 그대로 저장하고,
             기기 1건의 응답 원본 JSON 전체를 raw_json(문자열)에 저장한다(링맥이 새 항목을 추가해도 화면 '링맥 원본 데이터'에 자동 반영). 혈압은 이력(ringmac_history)에는 쌓지 않는다.
- 바뀐 값이 없는 기기는 쓰지 않는다(Table API 호출 최소화).  업스트림 응답이 비어 있으면 그 회는 아무것도 바꾸지 않고 실패로 친다.
- DRY_RUN=1 : 1회만 실행. 업스트림만 읽고 저장 계획(생성·갱신·비활성 건수와 샘플)만 출력. Table API 는 읽기만 하고 생존 신호도 쓰지 않는다.
- 측정 이력 : 기기의 측정 시각(hr_at 등)이 저장된 값과 달라졌을 때(= 새 측정이 도착했을 때) tables/ringmac_history 에 1건씩 추가한다.
             (심박·HRV·산소·체온·배터리·신호, 같은 측정은 한 번만). 이력 저장이 실패하면 그 측정 항목은 기기 행에도 반영하지 않아 다음 회에 다시 시도한다.
             드물게 '이력은 저장됐는데 기기 행 갱신이 실패'하면 다음 회에 같은 측정이 한 번 더 기록될 수 있다 → 일별 요약(summarize_ringmac.py)이 (기기·종류·측정시각)으로 중복을 제거한다.
             일별 요약은 이 스크립트가 아니라 summarize_ringmac.py 가 따로 계산한다.
- 알람·알림톡 : 연동하지 않는다. alarm_grade·daily_vitals 는 읽지도 쓰지도 않는다(링맥은 별도 테이블).
- 환경변수 : AURAP_TABLE_API_BASE(필수), RINGMAC_API_BASE, RINGMAC_API_VERSION, DRY_RUN, RUN_MINUTES(기본 0), INTERVAL_SEC(기본 60, 최소 30),
             HISTORY_METRICS(기본 hr,hrv,spo2,temp,battery,signal — 쉼표로 일부만 지정, 'none' 이면 이력 저장 끔)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta

import requests

TABLE_API_BASE = os.environ.get('AURAP_TABLE_API_BASE', '').strip().rstrip('/')
RM_BASE = (os.environ.get('RINGMAC_API_BASE') or 'https://api.dev.ringmac.com').strip().rstrip('/')
RM_VER = (os.environ.get('RINGMAC_API_VERSION') or 'v3').strip().strip('/')
DRY_RUN = os.environ.get('DRY_RUN', '0').strip() == '1'


def _env_int(name, default):
    try:
        return int(float((os.environ.get(name) or '').strip() or default))
    except (TypeError, ValueError):
        return default


RUN_MINUTES = 0 if DRY_RUN else max(0, _env_int('RUN_MINUTES', 0))
INTERVAL_SEC = max(30, _env_int('INTERVAL_SEC', 60))
MAX_FAILS = 10          # 연속 실패 허용 횟수(1분 간격이면 약 10분)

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
    """429·5xx·네트워크 오류는 재시도. 4xx 는 그대로 돌려줌. (POST 는 호출하는 쪽에서 retries=1 로 중복 생성 방지)"""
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
            last_err = str(e)
            if attempt < retries:
                time.sleep(3 * attempt)
    raise RuntimeError('%s %s 실패: %s' % (method, url, last_err))


# ── 업스트림 ────────────────────────────────────────────────────────────────
def fetch_upstream():
    url = '%s/%s/devices' % (RM_BASE, RM_VER)
    r = _request('GET', url, headers={'Accept': 'application/json'})
    if r.status_code != 200:
        raise RuntimeError('링맥 목록 조회 HTTP %s: %s' % (r.status_code, r.text[:200]))
    j = r.json()
    devices = j.get('devices') if isinstance(j, dict) else j
    if not isinstance(devices, list):
        raise RuntimeError('링맥 응답 형식 이상(목록 아님): %s' % str(j)[:200])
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
            raise RuntimeError('ringmac_devices 조회 HTTP %s: %s' % (r.status_code, r.text[:200]))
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
        print('    [WARN] 이력 저장 예외: %s' % e)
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
        print('  [WARN] 생존 신호 기록 실패(수집은 계속): %s' % e)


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
    shown = 0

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
            print('    [NEW] %s (%s) gateway=%s hr=%s hrv=%s spo2=%s temp=%s bat=%s%s' % (
                did, fields['kind'], fields['gateway'] or '-', fields['hr'], fields['hrv'], fields['spo2'],
                fields['temp_c'], fields['battery'], fields['battery_unit'] or ''))
            if DRY_RUN:
                if HISTORY_METRICS:
                    st['hist'] += len(new_measurements(fields, None, collected_at))
                continue
            ok, code = table_post(fields)
            if not ok:
                st['fail'] += 1
                st['new'] -= 1
                print('    [FAIL] 생성 실패 %s → HTTP %s' % (did, code))
            elif HISTORY_METRICS:
                # 기기 행이 만들어진 뒤에만 이력을 쓴다(만들기 실패 시 다음 회에 새 기기로 다시 처리되므로 중복 방지)
                for metric, body in new_measurements(fields, None, collected_at):
                    if history_post(body):
                        st['hist'] += 1
                    else:
                        st['hist_fail'] += 1
                        print('    [FAIL] 이력 저장 실패 %s %s' % (did, metric))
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
                        print('    [FAIL] 이력 저장 실패 %s %s → 기기 행 갱신도 미룸(다음 회 재시도)' % (did, metric))

        diff = changed_fields(row, fields)
        if not diff:
            st['same'] += 1
            continue
        st['upd'] += 1
        diff['collected_at'] = collected_at
        if DRY_RUN:
            if shown < 5:
                shown += 1
                print('    [UPD] %s 바뀐 필드: %s' % (did, ', '.join(sorted(k for k in diff if k != 'collected_at'))))
            continue
        ok, code = table_patch(row.get('id'), diff)
        if not ok:
            st['fail'] += 1
            st['upd'] -= 1
            print('    [FAIL] 갱신 실패 %s → HTTP %s' % (did, code))

    # 업스트림에서 사라진 기기 → 삭제하지 않고 비활성만
    for did, row in existing.items():
        if did in seen or row.get('active') is False:
            continue
        st['off'] += 1
        print('    [OFF] %s → 업스트림 목록에 없음%s' % (did, '(비활성 예정)' if DRY_RUN else '(비활성 처리)'))
        if DRY_RUN:
            continue
        ok, code = table_patch(row.get('id'), {'active': False, 'collected_at': collected_at})
        if not ok:
            st['fail'] += 1
            st['off'] -= 1
            print('    [FAIL] 비활성 실패 %s → HTTP %s' % (did, code))
    return st


# ── 메인 ────────────────────────────────────────────────────────────────────
def main():
    loop = RUN_MINUTES > 0
    print('=' * 60)
    print('  ▶ 스크립트: sync_ringmac.py  (링맥 최신값 → ringmac_devices)')
    print('  시작 시각  : %s KST' % now_kst_iso())
    print('  업스트림   : %s/%s/devices  (읽기 전용 호출)' % (RM_BASE, RM_VER))
    print('  DRY_RUN    : %s' % ('✅ ON  — 1회만, 저장 없이 계획만 출력' if DRY_RUN else '❌ OFF — Table API 에 저장'))
    print('  실행 방식  : %s' % ('반복 — %d분 동안 %d초 간격' % (RUN_MINUTES, INTERVAL_SEC) if loop else '1회 실행'))
    print('  측정 이력  : %s' % (', '.join(HISTORY_METRICS) + ' → tables/ringmac_history' if HISTORY_METRICS else '끔(HISTORY_METRICS=none)'))
    print('  알람·알림톡: 연동 없음 (alarm_grade·daily_vitals 미사용)')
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
            print('  [%s] #%d 기기 %d대(게이트웨이 %d) · 신규 %d / 갱신 %d / 변경 없음 %d / 비활성 %d / 실패 %d · 이력 %s%d건' % (
                collected_at[11:19], cycle, st['total'], st['gateways'], st['new'], st['upd'], st['same'], st['off'], st['fail'],
                '(예정) ' if DRY_RUN else '+', st['hist']))
        except Exception as e:
            err = str(e)[:200]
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
