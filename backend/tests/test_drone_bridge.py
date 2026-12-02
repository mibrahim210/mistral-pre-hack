"""HTTP adapter tests; no safety logic or external service is replaced globally."""
import asyncio
import os
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import drone


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(drone,'get_settings',lambda:SimpleNamespace(
        drone_mode='bridge',drone_bridge_url='http://bridge',drone_timeout_s=5,
        bridge_token='private-test-token'))
    original = httpx.AsyncClient
    requests = []

    def install(status=200, error=None):
        def handle(request):
            requests.append(request)
            if error:
                raise error('test transport error',request=request)
            return httpx.Response(status,json=dict(sent=True,ack_result=0,observed_mode='ALT_HOLD',ok=True))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(
            transport=httpx.MockTransport(handle),**kw))
    return install,requests


def test_token_on_every_bridge_endpoint(bridge):
    install,requests = bridge
    install()
    async def run():
        await drone.set_mode('ALT_HOLD','p')
        await drone.disturbance(True,'r','s')
        await drone.disturbance(False)
        await drone.state()
    asyncio.run(run())
    assert [r.url.path for r in requests] == ['/mode','/disturbance/start','/disturbance/stop','/state']
    assert all(r.headers['X-Bridge-Token']=='private-test-token' for r in requests)


@pytest.mark.parametrize('status',[400,401,503])
def test_known_pre_dispatch_failure_raises(bridge,status):
    install,_ = bridge
    install(status)
    with pytest.raises(drone.DroneError,match=str(status)):
        asyncio.run(drone.set_mode('LAND','p'))


@pytest.mark.parametrize('status',[403,404,409,422,500,502,504])
def test_other_http_failure_is_explicit_unsent_unknown(bridge,status):
    install,_ = bridge
    install(status)
    result = asyncio.run(drone.set_mode('LAND','p'))
    assert result['sent'] is False and result['ack_result'] is None
    assert str(status) in result['error']


def test_timeout_remains_conservatively_sent(bridge):
    install,_ = bridge
    install(error=httpx.ReadTimeout)
    result = asyncio.run(drone.set_mode('LAND','p'))
    assert result['sent'] is True and result['ack_result'] is None
    assert result['error']=='timeout'


def test_connection_failure_is_dispatch_failed(bridge):
    install,_ = bridge
    install(error=httpx.ConnectError)
    with pytest.raises(drone.DroneError):
        asyncio.run(drone.set_mode('LAND','p'))
