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

from sa.stage import _safe_stage_file, check_acceptance, parse_brief_states  # noqa: E402
from sa.store import Repo  # noqa: E402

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
else:
    class Phase3HardInvariantPBT(unittest.TestCase):
        @unittest.skip("hypothesis not installed; run via `uv run --with hypothesis`")
        def test_requires_hypothesis(self) -> None:
            pass


if __name__ == "__main__":
    unittest.main()
