import importlib.util
from pathlib import Path

def test_contract_replay_is_explicitly_not_human_model_accuracy():
    root=Path(__file__).resolve().parents[2]
    spec=importlib.util.spec_from_file_location('condition_replay',root/'scripts/evaluate_conditions.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.replay(root/'data/eval/conditions.json')
    assert result['samples']==20 and result['passed']==20 and not result['failed']
    assert not result['human_gold'] and result['evidence_membership_violations']==0
    assert result['field_precision']==1 and result['field_recall']==1
