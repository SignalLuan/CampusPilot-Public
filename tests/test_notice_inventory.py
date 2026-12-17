import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location("inventory",Path(__file__).parents[1]/"scripts"/"inspect_public_notice.py")
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class InventoryTests(unittest.TestCase):
    def test_unmatched_closing_tag_does_not_end_the_notice_early(self):
        r=module.inspect('<div id="notice">规则</span><p>截止10月7日</p><img src="/terms.png"></div>',"https://example.edu/a",root_id="notice")
        self.assertIn("截止10月7日",r["text"])
        self.assertEqual(len(r["media"]),1)
    def test_video_track_does_not_leak_footer_into_selected_body(self):
        r=module.inspect('<div id="notice"><p>Notice body</p><video><track src="/captions.vtt"></video></div><footer>Unrelated footer</footer>',"https://example.edu/a",root_id="notice")
        self.assertEqual(r["text"],"Notice body")
    def test_embedded_pdf_outside_body_remains_in_resource_inventory(self):
        r=module.inspect('<div id="notice">报名</div><object data="/rules.pdf" type="application/pdf"></object>',"https://example.edu/a",root_id="notice")
        self.assertEqual(r["page_media"][0]["url"],"https://example.edu/rules.pdf")
    def test_targets_official_body_block_without_footer_with_same_class(self):
        r=module.inspect('<div class="field-body">banner</div><div data-block-plugin-id="entity_field:node:body"><div class="field-body">报名规则</div></div><div class="field-body">页脚</div>',"https://example.edu/a",block_plugin="entity_field:node:body")
        self.assertEqual(r["text"],"报名规则")
    def test_retains_attachments_outside_the_selected_body(self):
        r=module.inspect('<div id="js_content">详见附件</div><a href="/rules.pdf">规程</a><img src="/poster.png">',"https://example.edu/a",root_id="js_content")
        self.assertEqual(r["page_links"][0]["url"],"https://example.edu/rules.pdf")
        self.assertEqual(r["page_media"][0]["review_status"],"unread")
        self.assertFalse(r["full_read_verified"])
    def test_missing_body_cannot_pass_as_complete(self):
        r=module.inspect('<body>完成验证后继续</body>',"https://example.edu/a",root_id="js_content")
        self.assertEqual(r["coverage_status"],"body_unavailable")
        self.assertFalse(r["full_read_verified"])
    def test_keeps_table_cells_and_lists_unread_images_and_attachments(self):
        r=module.inspect('<div id="js_content"><table><tr><td>甲岗</td><td>7人</td></tr></table><img data-src="/rule.png"><a href="/apply.pdf">申请表</a></div>',"https://example.edu/a",root_id="js_content")
        self.assertIn("甲岗\t7人",r["text"])
        self.assertEqual(r["media"][0]["url"],"https://example.edu/rule.png")
        self.assertEqual(r["links"][0]["url"],"https://example.edu/apply.pdf")
        self.assertFalse(r["full_read_verified"])
    def test_excludes_scripts_and_page_navigation(self):
        r=module.inspect('<nav>主页</nav><div class="field--name-body"><p>仅本科生</p><script>secret()</script></div><footer>尾注</footer>',"https://example.edu/a",body_class="field--name-body")
        self.assertEqual(r["text"],"仅本科生")
if __name__=="__main__":unittest.main()
