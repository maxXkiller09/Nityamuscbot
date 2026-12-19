import importlib.util, json, os, sys, types, unittest

# Load the module by path so the test needs neither Pyrogram nor the package __init__.
_p = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils", "richtext.py")
spec = importlib.util.spec_from_file_location("richtext", _p)
rt = importlib.util.module_from_spec(spec)
sys.modules["richtext"] = rt
spec.loader.exec_module(rt)


class FakeBtn:
    def __init__(self, text, **kw):
        self.text = text
        for k in ("callback_data", "url", "web_app", "login_url", "copy_text",
                  "switch_inline_query", "switch_inline_query_current_chat",
                  "style", "icon_custom_emoji_id"):
            setattr(self, k, kw.get(k))


class FakeMarkup:
    def __init__(self, rows):
        self.inline_keyboard = rows


class TextTests(unittest.TestCase):
    def test_txt_merges_and_drops_empty(self):
        self.assertEqual(rt.txt("a", "", None, "b"), "ab")
        self.assertEqual(rt.txt(), "")
        self.assertEqual(rt.txt("a", rt.bold("b")), ["a", {"type": "bold", "text": "b"}])

    def test_plain(self):
        t = rt.txt("x ", rt.bold("y"), rt.emoji(1, "🎵"))
        self.assertEqual(rt.plain(t), "x y🎵")


class HtmlTests(unittest.TestCase):
    def test_hostile_title_cannot_break_message(self):
        # literal text: angle brackets / ampersands in a song title are just text
        blocks = rt.html_to_blocks("<b>AC&lt;3DC &amp; &quot;Live&quot;</b>")
        self.assertEqual(blocks, [{"type": "paragraph",
                                   "text": {"type": "bold", "text": 'AC<3DC & "Live"'}}])

    def test_one_paragraph_per_line_and_formatting_survives_lines(self):
        blocks = rt.html_to_blocks("<b>one\ntwo</b>\n\nthree")
        texts = [rt.plain(b["text"]) for b in blocks]
        self.assertEqual(texts, ["one", "two", "three"])
        self.assertEqual(blocks[0]["text"]["type"], "bold")
        self.assertEqual(blocks[1]["text"]["type"], "bold")

    def test_nested_inline(self):
        b = rt.html_to_blocks("<i><b>x</b> y</i>")[0]["text"]
        self.assertEqual(b["type"], "italic")
        self.assertEqual(b["text"][0], {"type": "bold", "text": "x"})

    def test_links_safe_and_unsafe(self):
        ok = rt.html_to_blocks('<a href="https://t.me/x">hi</a>')[0]["text"]
        self.assertEqual(ok, {"type": "url", "text": "hi", "url": "https://t.me/x"})
        # unquoted attribute, as Kurigram's User.mention() generates
        m = rt.html_to_blocks("<a href=tg://user?id=123>Bob</a>")[0]["text"]
        self.assertEqual(m["url"], "tg://user?id=123")
        bad = rt.html_to_blocks('<a href="javascript:alert(1)">x</a>')[0]["text"]
        self.assertEqual(bad, "x")

    def test_blockquote_expandable_and_pre(self):
        blocks = rt.html_to_blocks(
            "<b>T</b>\n<blockquote expandable>l1\nl2</blockquote>\n<pre>a\n b</pre>tail")
        types_ = [b["type"] for b in blocks]
        self.assertEqual(types_, ["paragraph", "blockquote", "pre", "paragraph"])
        self.assertEqual(len(blocks[1]["blocks"]), 2)
        self.assertEqual(blocks[2]["text"], "a\n b")

    def test_pre_language(self):
        b = rt.html_to_blocks('<pre><code class="language-python">x=1</code></pre>')[0]
        self.assertEqual((b["type"], b["language"], b["text"]), ("pre", "python", "x=1"))

    def test_custom_emoji(self):
        b = rt.html_to_blocks('<tg-emoji emoji-id="5368">🎵</tg-emoji> hi')[0]["text"]
        self.assertEqual(b[0], {"type": "custom_emoji", "custom_emoji_id": "5368",
                                "alternative_text": "🎵"})

    def test_unclosed_and_mismatched_tags_do_not_crash(self):
        for s in ("<b>x", "x</b>", "<b><i>x</b>", "<blockquote>x", "<pre>x", "<<>>", ""):
            rt.html_to_blocks(s)

    def test_br_and_p(self):
        texts = [rt.plain(b["text"]) for b in rt.html_to_blocks("a<br/>b<p>c</p>d")]
        self.assertEqual(texts, ["a", "b", "c", "d"])

    def test_output_is_json_serialisable(self):
        json.dumps(rt.html_to_blocks("<b>a</b> <code>b</code>\n<blockquote>q</blockquote>"))


