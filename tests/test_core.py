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

    def test_delete_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Config(data_dir=Path(tmp)))
            wid = store.add_work("待删除草稿", "正文", "正文内容")
            self.assertIsNotNone(store.get_work(wid))
            store.delete_work(wid)
            self.assertIsNone(store.get_work(wid))
            self.assertEqual(store.list_works(), [])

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


class StudioTests(unittest.TestCase):
    def test_parse_outline_chapters(self):
        from novel_forge.studio import parse_outline_chapters

        outline = """## 分章大纲
第1章 雨夜来客：沈砚收到一封来自未来的信
- 第2章 旧怀表：他发现怀表停在三十年后
第3章 钟楼倒转：指针开始逆行"""
        cs = parse_outline_chapters(outline)
        self.assertEqual([c["no"] for c in cs], [1, 2, 3])
        self.assertEqual(cs[0]["title"], "雨夜来客")
        self.assertIn("未来的信", cs[0]["goal"])

    def test_studio_crud_and_overview(self):
        from novel_forge.studio import Studio

        with tempfile.TemporaryDirectory() as d:
            cfg = Config(data_dir=Path(d))
            store = Store(cfg)
            s = Studio(store)
            pid = s.ensure_project("灯火照归途", genre="近代·温情", planned_chapters=6)
            s.add("characters", {"project_id": pid, "name": "沈知夏", "role": "茶室掌柜", "relation": "闻婉仪养女"})
            s.add("foreshadows", {"project_id": pid, "content": "旧灯笼的来历", "planted": 2, "planned_recover": 5})
            s.add("timeline", {"project_id": pid, "label": "1152", "event": "旧城灯会筹备"})
            cid = s.add("chapters", {"project_id": pid, "no": 1, "title": "雨夜", "status": "已起草", "words": 1200})
            s.update("chapters", cid, {"status": "已定稿"})
            o = s.overview(pid)
            self.assertTrue(o["has_project"])
            self.assertEqual(o["stats"]["已起草"], 1)
            self.assertEqual(o["stats"]["已定稿"], 1)
            self.assertEqual(o["total_words"], 1200)
            self.assertEqual(o["stats"]["伏笔待回收"], 1)
            self.assertEqual(len(o["characters"]), 1)
            self.assertEqual(o["progress"], 17)
            s.delete("characters", o["characters"][0]["id"])
            self.assertEqual(len(s.list("characters", pid)), 0)
            with self.assertRaises(ValueError):
                s.add("not_a_table", {"x": 1})

    def test_populate_from_materials(self):
        from novel_forge.studio import Studio

        with tempfile.TemporaryDirectory() as d:
            cfg = Config(data_dir=Path(d))
            store = Store(cfg)
            bid = store.import_book("样书", "正文")
            store.add_material("人物", "沈砚是钟表匠，在等一封未来的信", book_id=bid, tags=["沈砚"])
            store.add_material("悬念", "钟楼的指针为何倒转", book_id=bid)
            store.add_material("悬念", "那封信究竟是谁寄出的", book_id=bid)
            store.add_material("悬念", "怀表停在三十年后的原因", book_id=bid)
            store.add_material("人物", "李天行是逍遥老祖，暗中主持灵鹫宫", book_id=bid)
            store.add_material("情节", "雨夜里女人推门进店", book_id=bid)
            s = Studio(store)
            pid = s.ensure_project("钟表店", planned_chapters=12, book_id=bid)
            counts = s.populate_from_materials(pid, bid, planned=12)
            self.assertEqual(counts["人物"], 2)
            self.assertEqual(counts["伏笔"], 3)
            self.assertEqual(counts["年表"], 1)
            fores = s.list("foreshadows", pid)
            self.assertTrue(all(f["status"] == "待回收" for f in fores))
            self.assertTrue(all(f["planned_recover"] > f["planted"] for f in fores))
            self.assertGreater(len({f["planted"] for f in fores}), 1)  # 不挤在同一章
            names = [c["name"] for c in s.list("characters", pid)]
            self.assertIn("李天行", names)  # 名字不吞掉后面的句子

    def test_autowrite_status_idle(self):
        from novel_forge import autowrite

        st = autowrite.status()
        self.assertIn("running", st)
        self.assertIn("phase", st)


if __name__ == "__main__":
    unittest.main()
