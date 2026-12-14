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


def gate_antwort(client, kw):
    """Antwort auf einen Qualitäts-Gate-Aufruf (Tool bewertung) oder None. Nimmt aus client.bewertungen
    (dict = Noten/kritik, Exception = raise, str = Text); ohne Liste lauter 9."""
    from types import SimpleNamespace as NS
    if not any(t.get("name") == "bewertung" for t in kw.get("tools") or []):
        return None
    client.gate_aufrufe = getattr(client, "gate_aufrufe", []) + [kw]
    b = getattr(client, "bewertungen", None)
    a = b.pop(0) if b else {k: 9 for k in ("neuheit", "konkretheit", "nutzen", "hook", "teilbarkeit", "faktentreue")} | {"kritik": "ok"}
    if isinstance(a, Exception):
        raise a
    block = NS(type="tool_use", input=a) if isinstance(a, dict) else NS(type="text", text=a)
    return NS(content=[block])


def noten(n, kritik="schwach"):
    return {k: n for k in ("neuheit", "konkretheit", "nutzen", "hook", "teilbarkeit", "faktentreue")} | {"kritik": kritik}


class FakeClaude:
    """anthropic-Client-Ersatz: liefert nacheinander Antworten (dict -> tool_use, str -> Text, Exception -> raise).
    Gate-Aufrufe (Tool bewertung) laufen getrennt über `bewertungen` und zählen nicht in `aufrufe` (siehe gate_antwort);
    `usage` (optional) wird an jede Antwort gehängt."""
    def __init__(self, antworten, bewertungen=None, usage=None):
        from types import SimpleNamespace
        self._ns = SimpleNamespace
        self.antworten, self.aufrufe = list(antworten), []
        self.bewertungen, self.usage = bewertungen, usage
        self.messages = self

    def create(self, model, **kw):
        g = gate_antwort(self, kw)
        if g is not None:
            g.usage = self.usage
            return g
        self.aufrufe.append({"model": model, **kw})
        a = self.antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        block = (self._ns(type="tool_use", input=a) if isinstance(a, dict) else self._ns(type="text", text=a))
        return self._ns(content=[block], usage=self.usage)


def system_text(system):
    """system-Parameter (str oder Liste von Textblöcken, Prompt-Caching) als ein Text."""
    if isinstance(system, str):
        return system
    return "".join(b["text"] for b in system)
