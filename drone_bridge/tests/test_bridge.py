import json
import math
import threading
import time
from collections import deque
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from drone_bridge.bridge import create_app
from drone_bridge.mav import AirSimTruth, GLITCH, IdentityError, MavLink, degrees_for_metres


class FakeLink:
    def __init__(self):
        self.sitl = True
        self.calls = []
        self.value = 0.00002
        self.writes = []

    def start(self): pass
    def close(self): pass

    def verify_identity(self):
        if not self.sitl:
            raise IdentityError('non-SITL identity')

    def snapshot(self):
        return dict(sitl_ok=self.sitl,mode='LOITER',armed=False,relative_alt_m=0,
                    rc3_override=False,last_statustext=[],telemetry_age_s=0)

    def set_mode(self, mode, operation_id='operator'):
        self.verify_identity()
        self.calls.append((mode,operation_id))
        return dict(sent=True,ack_result=0,ack_ms=1.2,observed_mode=mode,observed_ms=2.3,error=None)

    def get_param(self, name):
        assert name == GLITCH
        return self.value

    def set_param(self, name, value):
        self.verify_identity()
        assert name == GLITCH
        self.value = value
        self.writes.append(value)


class FakeTruth:
    def start(self): pass
    def close(self): pass
    def flush(self): pass
    def snapshot(self):
        return dict(true_ned=[0,0,0],reported_ned=[0,0,0],separation_m=0)


@pytest.fixture
def harness(tmp_path):
    link = FakeLink()
    with TestClient(create_app(link,FakeTruth(),'test-token',tmp_path,step_period=0.005)) as client:
        client.headers['X-Bridge-Token'] = 'test-token'
        yield client,link,tmp_path


def test_unknown_mode_sends_nothing(harness):
    c,link,_ = harness
    assert c.post('/mode',json={'mode':'RTL'}).status_code == 400
    assert c.post('/mode',json={'mode':'LAND'}).status_code == 400
    assert link.calls == []


@pytest.mark.parametrize('token',[None,'wrong'])
def test_authentication(harness,token):
    c,link,path = harness
    c.headers.pop('X-Bridge-Token')
    if token:
        c.headers['X-Bridge-Token'] = token
    assert c.post('/mode',json={'mode':'LAND','proposal_id':'p'}).status_code == 401
    assert link.calls == []
    assert 'test-token' not in next(path.glob('*.jsonl')).read_text()


def test_repeated_id_sends_once_even_for_different_mode(harness):
    c,link,_ = harness
    a = c.post('/mode',json={'mode':'ALT_HOLD','proposal_id':'p'})
    b = c.post('/mode',json={'mode':'LAND','proposal_id':'p'})
    assert a.json() == b.json()
    assert link.calls == [('ALT_HOLD','p')]


def test_idempotence_survives_restart(tmp_path):
    link = FakeLink()
    for _ in range(2):
        with TestClient(create_app(link,FakeTruth(),'test-token',tmp_path)) as c:
            assert c.post('/mode',headers={'X-Bridge-Token':'test-token'},
                          json={'mode':'LAND','proposal_id':'p'}).json()['ack_result'] == 0
    assert len(link.calls) == 1


def test_non_sitl_refuses_all_operations(harness):
    c,link,_ = harness
    link.sitl = False
    for path,body in [('/mode',dict(mode='LAND',proposal_id='p')),('/prepare',{}),
                      ('/reset',{}),('/disturbance/start',dict(run_id='r',scenario_id='s')),
                      ('/disturbance/stop',{})]:
        assert c.post(path,json=body).status_code == 503
    assert c.get('/state').status_code == 503
    assert not link.calls and not link.writes


def test_stop_restores_original_and_start_is_idempotent(harness):
    c,link,_ = harness
    original = link.value
    assert c.post('/disturbance/start',json=dict(run_id='r',scenario_id='s')).json()['ok']
    assert c.post('/disturbance/start',json=dict(run_id='r',scenario_id='s')).json()['already']
    deadline = time.perf_counter()+2
    while not link.writes and time.perf_counter()<deadline:
        time.sleep(0.005)
    assert link.writes and link.value > original
    assert c.post('/disturbance/stop',json={}).json() == dict(ok=True,restored=True)
    assert link.value == original
    assert c.get('/state').json()['disturbance_active'] is False


def test_degrees_conversion():
    assert math.isclose(degrees_for_metres(15),0.0001347473,abs_tol=1e-10)


