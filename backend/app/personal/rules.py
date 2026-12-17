"""Versioned, source-controlled rules shared with the UI; keywords are clues."""
import json
from pathlib import Path

RULES=json.loads((Path(__file__).resolve().parents[3]/'contracts/direction-rules.json').read_text(encoding='utf-8'))
RULE_VERSION=RULES['version']
DIMENSIONS=tuple(RULES['dimensions'])
PRESETS={name:tuple(weights[key] for key in DIMENSIONS) for name,weights in RULES['weights'].items()}
if len(set(DIMENSIONS))!=6 or any(sum(w)!=100 or any(type(n) is not int or n<0 for n in w) for w in PRESETS.values()):
    raise ValueError('invalid_direction_rules')

def rubric_prompt():
    return '\n'.join(key+' '+rule['label']+'：'+'；'.join(str(i)+'分 '+anchor for i,anchor in enumerate(rule['anchors'],1))+'。线索词（不是分数）：'+ '、'.join(rule['keywords']) for key,rule in RULES['rubrics'].items())
