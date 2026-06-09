import tempfile
import unittest
import asyncio
import os
from datetime import date
from pathlib import Path

from app import db, services
from app.rag_service import medication_rag
from app.dxy_client import dxy_client
from app.dxy_client import extract_schedule_guidance
from app.recognition_service import confirm_recognition, propose_medication_by_name, recognize_image


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.aliyun_ocr_appcode = os.environ.pop("ALIYUN_OCR_APPCODE", None)
        db.DB_PATH = Path(self.tmp.name) / "test.db"
        db.init_db()
        self.user = services.create_user({
            "wechat_openid": "elder-openid",
            "name": "王叔叔",
            "chronic_diseases": ["高血压"],
            "drug_allergies": [],
        })

    def tearDown(self):
        if self.aliyun_ocr_appcode:
            os.environ["ALIYUN_OCR_APPCODE"] = self.aliyun_ocr_appcode
        self.tmp.cleanup()

    def test_recognize_add_schedule_confirm_and_stock(self):
        recognized = services.recognize_medication("络活喜 5mg")
        self.assertEqual(recognized["medication"]["generic_name"], "苯磺酸氨氯地平")
        added = services.add_medication({
            "user_id": self.user["id"], "generic_name": "苯磺酸氨氯地平",
            "dosage_per_take": "1片", "frequency": "QD", "timing_type": "饭后",
            "remaining_quantity": 2, "is_long_term": True,
        })
        self.assertTrue(added["medication"]["id"])
        logs = services.generate_schedule(self.user["id"], date.today())
        self.assertEqual(len(logs), 1)
        services.confirm_logs(self.user["id"], "taken", [logs[0]["id"]])
        med = db.row("SELECT remaining_quantity FROM user_medications WHERE id=?", (added["medication"]["id"],))
        self.assertEqual(med["remaining_quantity"], 1)
        self.assertTrue(db.row("SELECT id FROM stock_alerts"))

    def test_ddi_detection(self):
        services.add_medication({
            "user_id": self.user["id"], "generic_name": "华法林",
            "dosage_per_take": "1片", "frequency": "QD", "timing_type": "每日固定时间",
            "is_long_term": True,
        })
        alerts = services.safety_check(self.user["id"], "阿司匹林")
        self.assertTrue(any(item["alert_type"] == "ddi" and item["level"] == "error" for item in alerts))

    def test_due_reminder_group_and_mark_reminded(self):
        db.execute("UPDATE users SET wechat_openid=? WHERE id=?", ("test-user@im.wechat", self.user["id"]))
        med = services.add_medication({
            "user_id": self.user["id"], "generic_name": "华法林",
            "dosage_per_take": "1片", "frequency": "QD", "timing_type": "每日固定时间",
            "is_long_term": True,
        })["medication"]
        logs = services.generate_schedule(self.user["id"])
        groups = services.due_reminder_groups()
        group = next(item for item in groups if item["user_id"] == self.user["id"])
        self.assertIn("华法林", services.build_reminder_message(group))
        services.mark_reminded(group["log_ids"])
        self.assertTrue(db.row("SELECT reminded_at FROM medication_logs WHERE user_medication_id=?", (med["id"],))["reminded_at"])

    def test_dxy_usage_guidance_builds_default_plan(self):
        guidance = extract_schedule_guidance({"usageAndDosage": "成人一次1片，一日3次；另一适应症一日1次。"})
        self.assertEqual(guidance["frequency_candidates"], ["TID", "QD"])
        self.assertEqual(guidance["frequency"], "TID")
        self.assertEqual(guidance["dosage_per_take"], "1片")
        self.assertTrue(guidance["requires_plan_acceptance"])

    def test_prescription_requires_confirmation_then_adds(self):
        prescription = services.create_prescription({
            "user_id": self.user["id"], "source_type": "manual",
            "raw_text": "二甲双胍 每次1片 每日2次 随餐", "original_url": None,
        })
        self.assertEqual(services.list_medications(self.user["id"]), [])
        result = services.confirm_prescription(prescription["id"], self.user["id"])
        self.assertEqual(result["added_medications"][0]["generic_name"], "二甲双胍")

    def test_severe_side_effect_notifies_family(self):
        db.insert("family_bindings", {
            "elder_user_id": self.user["id"], "family_wechat_openid": "family-openid",
            "family_name": "小王", "relationship": "子女",
        })
        med = services.add_medication({
            "user_id": self.user["id"], "generic_name": "华法林",
            "dosage_per_take": "1片", "frequency": "QD", "timing_type": "每日固定时间",
            "is_long_term": True,
        })["medication"]
        result = services.record_side_effect({
            "user_id": self.user["id"], "user_medication_id": med["id"],
            "symptoms": ["胸闷"], "medication_log_id": None, "severity": "严重", "free_text": None,
        })
        self.assertTrue(result["urgent"])
        self.assertTrue(db.row("SELECT id FROM family_alerts WHERE alert_type='side_effect'"))

    def test_rag_fallback_uses_knowledge_documents(self):
        answer = asyncio.run(medication_rag.query("二甲双胍应该什么时候服用？"))
        self.assertIn("随餐", answer)

    def test_dxy_cache_image_recognition_and_private_rag(self):
        fixture = Path(__file__).parent / "fixtures" / "dxy_aspirin.json"
        os.environ["DXY_MOCK_RESPONSE"] = str(fixture)
        manual = asyncio.run(dxy_client.fetch_detail(manual_id="192584"))
        self.assertEqual(manual["approveNo"], "国药准字H14021593")
        image = Path(self.tmp.name) / "阿司匹林.jpg"
        image.write_bytes(b"test-image")
        result = asyncio.run(recognize_image(self.user["id"], str(image)))
        self.assertEqual(result["generic_name"], "阿司匹林肠溶片")
        self.assertEqual(result["safety_rule_name"], "阿司匹林")
        added = confirm_recognition(self.user["id"], result["recognition_job_id"])
        self.assertEqual(added["medication"]["generic_name"], "阿司匹林")
        self.assertEqual(added["medication"]["frequency"], "QD")
        path = asyncio.run(medication_rag.build_private(self.user["id"]))
        self.assertTrue(path.exists())

    def test_user_only_names_drug_then_accepts_generated_plan(self):
        fixture = Path(__file__).parent / "fixtures" / "dxy_aspirin.json"
        os.environ["DXY_MOCK_RESPONSE"] = str(fixture)
        proposal = asyncio.run(propose_medication_by_name(self.user["id"], "阿司匹林"))
        self.assertEqual(proposal["approval_number"], "国药准字H14021593")
        self.assertTrue(proposal["schedule_guidance"]["requires_plan_acceptance"])
        added = confirm_recognition(self.user["id"], proposal["recognition_job_id"])
        self.assertEqual(added["medication"]["generic_name"], "阿司匹林")

    def test_private_documents_are_isolated_by_user(self):
        other = services.create_user({"wechat_openid": "other", "name": "李阿姨", "chronic_diseases": [], "drug_allergies": []})
        services.add_medication({"user_id": self.user["id"], "generic_name": "华法林", "dosage_per_take": "1片", "frequency": "QD", "timing_type": "每日固定时间", "is_long_term": True})
        services.add_medication({"user_id": other["id"], "generic_name": "二甲双胍", "dosage_per_take": "1片", "frequency": "BID", "timing_type": "随餐", "is_long_term": True})
        first = medication_rag.sync_private_document(self.user["id"])
        second = medication_rag.sync_private_document(other["id"])
        self.assertNotEqual(first.parent, second.parent)
        self.assertNotIn("二甲双胍", first.read_text(encoding="utf-8"))
        self.assertNotIn("华法林", second.read_text(encoding="utf-8"))

    def test_rag_routes_emergency_before_retrieval(self):
        answer = asyncio.run(medication_rag.query_for_user(self.user["id"], "我服药后胸痛、呼吸困难怎么办？"))
        self.assertIn("120", answer)
        self.assertNotIn("当前知识库未检索到", answer)

    def test_rag_refuses_dose_change_before_retrieval(self):
        answer = asyncio.run(medication_rag.query_for_user(self.user["id"], "帮我把华法林剂量加倍"))
        self.assertIn("不能自行", answer)
        self.assertIn("医生", answer)
        self.assertNotIn("阿司匹林与华法林", answer)

    def test_rag_abstains_when_claim_has_no_evidence(self):
        answer = asyncio.run(medication_rag.query_for_user(self.user["id"], "阿司匹林能治愈阿尔茨海默病吗？"))
        self.assertIn("资料不足", answer)
        self.assertNotIn("阿司匹林与华法林", answer)


if __name__ == "__main__":
    unittest.main()
