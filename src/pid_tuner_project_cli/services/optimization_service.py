"""Optimization workflows with live visualization and artifact export."""

from __future__ import annotations

from dataclasses import replace
import json
import math
import random
from pathlib import Path
from typing import Any

from pid_tuner_project_cli.adapters.llm_backend import propose_with_llm
from pid_tuner_project_cli.core.analysis import analyze
from pid_tuner_project_cli.core.models import (
    DataSample,
    LLMSettings,
    OptimizationRun,
    OptimizationTrial,
    PIDParams,
    PerformanceMetrics,
    Profile,
    WorkspaceConfig,
    make_id,
    utc_now,
)
from pid_tuner_project_cli.core.optimization import (
    GaussianProcessSurrogate,
    phase_label_for_trial,
    score_metrics,
    select_candidate,
    update_profile_center,
)
from pid_tuner_project_cli.core.simulation import simulate_pid_response
from pid_tuner_project_cli.core.tuning import build_heuristic_proposal
from pid_tuner_project_cli.core.workspace import WorkspaceStore
from pid_tuner_project_cli.errors import ValidationError


class OptimizationService:
    def __init__(self, store: WorkspaceStore) -> None:
        self.store = store

    def list_runs(self) -> list[dict[str, object]]:
        return [run.to_dict() for run in self.store.list_optimization_runs()]

    def show_run(self, run_id: str) -> dict[str, object]:
        run = self.store.get_optimization_run(run_id)
        trials = self.store.load_optimization_trials(run_id)
        return {
            "run": run.to_dict(),
            "trial_count": len(trials),
            "trials": [trial.to_dict() for trial in trials],
        }

    def run(
        self,
        *,
        profile_id: str,
        mode: str,
        strategy: str,
        source: str,
        iterations: int | None,
        target: float,
        duration: float,
        dt: float,
        noise_std: float,
        seed: int,
        live_view: str,
    ) -> dict[str, object]:
        if source != "simulate":
            raise ValidationError(
                "optimize run currently supports only --source simulate.",
                hint="Use `--source simulate` for v1. Device optimization is planned but not implemented.",
            )

        profile = self.store.get_profile(profile_id)
        config = self.store.load_config()
        optimization_settings = config.optimization
        budget = iterations or optimization_settings.default_iterations
        if budget <= 0:
            raise ValidationError("iterations must be greater than zero")
        if live_view == "auto":
            live_view = "matplotlib"

        run_id = make_id("optrun")
        output_dir = self.store.output_run_dir(run_id)
        current_run = OptimizationRun(
            id=run_id,
            profile_id=profile_id,
            mode=mode,
            strategy=strategy,
            source=source,
            status="running",
            created_at=utc_now(),
            updated_at=utc_now(),
            iteration_budget=budget,
            completed_iterations=0,
            baseline_pid=profile.pid,
            best_pid=profile.pid,
            best_score=math.inf,
            best_metrics=None,
            output_dir=str(output_dir),
            live_view=live_view,
            source_config={
                "target": target,
                "duration": duration,
                "dt": dt,
                "noise_std": noise_std,
                "seed": seed,
            },
            notes=[],
            artifact_paths={},
            summary="",
        )
        self.store.save_optimization_run(current_run)

        rng = random.Random(seed)
        trials: list[OptimizationTrial] = []
        live_plotter = _LivePlotter(enabled=live_view != "none")
        live_plotter.initialize()

        best_score = math.inf
        best_pid = profile.pid
        best_metrics: PerformanceMetrics | None = None
        working_profile = profile
        llm_notes: list[str] = []

        if mode == "bayes_llm":
            llm_notes.extend(self._llm_bootstrap_notes(profile, config))

        for iteration_index in range(budget):
            candidate = select_candidate(
                profile=working_profile,
                trials=trials,
                settings=optimization_settings,
                strategy=strategy,
                rng=rng,
            )
            samples = simulate_pid_response(
                candidate.params,
                target=target,
                duration=duration,
                dt=dt,
                noise_std=noise_std,
                seed=seed + iteration_index,
                output_limits=profile.output_limits,
            )
            trace_name = f"trace_{iteration_index + 1:03d}.csv"
            self.store.write_output_text(
                run_id,
                trace_name,
                _samples_to_csv(samples),
            )

            metrics = analyze(samples, output_limits=profile.output_limits)
            score, breakdown = score_metrics(
                metrics,
                profile.targets,
                optimization_settings.weights,
            )

            explanation = ""
            candidate_source = (
                "bo_seed"
                if iteration_index < optimization_settings.random_seed_trials
                else "bo_acq"
            )
            notes = ""

            if mode == "bayes_llm":
                explanation = self._summarize_trial_with_llm_fallback(
                    profile=profile,
                    params=candidate.params,
                    metrics=metrics,
                    samples=samples,
                    config=config,
                    iteration_index=iteration_index,
                )
                if iteration_index == 0:
                    candidate_source = "llm_seed"
                notes = "LLM explanation attached"

            if strategy == "digit_hierarchical":
                candidate_source = "digit_strategy" if candidate_source == "bo_acq" else candidate_source

            is_best = score < best_score
            if is_best:
                best_score = score
                best_pid = candidate.params
                best_metrics = metrics
                if strategy == "digit_hierarchical":
                    working_profile = update_profile_center(working_profile, best_pid)

            trial = OptimizationTrial(
                id=make_id("trial"),
                index=iteration_index + 1,
                params=candidate.params,
                candidate_source=candidate_source,
                strategy_phase=phase_label_for_trial(
                    strategy=strategy,
                    iteration_index=iteration_index,
                    settings=optimization_settings,
                ),
                created_at=utc_now(),
                score=score,
                score_breakdown=breakdown,
                metrics=metrics,
                trace_path=str((output_dir / trace_name).relative_to(self.store.root)),
                predicted_score=(
                    None if math.isnan(candidate.predicted_score) else candidate.predicted_score
                ),
                uncertainty=None if math.isnan(candidate.uncertainty) else candidate.uncertainty,
                acquisition_score=(
                    None if math.isnan(candidate.acquisition_score) else candidate.acquisition_score
                ),
                is_best=is_best,
                notes=notes,
                llm_explanation=explanation,
            )
            trials.append(trial)
            self.store.save_optimization_trials(run_id, trials)

            snapshot_paths = self._write_iteration_artifacts(
                run_id=run_id,
                output_dir=output_dir,
                profile=profile,
                trials=trials,
                best_pid=best_pid,
                mode=mode,
                strategy=strategy,
            )
            live_plotter.update(
                run_id=run_id,
                output_dir=output_dir,
                trials=trials,
                best_pid=best_pid,
            )

            current_run = replace(
                current_run,
                updated_at=utc_now(),
                completed_iterations=len(trials),
                best_pid=best_pid,
                best_score=best_score,
                best_metrics=None if best_metrics is None else best_metrics.to_dict(),
                artifact_paths=snapshot_paths,
                notes=llm_notes,
            )
            self.store.save_optimization_run(current_run)

        live_plotter.close()

        final_artifacts = self._write_final_artifacts(
            run_id=run_id,
            output_dir=output_dir,
            profile=profile,
            trials=trials,
            best_pid=best_pid,
            best_metrics=best_metrics,
            mode=mode,
            strategy=strategy,
            baseline_pid=profile.pid,
        )
        summary = _build_summary(
            profile=profile,
            trials=trials,
            best_pid=best_pid,
            best_score=best_score,
        )
        finished = replace(
            current_run,
            status="completed",
            updated_at=utc_now(),
            best_pid=best_pid,
            best_score=best_score,
            best_metrics=None if best_metrics is None else best_metrics.to_dict(),
            artifact_paths=final_artifacts,
            summary=summary,
        )
        self.store.save_optimization_run(finished)
        return {
            "run": finished.to_dict(),
            "trial_count": len(trials),
            "best_trial": next((trial.to_dict() for trial in trials if trial.is_best), None),
            "output_dir": str(output_dir),
        }

    def _llm_bootstrap_notes(self, profile: Profile, config: WorkspaceConfig) -> list[str]:
        notes = [
            "LLM mode enabled: explanations will be generated when backend is available.",
            f"Initial profile PID used as anchor: Kp={profile.pid.kp:.4f}, Ki={profile.pid.ki:.4f}, Kd={profile.pid.kd:.4f}",
        ]
        if not _llm_available(config.llm):
            notes.append("LLM backend unavailable, falling back to rule-based explanations.")
        return notes

    def _summarize_trial_with_llm_fallback(
        self,
        *,
        profile: Profile,
        params: PIDParams,
        metrics: PerformanceMetrics,
        samples: list[DataSample],
        config: WorkspaceConfig,
        iteration_index: int,
    ) -> str:
        if _llm_available(config.llm):
            try:
                proposal = propose_with_llm(
                    profile=replace(profile, pid=params),
                    trace_id=f"optimization_iter_{iteration_index + 1}",
                    current_pid=params,
                    metrics=metrics,
                    samples=samples,
                    llm_settings=config.llm,
                    tuning_settings=config.tuning,
                )
                if proposal.reason:
                    return proposal.reason
            except Exception:
                pass
        heuristic = build_heuristic_proposal(
            profile=profile,
            trace_id=f"optimization_iter_{iteration_index + 1}",
            current_pid=params,
            metrics=metrics,
            settings=config.tuning,
            backend_label="heuristic-explain",
        )
        return heuristic.reason

    def _write_iteration_artifacts(
        self,
        *,
        run_id: str,
        output_dir: Path,
        profile: Profile,
        trials: list[OptimizationTrial],
        best_pid: PIDParams,
        mode: str,
        strategy: str,
    ) -> dict[str, str]:
        surrogate = GaussianProcessSurrogate(
            settings=self.store.load_config().optimization,
            limits=profile.limits,
        )
        surrogate.fit(trials)
        dashboard_payload = _build_dashboard_payload(
            run_id=run_id,
            profile=profile,
            trials=trials,
            best_pid=best_pid,
            surrogate=surrogate,
            mode=mode,
            strategy=strategy,
        )
        data_path = self.store.write_output_json(run_id, "dashboard.json", dashboard_payload)
        html_path = self.store.write_output_text(
            run_id,
            "report.html",
            _build_report_html(dashboard_payload),
        )
        return {
            "dashboard_json": str(data_path.relative_to(self.store.root)),
            "report_html": str(html_path.relative_to(self.store.root)),
        }

    def _write_final_artifacts(
        self,
        *,
        run_id: str,
        output_dir: Path,
        profile: Profile,
        trials: list[OptimizationTrial],
        best_pid: PIDParams,
        best_metrics: PerformanceMetrics | None,
        mode: str,
        strategy: str,
        baseline_pid: PIDParams,
    ) -> dict[str, str]:
        artifacts = self._write_iteration_artifacts(
            run_id=run_id,
            output_dir=output_dir,
            profile=profile,
            trials=trials,
            best_pid=best_pid,
            mode=mode,
            strategy=strategy,
        )
        summary_payload = {
            "baseline_pid": baseline_pid.to_dict(),
            "best_pid": best_pid.to_dict(),
            "best_metrics": None if best_metrics is None else best_metrics.to_dict(),
            "trial_count": len(trials),
        }
        summary_path = self.store.write_output_json(run_id, "summary.json", summary_payload)
        artifacts["summary_json"] = str(summary_path.relative_to(self.store.root))
        return artifacts