class ButtonTests(unittest.TestCase):
    def test_callback_url_webapp_copy(self):
        class WA: url = "https://x/app"
        class CT: text = "hello"
        m = FakeMarkup([[
            FakeBtn("A", callback_data="a", style="primary"),
            FakeBtn("B", url="https://t.me/b"),
            FakeBtn("C", web_app=WA()),
            FakeBtn("D", copy_text=CT()),
        ]])
        rows = rt.markup_to_blocks(m)
        self.assertEqual(len(rows), 1)
        bs = rows[0]["buttons"]
        self.assertEqual(bs[0], {"text": "A", "style": "primary", "callback_data": "a"})
        self.assertEqual(bs[1]["url"], "https://t.me/b")
        self.assertEqual(bs[2]["web_app"], {"url": "https://x/app"})
        self.assertEqual(bs[3]["copy_text"], {"text": "hello"})

    def test_style_enum_and_styles_off(self):
        class E:  # mimics enums.ButtonStyle.PRIMARY
            value = "primary"
        m = FakeMarkup([[FakeBtn("A", callback_data="a", style=E())]])
        self.assertEqual(rt.markup_to_blocks(m)[0]["buttons"][0]["style"], "primary")
        self.assertNotIn("style", rt.markup_to_blocks(m, styles=False)[0]["buttons"][0])

    def test_icon_becomes_custom_emoji_prefix(self):
        m = FakeMarkup([[FakeBtn("Play", callback_data="p", icon_custom_emoji_id="99")]])
        t = rt.markup_to_blocks(m)[0]["buttons"][0]["text"]
        self.assertEqual(t[0]["type"], "custom_emoji")
        self.assertEqual(rt.plain(t), "⭐ Play")      # never "•": a non-emoji alt text is rejected by Telegram

    def test_more_than_eight_buttons_split_into_rows(self):
        m = FakeMarkup([[FakeBtn(str(i), callback_data=str(i)) for i in range(10)]])
        rows = rt.markup_to_blocks(m)
        self.assertEqual([len(r["buttons"]) for r in rows], [8, 2])

    def test_callback_data_over_64_bytes_is_unsupported(self):
        m = FakeMarkup([[FakeBtn("A", callback_data="x" * 65)]])
        with self.assertRaises(rt.RichUnsupported):
            rt.markup_to_blocks(m)

    def test_unknown_button_type_is_unsupported(self):
        with self.assertRaises(rt.RichUnsupported):
            rt.markup_to_blocks(FakeMarkup([[FakeBtn("pay")]]))

    def test_link_style_dropped_for_url_buttons(self):
        b = rt.button("x", url="https://a.b", style="link")
        self.assertNotIn("style", b)
        self.assertEqual(rt.button("x", callback="c", style="link")["style"], "link")


class BlockTests(unittest.TestCase):
    def test_table_cells_have_required_alignment(self):
        t = rt.kv_table([("A", "1"), ("B", None), ("C", "3")])
        self.assertEqual(len(t["cells"]), 2)       # None value skipped
        for row in t["cells"]:
            for c in row:
                self.assertIn(c["align"], ("left", "center", "right"))
                self.assertIn(c["valign"], ("top", "middle", "bottom"))
        self.assertTrue(t["is_compact"])

    def test_media_blocks_and_uploads(self):
        up = rt.Uploads()
        self.assertEqual(rt.photo("https://x/y.jpg")["photo"]["media"], "https://x/y.jpg")
        self.assertEqual(rt.video("BAACAgFILEID")["video"]["media"], "BAACAgFILEID")
        here = os.path.abspath(__file__)
        b = rt.video(here, uploads=up)
        self.assertEqual(b["video"]["media"], "attach://m0")
        self.assertEqual(up.files, [("m0", here)])

    def test_validate_limits(self):
        with self.assertRaises(rt.RichUnsupported):
            rt.validate([])
        with self.assertRaises(rt.RichUnsupported):
            rt.validate([rt.paragraph("x" * (rt.MAX_CHARS + 1))])
        with self.assertRaises(rt.RichUnsupported):
            rt.validate([rt.paragraph("x")] * (rt.MAX_BLOCKS + 1))
        rt.validate([rt.paragraph("ok")])

    def test_button_row_limits(self):
        with self.assertRaises(rt.RichUnsupported):
            rt.button_row([])
        with self.assertRaises(rt.RichUnsupported):
            rt.button_row([rt.button("x", callback="a")] * 9)


