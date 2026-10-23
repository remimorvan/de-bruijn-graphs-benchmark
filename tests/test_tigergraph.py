import io
import json
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from utils import execution_tigergraph as runner
from utils.execution import summarize, engine_data_files
from utils.full_pipeline import selected_stages
from utils.query_specs import classify, discover_queries
from utils.run_state import STATE
from utils.tigergraph import ROOT, TigerGraphError, TigerGraphServer, services_online
from utils.tigergraph_query import request, result_rows
from utils.benchmark_requirements import required_paths
from export_dbs.export_tigergraph import prepare_input, restore_escaped_strings


class TigerGraphTests(unittest.TestCase):
    def test_oar_requirements_follow_selected_engines(self):
        root = Path("/code")
        sql = required_paths(["sqlite3", "tigergraph_interpreted"], root)
        self.assertEqual(sql, [root / "venv/bin/python", root / "tools/bin/sqlite3", root / "tools/bin/duckdb"])
        all_paths = required_paths(["lbug", "neo4j", "tigergraph"], root)
        self.assertIn(root / "tools/gds", all_paths)
        self.assertIn(root / "tools/bin/lbug", all_paths)

    def test_orphaned_container_blocks_run_before_results_are_created(self):
        from utils.run import Selection, run
        spec = classify(ROOT / "queries/tips/tips.sql")
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "results"
            selection = Selection(graphs=["tiny"], classes=["tips"], engines=["sqlite3"],
                                  specs=[spec], timeout_s=1, repeat=1, faster=False, evict=True,
                                  run_dir=out, scratch_dir=out / "scratch", no_commit=True,
                                  scratch_results=True, known_graphs=None)
            with patch("utils.run.orphaned_servers", return_value=[]), \
                 patch("utils.run.tigergraph_running_servers", return_value=["orphan"]), \
                 redirect_stdout(io.StringIO()), \
                 self.assertRaisesRegex(SystemExit, "stop the TigerGraph containers"):
                run(selection)
            self.assertFalse(out.exists())

    def test_eviction_uses_regular_graph_files(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(STATE, "db_dir", Path(directory)):
            root = Path(directory) / "tiny.tigergraph"
            store = root / "data/gstore"
            store.mkdir(parents=True)
            (store / "pages").write_bytes(b"graph")
            (store / "container_alias").symlink_to("/home/tigergraph/absent")
            (root / "log").mkdir()
            (root / "log/private").write_bytes(b"log")
            for engine in ("tigergraph", "tigergraph_interpreted"):
                self.assertEqual(engine_data_files(engine, "tiny"), [store / "pages"])

    def test_loading_preserves_special_strings(self):
        import csv
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = {"nodes": (["node", "sequence"], [(1, "ACGT")]),
                      "annotation_names": (["id", "type", "name", "fullname"],
                                           [(3, "Gene", 'a,"\n\\b', 'Gene(a,"\n\\b)')]),
                      "color_names": (["id", "name"], [(2, "bleu é")])}
            for name, (header, rows) in values.items():
                with (root / f"{name}.csv").open("w", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(header)
                    writer.writerows(rows)
            counts = prepare_input(root, root / "json", tuple(values))
            self.assertEqual(counts, {name: 1 for name in values})
            loaded = json.loads((root / "json/annotation_names.jsonl").read_text())
            self.assertEqual(loaded["c3"], values["annotation_names"][1][0][3])
            with patch("export_dbs.export_tigergraph.upsert_strings") as upsert:
                server = MagicMock()
                restore_escaped_strings(root, server)
                upsert.assert_called_once_with(server, "Annotations", {
                    "3": {"name": {"value": 'a,"\n\\b'}, "fullname": {"value": 'Gene(a,"\n\\b)'}}})

    def test_rest_echo_is_not_graph_readiness(self):
        status = "\n".join(f"| {s} | Online | Running |" for s in ("GPE", "GSE", "GSQL", "RESTPP"))
        self.assertTrue(services_online(status))
        self.assertFalse(services_online(status.replace("GPE | Online", "GPE | Warmup")))
        self.assertTrue(services_online(status.replace("GPE | Online", "GPE | Warmup"), graph_loaded=False))
        self.assertFalse(services_online(status.replace("GSQL | Online", "GSQL | Down")))

    def test_discovery_and_shared_export(self):
        specs = [s for s in discover_queries() if s.qtype == "gsql"]
        self.assertEqual(len(specs), 3)
        self.assertTrue(all(s.engines == ("tigergraph", "tigergraph_interpreted") for s in specs))
        stages = selected_stages(["tigergraph", "tigergraph_interpreted"])
        self.assertEqual(stages, ["sqlite", "csv", "move into dbs", "tigergraph"])

    def test_duplicate_rows_are_preserved(self):
        reply = {"error": False, "results": [{"rows": [
            {"secondpath": 5, "tgt": 3, "src": 1, "firstpath": 4},
            {"secondpath": 5, "tgt": 3, "src": 1, "firstpath": 4}]}]}
        self.assertEqual(result_rows(reply, "simple_bubbles"), [(1, 3, 4, 5)] * 2)
        with patch.dict(STATE.output_types, {"simple_bubbles": ["int"] * 4}):
            self.assertEqual(summarize("1,3,4,5\n1,3,4,5\n", "sql", "simple_bubbles")[0], 2)

    def test_empty_and_invalid_responses(self):
        self.assertEqual(result_rows({"error": False, "results": [{"rows": []}]}, "tips"), [])
        for reply in ({}, {"error": False, "results": []},
                      {"error": False, "results": [{"rows": [True]}]},
                      {"error": False, "results": [{"rows": [1.5]}]},
                      {"error": False, "results": [{"rows": ["2"]}]}):
            with self.assertRaises(ValueError):
                result_rows(reply, "tips")
        with self.assertRaisesRegex(ValueError, "TigerGraph TIMEOUT"):
            result_rows({"error": True, "message": "query timed out"}, "tips")

    def test_interpretation_submits_source_and_bound_parameters(self):
        source = (ROOT / "queries/tips/tips.gsql").read_text()
        response = io.BytesIO(b'{"error":false,"results":[{"rows":[]}]}')
        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            request("http://127.0.0.1:1234", "tips", {"label": "x'\"&\n"}, 1.5, source)
        req = urlopen.call_args.args[0]
        self.assertTrue(req.data.startswith(b"INTERPRET QUERY ("))
        self.assertIn("label=x%27%22%26%0A", req.full_url)
        self.assertEqual(req.get_header("Gsql-timeout"), "1500")
        self.assertIsNotNone(req.get_header("Authorization"))

    def test_missing_export_never_starts_container(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch("utils.tigergraph.check_host"), patch("utils.tigergraph.docker") as docker:
            with self.assertRaisesRegex(TigerGraphError, "incomplete"):
                with TigerGraphServer(Path(directory)):
                    self.fail("missing export was opened")
            docker.assert_not_called()

    def test_stale_export_never_starts_container(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch("utils.tigergraph.check_host", return_value=False), \
             patch("utils.tigergraph.docker") as docker:
            (Path(directory) / "manifest.json").write_text('{"image":"old"}')
            with self.assertRaisesRegex(TigerGraphError, "re-export"):
                with TigerGraphServer(Path(directory)):
                    self.fail("stale installed query was used")
            docker.assert_not_called()

    def test_startup_failure_cleans_up(self):
        server = TigerGraphServer(Path("/unused"))
        with patch.object(server, "boot", side_effect=TigerGraphError("not ready")), \
             patch.object(server, "close") as close:
            with self.assertRaisesRegex(TigerGraphError, "not ready"):
                server.__enter__()
            close.assert_called_once_with(force=True)

    def test_interrupted_shutdown_restores_ownership_before_removal(self):
        server = TigerGraphServer(Path("/unused"))
        server.created = True
        with patch.object(server, "exec", side_effect=[KeyboardInterrupt(), "", ""]) as execute, \
             patch("utils.tigergraph.docker") as docker:
            with self.assertRaises(KeyboardInterrupt):
                server.close()
            self.assertEqual(execute.call_args_list[1].args[0], "chown")
            self.assertEqual(execute.call_args_list[2].args[0], "chmod")
            self.assertEqual([call.args[0] for call in docker.call_args_list], ["stop", "start", "rm"])
            self.assertFalse(server.created)

    def test_parameter_literals(self):
        spec = classify(ROOT / "queries/reachability_between_annotations/reachability_between_annotations.gsql")
        with patch.dict(STATE.placeholders, {spec.queryclass: [":LEFT", ":RIGHT", ":BLOCK", ":MAXDEPTH"]}):
            result = runner.invocation(spec, ("'Gene(O''Brien)'", "'x, y'", "'Gene'", "20"), True)
        self.assertEqual(result["params"], {"left_label": "Gene(O'Brien)", "right_label": "x, y",
                                            "block_type": "Gene", "maxdepth": 20})
        self.assertIn("source", result)

    def test_timeout_stops_server_before_recording(self):
        spec = classify(ROOT / "queries/tips/tips.gsql")
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(STATE, "scratch_dir", Path(directory)), \
             patch.object(STATE, "tigergraph_server", MagicMock(uri="http://local")), \
             patch.object(STATE, "repeat", 3), \
             patch.object(STATE, "timeout_s", 1), \
             patch.object(runner, "record_query"), patch.object(runner, "advance_progress"), \
             patch.object(runner, "execute", return_value=("timeout", None, None, None, None)), \
             patch.object(runner, "stop_server") as stop, \
             patch.object(runner, "save_result", return_value=(None, None, None)) as save, \
             patch.object(runner, "finalize") as final:
            order = MagicMock()
            order.attach_mock(stop, "stop")
            order.attach_mock(save, "save")
            gave_up = set()
            runner.run_tigergraph("tiny", "tigergraph", spec, (), "tips", gave_up)
            self.assertEqual(order.mock_calls[0][0], "stop")
            stop.assert_called_once_with(force=True)
            self.assertEqual(final.call_args.args[5], "timeout")
            self.assertIn(("tips", "tigergraph", ()), gave_up)
            self.assertEqual(final.call_count, 1)

    def test_failed_cleanup_preserves_timeout_and_aborts_run(self):
        spec = classify(ROOT / "queries/tips/tips.gsql")
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(STATE, "scratch_dir", Path(directory)), \
             patch.object(STATE, "tigergraph_server", MagicMock(uri="http://local")), \
             patch.object(STATE, "repeat", 3), \
             patch.object(runner, "record_query"), patch.object(runner, "advance_progress"), \
             patch.object(runner, "execute", return_value=("timeout", None, None, None, None)), \
             patch.object(runner, "stop_server", side_effect=TigerGraphError("Docker unavailable")), \
             patch.object(runner, "save_result", return_value=(None, None, None)), \
             patch.object(runner, "log_error") as log, \
             patch.object(runner, "finalize") as final:
            with self.assertRaisesRegex(TigerGraphError, "after recording"):
                runner.run_tigergraph("tiny", "tigergraph", spec, (), "tips", None)
            self.assertEqual(final.call_count, 1)
            self.assertEqual(final.call_args.args[5], "timeout")
            self.assertEqual(log.call_args.kwargs["value"], "CLEANUP")


if __name__ == "__main__":
    unittest.main()