def wire_link():
    """Exercise production command/identity code without opening a UDP socket."""
    link = MavLink.__new__(MavLink)
    link.lock,link.cv = threading.RLock(),threading.Condition()
    link.acks,link.params,link.status = deque(),deque(),deque()
    link.rc3_override,link.last_rc = False,0
    now = time.perf_counter()
    link.latest = {'HEARTBEAT':(now,SimpleNamespace(custom_mode=5,base_mode=0)),
                   'AUTOPILOT_VERSION':(now,SimpleNamespace(vendor_id=0,product_id=0))}
    link.audit = lambda **kw: None
    sends = []
    link.wire = SimpleNamespace(target_system=1,target_component=1,
        mode_mapping=lambda: {'LOITER':5,'ALT_HOLD':2,'LAND':9},
        mav=SimpleNamespace(command_long_send=lambda *a:sends.append(('command',a)),
                            rc_channels_override_send=lambda *a:sends.append(('rc',a))))
    link.util = SimpleNamespace(mavlink=SimpleNamespace(MAV_CMD_DO_SET_MODE=176,
                               MAV_MODE_FLAG_CUSTOM_MODE_ENABLED=1))
    return link,sends


def test_real_command_ack_timeout(harness,monkeypatch):
    c,fake,_ = harness
    link,sends = wire_link()
    monkeypatch.setattr(link,'_wait',lambda predicate,timeout:None)
    monkeypatch.setattr(fake,'set_mode',link.set_mode)
    result = c.post('/mode',json=dict(mode='LAND',proposal_id='timeout')).json()
    assert result['sent'] and result['ack_result'] is None
    assert result['error'] == 'ack timeout'
    assert [s[0] for s in sends] == ['rc','command']  # release BEFORE LAND
    assert sends[0][1][4] == 0


@pytest.mark.parametrize('vendor,product',[(1,0),(0,1)])
def test_real_identity_blocks_send(vendor,product):
    link,sends = wire_link()
    link.latest['AUTOPILOT_VERSION'][1].vendor_id = vendor
    link.latest['AUTOPILOT_VERSION'][1].product_id = product
    with pytest.raises(IdentityError):
        link.set_mode('LAND')
    assert not sends


def test_missing_token_refuses_startup(tmp_path):
    with pytest.raises(RuntimeError,match='BRIDGE_TOKEN'):
        with TestClient(create_app(FakeLink(),FakeTruth(),'',tmp_path)):
            pass


def test_audit_redacts_token_in_body(harness):
    c,_,path = harness
    c.post('/mode',json=dict(mode='LAND',proposal_id='test-token'))
    logs = next(path.glob('*.jsonl')).read_text()
    assert 'test-token' not in logs
    assert '[REDACTED]' in logs
    assert any(json.loads(line)['event']=='http' for line in logs.splitlines())


@pytest.mark.parametrize('kind',['HEARTBEAT','AUTOPILOT_VERSION'])
def test_stale_identity_blocks_send(kind):
    link,sends = wire_link()
    _,message = link.latest[kind]
    link.latest[kind] = (time.perf_counter()-20,message)
    with pytest.raises(IdentityError):
        link.set_mode('LAND')
    assert not sends


def test_raised_landing_preserves_vertical_reference(monkeypatch):
    import airsim
    index = [0]
    heights = [2.5,-17.5,-1.5]
    relative = [0,20,4]
    client = SimpleNamespace(
        getSettingsString=lambda:json.dumps({'OriginGeopoint':dict(Latitude=0,Longitude=0,Altitude=0)}),
        simGetGroundTruthKinematics=lambda **kw:SimpleNamespace(
            position=SimpleNamespace(x_val=0,y_val=0,z_val=heights[index[0]])))
    monkeypatch.setattr(airsim,'MultirotorClient',lambda **kw:client)
    link = SimpleNamespace(snapshot=lambda:dict(armed=index[0]==1,mode='LOITER',
        relative_alt_m=relative[index[0]],telemetry_age_s=0,lat=0,lon=0))
    truth = AirSimTruth(link)
    def advance(timeout):
        index[0] += 1
        if index[0]==3:
            truth.stop_event.set()
    monkeypatch.setattr(truth.stop_event,'wait',advance)
    truth._run()
    assert truth.snapshot()['reported_ned'][2] == -1.5
    assert truth.snapshot()['separation_m'] == 0
