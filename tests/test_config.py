from pathlib import Path

import json
import pytest
import yaml

from rtlscout_bench import config
from rtlscout_bench.config import MatrixError, load_matrix, parse_matrix

from conftest import MATRIX, REPO


def _parse(bench, mutate):
    raw = yaml.safe_load(MATRIX)
    mutate(raw)
    return parse_matrix(raw, bench / "campaign_matrix.yaml")


def _problems(bench, mutate) -> str:
    with pytest.raises(MatrixError) as exc:
        _parse(bench, mutate)
    return "\n".join(exc.value.problems)


def test_shipped_matrix_is_the_open_weights_first_campaign(monkeypatch):
    monkeypatch.chdir(REPO)
    m = load_matrix()
    assert m.suite == "suite-v2" and m.open_weights_only is True
    enabled = [e.id for e in m.entries if e.enabled]
    assert enabled[:4] == ["glm-5.2", "kimi-k3", "nemotron-3-ultra", "kimi-k3-high"]     # the first campaign
    models = json.loads((REPO / "data" / "models.json").read_text())["models"]
    assert all(models[m.entry(i).model]["open_weights"] for i in enabled), "every enabled entry is open-weights"
    assert [e.id for e in m.entries if not e.enabled] == ["glm-5.2-spire", "glm-5.2-spire-autoconfig"]
    assert [t.id for t in m.enabled_tasks()] == ["tpu-adp", "jpeg-adp", "pdpu-adp", "fpmul-adp", "alu-adp"]
    assert {t.id for t in m.tasks.values() if not t.enabled} == {"qr-adp-fast", "tpu-area-at-500"}
    assert all(e.max_steps == 60 and e.repeats == 3 and e.agent_backend == "react" for e in m.entries)
    assert m.entry("kimi-k3-high").reasoning_effort == "high" and m.entry("kimi-k3").reasoning_effort == "default"
    assert m.entry("glm-5.3-flash-high").reasoning_effort == "high"       # the second campaign (2026-10): effort rows
    assert m.entry("glm-5.2-nothink").reasoning_effort == "off" and m.entry("glm-5.2").reasoning_effort == "default"
    assert m.entry("glm-5.2-high").reasoning_effort == "high"
    assert ("RTLSCOUT_OPENROUTER_PROVIDERS", "coreweave") in m.entry("deepseek-v4.1-flash").env, "DeepSeek pinned too"
    assert ("RTLSCOUT_OPENROUTER_PROVIDERS", "xiaomi") in m.entry("mimo-v2.6-flash").env
    for e, pin in (("deepseek-v4-pro", "alibaba"), ("glm-5.3", "z-ai"), ("mimo-v2.6-pro", "xiaomi"), ("qwen3.8-2.4t", "alibaba")):
        assert ("RTLSCOUT_OPENROUTER_PROVIDERS", pin) in m.entry(e).env                                      # round 3
    assert all(any(k == "RTLSCOUT_OPENROUTER_PROVIDERS" for k, _ in e.env) for e in m.entries
               if e.id not in ("kimi-k3", "nemotron-3-ultra", "kimi-k3-high")), "every entry since suite-v2 is pinned"
    assert m.entry("glm-5.2-spire-autoconfig").flags == ("--fsm-optimize", "--arith-autoconfig")
    cap = ("RTLSCOUT_OPENROUTER_MAX_TOKENS", "65536")
    assert all(cap in e.env for e in m.entries), "every OpenRouter entry runs under the completion cap"
    pinned = {e.id for e in m.entries if ("RTLSCOUT_OPENROUTER_PROVIDERS", "z-ai") in e.env}
    assert pinned == {e.id for e in m.entries if e.model.startswith("openrouter:z-ai/") and e.id not in ("glm-5.4", "glm-5.4-xhigh", "glm-5.4-high")}, "GLM entries pinned to Z.AI (GLM 5.4: Inferact vLLM, Z.AI was down)"
    assert m.tasks["tpu-adp"].flags == ("--skip-cec",) and m.tasks["qr-adp-fast"].heavy
    enabled_tasks = {t.id for t in m.enabled_tasks()}
    n_jobs = sum(len(set(e.tasks) & enabled_tasks) for e in m.entries if e.enabled)     # round-3 entries run tpu-adp only
    assert len(m.jobs()) == n_jobs and sum(e.repeats for _, e in m.jobs()) == 3 * n_jobs


def test_a_bare_yaml_off_is_the_off_effort(bench):
    Path("campaign_matrix.yaml").write_text(MATRIX.replace("reasoning_effort: high", "reasoning_effort: off"))
    assert load_matrix().entry("model-a-high").reasoning_effort == "off"      # YAML parses a bare off as false
    Path("campaign_matrix.yaml").write_text(MATRIX.replace("reasoning_effort: high", 'reasoning_effort: "off"'))
    assert load_matrix().entry("model-a-high").reasoning_effort == "off"


def test_defaults_are_applied_and_overridden(bench):
    m = load_matrix()
    a, high, spire = m.entry("model-a"), m.entry("model-a-high"), m.entry("model-a-spire")
    assert (a.language, a.repeats, a.max_steps, a.reasoning_effort) == ("verilog", 2, 10, "default")
    assert a.tasks == ("demo-adp",)
    assert high.reasoning_effort == "high" and spire.language == "spirehdl" and spire.flags == ("--fsm-optimize",)
    assert [(t.id, e.id) for t, e in m.jobs()] == [("demo-adp", "model-a"), ("demo-adp", "model-a-high")]
    assert m.bench_dir(m.tasks["demo-adp"], "spirehdl").name == "demo_spire"


