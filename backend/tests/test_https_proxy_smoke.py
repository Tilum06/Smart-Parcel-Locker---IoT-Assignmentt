"""Focused HTTPS guard check with the production Uvicorn proxy middleware."""
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware


def test_https_guard_trusts_only_loopback_proxy(system):
    _, client, _ = system
    app = ProxyHeadersMiddleware(client.app, trusted_hosts=['127.0.0.1'])
    cases = [
        ('http://testserver', '127.0.0.1', {}, 426),
        ('http://testserver', '127.0.0.1', {'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '100.64.0.20'}, 401),
        ('http://testserver', '192.0.2.10', {'X-Forwarded-Proto': 'https'}, 426),
        ('http://testserver', '192.0.2.10', {'Forwarded': 'proto=https'}, 426),
        ('http://testserver', '127.0.0.1', {'X-Forwarded-Proto': 'https,http'}, 426),
        ('http://testserver', '127.0.0.1', {'X-Forwarded-Proto': 'http'}, 426),
        ('https://testserver', '192.0.2.10', {}, 401),
    ]
    for origin, peer, headers, expected in cases:
        with TestClient(app, base_url=origin, client=(peer, 50000)) as probe:
            response = probe.get('/api/v1/me/totp', headers=headers)
        assert response.status_code == expected
        assert response.json()['detail'] == ('https_required' if expected == 426 else 'authentication_required')
        assert response.headers['cache-control'] == 'no-store'
