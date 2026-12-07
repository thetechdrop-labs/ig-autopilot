class FakeResp:
    def __init__(self, status=200, body=None, headers=None, text=""):
        self.text = text
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._body


class FakeSession:
    """Antworten pro (Methode, URL-Endung) als Liste; letzte wird wiederholt."""
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.calls = []

    def _answer(self, method, url, **kw):
        self.calls.append((method, url, kw))
        for (m, suffix), antworten in self.routes.items():
            if m == method and url.split("?")[0].endswith(suffix):
                return antworten.pop(0) if len(antworten) > 1 else antworten[0]
        return FakeResp(404, {"error": {"message": "keine Route", "code": 100}})

    def request(self, method, url, **kw):
        return self._answer(method, url, **kw)

    def head(self, url, **kw):
        return self._answer("HEAD", url, **kw)

    def get(self, url, **kw):
        return self._answer("GET", url, **kw)

    def put(self, url, **kw):
        return self._answer("PUT", url, **kw)
