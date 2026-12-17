"""Conservative source-quality projection; nonempty snippets are not full reads."""


def source_complete(value):
    if not isinstance(value,dict):return False
    report=value.get('report')
    if hasattr(report,'model_dump'):report=report.model_dump()
    if isinstance(report,dict):
        body=report.get('body',{})
        if isinstance(body,dict) and body.get('status')=='read' and str(body.get('text','')).strip():
            if isinstance(report.get('gaps'),list) and isinstance(report.get('resources'),list):
                return not report['gaps'] and all(isinstance(resource,dict) and resource.get('read_state') in {'reviewed','decorative','not_relevant'} for resource in report['resources'])
    return (value.get('body_text_available') is True and value.get('coverage')=='web_body_only'
            and isinstance(value.get('unread_resources'),list) and not value['unread_resources'])
