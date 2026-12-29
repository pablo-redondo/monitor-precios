"""Seguridad y buenos modales al descargar páginas. Nada de esto usa la red."""

import socket

import httpx
import pytest

from app import fetch
from app.fetch import Page, StoreError, check_url, download, public_address

URL = "https://tienda.example/p/1"


@pytest.mark.parametrize(
    "url",
    [
        "http://tienda.example/",
        "https://localhost/admin",
        "https://127.0.0.1/",
        "https://2130706433/",
        "https://0x7f.1/",
        "https://[::1]/",
        "https://169.254.169.254/latest/meta-data",
        "https://tienda.example:8080/",
        "https://tienda.example@evil.example/",
        "file:///etc/passwd",
        "https://[mal",
    ],
)
def test_check_url_blocks_odd_addresses(url):
    with pytest.raises(StoreError):
        check_url(url)


def fake_dns(monkeypatch, *addresses):
    answer = [(2, 1, 6, "", (a, 443)) for a in addresses]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args: answer)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254"])
def test_domains_that_point_inside_are_blocked(monkeypatch, address):
    fake_dns(monkeypatch, "93.184.215.14", address)
    with pytest.raises(StoreError, match="tienda pública"):
        public_address("trampa.example")


def test_connects_to_the_checked_address(monkeypatch):
    """Se conecta a la IP comprobada, sin preguntar otra vez al DNS."""
    fake_dns(monkeypatch, "93.184.215.14")
    monkeypatch.setattr(fetch, "getproxies", dict)
    seen = {}

    def handler(request):
        seen.update(host=request.url.host, header=request.headers["host"], **request.extensions)
        return httpx.Response(200, content=b"ok")

    client = httpx.Client
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    page, _ = fetch._request(URL)
    assert page.body == b"ok"
    assert (seen["host"], seen["header"]) == ("93.184.215.14", "tienda.example")
    assert seen["sni_hostname"] == "tienda.example"


@pytest.fixture
def web(monkeypatch):
    """Una web simulada: a cada dirección le corresponde una lista de respuestas."""
    pages = {"https://tienda.example/robots.txt": [(404, b"", None)]}
    calls = []

    def request(url):
        check_url(url)
        calls.append(url)
        replies = pages[url]
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        status, body, location = reply
        return Page(url, status, body), location

    fetch._robots.clear()
    monkeypatch.setattr(fetch, "_request", request)
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    pages["calls"] = calls
    return pages


def test_retries_temporary_failures(web):
    web[URL] = [httpx.ConnectError("caída"), (200, b"ok", None)]
    assert download(URL).body == b"ok"
    web[URL] = [(503, b"", None)]
    with pytest.raises(StoreError, match="no responde"):
        download(URL)


@pytest.mark.parametrize(
    ("status", "message"), [(403, "no permite"), (429, "no permite"), (404, "no existe")]
)
def test_does_not_insist_when_the_store_says_no(web, status, message):
    web[URL] = [(status, b"", None)]
    with pytest.raises(StoreError, match=message):
        download(URL)
    assert web["calls"].count(URL) == 1


def test_robots_txt_is_respected_and_cached(web):
    rules = b"User-agent: *\nDisallow: /p/\nAllow: /q/"
    web["https://tienda.example/robots.txt"] = [(200, rules, None)]
    web["https://tienda.example/q/1"] = [(200, b"ok", None)]
    with pytest.raises(StoreError, match="pide que los programas"):
        download(URL)
    assert download("https://tienda.example/q/1").body == b"ok"
    assert web["calls"] == ["https://tienda.example/robots.txt", "https://tienda.example/q/1"]


def test_redirects_are_checked_too(web):
    web[URL] = [(302, b"", "https://127.0.0.1/admin")]
    with pytest.raises(StoreError):
        download(URL)
    web[URL] = [(301, b"", "/p/2")]
    web["https://tienda.example/p/2"] = [(200, b"ok", None)]
    assert download(URL).url == "https://tienda.example/p/2"
    web[URL] = [(302, b"", URL)]
    with pytest.raises(StoreError, match="demasiadas veces"):
        download(URL)
