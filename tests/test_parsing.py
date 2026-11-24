"""Reading provider replies: what counts as an answer, what is retried, and what the user is told."""
import json

import pytest

from earthdots.runner import parse_response, parse_systemone

MISSING = object()
RETRYABLE = (408, 409, 425, 429, 500, 502, 503, 504, 529)


def chat(answer="Land", finish="stop", usage=MISSING):
    choice = {"message": {"role": "assistant", "content": answer}}
    if finish is not MISSING:
        choice["finish_reason"] = finish
    reply = {"choices": [choice]}
    if usage is not MISSING:
        reply["usage"] = usage
    return json.dumps(reply)


@pytest.mark.parametrize("answer,label", [
    ("<think>The point is in the Sahara, so this is land.</think>\n\nLand", 1),
    ("<thinking>\nOpen ocean,\nfar from any coast.\n</thinking>\nWater", 0),
    ("  <THINK>upper case tags</THINK>  water  ", 0),
    ("<think></think>Land", 1),
    ("<think>It says Water but I mean</think>Land", 1),
])
def test_leading_think_block_is_stripped_before_matching(answer, label):
    result = parse_response(chat(answer), 200, {})
    assert result["status"] == "ok" and result["label"] == label
    # The stored answer stays exactly what the model sent.
    assert result["answer"] == answer and "error" not in result


@pytest.mark.parametrize("answer", [
    "<think>never closed, so there is no answer: Land",
    "Land <think>reasoning after the answer</think>",
    "<think>fine</think> Land.",
    "<think>fine</think> Water, probably",
    "<think>Land</think>",
    "<think>only reasoning</think>   ",
    "<reasoning>other wrappers are not unwrapped</reasoning>Land",
])
def test_think_block_does_not_excuse_other_text(answer):
    result = parse_response(chat(answer), 200, {})
    assert result["status"] == "invalid" and "label" not in result
    assert result["error"] == "No valid Land / Water answer" and result["answer"] == answer


@pytest.mark.parametrize("finish", ["stop", None, MISSING, "", "end_turn", "eos", "tool_calls", "STOP"])
@pytest.mark.parametrize("answer,label", [("Land", 1), (" water\n", 0)])
def test_finish_reason_other_than_truncation_keeps_an_exact_answer(finish, answer, label):
    result = parse_response(chat(answer, finish), 200, {})
    assert result["status"] == "ok" and result["label"] == label


@pytest.mark.parametrize("finish", ["length", "content_filter"])
@pytest.mark.parametrize("answer", ["Land", "Water", "<think>short</think>Land"])
def test_truncated_or_filtered_replies_are_invalid_even_with_an_exact_answer(finish, answer):
    result = parse_response(chat(answer, finish), 200, {})
    assert result["status"] == "invalid" and "label" not in result and result["retryable"] is True
    assert result["error"] == "No valid Land / Water answer"


@pytest.mark.parametrize("usage,expected", [
    ({"prompt_tokens": 51, "completion_tokens": 1}, (51, 1)),
    ({"input_tokens": 40, "output_tokens": 2}, (40, 2)),
    # The OpenAI names win when a gateway reports both.
    ({"prompt_tokens": 51, "completion_tokens": 1, "input_tokens": 40, "output_tokens": 2}, (51, 1)),
    ({"prompt_tokens": None, "input_tokens": 40, "completion_tokens": 0}, (40, 0)),
    ({"prompt_tokens": 51}, (51, None)),
    ({"prompt_tokens": True, "completion_tokens": -1}, (None, None)),
    ({"prompt_tokens": "51", "output_tokens": 1.0}, (None, None)),
    ({}, (None, None)),
    (None, (None, None)),
    (MISSING, (None, None)),
])
def test_usage_accepts_both_naming_schemes(usage, expected):
    result = parse_response(chat("Water", usage=usage), 200, {})
    assert result["status"] == "ok" and result["label"] == 0
    assert (result["input_tokens"], result["output_tokens"]) == expected


