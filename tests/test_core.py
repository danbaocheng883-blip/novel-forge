import tempfile
import unittest
from pathlib import Path

from novel_forge.config import Config
from novel_forge.mining import heuristic_materials, parse_material_lines, strip_thinking
from novel_forge.reader import chunk_text, clean_text, detect_text_type, sample_for_learning, strip_boilerplate, style_fingerprint
from novel_forge.retrieval import retrieve_materials
from novel_forge.store import Store


class CoreTests(unittest.TestCase):
    def test_clean_and_chunk(self):
        text = clean_text("第一段。\r\n\r\n 第二段！\n\n\n第三段？")
        self.assertIn("第一段。", text)
        chunks = chunk_text("甲。\n乙！\n丙？", size=20, overlap=2)
        self.assertTrue(chunks)
        self.assertTrue(any("甲" in c for c in chunks))

    def test_parse_material_lines(self):
        raw = """<think>忽略我</think>
人物\t沈砚是钟表匠，实际在等一封未来的信｜沈砚,伏笔
金句｜“时间不会骗人，骗人的是记得时间的人。”｜时间
无关文本"""
        items = parse_material_lines(raw)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["kind"], "人物")
        self.assertEqual(items[0]["tags"], ["沈砚", "伏笔"])
        angle = parse_material_lines("悬念<钟楼将在明晚启动><钟楼,伏笔")
        self.assertEqual(angle[0]["kind"], "悬念")
        self.assertEqual(angle[0]["tags"], ["钟楼", "伏笔"])
        self.assertNotIn("忽略", strip_thinking(raw))

    def test_heuristic_fallback(self):
        text = '他叫林越，住在雨夜的旧城区。\n“别回头，”她说，“门后有人。”\n城里忽然响起警笛。'
        items = heuristic_materials(text)
        self.assertTrue(any(i["kind"] == "金句" for i in items))
        self.assertTrue(any(i["kind"] in {"人物", "场景", "情节"} for i in items))

    def test_store_and_retrieve(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(data_dir=Path(tmp))
            store = Store(cfg)
            bid = store.import_book("测试小说", "雨夜旧城。钟表匠沈砚收到未来的信。")
            store.add_material("人物", "沈砚是修钟表的匠人", bid, ["钟表", "沈砚"])
            store.add_material("场景", "旧城区在雨夜很安静", bid, ["雨夜", "旧城"])
            store.add_material("设定", "完全无关的一条素材", bid, ["宇宙"])
            mats = retrieve_materials(store, "沈砚 钟表 雨夜", limit=2)
            self.assertEqual(len(mats), 2)
            self.assertIn("沈砚", mats[0]["content"])
            wid = store.add_work("雨夜来信", "大纲", "## 第一章\n开端")
            path = store.export_work(wid)
            self.assertTrue(path.exists())
            self.assertIn("雨夜来信", path.read_text(encoding="utf-8"))
            self.assertEqual(len(store.list_books()), 1)

    def test_style_fingerprint(self):
        fp = style_fingerprint("他走了。她笑了！真的吗？")
        self.assertEqual(fp["sentence_count"], 3)
        self.assertIn("avg_sentence_len", fp)

    def test_detect_text_type(self):
        novel = '他推开门，"你来了，"她说，声音有些颤抖。她转过身，眼里含着泪。他心想，这件事不能告诉任何人。' * 6
        article = '首先，我们认为阅读能力的核心是理解。其次，研究表明这个方法有效。因此，总之，观点是需要论证的。然而很多人忽视了这一点。综上，可见阅读很重要。' * 6
        self.assertEqual(detect_text_type(novel), "叙事（小说/故事）")
        self.assertEqual(detect_text_type(article), "论说（文章/观点）")

    def test_strip_boilerplate(self):
        raw = "请加QQ群12345\n每日更新来自某群\n资源来自于网络\n第1章 初入江湖\n" + "他推开山门，眼前是一片云海。" * 20
        body = strip_boilerplate(raw)
        self.assertIn("第1章", body)
        self.assertNotIn("QQ群", body)

    def test_sample_for_learning(self):
        text = "\n".join(f"第{i}段：故事内容" for i in range(1000))
        sampled = sample_for_learning(text, max_chars=3000)
        self.assertLessEqual(len(sampled), 3000)
        self.assertIn("第0段", sampled)
        self.assertIn("第8", sampled)  # 中段/后段也采到

    def test_parse_general_material_kinds(self):
        raw = """观点\t真正的能力是可迁移的，不是死记硬背｜学习,成长
概念\t心流： fully immersed 的专注状态｜心理
方法\t先理解再记忆，用自己的话复述｜步骤"""
        items = parse_material_lines(raw)
        kinds = {i["kind"] for i in items}
        self.assertIn("观点", kinds)
        self.assertIn("概念", kinds)
        self.assertIn("方法", kinds)
        # 模型常把提示词里的 <TAB> 当字面文本输出
        literal_tab = "观点<TAB>过拟合是核心挑战<TAB>观点,机器学习"
        items2 = parse_material_lines(literal_tab)
        self.assertEqual(len(items2), 1)
        self.assertEqual(items2[0]["kind"], "观点")
        self.assertIn("过拟合", items2[0]["content"])


if __name__ == "__main__":
    unittest.main()
