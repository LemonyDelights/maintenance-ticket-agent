"""V4.2 state, evidence applicability, API and persistence regression tests."""
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from fastapi.testclient import TestClient

import api_v42
from api_v42 import SessionStore
from agent42.integrated import IntegratedSession


class IntegratedSessionTests(unittest.TestCase):
    def ready_pump(self):
        session = IntegratedSession()
        session.turn("2号泵启动后异响，出口压力下降，怀疑叶轮堵塞，尚未拆检。")
        return session, session.turn("A线")

    def test_two_observations_are_separately_retrieved_without_diagnosis(self):
        session, result = self.ready_pump()
        self.assertEqual(set(result["observations"]), {"声音", "压力"})
        self.assertIsNone(result["draft"]["故障类别"])
        self.assertEqual(result["reference"]["status"], "ANSWERED")
        self.assertEqual(len(result["reference"]["items"]), 2)
        self.assertEqual({row["citations"][0] for row in result["reference"]["items"]},
                         {"P-LOG/noise", "P-LOG/press"})
        self.assertTrue(all(ref["asset"] == "A-LINE-PUMP-02" for ref in result["refs"]))

    def test_device_correction_rebinds_observations_and_retires_old_references(self):
        session, _ = self.ready_pump()
        result = session.turn("刚才说错了，正确设备是B线2号泵。")
        self.assertEqual(result["workflow"]["asset_id"], "B-LINE-PUMP-02")
        self.assertEqual(result["draft"]["设备"], "B线2号循环水泵")
        self.assertIsNone(result["draft"]["故障类别"])
        self.assertEqual(len(result["refs"]), 2)
        self.assertTrue(all(ref["asset"] == "B-LINE-PUMP-02" for ref in result["refs"]))
        self.assertTrue(all(ref["asset"] == "A-LINE-PUMP-02" and not ref["active"]
                            for ref in result["invalidated_refs"]))

    def test_symptom_correction_updates_draft_and_retrieval_together(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，已确认轴承磨损。")
        result = session.turn("现象更正为出口压力下降。")
        self.assertEqual(result["draft"]["现象"], "出口压力下降")
        self.assertEqual([ref["id"] for ref in result["refs"]], ["P-LOG/press"])
        self.assertFalse(any(ref["id"] == "P-LOG/noise" for ref in result["refs"]))
        self.assertEqual(result["draft"]["故障类别"], "轴承故障")

    def test_symptom_revoke_removes_current_observation_and_keeps_diagnosis_distinct(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，已确认轴承磨损。")
        result = session.turn("异响是误报，请撤销异响。")
        self.assertIsNone(result["draft"]["现象"])
        self.assertEqual(result["draft"]["故障类别"], "轴承故障")
        self.assertEqual(result["refs"], [])
        self.assertTrue(any(row["op"] == "revoke" for row in result["observation_changes"]))

    def test_revoke_one_observation_preserves_another(self):
        session, _ = self.ready_pump()
        result = session.turn("异响是误报，请撤销异响。")
        self.assertEqual(set(result["observations"]), {"压力"})
        self.assertEqual(result["draft"]["现象"], "出口压力下降")
        self.assertEqual([ref["id"] for ref in result["refs"]], ["P-LOG/press"])

    def test_old_diagnosis_can_be_retracted_and_new_one_confirmed_same_turn(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，已确认轴承磨损。")
        result = session.turn("上一条诊断写错了，本次拆检确认密封泄漏。")
        self.assertEqual(result["draft"]["故障类别"], "密封泄漏")
        self.assertEqual(result["draft"]["evidence_turn"], 2)
        self.assertEqual(session.state.live["category"], "密封泄漏")

    def test_admin_date_correction_preserves_diagnosis(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，已确认轴承磨损。")
        result = session.turn("报修单日期写错了，刚才的诊断不变。")
        self.assertEqual(result["draft"]["故障类别"], "轴承故障")
        self.assertEqual(result["draft"]["evidence_turn"], 1)

    def test_negated_revoke_instruction_keeps_diagnosis(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，已确认轴承磨损。")
        result = session.turn("别撤销诊断。")
        self.assertEqual(result["draft"]["故障类别"], "轴承故障")

    def test_lookup_does_not_mutate_work_order_diagnosis(self):
        session = IntegratedSession()
        session.turn("A线2号泵启动后异响，怀疑轴承磨损，尚未拆检。")
        before = session.snapshot()
        answer = session.ask("水泵启动后持续异响，最大允许噪声是多少分贝？")
        after = session.snapshot()
        self.assertEqual(before["state"]["diagnosis"], after["state"]["diagnosis"])
        self.assertEqual(answer["status"], "RELATED_ONLY")
        self.assertEqual(answer["items"][0]["related"], ["P-LOG/noise"])

    def test_open_decision_questions_are_not_answered_from_symptom_records(self):
        session = IntegratedSession()
        questions = ["水泵异响能带病工作吗？", "水泵振动大是联轴器不对中吗？",
                     "风机转速偏低，怎么恢复？"]
        for question in questions:
            with self.subTest(question=question):
                self.assertNotEqual(session.ask(question)["status"], "ANSWERED")

    def test_model_property_mismatch_is_related_only(self):
        result = IntegratedSession().ask("EF-03 电机额定功率是多少？")
        self.assertEqual(result["status"], "RELATED_ONLY")
        self.assertEqual(result["items"][0]["citations"], [])
        self.assertTrue(result["related_passages"])

    def test_alternative_units_can_be_resolved_by_exact_model_document(self):
        result = IntegratedSession().ask("CW-20出口压力测点标签卡上，读数单位应该填 kPa 还是 MPa？")
        self.assertEqual(result["status"], "ANSWERED")
        self.assertEqual(result["items"][0]["citations"], ["P-CARD/p20", "P-CARD/pu20"])
        self.assertTrue(any("MPa" in item["quote"] for item in result["passages"]))

    def test_inlet_question_is_not_answered_by_outlet_evidence(self):
        for question in ("CW-200进口压力测点编号是什么？", "CW-20入口压力测点位号？"):
            with self.subTest(question=question):
                result = IntegratedSession().ask(question)
                self.assertEqual(result["status"], "RELATED_ONLY")
                self.assertEqual(result["items"][0]["citations"], [])
                self.assertTrue(result["items"][0]["related"])

    def test_changed_knowledge_metadata_blocks_stale_index(self):
        session = IntegratedSession()
        with patch("agent41.files.documents", return_value=[]):
            with self.assertRaisesRegex(ValueError, "metadata/source mismatch"):
                session.ask("CW-20出口压力测点标签是什么？")

    def test_outlet_question_keeps_matching_position_evidence(self):
        result = IntegratedSession().ask("CW-20出口压力测点标签是什么？")
        self.assertEqual(result["status"], "ANSWERED")
        self.assertEqual(result["items"][0]["citations"], ["P-CARD/p20"])

    def test_multiple_questions_are_returned_independently(self):
        result = IntegratedSession().ask("CW-20压力测点和单位分别是什么？EF-03风速单位是什么？")
        self.assertGreaterEqual(len(result["items"]), 2)
        self.assertTrue(all(item["status"] in {"ANSWERED", "RELATED_ONLY", "INSUFFICIENT", "CLARIFY"}
                            for item in result["items"]))


class ApiAndPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        database = Path(self.temp.name) / "sessions.sqlite"
        api_v42.app.state.sessions = SessionStore(database)
        self.client = TestClient(api_v42.app)

    def tearDown(self):
        self.temp.cleanup()

    def test_page_and_versioned_api_work(self):
        self.assertEqual(self.client.get("/v42/").status_code, 200)
        created = self.client.post("/v42/sessions", json={})
        self.assertEqual(created.status_code, 200)
        session_id = created.json()["session_id"]
        first = self.client.post(f"/v42/sessions/{session_id}/turn", json={
            "text": "2号泵启动后异响，出口压力下降，怀疑叶轮堵塞，尚未拆检。"})
        self.assertEqual(first.status_code, 200)
        second = self.client.post(f"/v42/sessions/{session_id}/turn", json={"text": "A线"})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["draft"]["故障类别"], None)
        self.assertEqual(len(second.json()["reference"]["items"]), 2)

    def test_sessions_are_isolated(self):
        a = self.client.post("/v42/sessions", json={}).json()["session_id"]
        b = self.client.post("/v42/sessions", json={}).json()["session_id"]
        self.client.post(f"/v42/sessions/{a}/turn", json={"text": "A线2号泵启动后异响。"})
        state_a = self.client.get(f"/v42/sessions/{a}").json()
        state_b = self.client.get(f"/v42/sessions/{b}").json()
        self.assertNotEqual(state_a["state"]["ticket_text"], state_b["state"]["ticket_text"])
        self.assertEqual(state_b["observations"], {})

    def test_session_recovers_from_sqlite_after_store_restart(self):
        session_id = self.client.post("/v42/sessions", json={}).json()["session_id"]
        self.client.post(f"/v42/sessions/{session_id}/turn", json={"text": "A线2号泵启动后异响。"})
        database = self.client.app.state.sessions.repository.path
        api_v42.app.state.sessions = SessionStore(database)
        restored = TestClient(api_v42.app).get(f"/v42/sessions/{session_id}")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["session_id"], session_id)
        self.assertIn("异响", restored.json()["state"]["symptom"])

    def test_client_cannot_submit_a_fragment_id_as_a_citation(self):
        session_id = self.client.post("/v42/sessions", json={}).json()["session_id"]
        response = self.client.post(f"/v42/sessions/{session_id}/ask", json={
            "question": "水泵异响能带病工作吗？", "fragment_id": "P-LOG/fake"})
        self.assertEqual(response.status_code, 422)

    def test_sqlite_ledger_tables_store_state_revisions_and_current_refs(self):
        session_id = self.client.post("/v42/sessions", json={}).json()["session_id"]
        self.client.post(f"/v42/sessions/{session_id}/turn", json={
            "text": "A线2号泵启动后异响。"})
        database = self.client.app.state.sessions.repository.path
        db = sqlite3.connect(database)
        try:
            revision = db.execute("SELECT state_revision FROM session WHERE session_id=?",
                                  (session_id,)).fetchone()[0]
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            reference_count = db.execute("SELECT COUNT(*) FROM reference WHERE session_id=?",
                                         (session_id,)).fetchone()[0]
        finally:
            db.close()
        self.assertGreater(revision, 0)
        self.assertGreater(reference_count, 0)
        self.assertTrue({"session", "turn", "evidence_ledger", "reference"} <= tables)

    def test_unknown_session_and_empty_input_are_rejected(self):
        missing = self.client.get("/v42/sessions/not-found")
        empty = self.client.post("/v42/sessions/not-found/turn", json={"text": "x"})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(empty.status_code, 404)


if __name__ == "__main__":
    unittest.main()
