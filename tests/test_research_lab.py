import json

import numpy as np
import pytest


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    import research_lab
    return research_lab


def test_numeric_program_projects_target(lab):
    program=lab.compile_program('d = pos-neg\nm = target-neg\nr = sum(d*m,1)/sum(d*d,1)\nresult = median(r)','macro')
    assert lab.synthetic(program,'macro')['passed']
    assert lab.program_hash(program)==lab.program_hash(lab.compile_program('d=pos-neg\nm=target-neg\nr=sum(d*m, 1)/sum(d*d,1)\nresult=median(r)','macro'))


@pytest.mark.parametrize('code', [
    'import math\nresult=anchor', 'result=target.shape', 'result=target[0]',
    'result=sum(target,axis=0)', 'result=0.3', 'raw=target\nresult=raw',
])
def test_numeric_lab_rejects_noncontract_syntax(lab,code):
    with pytest.raises(lab.LabError): lab.compile_program(code,'macro')


def test_controls_catch_constant_disguised_as_model(lab):
    tree=lab.compile_program('result=anchor+mean(target)*0','macro')
    with pytest.raises(lab.LabError): lab.synthetic(tree,'macro')
    tree=lab.compile_program('x=col(features,0)\nresult=sigmoid(logit(base)+0.02*tanh(x))','micro')
    assert lab.synthetic(tree,'micro')['passed']


def test_model_authorship_registration_and_parse(tmp_path,lab):
    import research_supervisor_v2 as v2
    proposal=dict(decision='experiment',slug='custom_interaction',mode='micro',hypothesis='test',falsifier='test',
                  source='x=col(features,0)\nresult=sigmoid(logit(base)+0.02*tanh(x))',review='test',citations=[])
    path=tmp_path/'agent.jsonl'; path.write_text(json.dumps(dict(type='text',sessionID='ses_test',part={'text':json.dumps(proposal)})))
    sid,p=v2.parse_response(path)
    assert sid=='ses_test' and len(v2.registration(p))==64 and p['slug']==proposal['slug']
    with pytest.raises(lab.LabError): v2.registration(proposal|{'slug':'../another_directory'})


def test_shape_limit(lab):
    tree=lab.compile_program('result=base*features','micro')
    with pytest.raises(lab.LabError):
        lab.run_program(tree,dict(base=np.ones(800),features=np.ones((800,1))))


def test_registered_script_runs_full_fold_contract(tmp_path,lab):
    src='d=pos-neg\nr=sum(d*(target-neg),1)/sum(d*d,1)\nresult=median(r)'
    digest=lab.program_hash(lab.compile_program(src,'macro'))
    (tmp_path/'program.lab').write_text(src+'\n')
    (tmp_path/'proposal.json').write_text(json.dumps(dict(mode='macro',source=src)))
    (tmp_path/'registration.json').write_text(json.dumps(dict(sha256=digest)))
    slots=[('rolling','2025-06','observed'),('rolling','2025-07','observed'),('rolling','2025-08','observed'),
           ('embargo','2025-07','observed'),('embargo','2025-08','observed')]
    bank={}
    for i in range(5):
        inputs=dict(champ=np.full(40,.2),base=np.full(40,.2),y=np.tile([0,0,0,0,1],8),quality=1.,
                    neg=np.zeros((1,5)),pos=np.full((1,5),.4),target=np.full(5,.08),anchor=.2,raw=np.array([.2]),prior=np.array([.2]))
        bank.update({f'{i}_{k}':v for k,v in inputs.items()})
    cache=tmp_path/'test.npz'; np.savez(cache,keys=np.array(slots),seeds=np.array([4]),**bank)
    lab.benchmark(cache,tmp_path)
    assert json.loads((tmp_path/'result.json').read_text())['delta_mae']==dict(rolling=0.,embargo=0.,normal=0.,shock=0.)
    (tmp_path/'program.lab').write_text(src.replace('median','mean'))
    with pytest.raises(RuntimeError,match='registro'): lab.benchmark(cache,tmp_path)


def test_cli_literature_tool_boundary(tmp_path,lab):
    import research_supervisor_v2 as v2
    p=tmp_path/'agent.jsonl'; text=dict(type='text',sessionID='ses_demo',part={'text':'{"decision":"no_hypothesis","review":"checked"}'})
    def store(tool,url):
        use=dict(type='tool_use',sessionID='ses_demo',part={'tool':tool,'state':{'input':{'url':url}}})
        p.write_text(json.dumps(use)+'\n'+json.dumps(text),encoding='utf-8')
    store('webfetch','https://arxiv.org/abs/2306.04376')
    assert v2.parse_response(p)[0]=='ses_demo'
    store('webfetch','https://example.org/abs/2306.04376')
    with pytest.raises(lab.LabError): v2.parse_response(p)
    store('shell','https://arxiv.org/abs/2306.04376')
    with pytest.raises(lab.LabError): v2.parse_response(p)