@pytest.mark.parametrize("parse", [parse_response, parse_systemone])
@pytest.mark.parametrize("status", [400, 401, 403, 404, 408, 409, 422, 425, 429, 500, 501, 502, 503, 504, 529])
def test_only_transient_statuses_are_retryable(parse, status):
    text = '{"error": {"message": "nope", "type": "new_api_error"}}'
    result = parse(text, status, {"x-request-id": "kept"})
    assert result["status"] == "error" and result["error"] == f"HTTP {status} · nope"
    assert result["retryable"] is (status in RETRYABLE)
    assert result["response_text"] == text and result["http_status"] == status
    assert result["headers"] == {"x-request-id": "kept"}
    assert result["input_tokens"] is None and result["output_tokens"] is None and "label" not in result


@pytest.mark.parametrize("parse", [parse_response, parse_systemone])
@pytest.mark.parametrize("status", [429, 500, 503, 529])
@pytest.mark.parametrize("payload", [
    {"error": {"code": "Arrearage", "message": "Access denied, your account is in arrears."}},
    {"error": {"code": "insufficient_quota", "type": "insufficient_quota"}},
    {"error": {"type": "insufficient_quota", "message": "You exceeded your current quota"}},
    {"error": {"code": "INSUFFICIENT_BALANCE"}},
    {"error": {"code": "billing_hard_limit_reached"}},
    {"error": {"type": "payment_required"}},
    {"code": "Arrearage", "message": "Top-level error objects are read the same way"},
])
def test_billing_failures_are_fatal_even_on_retryable_statuses(parse, status, payload):
    result = parse(json.dumps(payload), status, {})
    assert status in RETRYABLE
    assert result["status"] == "error" and result["retryable"] is False
    assert result["error"].startswith(f"HTTP {status} · ")


@pytest.mark.parametrize("payload", [
    {"error": {"code": "rate_limit_exceeded", "type": "requests", "message": "Rate limit reached"}},
    {"error": {"code": "Throttling.RateQuota"}},
    # Only the machine-readable code and type are inspected, never the prose.
    {"error": {"code": "rate_limit_exceeded",
               "message": "Rate limit reached. Add a payment method to raise your billing tier."}},
    {"error": {"code": 429}},
    {},
])
def test_ordinary_rate_limits_stay_retryable(payload):
    assert parse_response(json.dumps(payload), 429, {})["retryable"] is True


@pytest.mark.parametrize("text,summary", [
    ('{"error": {"message": "The model `x` does not exist", "code": "model_not_found"}}',
     "The model `x` does not exist"),
    ('{"detail": "upstream_error"}', "upstream_error"),
    ('{"error": {"msg": "Invalid token"}}', "Invalid token"),
    ('{"message": "top-level message"}', "top-level message"),
    ('{"error": {"message": "   ", "detail": "first non-blank text wins"}}', "first non-blank text wins"),
    ('{"error": {"message": "  spread\\n over\\tseveral   lines  "}}', "spread over several lines"),
    # Nothing readable: fall back to a fixed phrase instead of echoing the raw body.
    ('{"error": {"code": "Throttling"}}', "Request failed"),
    ('{"error": {"message": {"nested": "object"}}}', "Request failed"),
    ('[{"message": "a list, not an object"}]', "Request failed"),
    ('"just a string"', "Request failed"),
    ("<html><body>502 Bad Gateway</body></html>", "Request failed"),
    ("", "Request failed"),
])
@pytest.mark.parametrize("parse", [parse_response, parse_systemone])
def test_http_failures_surface_the_provider_message(parse, text, summary):
    result = parse(text, 400, {})
    assert result["status"] == "error" and result["retryable"] is False
    assert result["error"] == f"HTTP 400 · {summary}"
    assert result["response_text"] == text


def test_provider_message_is_truncated_to_200_characters():
    message = "".join(chr(ord("a") + index % 26) for index in range(500))
    result = parse_response(json.dumps({"error": {"message": message}}), 500, {})
    assert result["error"] == "HTTP 500 · " + message[:200]
    assert result["response_text"] == json.dumps({"error": {"message": message}})
    exact = parse_response(json.dumps({"error": {"message": message[:200]}}), 500, {})
    assert exact["error"] == "HTTP 500 · " + message[:200]


def test_systemone_failures_keep_their_score_fields_empty():
    result = parse_systemone('{"error": {"message": "Invalid token"}}', 401, {})
    assert result["error"] == "HTTP 401 · Invalid token" and result["retryable"] is False
    assert result["confidence"] is None and result["p_land"] is None
