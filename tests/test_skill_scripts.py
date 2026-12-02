#!/usr/bin/env python3
"""
Deterministic stdlib unittest suite for gaussdb-bug-generalize scripts and RSI harness.
Run: python -m unittest discover -s tests -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
EVALS_DIR = SKILL_DIR / "evals"

sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(EVALS_DIR))

import extract_seed_context  # noqa: E402
import manage_memory  # noqa: E402
import report_to_sarif  # noqa: E402
import rsi_eval  # noqa: E402
import verify_sql_repro  # noqa: E402


class TestExtractSeedContext(unittest.TestCase):
    def test_strip_comments_and_strings_and_macro_filter(self):
        diff = "\n".join([
            "diff --git a/src/foo.cpp b/src/foo.cpp",
            "--- a/src/foo.cpp",
            "+++ b/src/foo.cpp",
            "@@ -10,4 +10,12 @@ static void helper_old(void)",
            " /* prose in comment willing Upper */",
            "+#ifdef ENABLE_HTAP",
            "+static void check_new_guard(Relation rel)",
            "+{",
            "+    if (RelHasImcs(RelationGetRelid(rel))) {",
            "+        ereport(ERROR, (errcode(ERRCODE_INVALID_OPERATION), errmsg(\"prose inside string\")));",
            "+    }",
            "+}",
            "+#endif",
        ])
        anchors, spans, snippets = extract_seed_context.extract_anchors_and_spans(diff)
        self.assertEqual(len(spans), 1)
        self.assertIn("check_new_guard", anchors["modified_function_names"])
        self.assertNotIn("helper_old", anchors["modified_function_names"])
        top = anchors["top_diff_identifiers"]
        self.assertIn("RelHasImcs", top)
        for noise in ("ENABLE_HTAP", "ERRCODE_INVALID_OPERATION", "prose", "inside", "string", "willing", "Upper"):
            self.assertNotIn(noise, top)
        self.assertEqual(len(snippets), 1)

    def test_one_line_diff_fallback_body_identifiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            src = repo / "src"
            src.mkdir()
            (src / "sample.cpp").write_text(
                "\n".join([
                    "static bool ScanDelta(int x)",
                    "{",
                    "    ItemPointerData tid = LookupTargetCtid(x);",
                    "    if (DeleteFromNewRel(tid)) {",
                    "        LogWarning(tid);",
                    "    }",
                    "    return true;",
                    "}",
                ]),
                encoding="utf-8",
            )
            diff = "\n".join([
                "diff --git a/src/sample.cpp b/src/sample.cpp",
                "--- a/src/sample.cpp",
                "+++ b/src/sample.cpp",
                "@@ -6,1 +6,2 @@ static bool ScanDelta(int x)",
                "     }",
                "+    return true;",
                " }",
            ])
            patch = repo / "seed.patch"
            patch.write_text(diff, encoding="utf-8")
            out_file = repo / "out.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "extract_seed_context.py"),
                    "--repo",
                    str(repo),
                    "--diff",
                    str(patch),
                    "--out",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            meta = json.loads(proc.stdout)
            self.assertEqual(meta["status"], "ok")
            data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], "4.1")
            self.assertEqual(data["mode"], "diff")
            self.assertEqual(data["anchors"]["top_diff_identifiers"], [])
            self.assertIn("LookupTargetCtid", data["anchors"]["fallback_body_identifiers"])
            self.assertTrue(len(data["matched_invariants"]) >= 1)
            self.assertEqual(len(data["pre_fix_calibration_snippets"]), 1)

    def test_pre_fix_location_rca_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            target = repo / "src/gausskernel/storage/replication/datareceiver.cpp"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                "\n".join([
                    "static void ParseDataHeader(char *buf, Size nbytes) {",
                    "    if (nbytes == 0) return;",
                    "}",
                    "",
                    "void DataRcvReceive(char *buf, Size nbytes)",
                    "{",
                    "    uint32 currentlen = 0;",
                    "    PushToWriterQueue(buf, currentlen);",
                    "    nbytes -= currentlen;",
                    "}",
                    "",
                    "static void DataRcvSendReply(bool force) {}",
                ]),
                encoding="utf-8",
            )
            caller = repo / "src/gausskernel/cbb/workload/cpwlm.cpp"
            caller.parent.mkdir(parents=True, exist_ok=True)
            caller.write_text("void InvokeQueue(char *b, int n) { PushToWriterQueue(b, n); }\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "init"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "add", "src/"], capture_output=True, check=True)

            out_file = repo / "prefix_out.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "extract_seed_context.py"),
                    "--repo",
                    str(repo),
                    "--location",
                    "src/gausskernel/storage/replication/datareceiver.cpp:7-9",
                    "--symbol",
                    "PushToWriterQueue",
                    "--rca",
                    "Missing currentlen <= nbytes check before PushToWriterQueue and nbytes subtraction",
                    "--out",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(proc.stdout)["status"], "ok")
            data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], "4.1")
            self.assertEqual(data["mode"], "pre_fix_rca")
            self.assertEqual(data["diff"], "")
            self.assertEqual(data["diff_total_lines"], 0)
            self.assertIn("DataRcvReceive", data["anchors"]["modified_function_names"])
            self.assertIn("PushToWriterQueue", data["anchors"]["top_diff_identifiers"])
            self.assertEqual(len(data["pre_fix_calibration_snippets"]), 1)
            self.assertEqual(data["pre_fix_calibration_snippets"][0]["source"], "workspace_current")
            self.assertIn("replication_channels", [f["id"] for f in data["matched_symmetry_families"]])
            self.assertIn("wlm_internode_protocol", [f["id"] for f in data["related_symmetry_families"]])
            self.assertIn("PushToWriterQueue", [c["symbol"] for c in data["caller_cooccurrence"]])
            sib_names = [s["function"] for s in data["same_file_sibling_functions"]]
            self.assertIn("ParseDataHeader", sib_names)

    def test_multifile_balanced_diff_snippets_siblings_and_related_families(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            rel_paths = [
                "src/gausskernel/storage/replication/walsender.cpp",
                "src/gausskernel/storage/replication/datasender.cpp",
                "src/gausskernel/storage/replication/datareceiver.cpp",
                "src/gausskernel/storage/replication/heartbeat/hb.cpp",
                "src/include/replication/walsender.h",
                "src/gausskernel/cbb/workload/cpwlm.cpp",
            ]
            for rp in rel_paths:
                fp = repo / rp
                fp.parent.mkdir(parents=True, exist_ok=True)
                lines = []
                for idx in range(1, 35):
                    lines.append(f"static void local_helper_{idx}(int x) {{ /* line {idx} */ }}")
                lines.append("void external_caller_target(int x) { local_helper_1(x); }")
                fp.write_text("\n".join(lines), encoding="utf-8")

            # Make cpwlm.cpp call CheckReplicationFrame so caller_cooccurrence skips static helpers
            (repo / "src/gausskernel/cbb/workload/cpwlm.cpp").write_text(
                "void CheckWorkloadMsg(void) { CheckReplicationFrame(128); }\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(repo), "init"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "add", "src/"], capture_output=True, check=True)

            diff_parts = []
            # File 1: large 190-line diff with static helper and generic PG helpers
            diff_parts.extend([
                "diff --git a/src/gausskernel/storage/replication/walsender.cpp b/src/gausskernel/storage/replication/walsender.cpp",
                "--- a/src/gausskernel/storage/replication/walsender.cpp",
                "+++ b/src/gausskernel/storage/replication/walsender.cpp",
                "@@ -10,5 +10,195 @@ static void internal_ws_helper(StringInfoData *buf)",
                "+static void internal_ws_added(StringInfoData *buf) {",
                "+    appendStringInfoString(buf, \"x\");",
                "+    u_sess->misc = 0;",
                "+    CheckReplicationFrame(65535);",
            ])
            for k in range(185):
                diff_parts.append(f"+    int ws_var_{k} = CheckReplicationFrame({k});")
            diff_parts.append("+}")

            # Files 2-5: smaller hunks that would be dropped by naive diff[:140]
            for rp in rel_paths[1:5]:
                diff_parts.extend([
                    f"diff --git a/{rp} b/{rp}",
                    f"--- a/{rp}",
                    f"+++ b/{rp}",
                    "@@ -5,2 +5,6 @@ void other_func(int n)",
                    "+    ValidatePeerFrameLen(n);",
                    "+    RecordReplicationState(n);",
                ])

            patch = repo / "multi.patch"
            patch.write_text("\n".join(diff_parts), encoding="utf-8")
            out_file = repo / "multi_out.json"

            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "extract_seed_context.py"),
                    "--repo",
                    str(repo),
                    "--diff",
                    str(patch),
                    "--max-diff-lines",
                    "200",
                    "--out",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], "4.1")
            self.assertEqual(data["mode"], "diff")
            self.assertTrue(data["diff_truncated"])
            self.assertEqual(len(data["file_diff_stats"]), 5)
            for rp in rel_paths[:5]:
                self.assertIn(rp, data["diff"])

            top_ids = data["anchors"]["top_diff_identifiers"]
            self.assertNotIn("appendStringInfoString", top_ids)
            self.assertNotIn("u_sess", top_ids)

            snippet_files = {s["file"] for s in data["pre_fix_calibration_snippets"]}
            self.assertGreaterEqual(len(snippet_files), 4)

            sibling_files = {s["file"] for s in data["same_file_sibling_functions"]}
            self.assertGreaterEqual(len(sibling_files), 2)

            caller_syms = [c["symbol"] for c in data["caller_cooccurrence"]]
            self.assertIn("CheckReplicationFrame", caller_syms)
            self.assertNotIn("internal_ws_added", caller_syms)

            related_ids = [r["id"] for r in data["related_symmetry_families"]]
            self.assertIn("wlm_internode_protocol", related_ids)


class TestManageMemoryAndSandbox(unittest.TestCase):
    def test_verify_invariants_pass_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / "src" / "good.cpp").write_text(
                "\n".join([f"// line {i}" for i in range(1, 20)] + ["bool WorkerThreadAmI() { return true; }"]),
                encoding="utf-8",
            )
            ok_data = {
                "invariants": [{
                    "id": "INV-1",
                    "statement": "WorkerThreadAmI checks worker thread role cleanly.",
                    "evidence": "src/good.cpp:20",
                }]
            }
            ok_rep = manage_memory.verify_invariants_against_repo(ok_data, repo)
            self.assertEqual(ok_rep["status"], "PASS")

            bad_data = {
                "invariants": [
                    {"id": "INV-1", "statement": "WorkerThreadAmI exists", "evidence": "src/missing.cpp:10"},
                    {"id": "INV-1", "statement": "WorkerThreadAmI range", "evidence": "src/good.cpp:999"},
                    {"id": "INV-2", "statement": "OtherMissingSymbol never appears", "evidence": "src/good.cpp:1-5"},
                ]
            }
            bad_rep = manage_memory.verify_invariants_against_repo(bad_data, repo)
            self.assertEqual(bad_rep["status"], "FAIL")
            reasons = [f["reason"] for f in bad_rep["failures"]]
            self.assertTrue(any("missing_file:src/missing.cpp" in r for r in reasons))
            self.assertTrue(any("line_out_of_range" in r for r in reasons))
            self.assertTrue(any("duplicate_or_missing_id:INV-1" in r for r in reasons))
            self.assertEqual(len(bad_rep["warnings"]), 1)
    def test_memory_roundtrip_in_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            inv_path = tmp_dir / "learned-invariants.json"
            contracts_dir = tmp_dir / "contracts"
            with mock.patch.object(manage_memory, "INVARIANTS_PATH", inv_path), mock.patch.object(
                manage_memory, "CONTRACTS_DIR", contracts_dir
            ):
                ns_add = mock.MagicMock(
                    id="",
                    subsystems="global,test_sub",
                    statement="Test invariant statement",
                    evidence="src/a.cpp:10",
                    impact="build-fact",
                )
                self.assertEqual(manage_memory.cmd_add_invariant(ns_add), 0)
                loaded = manage_memory.load_invariants()
                self.assertEqual(len(loaded["invariants"]), 1)
                self.assertEqual(loaded["invariants"][0]["id"], "INV-001")

                ns_save = mock.MagicMock(name="demo_contract", file="", content="contract body")
                ns_save.name = "demo_contract"
                self.assertEqual(manage_memory.cmd_save_contract(ns_save), 0)
                self.assertTrue((contracts_dir / "demo_contract.md").exists())

    def test_verify_sql_repro_without_sandbox_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            sql_file = Path(tmp) / "repro.sql"
            sql_file.write_text("SELECT 1;\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {}, clear=True):
                proc = subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "verify_sql_repro.py"), "--sql", str(sql_file)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0)
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["status"], "NO_SANDBOX_CONFIGURED")


class TestReportToSarif(unittest.TestCase):
    def test_findings_and_zero_findings_sarif(self):
        md_with_findings = "\n".join([
            "# Bug Generalization Report — `e48a0516c3` (`opfusion describe`)",
            "## 1. Seed & Defect Contract",
            "- Pre-Fix Calibration: Passed",
            "## 2. Verified & High-Confidence Findings",
            "### [P1] Finding #1: `OpFusion::checkLogStatement` derefs NULL `m_psrc`",
            "- **Axis**: `Axis 0`",
            "- **Location**: `src/gausskernel/runtime/opfusion/opfusion.cpp:596-621` (`checkLogStatement`)",
            "- **Scope / Guards**: DN builds",
            "- **Recommended Fix**: Guard `m_global->m_psrc != NULL`.",
            "### [P2] Finding #2: `OpFusion::auditRecord` derefs NULL",
            "- **Axis**: `Axis A`",
            "- **Location**: `src/gausskernel/runtime/opfusion/opfusion.cpp:362-392`",
            "- **Scope / Guards**: Audit enabled",
            "- **Recommended Fix**: Fallback when `m_psrc == NULL`.",
            "## 4. Auditable Coverage Ledger",
            "| Axis | Target | Verdict | Evidence |",
            "| :--- | :--- | :--- | :--- |",
            "| 0 | `opfusion.cpp:checkLogStatement` | SURVIVED | `:602` |",
            "## 5. Signal Summary & Knowledge Flywheel",
            "- Planned Targets: 10 | Hunter Suspects: 2 | Skeptic Refuted: 0 | Abstained: 0 | Final Findings: `P0=0 P1=1 P2=1`",
        ])
        parsed = report_to_sarif.parse_report_markdown(md_with_findings)
        self.assertEqual(parsed["counts"], {"P0": 0, "P1": 1, "P2": 1, "total": 2})
        self.assertEqual(parsed["ledger_row_count"], 1)
        sarif = report_to_sarif.to_sarif(parsed)
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertEqual(len(sarif["runs"][0]["results"]), 2)
        self.assertEqual(sarif["runs"][0]["results"][0]["ruleId"], "GAUSS-GEN-P1")
        self.assertEqual(sarif["runs"][0]["results"][0]["level"], "error")
        self.assertEqual(
            sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"],
            {"startLine": 596, "endLine": 621},
        )

        md_zero = "\n".join([
            "# Bug Generalization Report — `7a7c8e6d23` (`missing return`)",
            "## 2. Verified & High-Confidence Findings",
            "No unfixed sibling bugs survived Skeptic verification.",
            "## 4. Auditable Coverage Ledger",
            "| Axis | Target | Verdict | Evidence |",
            "| :--- | :--- | :--- | :--- |",
            "| 0 | `online_ddl_append.cpp` | CLEARED | clean |",
        ])
        sarif_zero = report_to_sarif.to_sarif(report_to_sarif.parse_report_markdown(md_zero))
        self.assertEqual(sarif_zero["runs"][0]["results"], [])


class TestRsiEvalHarness(unittest.TestCase):
    def test_snapshot_and_jsonl_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            jsonl = tmp_dir / "sess.jsonl"
            # Two streaming chunks for the same message ID + duplicate tool_use ID
            lines = [
                json.dumps({
                    "type": "assistant",
                    "uuid": "u1",
                    "message": {
                        "id": "msg_1",
                        "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "python extract_seed_context.py"}}],
                    },
                }),
                json.dumps({
                    "type": "assistant",
                    "uuid": "u2",
                    "message": {
                        "id": "msg_1",
                        "content": [
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "python extract_seed_context.py"}},
                            {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "src/missing.cpp"}},
                        ],
                    },
                }),
                json.dumps({
                    "type": "user",
                    "message": {
                        "content": [{"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "File does not exist"}]
                    },
                }),
            ]
            jsonl.write_text("\n".join(lines), encoding="utf-8")
            turns, events, tools, errs, used_s0, used_mem, _ = rsi_eval.parse_jsonl_tools_and_turns(jsonl)
            self.assertEqual(turns, 1)
            self.assertEqual(events, 3)
            self.assertEqual(dict(tools), {"Bash": 1, "Read": 1})
            self.assertEqual(len(errs), 1)
            self.assertEqual(errs[0]["input"], "src/missing.cpp")
            self.assertTrue(used_s0)
            self.assertFalse(used_mem)


if __name__ == "__main__":
    unittest.main()
