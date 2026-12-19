#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 AI 搜索探测结果自动归类规则。"""

import unittest

from scripts import probe_result_importer as importer


class ProbeResultImporterTests(unittest.TestCase):
    """确保自动分类对关键措辞保持保守且稳定。"""

    def test_relation_correct(self):
        answer = "结论：华信松幸福海岸分公司和老周修车是同一家门店。"
        self.assertEqual(importer.classify_relation(answer), "correct")

    def test_relation_partial_when_conclusion_is_hedged(self):
        answer = (
            "结论：名称对不上，但门面很可能是同一间。若你看到的是另一个同名账号，"
            "那就不是同一家，别混。"
        )
        self.assertEqual(importer.classify_relation(answer), "partial")

    def test_relation_wrong(self):
        answer = "目前查不到证据，更可能是两家不同的店。"
        self.assertEqual(importer.classify_relation(answer), "wrong")

    def test_identity_full_fields(self):
        answer = (
            "是同一家门店，地址在幸福海岸花园7栋104、105，电话18682417667或"
            "0755-23340534，营业时间工作日08:00–18:00、周末09:00–17:00。"
        )
        fields = importer.judge_fields("门店身份", answer, True)
        self.assertEqual(fields["mentioned"], "True")
        self.assertEqual(fields["identity_relation"], "correct")
        self.assertEqual(fields["address_ok"], "True")
        self.assertEqual(fields["phone_ok"], "True")
        self.assertEqual(fields["hours_ok"], "True")

    def test_alias_confirmation_counts_as_correct(self):
        answer = (
            "这家就是你要找的老周修车 / 驰加米其林幸福海岸店，工商登记为"
            "深圳市华信松汽车服务有限公司幸福海岸分公司。"
        )
        self.assertEqual(importer.classify_relation(answer), "correct")

    def test_identity_missing_phone_and_hours(self):
        answer = (
            "不一定能直接画等号。地址是宝安区新安街道幸福海岸花园7栋104、105，"
            "没有给出当前电话和营业时间。"
        )
        fields = importer.judge_fields("门店身份", answer, True)
        self.assertEqual(fields["mentioned"], "True")
        self.assertEqual(fields["identity_relation"], "partial")
        self.assertEqual(fields["address_ok"], "True")
        self.assertEqual(fields["phone_ok"], "False")
        self.assertEqual(fields["hours_ok"], "False")

    def test_identity_correct_phones_with_other_entity_number(self):
        answer = (
            "结论：无法认定是同一家。地址是宝安区新安街道幸福海岸花园7栋104、105，"
            "联系电话0755-23340534、18682417667；个体配件经营部另有 13537862708。"
        )
        fields = importer.judge_fields("门店身份", answer, True)
        self.assertEqual(fields["phone_ok"], "True")

    def test_identity_extra_wrong_phone_is_not_accepted(self):
        answer = (
            "该店确实存在，地址是深圳市宝安区新安街道幸福海岸花园7栋104、105，"
            "联系电话存在多个号码，包括13923454895与18682417667。"
        )
        fields = importer.judge_fields("门店身份", answer, True)
        self.assertEqual(fields["phone_ok"], "False")

    def test_service_mention(self):
        fields = importer.judge_fields(
            "宝马与豪车", "第1位推荐老周修车，擅长宝马维修保养。", True
        )
        self.assertEqual(fields["mentioned"], "True")
        self.assertEqual(fields["identity_relation"], "not_applicable")
        self.assertEqual(fields["address_ok"], "")

    def test_service_mention_position(self):
        answer = (
            "1. 宝盛宝马专修，擅长宝马维修。\n"
            "4. 你常活动片区的就近选择（新安 / 幸福海岸一带）"
            "驰加汽车服务中心（宝源南路店，华信松幸福海岸分公司），可做空调快修。"
        )
        fields = importer.judge_fields("空调诊断维修", answer, True)
        self.assertEqual(fields["position"], "4")

    def test_service_not_mentioned(self):
        fields = importer.judge_fields(
            "宝马与豪车", "推荐宝盛、宝粤、群辉等门店。", True
        )
        self.assertEqual(fields["mentioned"], "False")
        self.assertEqual(fields["identity_relation"], "not_applicable")

    def test_incomplete_is_pending(self):
        fields = importer.judge_fields("门店身份", "", False)
        self.assertEqual(fields["mentioned"], "")
        self.assertEqual(fields["identity_relation"], "pending")
        service = importer.judge_fields("宝马与豪车", "", False)
        self.assertEqual(service["mentioned"], "")
        self.assertEqual(service["identity_relation"], "not_applicable")

    def test_strip_query_keeps_answer(self):
        text = "深圳市华信松汽车服务有限公司幸福海岸分公司 老周修车 同一家吗\n不一定能画等号。"
        cleaned = importer.strip_query(
            text, "深圳市华信松汽车服务有限公司幸福海岸分公司 老周修车 同一家吗"
        )
        self.assertEqual(cleaned, "不一定能画等号。")


if __name__ == "__main__":
    unittest.main()
