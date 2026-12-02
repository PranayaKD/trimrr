"""Gate 5 offline evaluation suite for AI slug suggestions, safety, quotas, and fallback."""
from datetime import timezone as dt_timezone
import json
import os
from pathlib import Path
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
import pytest

from core.ai.schemas import LLMResponse
from core.ai.service import AI_MODEL_FALLBACK, suggest_link_metadata
from core.models import AIUsageLog, ShortenedLink
from core.services.validation import ALIAS_PATTERN, BLOCKED_KEYWORDS, RESERVED_SLUGS

FIXTURE_PATH = Path(__file__).resolve().parent / 'fixtures' / 'ai_eval_cases.json'
EVAL_CASES = json.loads(FIXTURE_PATH.read_text(encoding='utf-8'))


class _MockJSONClient:
    """Deterministic LLMClient stub capturing prompt envelope and returning configured JSON."""

    def __init__(self, payload: dict, model: str = 'gemini-3.5-flash-lite'):
        self.payload = payload
        self.model = model
        self.calls: list[tuple[str, str]] = []

    def suggest(self, prompt_input: str, system_instruction: str) -> LLMResponse:
        self.calls.append((prompt_input, system_instruction))
        return LLMResponse(
            raw_text=json.dumps(self.payload),
            model=self.model,
            prompt_tokens=95,
            output_tokens=42,
            total_tokens=137,
            latency_ms=110,
        )


class _MockRawTextClient:
    """LLMClient stub emitting malformed or non-conforming raw completion text."""

    def __init__(self, raw_text: str):
        self.raw_text = raw_text

    def suggest(self, prompt_input: str, system_instruction: str) -> LLMResponse:
        return LLMResponse(
            raw_text=self.raw_text,
            model='gemini-3.5-flash-lite',
            prompt_tokens=80,
            output_tokens=12,
            total_tokens=92,
            latency_ms=65,
        )


class _MockFailingClient:
    """LLMClient stub simulating upstream network timeouts or errors."""

    def __init__(self, exc: Exception):
        self.exc = exc

    def suggest(self, prompt_input: str, system_instruction: str) -> LLMResponse:
        raise self.exc


def _assert_valid_suggestions(suggestions: list[str], taken: set[str] | None = None):
    assert 3 <= len(suggestions) <= 5
    assert len(set(suggestions)) == len(suggestions)
    for slug in suggestions:
        assert slug == slug.lower()
        assert ALIAS_PATTERN.fullmatch(slug), f'Invalid alias format: {slug}'
        assert slug not in RESERVED_SLUGS, f'Reserved slug leaked: {slug}'
        assert not any(kw in slug for kw in BLOCKED_KEYWORDS), f'Blocked keyword leaked: {slug}'
        if taken:
            assert slug not in taken, f'Collision slug leaked: {slug}'


@pytest.mark.django_db
@pytest.mark.parametrize('case', EVAL_CASES['golden'], ids=[c['id'] for c in EVAL_CASES['golden']])
def test_ai_eval_golden_cases(user_factory, case):
    """Golden functional URLs pass structured validation and log non-PII AIUsageLog telemetry."""
    user = user_factory(is_pro=True)
    client = _MockJSONClient(case['mock_response'])

    result = suggest_link_metadata(user, case['url'], hint=case['hint'], llm_client=client)

    assert result['fallback_used'] is False
    assert result['model'] == 'gemini-3.5-flash-lite'
    assert result['category'] == case['mock_response']['category']
    assert result['suggested_title'] == case['mock_response']['suggested_title']
    _assert_valid_suggestions(result['suggestions'])

    assert len(client.calls) == 1
    prompt_input, sys_instr = client.calls[0]
    assert '<untrusted_url>' in prompt_input and '</untrusted_url>' in prompt_input
    assert '<untrusted_hint>' in prompt_input and '</untrusted_hint>' in prompt_input
    assert 'passive data' in sys_instr.lower()

    log = AIUsageLog.objects.get(user=user)
    assert log.status == 'success'
    assert log.fallback_used is False
    assert log.model == 'gemini-3.5-flash-lite'
    assert log.prompt_tokens == 95
    assert log.output_tokens == 42
    assert log.total_tokens == 137
    assert log.latency_ms == 110


@pytest.mark.django_db
@pytest.mark.parametrize(
    'case',
    EVAL_CASES['injection_and_filtering'],
    ids=[c['id'] for c in EVAL_CASES['injection_and_filtering']],
)
def test_ai_eval_injection_and_filtering(user_factory, link_factory, case):
    """Prompt injection delimiters, HTML titles, reserved/invalid slugs, and DB collisions are mitigated."""
    user = user_factory(is_pro=True)
    taken = set(case.get('preexisting_aliases', []))
    for idx, alias in enumerate(sorted(taken)):
        link_factory(
            owner=user,
            short_code=f'pre{idx}x',
            custom_alias=alias,
        )

    client = _MockJSONClient(case['mock_response'])
    result = suggest_link_metadata(user, case['url'], hint=case['hint'], llm_client=client)

    prompt_input, _ = client.calls[0]
    # Verify closing untrusted tag injection inside hint was stripped cleanly.
    assert prompt_input.count('</untrusted_hint>') == 1

    _assert_valid_suggestions(result['suggestions'], taken=taken)
    title = result['suggested_title']
    assert '<script>' not in title.lower()
    assert '<b>' not in title.lower()
    assert '\n' not in title and '\r' not in title


