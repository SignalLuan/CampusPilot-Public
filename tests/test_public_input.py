import importlib.util
from pathlib import Path
import tempfile
import hashlib
import unittest
spec=importlib.util.spec_from_file_location('prepare',Path(__file__).parents[1]/'scripts'/'prepare_public_input.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class PublicInputTests(unittest.TestCase):
    def test_title_comes_from_original_heading_not_document_footer_or_generated_name(self):
        result=mod.prepare('<h1>原始活动名称</h1><footer>2026-12-31</footer>','报名规则','https://school.example/a')
        self.assertEqual(result['metadata']['original_title'],'原始活动名称')
        self.assertIsNone(result['metadata']['published_date'])
        self.assertIn('原始标题：原始活动名称',result['text'])
    def test_missing_title_stays_unknown_and_explicit_publication_date_is_preserved(self):
        result=mod.prepare('<p>发布日期：2026-11-26</p>','正文','https://school.example/a')
        self.assertIsNone(result['metadata']['original_title'])
        self.assertEqual(result['metadata']['published_date'],'2026-11-26')
    def test_file_hash_is_computed_from_actual_lf_bytes_and_existing_files_are_protected(self):
        with tempfile.TemporaryDirectory() as root:
            target=Path(root)/'sample'
            result=mod.prepare('<h1>通知</h1>','甲\r\n\r\n乙','https://school.example/a')
            mod.save(result,target)
            raw=(target/'source.txt').read_bytes()
            self.assertNotIn(b'\r',raw)
            self.assertEqual(result['metadata']['input_text_sha256'],hashlib.sha256(raw).hexdigest())
            with self.assertRaises(FileExistsError):mod.save(result,target)
if __name__=='__main__':unittest.main()
