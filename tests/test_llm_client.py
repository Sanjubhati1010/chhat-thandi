"""Unit tests for llm/client.py (with Gemini API calls mocked)."""

from __future__ import annotations

import io
import logging
from types import SimpleNamespace

import pytest
from google.genai import errors
from PIL import Image

from calc.savings import calculate_options
import llm.client as llm_client


def _sample_inputs():
    return {
        "roof_area_sqft": 200.0,
        "budget_rs": 25000.0,
        "monthly_bill_rs": 1500.0,
        "tariff_rs_per_kwh": 7.0,
        "roof_is_dark": False,
        "insulated": "no",
        "cooling": "ac",
        "roof_type": "RCC flat",
    }


def _sample_calc():
    return calculate_options(**_sample_inputs())


def _sample_chunks():
    return [
        {
            "source_file": "Cool-Roof-Handbook.pdf",
            "printed_page": "10",
            "pdf_page": 15,
            "option_id": "cool_roof_paint",
            "text": "Cool roof coatings reflect sunlight and act as waterproof membrane.",
        },
        {
            "source_file": "1026804.pdf",
            "printed_page": "i",
            "pdf_page": 3,
            "option_id": None,
            "text": "Cumulative 10-year cooling energy savings of 73 - 79 GWh and 790 GWh nationally.",
        },
    ]


def test_only_three_public_functions_exposed():
    public_funcs = sorted(
        name
        for name, val in vars(llm_client).items()
        if callable(val) and not name.startswith("_") and getattr(val, "__module__", "") == llm_client.__name__
    )
    assert public_funcs == [
        "describe_roof_photo",
        "explain_recommendations",
        "is_question_in_scope",
    ]


def test_no_relevant_result_returns_fixed_string_without_calling_model(monkeypatch):
    called = False

    def _fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Gemini client should not be instantiated")

    monkeypatch.setattr(llm_client.genai, "Client", _fail_if_called)

    out1 = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=True
    )
    out2 = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), [], no_relevant_result=False
    )
    assert out1 == "इस बारे में मेरे पास जानकारी नहीं है"
    assert out2 == "इस बारे में मेरे पास जानकारी नहीं है"
    assert called is False


def test_numeric_guard_rejects_ungrounded_and_devanagari_numbers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    calls: list[str] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            calls.append(contents)
            if len(calls) == 1:
                # Contains invented 45% (Devanagari ४५) and chunk GWh 790
                return SimpleNamespace(text="कूल रूफ पेंट से ४५% और 790 GWh बचत होगी।")
            # Second attempt also invents 9999
            return SimpleNamespace(text="अनुमानित खर्च 9999 रुपये है।")

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
    )
    assert len(calls) == 2  # Original call + 1 retry
    assert "9999" not in res
    assert "790" not in res
    assert "४५" not in res
    assert "स्रोत: Cool-Roof-Handbook.pdf" in res


def test_numeric_guard_accepts_clean_retry(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    responses = iter(
        [
            "कूल रूफ पेंट से 888 रुपये की बचत होगी।",
            "- कूल रूफ पेंट: खर्च up to Rs 20000, अवधि 3-5 years, सालाना बचत अनुमान Rs 1694 - Rs 1820 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।",
        ]
    )

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(text=next(responses))

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
    )
    assert "1694" in res
    assert "Cool-Roof-Handbook.pdf, पृष्ठ 10" in res


def test_429_triggers_retry_then_fallback_then_friendly_message(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    models_called: list[str] = []
    sleeps: list[float] = []

    monkeypatch.setattr(llm_client.time, "sleep", lambda s: sleeps.append(s))

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            models_called.append(model)
            raise errors.APIError(429, {"error": {"message": "Quota exceeded"}})

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
    )
    assert models_called == [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ]
    assert sleeps == [1.5, 3.0]
    assert res.startswith("AI की व्याख्या अभी उपलब्ध नहीं है")
    assert "स्रोत: Cool-Roof-Handbook.pdf" in res


