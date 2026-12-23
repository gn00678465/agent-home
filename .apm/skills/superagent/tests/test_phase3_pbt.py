"""Deterministic Property-Based Tests (Hypothesis) for Phase 3 Hard Invariants."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent / "scripts"
for p in (str(SCRIPTS_DIR), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st
    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False

from sa.stage import _safe_stage_file, check_acceptance, evaluate_fail_reviews, parse_brief_states  # noqa: E402
from sa.store import Repo  # noqa: E402
from sa.watch import check_report_marker  # noqa: E402

if HAS_HYPOTHESIS:
    PBT_SETTINGS = settings(
        derandomize=True,
        deadline=None,
        database=None,
        max_examples=50,
    )
    # Allow state names starting with `none` (e.g. "nonexistent-user", "none selected"); exclude only the directive form `none` / `none:`
    STATE_NAME = st.from_regex(r"[a-z][a-z0-9 _-]{1,15}", fullmatch=True).map(str.strip).filter(
        lambda s: bool(s) and not re.fullmatch(r"none(?:\s*[:：].*)?", s, re.I)
    )
    STATE_LIST = st.lists(STATE_NAME, min_size=1, max_size=6, unique=True)


    class Phase3HardInvariantPBT(unittest.TestCase):
        """Property-based verification of Phase 3 hard invariants (deterministic, zero assume/try-catch cheating)."""

        @PBT_SETTINGS
        @given(states=STATE_LIST)
        def test_inv01_parse_brief_states_roundtrip_and_none_rejection(self, states: list[str]) -> None:
            brief = "# Stage\n```states\n" + "\n".join(states) + "\n```\n"
            mode, parsed, err = parse_brief_states(brief, required=True)
            self.assertEqual((mode, parsed, err), ("states", states, None))

            mixed = "# Stage\n```states\nnone: cli only\n" + "\n".join(states) + "\n```\n"
            mode_m, parsed_m, err_m = parse_brief_states(mixed, required=True)
            self.assertEqual(mode_m, "error")
            self.assertEqual(parsed_m, [])
            self.assertIsNotNone(err_m)

        @PBT_SETTINGS
        @given(comments=st.lists(st.from_regex(r"# [a-z0-9 ]{0,20}", fullmatch=True), max_size=4))
        def test_inv01b_empty_or_comment_only_states_block_always_errors(self, comments: list[str]) -> None:
            brief = "# Stage\n```states\n" + "\n".join(comments) + "\n```\n"
            mode, parsed, err = parse_brief_states(brief, required=False)
            self.assertEqual(mode, "error")
            self.assertEqual(parsed, [])
            self.assertIsNotNone(err)

        @PBT_SETTINGS
        @given(
            states=st.lists(STATE_NAME, min_size=2, max_size=5, unique=True),
            drop_idx=st.data(),
            bad_pass=st.sampled_from([False, None, "true", 1, 0, []]),
        )
        def test_inv02_missing_state_or_non_true_pass_never_passes_gate(
            self, states: list[str], drop_idx: st.DataObject, bad_pass: object,
        ) -> None:
            idx = drop_idx.draw(st.integers(min_value=0, max_value=len(states) - 1))
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                proj = root / "proj"
                proj.mkdir()
                home = root / "home"
                home.mkdir()
                with mock.patch.dict("os.environ", {"SUPERAGENT_HOME": str(home)}), \
                        mock.patch("sa.stage.resolve_commit", side_effect=lambda _r, ref: ref):
                    repo = Repo(str(proj))
                    sdir = repo.stage_dir("s1")
                    (sdir / "shots").mkdir(parents=True, exist_ok=True)
                    brief = sdir / "brief.md"
                    brief.write_text("# S\n```states\n" + "\n".join(states) + "\n```\n", encoding="utf-8")
                    ui_brief = sdir / "brief-ui-review.md"
                    ui_brief.write_text("# UI\n", encoding="utf-8")
                    ui_rep = sdir / "report-ui-review-r1.md"
                    ui_rep.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
                    members = {
                        "workers": {
                            "ui-review-s1-r1": {
                                "stage": "s1", "kind": "review", "attempt": 1, "round": 1,
                                "brief_path": str(ui_brief), "report_path": str(ui_rep),
                            }
                        }
                    }
                    entries = []
                    for i, s in enumerate(states):
                        shot = f"shots/s{i}.png"
                        (sdir / shot).write_bytes(b"png")
                        entries.append({"state": s, "screenshot": shot, "expected": "e", "actual": "a", "pass": True})

                    dropped = [e for i, e in enumerate(entries) if i != idx]
                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": "report-ui-review-r1.md",
                        "states": dropped, "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    res_drop = check_acceptance(repo, "s1", "abc1234", stage_rec={"brief_path": str(brief), "states_required": True},
                                                members=members, attempt=1, rnd=1)
                    self.assertFalse(res_drop["pass"])

                    mutated = [dict(e) for e in entries]
                    mutated[idx]["pass"] = bad_pass
                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": "report-ui-review-r1.md",
                        "states": mutated, "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    res_bad = check_acceptance(repo, "s1", "abc1234", stage_rec={"brief_path": str(brief), "states_required": True},
                                               members=members, attempt=1, rnd=1)
                    self.assertFalse(res_bad["pass"])

                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": "report-ui-review-r1.md",
                        "states": entries, "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    res_ok = check_acceptance(repo, "s1", "abc1234", stage_rec={"brief_path": str(brief), "states_required": True},
                                              members=members, attempt=1, rnd=1)
                    self.assertTrue(res_ok["pass"])

        @PBT_SETTINGS
        @given(
            w_attempt=st.integers(min_value=1, max_value=4),
            w_round=st.integers(min_value=1, max_value=4),
            cur_attempt=st.integers(min_value=1, max_value=4),
            cur_round=st.integers(min_value=1, max_value=4),
        )
        def test_inv03_stale_round_or_attempt_ui_report_never_passes(
            self, w_attempt: int, w_round: int, cur_attempt: int, cur_round: int,
        ) -> None:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                proj, home = root / "proj", root / "home"
                proj.mkdir()
                home.mkdir()
                with mock.patch.dict("os.environ", {"SUPERAGENT_HOME": str(home)}), \
                        mock.patch("sa.stage.resolve_commit", side_effect=lambda _r, ref: ref):
                    repo = Repo(str(proj))
                    sdir = repo.stage_dir("s1")
                    (sdir / "shots").mkdir(parents=True, exist_ok=True)
                    brief = sdir / "brief.md"
                    brief.write_text("# S\n```states\nhome\n```\n", encoding="utf-8")
                    ui_brief = sdir / "brief-ui-review.md"
                    ui_brief.write_text("# UI\n", encoding="utf-8")
                    ui_rep = sdir / "report-ui-review.md"
                    ui_rep.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
                    (sdir / "shots" / "home.png").write_bytes(b"png")
                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": "report-ui-review.md",
                        "states": [{"state": "home", "screenshot": "shots/home.png", "expected": "e", "actual": "a", "pass": True}],
                        "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    members = {
                        "workers": {
                            "ui-w": {
                                "stage": "s1", "kind": "review", "attempt": w_attempt, "round": w_round,
                                "brief_path": str(ui_brief), "report_path": str(ui_rep),
                            }
                        }
                    }
                    res = check_acceptance(repo, "s1", "abc1234", stage_rec={"brief_path": str(brief), "states_required": True},
                                           members=members, attempt=cur_attempt, rnd=cur_round)
                    self.assertEqual(res["pass"], (w_attempt == cur_attempt and w_round == cur_round))

        @PBT_SETTINGS
        @given(seg=st.from_regex(r"[a-z0-9_]{1,10}", fullmatch=True))
        def test_inv04_parent_traversal_never_passes_safe_stage_file(self, seg: str) -> None:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td).resolve()
                missing: list[str] = []
                self.assertIsNone(_safe_stage_file(root, f"../{seg}.png", "shot", missing))
                self.assertTrue(missing)

        @settings(derandomize=True, deadline=None, database=None, max_examples=80)
        @given(
            n_workers=st.integers(min_value=1, max_value=5),
            data=st.data(),
        )
        def test_inv05_ui_review_completeness_invariants(self, n_workers: int, data: st.DataObject) -> None:
            anchor = data.draw(st.integers(min_value=0, max_value=n_workers - 1))
            roles: list[str] = []
            close_at: list[int | None] = []
            for i in range(n_workers):
                if i == anchor:
                    roles.append("pass_done")
                    close_at.append(None)
                else:
                    role = data.draw(st.sampled_from([
                        "pass_done", "pass_active", "active_empty",
                        "closed_no_report", "closed_empty", "fail_closed", "fail_done",
                    ]))
                    roles.append(role)
                    if role in ("closed_no_report", "closed_empty", "fail_closed"):
                        close_at.append(data.draw(st.integers(min_value=i, max_value=n_workers - 1)))
                    else:
                        close_at.append(None)

            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                proj, home = root / "proj", root / "home"
                proj.mkdir()
                home.mkdir()
                with mock.patch.dict("os.environ", {"SUPERAGENT_HOME": str(home)}), \
                        mock.patch("sa.stage.resolve_commit", side_effect=lambda _r, ref: ref):
                    repo = Repo(str(proj))
                    sdir = repo.stage_dir("s1")
                    (sdir / "shots").mkdir(parents=True, exist_ok=True)
                    brief = sdir / "brief.md"
                    brief.write_text("# S\n```states\nhome\n```\n", encoding="utf-8")
                    ui_brief = sdir / "brief-ui-review.md"
                    ui_brief.write_text("# UI\n", encoding="utf-8")
                    (sdir / "shots" / "home.png").write_bytes(b"png")

                    workers: dict[str, dict[str, object]] = {}
                    peak_concurrent = 0
                    for k in range(n_workers):
                        seq = k + 1
                        wid = f"ui-w{seq}"
                        rep = sdir / f"report-ui-{seq}.md"
                        w: dict[str, object] = {
                            "stage": "s1", "kind": "review", "attempt": 1, "round": 1,
                            "dispatch_seq": seq, "brief_path": str(ui_brief),
                            "report_path": str(rep), "status": "active",
                        }
                        workers[wid] = w
                        cur_live = sum(1 for item in workers.values() if item["status"] != "closed")
                        peak_concurrent = max(peak_concurrent, cur_live)

                        role = roles[k]
                        if role == "pass_done":
                            rep.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
                            w["status"] = "ready"
                            w["done_seq"] = seq + 100
                        elif role == "pass_active":
                            rep.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
                        elif role == "closed_empty":
                            rep.write_text("", encoding="utf-8")
                        elif role == "fail_closed":
                            rep.write_text("bad\nVERDICT: FAIL\n", encoding="utf-8")
                        elif role == "fail_done":
                            rep.write_text("bad\nVERDICT: FAIL\n", encoding="utf-8")
                            w["status"] = "ready"
                            w["done_seq"] = seq + 100

                        for j in range(k + 1):
                            if close_at[j] == k:
                                wj = workers[f"ui-w{j + 1}"]
                                wj["status"] = "closed"
                                wj["closed_dispatch_seq"] = seq

                    anchor_rep = f"report-ui-{anchor + 1}.md"
                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": anchor_rep,
                        "states": [{"state": "home", "screenshot": "shots/home.png", "expected": "e", "actual": "a", "pass": True}],
                        "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    members = {"workers": workers}
                    acc = check_acceptance(
                        repo, "s1", "abc1234",
                        stage_rec={"brief_path": str(brief), "states_required": True},
                        members=members, attempt=1, rnd=1,
                    )
                    fail_rev = evaluate_fail_reviews(members, [], "s1", 1, 1)
                    if acc["pass"] and fail_rev["pass"]:
                        valid_conclusions = sum(
                            1 for w in workers.values()
                            if check_report_marker(Path(str(w["report_path"])), "VERDICT: PASS|VERDICT: FAIL")[0]
                        )
                        has_fail = any(
                            check_report_marker(Path(str(w["report_path"])), "VERDICT: PASS|VERDICT: FAIL") == (True, "VERDICT: FAIL")
                            for w in workers.values()
                        )
                        still_working = any(w["status"] == "active" and not w.get("done_seq") for w in workers.values())
                        self.assertGreaterEqual(valid_conclusions, peak_concurrent)
                        self.assertFalse(has_fail)
                        self.assertFalse(still_working)

        @PBT_SETTINGS
        @given(
            crashes=st.lists(st.sampled_from(["missing", "empty", "no_verdict"]), min_size=0, max_size=5),
        )
        def test_inv05b_chained_crash_close_replacement_always_passes(self, crashes: list[str]) -> None:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                proj, home = root / "proj", root / "home"
                proj.mkdir()
                home.mkdir()
                with mock.patch.dict("os.environ", {"SUPERAGENT_HOME": str(home)}), \
                        mock.patch("sa.stage.resolve_commit", side_effect=lambda _r, ref: ref):
                    repo = Repo(str(proj))
                    sdir = repo.stage_dir("s1")
                    (sdir / "shots").mkdir(parents=True, exist_ok=True)
                    brief = sdir / "brief.md"
                    brief.write_text("# S\n```states\nhome\n```\n", encoding="utf-8")
                    ui_brief = sdir / "brief-ui-review.md"
                    ui_brief.write_text("# UI\n", encoding="utf-8")
                    (sdir / "shots" / "home.png").write_bytes(b"png")

                    workers: dict[str, dict[str, object]] = {}
                    for i, kind in enumerate(crashes):
                        seq = i + 1
                        rep = sdir / f"report-ui-{seq}.md"
                        if kind == "empty":
                            rep.write_text("", encoding="utf-8")
                        elif kind == "no_verdict":
                            rep.write_text("partial log without marker\n", encoding="utf-8")
                        workers[f"ui-w{seq}"] = {
                            "stage": "s1", "kind": "review", "attempt": 1, "round": 1,
                            "dispatch_seq": seq, "closed_dispatch_seq": seq,
                            "brief_path": str(ui_brief), "report_path": str(rep), "status": "closed",
                        }
                    last_seq = len(crashes) + 1
                    last_rep = sdir / f"report-ui-{last_seq}.md"
                    last_rep.write_text("ok\nVERDICT: PASS\n", encoding="utf-8")
                    workers[f"ui-w{last_seq}"] = {
                        "stage": "s1", "kind": "review", "attempt": 1, "round": 1,
                        "dispatch_seq": last_seq, "brief_path": str(ui_brief),
                        "report_path": str(last_rep), "status": "ready", "done_seq": 100,
                    }
                    (sdir / "acceptance.json").write_text(json.dumps({
                        "served_commit": "abc1234", "ui_review_report": last_rep.name,
                        "states": [{"state": "home", "screenshot": "shots/home.png", "expected": "e", "actual": "a", "pass": True}],
                        "deploy_steps": [{"step": "s", "done": True}],
                    }), encoding="utf-8")
                    members = {"workers": workers}
                    acc = check_acceptance(
                        repo, "s1", "abc1234",
                        stage_rec={"brief_path": str(brief), "states_required": True},
                        members=members, attempt=1, rnd=1,
                    )
                    fail_rev = evaluate_fail_reviews(members, [], "s1", 1, 1)
                    self.assertTrue(acc["pass"], acc["missing"])
                    self.assertTrue(fail_rev["pass"])
else:
    class Phase3HardInvariantPBT(unittest.TestCase):
        @unittest.skip("hypothesis not installed; run via `uv run --with hypothesis`")
        def test_requires_hypothesis(self) -> None:
            pass


if __name__ == "__main__":
    unittest.main()