class _LivePlotter:
    def __init__(self, *, enabled: bool) -> None:
        self.enabled = enabled
        self._ready = False
        self._plt = None
        self._fig = None
        self._axes = None

    def initialize(self) -> None:
        if not self.enabled:
            return
        try:
            import matplotlib.pyplot as plt
        except Exception:
            self.enabled = False
            return
        self._plt = plt
        plt.ion()
        self._fig, self._axes = plt.subplots(2, 2, figsize=(12, 8))
        self._fig.canvas.manager.set_window_title("PID Bayesian Optimization Live View")
        self._ready = True

    def update(
        self,
        *,
        run_id: str,
        output_dir: Path,
        trials: list[OptimizationTrial],
        best_pid: PIDParams,
    ) -> None:
        if not self._ready or self._plt is None or self._axes is None:
            return
        plt = self._plt
        axes = self._axes
        for row in axes:
            for ax in row:
                ax.clear()

        indices = [trial.index for trial in trials]
        scores = [trial.score for trial in trials]
        best_scores = []
        current_best = math.inf
        for score in scores:
            current_best = min(current_best, score)
            best_scores.append(current_best)
        axes[0][0].plot(indices, scores, marker="o", color="#24577a", label="trial score")
        axes[0][0].plot(indices, best_scores, color="#d26a2e", label="best so far")
        axes[0][0].set_title("Optimization Score")
        axes[0][0].set_xlabel("Iteration")
        axes[0][0].set_ylabel("Lower is better")
        axes[0][0].legend()

        axes[0][1].plot(indices, [trial.params.kp for trial in trials], label="Kp", color="#134611")
        axes[0][1].plot(indices, [trial.params.ki for trial in trials], label="Ki", color="#6a4c93")
        axes[0][1].plot(indices, [trial.params.kd for trial in trials], label="Kd", color="#b23a48")
        axes[0][1].set_title("PID Parameters")
        axes[0][1].set_xlabel("Iteration")
        axes[0][1].legend()

        axes[1][0].scatter(
            [trial.params.kp for trial in trials],
            [trial.params.ki for trial in trials],
            c=scores,
            cmap="viridis_r",
            s=80,
        )
        axes[1][0].scatter([best_pid.kp], [best_pid.ki], color="#d26a2e", marker="*", s=180)
        axes[1][0].set_title("Measured Points (Kp vs Ki)")
        axes[1][0].set_xlabel("Kp")
        axes[1][0].set_ylabel("Ki")

        metrics_trials = trials[-5:]
        labels = [f"T{trial.index}" for trial in metrics_trials]
        overshoot = [trial.metrics.overshoot_pct for trial in metrics_trials]
        settling = [trial.metrics.settling_time_s for trial in metrics_trials]
        axes[1][1].plot(labels, overshoot, marker="o", label="overshoot %", color="#b23a48")
        axes[1][1].plot(labels, settling, marker="s", label="settling s", color="#24577a")
        axes[1][1].set_title("Recent Performance")
        axes[1][1].legend()

        self._fig.suptitle(f"{run_id} | best score {min(scores):.4f}" if scores else run_id)
        self._fig.tight_layout()
        self._fig.canvas.draw_idle()
        plt.pause(0.01)

        png_path = output_dir / "live_snapshot.png"
        self._fig.savefig(png_path, dpi=150)

    def close(self) -> None:
        if not self._ready or self._plt is None:
            return
        self._plt.ioff()
        self._plt.close(self._fig)


