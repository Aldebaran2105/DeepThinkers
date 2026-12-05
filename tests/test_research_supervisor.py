import json
import os
import subprocess
import sys

import pytest


def test_cli_result_only_allows_registered_work(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from research_supervisor import agent_result

    log=tmp_path/'agent.jsonl'
    def emit(job,extra=()):
        events=[dict(type='text',sessionID='ses_one',part=dict(text=json.dumps({'job':job,'reason':'hypothesis'}))), *extra]
        log.write_text('\n'.join(map(json.dumps,events)),encoding='utf-8')

    emit('view_jackknife')
    assert agent_result(log,{'view_jackknife'},False)[0]=='ses_one'
    with pytest.raises(ValueError): agent_result(log,{'view_jackknife'},True)
    emit('not_registered')
    with pytest.raises(ValueError): agent_result(log,{'view_jackknife'},False)
    emit('review',[{'type':'tool_use'}])
    with pytest.raises(ValueError): agent_result(log,{},True)
    emit('review',[{'type':'error','message':'503 Service Unavailable'}])
    with pytest.raises(TimeoutError): agent_result(log,{},True)


def test_lock_and_subprocess_cancellation(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from research_supervisor import lock, stop_tree

    with lock(tmp_path/'run.lock'):
        with pytest.raises(SystemExit):
            with lock(tmp_path/'run.lock'): pass
    with lock(tmp_path/'run.lock'): pass

    p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],start_new_session=os.name!='nt',
                       creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)
    stop_tree(p)
    assert p.poll() is not None


def test_covering_bound_recovers_single_decision(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from supervisor_experiments import covering

    result=covering(tmp_path)
    single=result['oracle_lower_k1_range']
    assert single[0]>0
    assert result['oracle_lower_k3_range']==[v/3 for v in single]


def test_loop_passes_result_to_next_round_and_reviews(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend('scripts')
    from types import SimpleNamespace
    import research_supervisor as r

    monkeypatch.setattr(r,'ROOT',tmp_path); monkeypatch.setattr(r,'BASE',tmp_path)
    monkeypatch.setattr(r,'RUNS',tmp_path/'runs'); monkeypatch.setattr(r,'audit',lambda:[])
    monkeypatch.setattr(r,'executable',lambda:'unused')
    monkeypatch.setattr(r,'now',lambda:r.CUTOFF-r.timedelta(minutes=1))
    sup=r.Supervisor(SimpleNamespace(minutes=5,max_calls=5,fresh=True,experiment_seconds=5),tmp_path)
    seen=[]
    def agent(allowed,review):
        seen.append((list(sup.results),review))
        return dict(job='review' if review else next(iter(allowed)),reason='test')
    def child(command,*args,**kwargs):
        dest=r.Path(command[-1]); dest.mkdir(); (dest/'result.json').write_text('{}')
        return 0,None,None
    monkeypatch.setattr(sup,'agent',agent); monkeypatch.setattr(sup,'child',child)
    assert sup.loop()==0
    assert seen==[([],False),(['view_jackknife'],False),(['view_jackknife','covering_bound'],True)]