def test_photo_not_a_roof_and_large_image_resized(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    sent_sizes: list[tuple[int, int]] = []

    img = Image.new("RGB", (2400, 1600), color=(120, 120, 120))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    big_bytes = buf.getvalue()

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            part = contents[0]
            with Image.open(io.BytesIO(part.inline_data.data)) as sent_img:
                sent_sizes.append(sent_img.size)
            return SimpleNamespace(text='{"is_roof": false}')

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.describe_roof_photo(big_bytes, "image/jpeg")
    assert res == {"is_roof": False}
    assert max(sent_sizes[0]) <= 1024


def test_api_key_never_appears_in_logs_or_output(monkeypatch, caplog):
    fake_key = "AIzaSyFakeSecretKey1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            raise RuntimeError(f"Auth failed with key={fake_key}")

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    with caplog.at_level(logging.WARNING):
        res = llm_client.explain_recommendations(
            _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
        )

    assert fake_key not in res
    assert fake_key not in caplog.text
    assert res.startswith("AI की व्याख्या अभी उपलब्ध नहीं है")


def test_source_file_comes_from_chunk_metadata(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    captured_payloads: list[str] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            captured_payloads.append(contents)
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च up to Rs 20000 (स्रोत: Custom-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    chunks = [
        {
            "source_file": "Custom-Handbook.pdf",
            "printed_page": "10",
            "pdf_page": 15,
            "option_id": "cool_roof_paint",
            "text": "Cool roof coating details.",
        }
    ]
    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), chunks, no_relevant_result=False
    )
    assert '"source_file": "Custom-Handbook.pdf"' in captured_payloads[0]
    assert "Custom-Handbook.pdf" in res


def test_break_even_numbers_allowed_by_numeric_guard(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    case_a_inputs = {
        "roof_area_sqft": 500.0,
        "budget_rs": 30000.0,
        "monthly_bill_rs": 3000.0,
        "tariff_rs_per_kwh": 8.0,
        "roof_is_dark": True,
        "insulated": "no",
        "cooling": "ac",
        "roof_type": "RCC flat",
    }
    case_a_calc = calculate_options(**case_a_inputs)

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(
                text="- कूल रूफ पेंट: अगर कारीगर का रेट ₹44.6 प्रति वर्ग फुट से कम है तो पैसा वसूल होने की संभावना है; ₹81.8 से ज्यादा हो तो कम है (अनुमान) (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        case_a_inputs, case_a_calc, _sample_chunks(), no_relevant_result=False
    )
    assert "44.6" in res
    assert "81.8" in res


def test_numeric_guard_accepts_rounded_rupee_comma_and_devanagari(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    case_a_inputs = {
        "roof_area_sqft": 500.0,
        "budget_rs": 30000.0,
        "monthly_bill_rs": 3000.0,
        "tariff_rs_per_kwh": 8.0,
        "roof_is_dark": True,
        "insulated": "no",
        "cooling": "ac",
        "roof_type": "RCC flat",
    }
    case_a_calc = calculate_options(**case_a_inputs)

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            # 7432.24 -> 7432, ₹7,432, and Devanagari ₹८,१७५ (8175.44 -> 8175)
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च अधिकतम ₹50,000, सालाना बचत ₹7,432 से ₹८,१७५ (7432 रुपये) (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        case_a_inputs, case_a_calc, _sample_chunks(), no_relevant_result=False
    )
    assert "₹7,432" in res
    assert "₹८,१७५" in res


def test_numeric_guard_rejects_invented_and_caveat_only_numbers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    # 19 comes only from saving_caveats ("10-19%"), 25 is invented, १९ is Devanagari 19
    bad_answers = iter(
        [
            "- कूल रूफ पेंट से 19% या 25% बिजली बचत होगी (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।",
            "- कूल रूफ पेंट से १९% बिजली बचत होगी (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।",
        ]
    )

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(text=next(bad_answers))

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
    )
    # Both LLM attempts must be rejected, falling back to deterministic template summary
    assert "19%" not in res
    assert "25%" not in res
    assert "१९%" not in res
    assert "स्रोत: Cool-Roof-Handbook.pdf" in res


def test_numeric_guard_rejects_unmentioned_option_page_number(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    chunks = _sample_chunks() + [
        {
            "source_file": "Cool-Roof-Handbook.pdf",
            "printed_page": "17",
            "pdf_page": 22,
            "option_id": "mud_phuska",
            "option_name": "Mud Phuska",
            "text": "Mud phuska details.",
        }
    ]
    # Only Cool Roof Paint is mentioned, yet LLM cites पृष्ठ 17 (Mud Phuska's page)
    bad_answers = iter(
        [
            "- कूल रूफ पेंट: खर्च up to Rs 20000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 17)।",
            "- कूल रूफ पेंट: खर्च up to Rs 20000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 17)।",
        ]
    )

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            return SimpleNamespace(text=next(bad_answers))

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    res = llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), chunks, no_relevant_result=False
    )
    assert "पृष्ठ 17" not in res
    assert "पृष्ठ 10" in res


def test_is_question_in_scope_caches_yes_no_and_uses_temp_zero(monkeypatch):
    llm_client._SCOPE_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    calls: list[tuple[str, float | None]] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            temp = getattr(config, "temperature", None) if config else None
            calls.append((contents, temp))
            if "tanki" in contents:
                return SimpleNamespace(text="NO")
            return SimpleNamespace(text="YES")

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    assert llm_client.is_question_in_scope("chhat par paani ki tanki ka rate") is False
    assert llm_client.is_question_in_scope("chhat par paani ki tanki ka rate") is False  # cache hit
    assert len(calls) == 1
    assert calls[0][1] == 0.0

    assert llm_client.is_question_in_scope("chhat par safed paint kaise karein") is True
    assert llm_client.is_question_in_scope("chhat par safed paint kaise karein") is True  # cache hit
    assert len(calls) == 2
    assert calls[1][1] == 0.0


def test_is_question_in_scope_fallback_on_429_does_not_cache(monkeypatch):
    llm_client._SCOPE_CACHE.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)

    fail = {"flag": True}

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            if fail["flag"]:
                raise errors.APIError(429, {"error": {"message": "Rate limit"}})
            return SimpleNamespace(text="NO")

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    # On 429/503 exhaustion, falls back to True (keyword rule) and does NOT cache the failure
    assert llm_client.is_question_in_scope("chhat par solar heater ka rate") is True
    assert "chhat par solar heater ka rate" not in llm_client._SCOPE_CACHE

    # Once recovered, same question calls Gemini again and caches NO -> False
    fail["flag"] = False
    assert llm_client.is_question_in_scope("chhat par solar heater ka rate") is False
    assert llm_client._SCOPE_CACHE["chhat par solar heater ka rate"] is False


def test_explanation_prompt_forbids_general_knowledge_for_unanswered_part(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-999")
    captured: list[str] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            captured.append(getattr(config, "system_instruction", ""))
            return SimpleNamespace(
                text="- कूल रूफ पेंट: खर्च up to Rs 20000 (स्रोत: Cool-Roof-Handbook.pdf, पृष्ठ 10)।"
            )

    monkeypatch.setattr(llm_client.genai, "Client", lambda api_key: SimpleNamespace(models=FakeModels()))

    llm_client.explain_recommendations(
        _sample_inputs(), _sample_calc(), _sample_chunks(), no_relevant_result=False
    )
    assert captured
    assert "इस बारे में मेरे पास जानकारी नहीं है" in captured[0]