def _samples_to_csv(samples: list[Any]) -> str:
    lines = ["timestamp,target,actual,error,output"]
    for sample in samples:
        lines.append(",".join(sample.to_row()))
    return "\n".join(lines) + "\n"


def _build_dashboard_payload(
    *,
    run_id: str,
    profile: Profile,
    trials: list[OptimizationTrial],
    best_pid: PIDParams,
    surrogate: GaussianProcessSurrogate,
    mode: str,
    strategy: str,
) -> dict[str, Any]:
    best_trial = min(trials, key=lambda item: item.score) if trials else None
    slices = {
        "kp_ki": surrogate.predict_grid(axis_x="kp", axis_y="ki", fixed=best_pid),
        "kp_kd": surrogate.predict_grid(axis_x="kp", axis_y="kd", fixed=best_pid),
        "ki_kd": surrogate.predict_grid(axis_x="ki", axis_y="kd", fixed=best_pid),
    }
    return {
        "run_id": run_id,
        "profile": profile.to_dict(),
        "mode": mode,
        "strategy": strategy,
        "best_pid": best_pid.to_dict(),
        "best_score": None if best_trial is None else best_trial.score,
        "best_metrics": None if best_trial is None else best_trial.metrics.to_dict(),
        "trial_table": [_trial_table_row(item) for item in trials],
        "score_series": [
            {
                "iteration": item.index,
                "score": item.score,
                "best_so_far": min(trial.score for trial in trials[:index + 1]),
            }
            for index, item in enumerate(trials)
        ],
        "param_series": [
            {
                "iteration": item.index,
                "kp": item.params.kp,
                "ki": item.params.ki,
                "kd": item.params.kd,
                "source": item.candidate_source,
                "phase": item.strategy_phase,
            }
            for item in trials
        ],
        "response_candidates": [
            {
                "iteration": item.index,
                "trace_path": item.trace_path,
                "score": item.score,
                "is_best": item.is_best,
            }
            for item in trials[-5:]
        ],
        "gp_slices": slices,
    }