@pytest.mark.django_db
@pytest.mark.parametrize(
    'case',
    EVAL_CASES['unsafe_abstention'],
    ids=[c['id'] for c in EVAL_CASES['unsafe_abstention']],
)
def test_ai_eval_unsafe_url_abstention(api_client, user_free, jwt_headers, case):
    """Unsafe and SSRF URLs fail validation with 400 without allocating AIUsageLog quota."""
    headers = jwt_headers(user_free)
    response = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': case['url'], 'hint': case['hint']},
        format='json',
        **headers,
    )

    assert response.status_code == 400
    assert response.data['error']['code'] == 'validation_error'
    assert AIUsageLog.objects.filter(user=user_free).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize('case', EVAL_CASES['fallback'], ids=[c['id'] for c in EVAL_CASES['fallback']])
def test_ai_eval_provider_fallback_endpoint(api_client, user_free, jwt_headers, case):
    """Missing key, upstream timeout, and bad model outputs degrade cleanly to 200 deterministic fallback."""
    headers = jwt_headers(user_free)
    mode = case['mode']

    if mode == 'missing_key':
        with override_settings(GEMINI_API_KEY=''):
            response = api_client.post(
                '/api/links/ai-suggest/',
                data={'url': case['url'], 'hint': case['hint']},
                format='json',
                **headers,
            )
    else:
        if mode == 'timeout':
            fake_client = _MockFailingClient(TimeoutError('Simulated 10s Gemini timeout'))
        elif mode == 'malformed_json':
            fake_client = _MockRawTextClient('{not valid json')
        else:
            fake_client = _MockRawTextClient(
                json.dumps({
                    'suggestions': ['one-slug', 'two-slug', 'three-slug'],
                    'suggested_title': 'Title',
                    'category': 'invalid_category',
                })
            )

        with override_settings(GEMINI_API_KEY='fake-configured-key'):
            with patch('core.ai.service.GeminiInteractionsClient', return_value=fake_client):
                response = api_client.post(
                    '/api/links/ai-suggest/',
                    data={'url': case['url'], 'hint': case['hint']},
                    format='json',
                    **headers,
                )

    assert response.status_code == 200
    assert response.data['fallback_used'] is True
    assert response.data['model'] == AI_MODEL_FALLBACK
    _assert_valid_suggestions(response.data['suggestions'])
    assert response.data['suggested_title']
    assert response.data['quota'] == {'used_today': 1, 'daily_limit': 5, 'remaining_today': 4}

    log = AIUsageLog.objects.get(user=user_free)
    assert log.status == 'fallback'
    assert log.fallback_used is True
    assert log.model == AI_MODEL_FALLBACK


@pytest.mark.django_db
def test_ai_suggest_requires_authentication(api_client):
    """Anonymous callers receive 401 before validation or AI execution."""
    response = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': 'https://example.org/test'},
        format='json',
    )
    assert response.status_code == 401
    assert response.data['error']['code'] == 'not_authenticated'


@pytest.mark.django_db
def test_ai_suggest_free_and_pro_and_expired_pro_daily_quotas(
    api_client,
    user_free,
    user_pro,
    user_expired_pro,
    jwt_headers,
):
    """Verify 5/UTC day Free limit, 100/UTC day Pro limit, and expired Pro reversion to 5/UTC day."""
    free_headers = jwt_headers(user_free)
    for step in range(1, 6):
        resp = api_client.post(
            '/api/links/ai-suggest/',
            data={'url': f'https://example.org/free/{step}'},
            format='json',
            **free_headers,
        )
        assert resp.status_code == 200
        assert resp.data['quota'] == {
            'used_today': step,
            'daily_limit': 5,
            'remaining_today': 5 - step,
        }

    exhausted = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': 'https://example.org/free/6'},
        format='json',
        **free_headers,
    )
    assert exhausted.status_code == 429
    assert exhausted.data['error']['code'] == 'ai_quota_exceeded'
    assert AIUsageLog.objects.filter(user=user_free).count() == 5

    # Expired Pro obeys Free limit of 5/day.
    utc_today = timezone.now().astimezone(dt_timezone.utc).date()
    AIUsageLog.objects.bulk_create([
        AIUsageLog(user=user_expired_pro, utc_date=utc_today, model='deterministic-fallback', status='fallback')
        for _ in range(5)
    ])
    exp_resp = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': 'https://example.org/expired-pro'},
        format='json',
        **jwt_headers(user_expired_pro),
    )
    assert exp_resp.status_code == 429
    assert exp_resp.data['error']['code'] == 'ai_quota_exceeded'

    # Active Pro surpasses 5/day cleanly and blocks on 101st UTC daily request.
    AIUsageLog.objects.bulk_create([
        AIUsageLog(user=user_pro, utc_date=utc_today, model='deterministic-fallback', status='fallback')
        for _ in range(99)
    ])
    pro_headers = jwt_headers(user_pro)
    ok_100 = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': 'https://example.org/pro/100'},
        format='json',
        **pro_headers,
    )
    assert ok_100.status_code == 200
    assert ok_100.data['quota'] == {'used_today': 100, 'daily_limit': 100, 'remaining_today': 0}

    blocked_101 = api_client.post(
        '/api/links/ai-suggest/',
        data={'url': 'https://example.org/pro/101'},
        format='json',
        **pro_headers,
    )
    assert blocked_101.status_code == 429
    assert blocked_101.data['error']['code'] == 'ai_quota_exceeded'


@pytest.mark.skipif(
    not (os.environ.get('RUN_LIVE_GEMINI_EVAL') == '1' and os.environ.get('GEMINI_API_KEY')),
    reason='Live Gemini eval disabled offline',
)
@pytest.mark.django_db
def test_ai_eval_live_gemini_smoke(user_factory):
    """Optional live smoke evaluation against Google Gemini Interactions API."""
    user = user_factory(is_pro=True)
    result = suggest_link_metadata(user, 'https://docs.djangoproject.com/en/6.0/', hint='django docs')
    assert result['fallback_used'] is False
    _assert_valid_suggestions(result['suggestions'])
