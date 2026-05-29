"""Optional LLM-backed proposal generator."""

from __future__ import annotations

import json
import os
import re

from pid_tuner_project_cli.core.analysis import summarize_samples
from pid_tuner_project_cli.core.models import (
    LLMSettings,
    PIDParams,
    PerformanceMetrics,
    Profile,
    TuningProposal,
    TuningSettings,
    make_id,
    utc_now,
)
from pid_tuner_project_cli.core.tuning import validate_change
from pid_tuner_project_cli.errors import ConfigError, TuningError


SYSTEM_PROMPT = """\
你是一位经验丰富的PID控制系统调参专家。
请根据性能指标和采样数据，给出下一组 PID 建议。

规则：
1. 超调过大，优先降低 Kp 或增加 Kd。
2. 稳态误差偏大，优先提高 Ki。
3. 发散时应优先收敛参数，而不是继续激进。
4. 单次参数变化不要超过当前值的 {max_change_pct}%。
5. 如果当前已经达到目标，请返回 converged=true 并保持参数不变。

仅输出 JSON，不要输出其他内容：
{{
  "kp": 0.0,
  "ki": 0.0,
  "kd": 0.0,
  "reason": "string",
  "confidence": 0.0,
  "expected_improvement": "string",
  "converged": false
}}
"""


def propose_with_llm(
    *,
    profile: Profile,
    trace_id: str,
    current_pid: PIDParams,
    metrics: PerformanceMetrics,
    samples: list,
    llm_settings: LLMSettings,
    tuning_settings: TuningSettings,
) -> TuningProposal:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ConfigError(
            "LLM backend requires the `openai` package.",
            hint="Install OpenAI-compatible SDK support before using `--backend llm`.",
        ) from exc

    api_key = os.environ.get(llm_settings.api_key_env, "")
    if not api_key:
        raise ConfigError(
            f"Environment variable {llm_settings.api_key_env} is not set.",
            hint=f"Export {llm_settings.api_key_env} before using `--backend llm`.",
        )

    client = OpenAI(api_key=api_key, base_url=llm_settings.base_url)
    system_prompt = SYSTEM_PROMPT.format(
        max_change_pct=int(tuning_settings.max_change_ratio * 100)
    )
    user_prompt = _build_user_prompt(profile, current_pid, metrics, samples)

    raw_text = ""
    model_used = llm_settings.model
    for attempt, model_name in enumerate((llm_settings.model, llm_settings.model_fallback)):
        try:
            model_used = model_name
            if "reasoner" in model_name.lower():
                response = client.chat.completions.create(
                    model=model_name,
                    messages=[{"role": "user", "content": f"{system_prompt}\n\n{user_prompt}"}],
                    max_tokens=llm_settings.max_tokens,
                )
            else:
                response = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=llm_settings.temperature,
                    max_tokens=llm_settings.max_tokens,
                )
            raw_text = response.choices[0].message.content or ""
            break
        except Exception as exc:
            if attempt == 1:
                raise TuningError(
                    f"LLM backend failed with both primary and fallback models: {exc}"
                ) from exc

    parsed = _parse_response(raw_text)
    proposed = PIDParams(
        kp=float(parsed["kp"]),
        ki=float(parsed["ki"]),
        kd=float(parsed["kd"]),
    )
    converged = bool(parsed.get("converged", False))
    if converged:
        new_params = current_pid
    else:
        new_params = validate_change(
            current=current_pid,
            proposed=proposed,
            settings=tuning_settings,
            profile=profile,
        )

    return TuningProposal(
        id=make_id("proposal"),
        profile_id=profile.id,
        trace_id=trace_id,
        backend=f"llm:{model_used}",
        created_at=utc_now(),
        current_pid=current_pid,
        proposed_pid=new_params,
        metrics=metrics,
        reason=str(parsed.get("reason", "")),
        confidence=float(parsed.get("confidence", 0.5)),
        expected_improvement=str(parsed.get("expected_improvement", "")),
        converged=converged,
    )


def _build_user_prompt(
    profile: Profile,
    current_pid: PIDParams,
    metrics: PerformanceMetrics,
    samples: list,
) -> str:
    metrics_text = "\n".join(
        [
            f"- Overshoot: {metrics.overshoot_pct:.2f}%",
            f"- Settling time: {metrics.settling_time_s:.3f}s",
            f"- Steady-state error: {metrics.steady_state_error_pct:.2f}%",
            f"- Rise time: {metrics.rise_time_s:.3f}s",
            f"- Oscillation count: {metrics.oscillation_count}",
            f"- Diverging: {'yes' if metrics.is_diverging else 'no'}",
            f"- Saturated: {'yes' if metrics.is_saturated else 'no'}",
        ]
    )
    return f"""\
Profile: {profile.id} ({profile.name})
Description: {profile.description}
Current PID: Kp={current_pid.kp}, Ki={current_pid.ki}, Kd={current_pid.kd}

Target constraints:
- Max overshoot: {profile.targets.max_overshoot_pct}%
- Max settling time: {profile.targets.max_settling_time_s}s
- Max steady-state error: {profile.targets.max_sse_pct}%

Current metrics:
{metrics_text}

Recent samples:
{summarize_samples(samples, max_rows=20)}
"""


def _parse_response(raw_text: str) -> dict[str, object]:
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", raw_text, re.DOTALL)
    if match:
        candidate = match.group(1)
    else:
        start = raw_text.find("{")
        end = raw_text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise TuningError("LLM response did not contain a JSON object.")
        candidate = raw_text[start : end + 1]

    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise TuningError(f"LLM response was not valid JSON: {exc}") from exc

    required = {"kp", "ki", "kd"}
    missing = required - set(payload)
    if missing:
        raise TuningError(f"LLM response missing required fields: {sorted(missing)}")
    return payload