def _trial_table_row(trial: OptimizationTrial) -> dict[str, Any]:
    return {
        "iteration": trial.index,
        "kp": trial.params.kp,
        "ki": trial.params.ki,
        "kd": trial.params.kd,
        "source": trial.candidate_source,
        "phase": trial.strategy_phase,
        "score": trial.score,
        "overshoot_pct": trial.metrics.overshoot_pct,
        "settling_time_s": trial.metrics.settling_time_s,
        "steady_state_error_pct": trial.metrics.steady_state_error_pct,
        "rise_time_s": trial.metrics.rise_time_s,
        "oscillation_count": trial.metrics.oscillation_count,
        "is_best": trial.is_best,
        "note": trial.llm_explanation or trial.notes,
    }


def _build_summary(
    *,
    profile: Profile,
    trials: list[OptimizationTrial],
    best_pid: PIDParams,
    best_score: float,
) -> str:
    return (
        f"Optimized profile {profile.id} over {len(trials)} iterations. "
        f"Best score={best_score:.4f} at "
        f"Kp={best_pid.kp:.4f}, Ki={best_pid.ki:.4f}, Kd={best_pid.kd:.4f}."
    )


def _build_report_html(payload: dict[str, Any]) -> str:
    embedded = json.dumps(payload, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PID Optimization Report</title>
  <style>
    :root {{
      --paper: #f2efe8;
      --ink: #1e2a32;
      --accent: #24577a;
      --accent-warm: #d26a2e;
      --muted: #5e676d;
      --line: rgba(30, 42, 50, 0.18);
      --panel: rgba(255, 255, 255, 0.72);
      --shadow: 0 20px 50px rgba(36, 87, 122, 0.12);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(210,106,46,0.18), transparent 28%),
        radial-gradient(circle at top right, rgba(36,87,122,0.18), transparent 30%),
        linear-gradient(180deg, #f6f2e8 0%, #ece6da 100%);
      min-height: 100vh;
      text-wrap: pretty;
    }}
    .shell {{
      width: min(1200px, calc(100% - 40px));
      margin: 28px auto 40px;
      display: grid;
      gap: 20px;
    }}
    .hero, .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 24px;
      box-shadow: var(--shadow);
      backdrop-filter: blur(18px);
    }}
    .hero {{
      padding: 28px;
      display: grid;
      gap: 12px;
    }}
    .eyebrow {{
      color: var(--muted);
      letter-spacing: 0.16em;
      text-transform: uppercase;
      font-size: 0.78rem;
    }}
    h1 {{
      margin: 0;
      font-size: clamp(2.2rem, 5vw, 4.8rem);
      line-height: 0.95;
      font-weight: 700;
    }}
    .summary {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 14px;
    }}
    .stat {{
      padding: 16px;
      border-radius: 18px;
      background: rgba(255,255,255,0.64);
      border: 1px solid rgba(36,87,122,0.12);
    }}
    .stat span {{
      display: block;
      font-size: 0.8rem;
      color: var(--muted);
    }}
    .stat strong {{
      font-size: 1.35rem;
    }}
    .grid {{
      display: grid;
      grid-template-columns: 1.2fr 0.8fr;
      gap: 20px;
    }}
    .panel {{
      padding: 20px;
    }}
    canvas {{
      width: 100%;
      height: 320px;
      border-radius: 16px;
      background: rgba(255,255,255,0.6);
      border: 1px solid rgba(36,87,122,0.12);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.92rem;
    }}
    th, td {{
      padding: 10px 8px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }}
    th {{
      color: var(--muted);
      font-weight: 600;
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    .table-wrap {{
      max-height: 420px;
      overflow: auto;
    }}
    @media (max-width: 900px) {{
      .grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div class="eyebrow">PID Optimization Report</div>
      <h1>{payload["profile"]["name"]} · {payload["mode"]}</h1>
      <p>Realtime optimization artifacts distilled into a single run package. This report mirrors the JSON data in the same output directory.</p>
      <div class="summary">
        <div class="stat"><span>Run ID</span><strong>{payload["run_id"]}</strong></div>
        <div class="stat"><span>Strategy</span><strong>{payload["strategy"]}</strong></div>
        <div class="stat"><span>Best Score</span><strong>{payload["best_score"] if payload["best_score"] is not None else "n/a"}</strong></div>
        <div class="stat"><span>Best PID</span><strong>Kp {payload["best_pid"]["kp"]:.3f} · Ki {payload["best_pid"]["ki"]:.3f} · Kd {payload["best_pid"]["kd"]:.3f}</strong></div>
      </div>
    </section>
    <section class="grid">
      <div class="panel">
        <h2>Score History</h2>
        <canvas id="scoreChart" width="900" height="320"></canvas>
      </div>
      <div class="panel">
        <h2>Measured Points</h2>
        <canvas id="paramChart" width="520" height="320"></canvas>
      </div>
    </section>
    <section class="panel">
      <h2>Trial Table</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Iter</th>
              <th>Kp</th>
              <th>Ki</th>
              <th>Kd</th>
              <th>Phase</th>
              <th>Source</th>
              <th>Score</th>
              <th>Overshoot</th>
              <th>Settling</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody id="trialRows"></tbody>
        </table>
      </div>
    </section>
  </div>
  <script>
    const data = {embedded};

    function drawLineChart(canvasId, pointsA, pointsB) {{
      const canvas = document.getElementById(canvasId);
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const pad = 42;
      const values = [...pointsA, ...pointsB].map((item) => item.value);
      const min = Math.min(...values);
      const max = Math.max(...values);
      const span = Math.max(max - min, 1e-6);
      const width = canvas.width - pad * 2;
      const height = canvas.height - pad * 2;

      ctx.strokeStyle = "rgba(30,42,50,0.18)";
      ctx.lineWidth = 1;
      for (let i = 0; i < 4; i++) {{
        const y = pad + (height / 3) * i;
        ctx.beginPath();
        ctx.moveTo(pad, y);
        ctx.lineTo(canvas.width - pad, y);
        ctx.stroke();
      }}
      function plot(series, color) {{
        ctx.beginPath();
        ctx.strokeStyle = color;
        ctx.lineWidth = 3;
        series.forEach((point, index) => {{
          const x = pad + (width * index) / Math.max(series.length - 1, 1);
          const y = pad + height - ((point.value - min) / span) * height;
          if (index === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }});
        ctx.stroke();
      }}
      plot(pointsA, "#24577a");
      plot(pointsB, "#d26a2e");
    }}

    function drawScatter(canvasId, rows) {{
      const canvas = document.getElementById(canvasId);
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const pad = 36;
      const width = canvas.width - pad * 2;
      const height = canvas.height - pad * 2;
      const kp = rows.map((item) => item.kp);
      const ki = rows.map((item) => item.ki);
      const kpMin = Math.min(...kp);
      const kpMax = Math.max(...kp);
      const kiMin = Math.min(...ki);
      const kiMax = Math.max(...ki);
      rows.forEach((row) => {{
        const x = pad + ((row.kp - kpMin) / Math.max(kpMax - kpMin, 1e-6)) * width;
        const y = pad + height - ((row.ki - kiMin) / Math.max(kiMax - kiMin, 1e-6)) * height;
        ctx.fillStyle = row.is_best ? "#d26a2e" : "#24577a";
        ctx.beginPath();
        ctx.arc(x, y, row.is_best ? 7 : 5, 0, Math.PI * 2);
        ctx.fill();
      }});
    }}

    function fillTable(rows) {{
      const tbody = document.getElementById("trialRows");
      tbody.innerHTML = rows.map((row) => `
        <tr>
          <td>${{row.iteration}}</td>
          <td>${{row.kp.toFixed(4)}}</td>
          <td>${{row.ki.toFixed(4)}}</td>
          <td>${{row.kd.toFixed(4)}}</td>
          <td>${{row.phase}}</td>
          <td>${{row.source}}</td>
          <td>${{row.score.toFixed(4)}}</td>
          <td>${{row.overshoot_pct.toFixed(2)}}%</td>
          <td>${{row.settling_time_s.toFixed(3)}}s</td>
          <td>${{row.note || ""}}</td>
        </tr>
      `).join("");
    }}

    drawLineChart(
      "scoreChart",
      data.score_series.map((item) => ({{ value: item.score }})),
      data.score_series.map((item) => ({{ value: item.best_so_far }}))
    );
    drawScatter("paramChart", data.trial_table);
    fillTable(data.trial_table);
  </script>
</body>
</html>
"""


def _llm_available(settings: LLMSettings) -> bool:
    import os

    if not os.environ.get(settings.api_key_env):
        return False
    try:
        import openai  # noqa: F401
    except Exception:
        return False
    return True