def test_conditions_carry_task_and_entry_settings(bench):
    m = load_matrix()
    c = m.conditions(m.tasks["demo-adp"], m.entry("model-a-spire"))
    assert c == dict(task="demo-adp", benchmark="demo_spire", language="spirehdl", cost_metric="area_delay_product",
                     target_delay=None, technology="asap7", entry="model-a-spire", model="openrouter:example/model-a",
                     reasoning_effort="default", agent_backend="react", max_steps=10,
                     flags=["--skip-cec", "--fsm-optimize"], env={})
    assert set(c) == set(config.CONDITION_FIELDS)


def test_entry_env_adds_to_defaults_env_and_is_a_condition(bench):
    def mutate(r):
        r["defaults"]["env"] = {"RTLSCOUT_OPENROUTER_MAX_TOKENS": 65536}
        r["entries"][1]["env"] = {"RTLSCOUT_OPENROUTER_PROVIDERS": "z-ai"}
        r["tasks"]["demo-adp"]["env"] = {"RTLSCOUT_ADP_FAST_TIMEOUT": "9"}
    m = _parse(bench, mutate)
    assert m.entry("model-a").env == (("RTLSCOUT_OPENROUTER_MAX_TOKENS", "65536"),)
    assert m.entry("model-a-high").env == (("RTLSCOUT_OPENROUTER_MAX_TOKENS", "65536"),
                                           ("RTLSCOUT_OPENROUTER_PROVIDERS", "z-ai"))
    c = m.conditions(m.tasks["demo-adp"], m.entry("model-a-high"))
    assert c["env"] == {"RTLSCOUT_ADP_FAST_TIMEOUT": "9", "RTLSCOUT_OPENROUTER_MAX_TOKENS": "65536",
                        "RTLSCOUT_OPENROUTER_PROVIDERS": "z-ai"}
    assert "env: must be a mapping" in _problems(bench, lambda r: r["entries"][0].update(env="z-ai"))


@pytest.mark.parametrize("mutate, expected", [
    (lambda r: r["entries"].append({"id": "model-a", "model": "openrouter:example/x"}), "duplicate id"),
    (lambda r: r["entries"][0].update(flags=["--skip-netlist-sim"]), "scoring flag and belongs to the task"),
    (lambda r: r["entries"][0].update(flags=["--cost-metric=area"]), "set by the tooling"),
    (lambda r: r["tasks"]["demo-adp"].update(flags=["--max-steps"]), "set by the tooling"),
    (lambda r: r["entries"][0].update(reasoning_effort="extreme"), "reasoning_effort must be one of"),
    (lambda r: r["entries"][0].update(agent_backend="opencode"), "agent_backend must be 'react'"),
    (lambda r: r["entries"][0].update(tasks=["nope"]), "unknown task 'nope'"),
    (lambda r: r["entries"][0].update(model="model-without-provider"), "'<provider>:<model>'"),
    (lambda r: r["entries"][0].update(repeats=0), "repeats must be a positive integer"),
    (lambda r: r["entries"][0].update(colour="blue"), "unknown key 'colour'"),
    (lambda r: r["entries"][0].update(id="Has Spaces"), "lower-case letters"),
    (lambda r: r["entries"][0].update(language="vhdl"), "language must be one of"),
    (lambda r: r["tasks"]["demo-adp"].pop("cost_metric"), "tasks.demo-adp.cost_metric: required"),
    (lambda r: r["tasks"]["demo-adp"].update(target_delay="fast"), "target_delay must be a number"),
    (lambda r: r.pop("suite"), "suite: required"),
    (lambda r: r["policy"].update(open_weights_only="yes"), "must be true or false"),
    (lambda r: r.update(leaderboard={}), "unknown key 'leaderboard'"),
])
def test_invalid_matrices_are_rejected_with_a_reason(bench, mutate, expected):
    assert expected in _problems(bench, mutate)


def test_all_problems_are_reported_together(bench):
    def mutate(r):
        r["entries"][0].update(reasoning_effort="extreme", repeats=-1)
        r["entries"][1].update(tasks=["nope"])
    text = _problems(bench, mutate)
    assert "reasoning_effort" in text and "repeats" in text and "unknown task" in text


def test_enabled_job_needs_its_benchmark_directory(bench):
    text = _problems(bench, lambda r: r["tasks"]["demo-adp"].update(benchmark="absent"))
    assert ("task demo-adp: benchmark directory benchmarks/absent_verilog (verilog entries) is missing or incomplete"
            in text)
    assert text.count("absent_verilog") == 1                # once per directory, not once per entry
    # a disabled example task may point at a benchmark that is not in the suite
    later = {"benchmark": "absent", "cost_metric": "area", "enabled": False}
    m = _parse(bench, lambda r: r["tasks"].update({"later": later}))
    assert not m.tasks["later"].enabled


def test_entry_flags_replace_default_flags(bench):
    m = _parse(bench, lambda r: (r["defaults"].update(flags=["--dont-touch-main-arith"]),
                                 r["entries"][1].update(flags=["--abc-optimize"])))
    assert m.entry("model-a").flags == ("--dont-touch-main-arith",)
    assert m.entry("model-a-high").flags == ("--abc-optimize",)


def test_cli_prints_resolved_matrix_and_fails_on_invalid(bench, capsys):
    assert config.main([]) == 0
    out = capsys.readouterr().out
    assert "suite:  suite-t1" in out and "demo-adp / model-a-high" in out
    assert "OK: 1 enabled task(s), 2 enabled entries, 4 runs for a full campaign" in out
    Path("campaign_matrix.yaml").write_text(MATRIX.replace("reasoning_effort: high", "reasoning_effort: maximal"))
    assert config.main([]) == 2
    assert "reasoning_effort must be one of" in capsys.readouterr().err
    assert config.main(["--matrix", "missing.yaml"]) == 2
