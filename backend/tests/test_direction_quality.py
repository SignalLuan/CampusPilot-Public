from app.personal.quality import source_complete


def test_nonempty_text_is_not_proof_of_read_completeness():
    assert not source_complete({'source_text':'标题或截取的一句话'})
    assert not source_complete({'body_text_available':True,'unread_resources':[{'url':'https://example.org/poster'}]})
    assert source_complete({'body_text_available':True,'coverage':'web_body_only','unread_resources':[]})
    assert not source_complete({'body_text_available':False,'coverage':'web_body_only','unread_resources':[]})


def test_saved_inspection_requires_read_body_and_no_unreviewed_gaps():
    report={'body':{'status':'read','text':'完整的合成正文'},'resources':[],'gaps':[]}
    assert source_complete({'report':report})
    assert not source_complete({'report':{**report,'gaps':[{'code':'unread'}]}})
    assert not source_complete({'report':{**report,'resources':[{'read_state':'text_extracted'}]}})
    assert source_complete({'report':{**report,'resources':[{'read_state':'decorative'}]}})