class EmojiAltTests(unittest.TestCase):
    def test_alt_is_always_a_real_fully_qualified_emoji(self):
        self.assertEqual(rt.emoji_alt("⏸"), "⏸\ufe0f")
        self.assertEqual(rt.emoji_alt("⏸\ufe0f"), "⏸\ufe0f")        # no double VS16
        self.assertEqual(rt.emoji_alt("🎧"), "🎧")                 # astral emoji: already emoji-style
        self.assertEqual(rt.emoji_alt("👨\u200d👩"), "👨\u200d👩")      # ZWJ sequence untouched
        for bad in (None, "", "•", "x", "  ", "1", "ا", "-"):
            self.assertEqual(rt.emoji_alt(bad), "⭐")

    def test_button_icon_uses_the_real_character(self):
        m = FakeMarkup([[FakeBtn("Play", callback_data="p", icon_custom_emoji_id="99")]])
        t = rt.markup_to_blocks(m, icon_alt=lambda eid: {"99": "▶"}.get(eid))[0]["buttons"][0]["text"]
        self.assertEqual(t[0]["alternative_text"], "▶\ufe0f")

    def test_emoji_node_shape(self):
        self.assertEqual(rt.emoji(5, "🎵"), {"type": "custom_emoji", "custom_emoji_id": "5", "alternative_text": "🎵"})


class PartialStripTests(unittest.TestCase):
    def test_ids_are_collected_in_order_without_duplicates(self):
        b = [rt.paragraph(rt.emoji(2, "🎵"), rt.emoji(1, "🎧"), rt.emoji(2, "🎵")),
             rt.button_row([rt.button("x", callback="a", icon="3", icon_alt="⏸")])]
        self.assertEqual(rt.custom_emoji_ids(b), ["2", "1", "3"])

    def test_only_listed_ids_are_stripped(self):
        b = [rt.paragraph(rt.emoji(1, "🎧"), " ", rt.emoji(2, "🎵")),
             rt.button_row([rt.button("Play", callback="p", icon="1", icon_alt="▶"),
                            rt.button("Stop", callback="s", icon="2", icon_alt="⏹")])]
        out = rt.strip_custom_emoji(b, only_ids={"1"})
        self.assertEqual(rt.custom_emoji_ids(out), ["2"])
        self.assertEqual(out[1]["buttons"][0]["text"], "Play")                 # icon 1 dropped
        self.assertEqual(rt.custom_emoji_ids([out[1]["buttons"][1]]), ["2"])  # icon 2 kept
        self.assertEqual(rt.strip_custom_emoji(b, only_ids=set())[0], b[0])   # nothing to strip
        self.assertEqual(rt.custom_emoji_ids(rt.strip_custom_emoji(b)), [])   # None = all


class StripEmojiTests(unittest.TestCase):
    def test_text_emoji_becomes_plain_char(self):
        blocks = [rt.heading(rt.emoji(1, "🎧"), " NOW PLAYING")]
        out = rt.strip_custom_emoji(blocks)
        self.assertFalse(rt.has_custom_emoji(out))
        self.assertEqual(rt.plain(out[0]["text"]), "🎧 NOW PLAYING")
        self.assertTrue(rt.has_custom_emoji(blocks))              # original untouched

    def test_button_icon_is_dropped_with_its_space(self):
        row = rt.button_row([rt.button("Pause", callback="pause", icon="99", style="primary")])
        out = rt.strip_custom_emoji([row])[0]["buttons"][0]
        self.assertEqual(out["text"], "Pause")
        self.assertEqual((out["callback_data"], out["style"]), ("pause", "primary"))

    def test_nested_blocks_tables_and_quotes(self):
        blocks = [rt.quote(rt.txt(rt.emoji(1, "✨"), " hi")),
                  rt.table([(rt.bold("A"), rt.txt(rt.emoji(2, "🔥"), " x"))]),
                  rt.details(rt.txt(rt.emoji(3, "📋"), " s"), [rt.paragraph(rt.emoji(4, "🎵"))])]
        out = rt.strip_custom_emoji(blocks)
        self.assertFalse(rt.has_custom_emoji(out))
        import json; json.dumps(out)

    def test_markup_with_icons_round_trip(self):
        m = FakeMarkup([[FakeBtn("Play", callback_data="p", icon_custom_emoji_id="99")]])
        out = rt.strip_custom_emoji(rt.markup_to_blocks(m))
        self.assertEqual(out[0]["buttons"][0]["text"], "Play")


if __name__ == "__main__":
    unittest.main()
