"""Client für die Instagram Graph API: Instagram Login (graph.instagram.com, Token "IG...") oder Systemnutzer-Token (graph.facebook.com).

Doku: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login
Content Publishing: .../instagram-api-with-instagram-login/content-publishing
Insights: https://developers.facebook.com/docs/instagram-platform/api-reference/instagram-media/insights
Token-Refresh: https://developers.facebook.com/documentation/instagram-platform/reference/refresh_access_token
"""
import json
import logging
import os
import re
import time

import requests

log = logging.getLogger(__name__)

# Neueste Graph-Version laut curl ohne Token (2026-12-07): graph.facebook.com/v27.0/me -> "active access token"
# (bekannt), v28.0 -> "Unknown path components" (unbekannt). graph.instagram.com unterscheidet nicht (v1.0 bis v99.0
# antworten alle 190 "Invalid OAuth"). Vor Echtbetrieb gegen die Doku/Changelog prüfen.
API_VERSION = "v27.0"
HOST_IG = "https://graph.instagram.com"            # Instagram-Login-Token (beginnt mit "IG")
HOST_FB = f"https://graph.facebook.com/{API_VERSION}"  # Systemnutzer-Token (Facebook Login for Business, "EAA...")
BASE = HOST_IG
VERSIONED = f"{BASE}/{API_VERSION}"


def pick_host(token, override=None):
    """Env IG_API_HOST überschreibt; sonst Token "IG..." -> graph.instagram.com, alles andere -> graph.facebook.com."""
    if override:
        return override.rstrip("/")
    return HOST_IG if (token or "").startswith("IG") else HOST_FB

# Metriknamen laut Media-Insights-Doku (Reels/Feed): reach, views, likes, comments, saved, shares.
MEDIA_METRICS = ["reach", "views", "likes", "comments", "saved", "shares"]
# Nur Reels: durchschnittliche Wiedergabezeit in Millisekunden (Karussells kennen die Metrik nicht).
REEL_METRICS = ["ig_reels_avg_watch_time"]
# Konto: follower_count nur mit period=day; reach/views als total_value.
ACCOUNT_METRICS_TOTAL = ["reach", "views", "accounts_engaged"]

# Zusatzmetriken je Post: jede in eigenem Aufruf, Ablehnung -> None (kein Abbruch).
ZUSATZ_METRIKEN = ["profile_visits", "follows"]
# Auth-/Sperrcodes: nie als "Metrik abgelehnt" verschlucken (Token ungültig, Berechtigung, Aktion gesperrt).
AUTH_SPERR_CODES = {10, 102, 190, 200, 368, 463, 467}

RETRY_CODES = {4, 17, 32, 613}  # Meta-Rate-Limit-Fehlercodes


class InstagramError(Exception):
    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


class ContainerError(InstagramError):
    pass


class AntwortUnklar(InstagramError):
    """Kommentar-Antwort: Ausgang unbekannt (Timeout/5xx/Rate-Limit). Nicht wiederholen."""


class PublishUnklar(InstagramError):
    """media_publish: Ausgang unbekannt (evtl. doch veröffentlicht). Nicht wiederholen, zur Grenze zählen."""


class InstagramClient:
    def __init__(self, token, user_id, session=None, sleep=time.sleep, max_retries=3, host=None):
        self._token = token
        self.ig_token = (token or "").startswith("IG")
        self.host = pick_host(token, host if host is not None else os.environ.get("IG_API_HOST"))
        # graph.instagram.com: Versionspfad wie bisher; HOST_FB enthält ihn bereits.
        self._base = f"{self.host}/{API_VERSION}" if self.host == HOST_IG else self.host
        self.user_id = user_id
        self.session = session or requests.Session()
        self._sleep = sleep
        self.max_retries = max_retries
        self._abgelehnt = set()  # {(medientyp, metrik)}: im Lauf abgelehnte Zusatzmetriken
        self._zusatz_aus = False  # nach Auth-/Sperr-/Rate-Limit-Code bei einer Zusatzmetrik: im Lauf keine Zusatzabfragen mehr

    def _clean(self, text):
        return str(text).replace(self._token, "***") if self._token else str(text)

    def _request(self, method, url, params=None, data=None, retry=True):
        params = dict(params or {})
        params["access_token"] = self._token
        last = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.request(method, url, params=params if method == "GET" else None,
                                            data={**(data or {}), "access_token": self._token} if method != "GET" else None,
                                            timeout=60)
            except requests.RequestException as e:
                last = InstagramError(f"Netzfehler: {self._clean(e)}")
                resp = None
            if resp is not None:
                try:
                    body = resp.json()
                except ValueError:
                    body = {}
                err = body.get("error") if isinstance(body, dict) else None
                if resp.status_code < 400 and not err:
                    return body
                code = err.get("code") if err else None
                msg = err.get("message") if err else f"HTTP {resp.status_code}"
                last = InstagramError(self._clean(f"Meta-Fehler: {msg} (HTTP {resp.status_code}, code {code})"),
                                      status=resp.status_code, code=code)
                if not (resp.status_code >= 500 or resp.status_code == 429 or code in RETRY_CODES):
                    raise last
            if not retry:
                raise last
            if attempt < self.max_retries:
                self._sleep(2 ** attempt * 2)
        raise last

    def _get(self, path, params=None):
        return self._request("GET", f"{self._base}/{path}", params=params)

    def _post(self, path, data):
        return self._request("POST", f"{self._base}/{path}", data=data)

    # --- Audio API (nur Facebook Login: graph.facebook.com) ---
    @property
    def kann_audio(self):
        return self.host != HOST_IG

    def ig_audio(self, audio_type, search_query=None):
        """Ohne Suchwort: Trend-Sounds."""
        p = {"audio_type": audio_type, "user_id": self.user_id}
        if search_query:
            p["search_query"] = search_query
        return self._get("ig_audio", p)

    # --- Container ---
    def create_image_container(self, image_url, caption=None, is_carousel_item=False, alt_text=None):
        d = {"image_url": image_url}
        if caption and not is_carousel_item:
            d["caption"] = caption
        if is_carousel_item:
            d["is_carousel_item"] = "true"
        if alt_text:
            d["alt_text"] = alt_text
        return self._post(f"{self.user_id}/media", d)["id"]

    def create_carousel_container(self, children, caption, ai_generated=False):
        d = {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption}
        if ai_generated:
            d["is_ai_generated"] = "true"
        return self._post(f"{self.user_id}/media", d)["id"]

    def create_reel_container(self, video_url, caption, share_to_feed=True, cover_url=None, ai_generated=False,
                            trial=False, audio=None):
        d = {"media_type": "REELS", "video_url": video_url, "caption": caption,
             "share_to_feed": "true" if share_to_feed else "false"}
        if cover_url:
            d["cover_url"] = cover_url
        if ai_generated:
            d["is_ai_generated"] = "true"
        if trial:  # Trial Reel: nur an Nicht-Follower, Auto-Share nach Performance (Analyse R-C)
            d["trial_params"] = json.dumps({"graduation_strategy": "SS_PERFORMANCE"})
        elif audio and self.kann_audio:   # Song aus der Bibliothek, nie bei Trial Reels
            d["audio_configuration"] = json.dumps({"audio_id": audio["audio_id"], "audio_volume": audio["audio_volume"],
                                                   "video_volume": audio.get("video_volume", 100)})
        return self._post(f"{self.user_id}/media", d)["id"]

    def wait_until_finished(self, container_id, timeout_s=300, poll_s=30):
        """Doku: Status höchstens 1x/min, höchstens 5 min lang abfragen."""
        waited = 0
        while True:
            body = self._get(container_id, {"fields": "status_code,status"})
            status = body.get("status_code")
            if status == "FINISHED":
                return status
            if status in ("ERROR", "EXPIRED"):
                raise ContainerError(f"Container {container_id}: {status} ({body.get('status', '')})")
            if waited >= timeout_s:
                raise ContainerError(f"Container {container_id}: Zeitüberschreitung (zuletzt {status})")
            self._sleep(poll_s)
            waited += poll_s

    def publish(self, container_id):
        """Ein Versuch pro Aufruf von media_publish. Bei 5xx/429/Netzfehler erst Container-Status prüfen:
        PUBLISHED -> jüngstes Medium als media_id; FINISHED -> erneut versuchen (höchstens max_retries);
        alles andere -> PublishUnklar."""
        url = f"{self._base}/{self.user_id}/media_publish"
        for versuch in range(self.max_retries + 1):
            try:
                return self._request("POST", url, data={"creation_id": container_id}, retry=False)["id"]
            except InstagramError as e:
                if not (e.status is None or e.status >= 500 or e.status == 429 or e.code in RETRY_CODES):
                    raise
                ursache = e
            self._sleep(2 ** versuch * 5)
            try:
                status = self._get(container_id, {"fields": "status_code"}).get("status_code")
                if status == "PUBLISHED":
                    neu = self._get(f"{self.user_id}/media", {"fields": "id", "limit": 1}).get("data") or []
                    if neu:
                        return neu[0]["id"]
            except InstagramError:
                status = None
            if status != "FINISHED":
                raise PublishUnklar(f"unklar: media_publish nach {ursache}, Container-Status {status}")
        raise PublishUnklar(f"unklar: media_publish nach {self.max_retries + 1} Versuchen ({ursache})")

    def publishing_limit(self):
        body = self._get(f"{self.user_id}/content_publishing_limit", {"fields": "quota_usage,config"})
        data = body.get("data") or [{}]
        return data[0]

    # --- Insights ---
    @staticmethod
    def _value(item):
        if "total_value" in item:
            return item["total_value"].get("value")
        vals = item.get("values") or []
        return vals[-1].get("value") if vals else None

    def _metric(self, path, metric, extra=None):
        try:
            body = self._get(path, {"metric": metric, **(extra or {})})
            data = body.get("data") or []
            return self._value(data[0]) if data else None
        except InstagramError as e:
            log.warning("Metrik %s nicht abrufbar: %s", metric, e)
            return None

    def media_insights(self, media_id, reel=False):
        """Ein Sammelabruf (metric=a,b,...); fehlt eine Metrik oder scheitert der Aufruf: Einzelabruf je Metrik.
        reel=True fragt zusätzlich REEL_METRICS ab."""
        metriken = MEDIA_METRICS + (REEL_METRICS if reel else [])
        out = {m: None for m in metriken}
        try:
            body = self._get(f"{media_id}/insights", {"metric": ",".join(metriken)})
            for item in body.get("data") or []:
                if item.get("name") in out:
                    out[item["name"]] = self._value(item)
        except InstagramError as e:
            log.warning("Sammelabruf Insights fehlgeschlagen, Einzelabrufe: %s", e)
        for m in metriken:
            if out[m] is None:
                out[m] = self._metric(f"{media_id}/insights", m)
        typ = "reel" if reel else "feed"
        for m in ZUSATZ_METRIKEN:
            out[m] = self._zusatz_metrik(media_id, typ, m)
        return out

    def _zusatz_metrik(self, media_id, typ, metrik):
        """Eigener Abruf je Zusatzmetrik. Scheitert er (egal mit welchem Code), ist der Wert None und die Basiswerte bleiben.
        Ablehnung -> für diesen Medientyp nicht erneut fragen; Auth-/Sperrcode oder Rate-Limit (u. a. 4, 10, 200, 368) ->
        im ganzen Lauf keine Zusatzabfragen mehr; Netz/5xx -> None ohne Merker."""
        if self._zusatz_aus or (typ, metrik) in self._abgelehnt:
            return None
        try:
            body = self._get(f"{media_id}/insights", {"metric": metrik})
        except InstagramError as e:
            if e.status in (401, 403) or e.code in AUTH_SPERR_CODES or e.code in RETRY_CODES:
                self._zusatz_aus = True
                log.warning("Zusatzmetrik %s abgelehnt (Code %s): keine weiteren Zusatzabfragen in diesem Lauf", metrik, e.code)
                return None
            if e.status is None or e.status >= 500 or e.status == 429:
                log.warning("Zusatzmetrik %s nicht abrufbar: %s", metrik, e)
                return None
            self._abgelehnt.add((typ, metrik))
            log.warning("Zusatzmetrik %s für %s abgelehnt: %s", metrik, typ, e)
            return None
        data = body.get("data") or []
        return self._value(data[0]) if data else None

    def media_skip_rate(self, media_id):
        """reels_skip_rate als eigener Abruf (Reels). None bei Fehler; das Log nennt weder URL noch Token."""
        if self._zusatz_aus:
            return None
        try:
            data = self._get(f"{media_id}/insights", {"metric": "reels_skip_rate"}).get("data") or []
        except InstagramError as e:
            log.warning("Skip-Rate nicht abrufbar (HTTP %s, Code %s)", e.status, e.code)
            return None
        return self._value(data[0]) if data else None

    def media_permalink(self, media_id):
        """Permalink des Mediums oder None bei Fehler (Auth-/Sperrcodes werden neu ausgelöst)."""
        try:
            return self._get(media_id, {"fields": "permalink"}).get("permalink")
        except InstagramError as e:
            if e.status in (401, 403) or e.code in AUTH_SPERR_CODES or e.code in RETRY_CODES:
                raise
            log.warning("Permalink nicht abrufbar: %s", e)
            return None

    def account_insights(self):
        out = {}
        try:
            info = self._get(f"{self.user_id}", {"fields": "followers_count,media_count"})
            out.update({k: info.get(k) for k in ("followers_count", "media_count")})
        except InstagramError as e:
            log.warning("Kontodaten nicht abrufbar: %s", e)
        out["follower_count_delta"] = self._metric(f"{self.user_id}/insights", "follower_count", {"period": "day"})
        for m in ACCOUNT_METRICS_TOTAL:
            out[m] = self._metric(f"{self.user_id}/insights", m, {"period": "day", "metric_type": "total_value"})
        return out

    def business_discovery(self, username, limit=25):
        """Versuch: Mit Instagram Login evtl. nicht verfügbar. Fehler -> None.
        Bild-URLs (media_url, thumbnail_url, children) sind kurzlebig; scheitert der Abruf mit children,
        einmal ohne children wiederholen (lesend); bei limit > 25 zuletzt noch mit 25."""
        if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username or ""):
            log.warning("Business Discovery: ungültiger Handle")
            return None
        limit = max(1, min(int(limit), 50))
        basis = "caption,like_count,comments_count,timestamp,media_type,media_product_type,permalink,media_url,thumbnail_url"
        versuche = [(",children{media_url,media_type}", limit), ("", limit)] + ([("", 25)] if limit > 25 else [])
        for kinder, n in versuche:
            fields = ("business_discovery.username(%s){username,followers_count,media_count,media.limit(%d){%s%s}}"
                      % (username, n, basis, kinder))
            try:
                return self._get(self.user_id, {"fields": fields}).get("business_discovery")
            except InstagramError as e:
                if e.code in RETRY_CODES:
                    raise  # App-Limit: weitere Varianten und Konten scheitern genauso
                log.warning("Business Discovery für %s fehlgeschlagen%s: %s", username,
                            " (Wiederholung ohne children)" if kinder else "", e)
        return None

    def business_discovery_weiter(self, username, after, limit=50):
        """Nächste Medien-Seite (lesend) nach Cursor `after` aus media.paging.cursors.after. Fehler -> None."""
        if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username or "") or not re.fullmatch(r"[A-Za-z0-9_=-]{1,400}", after or ""):
            return None
        basis = "caption,like_count,comments_count,timestamp,media_type,media_product_type,permalink,media_url,thumbnail_url"
        fields = ("business_discovery.username(%s){media.after(%s).limit(%d){%s}}"
                  % (username, after, max(1, min(int(limit), 50)), basis))
        try:
            return ((self._get(self.user_id, {"fields": fields}).get("business_discovery") or {}).get("media"))
        except InstagramError as e:
            if e.code in RETRY_CODES:
                raise
            log.warning("Business Discovery Folgeseite für %s fehlgeschlagen: %s", username, e)
            return None

    def hashtag_top(self, tag, limit=50):
        """Top-Medien eines Hashtags (lesend; Meta: höchstens 30 verschiedene Hashtags je 7 Tage).
        Fehler wirft InstagramError (z. B. code 10 = Recht fehlt), damit der Aufrufer abbrechen kann."""
        if not re.fullmatch(r"[A-Za-z0-9_]{1,60}", tag or ""):
            raise ValueError("ungültiger Hashtag")
        such = self._get("ig_hashtag_search", {"user_id": self.user_id, "q": tag}).get("data") or []
        if not such:
            return []
        body = self._get(f"{such[0]['id']}/top_media", {
            "user_id": self.user_id, "limit": max(1, min(int(limit), 50)),
            "fields": "id,caption,like_count,comments_count,timestamp,media_type,permalink,media_url"})
        return body.get("data") or []

    # --- Kommentare (Recht instagram_manage_comments) ---
    def kommentare(self, media_id):
        """Kommentare eines Mediums (erste Seite, neueste zuerst)."""
        body = self._get(f"{media_id}/comments", {"fields": "id,text,username,timestamp,replies{id,username}",
                                                   "limit": 50})
        return body.get("data") or []

    def antworte(self, comment_id, text):
        """Antwort auf einen Kommentar; gibt die ID der Antwort zurück. Keine Wiederholung (sonst evtl. doppelt):
        bei Timeout/5xx/429/Rate-Limit AntwortUnklar."""
        try:
            return self._request("POST", f"{self._base}/{comment_id}/replies", data={"message": text}, retry=False)["id"]
        except InstagramError as e:
            if e.status is None or e.status >= 500 or e.status == 429 or e.code in RETRY_CODES:
                raise AntwortUnklar(f"unklar: Antwort auf {comment_id}: {e}") from e
            raise

    @staticmethod
    def recht_fehlt(e):
        """Graph-Fehlercode 10 oder 200-299, sonst "permission" im Text: Berechtigung fehlt. Code 100 nie: Meta nennt dort für
        ein gelöschtes oder unsichtbares Objekt auch "missing permissions"; das ist kein Rechtefehler."""
        if not isinstance(e, InstagramError) or e.code == 100:
            return False
        return e.code == 10 or (isinstance(e.code, int) and 200 <= e.code <= 299) or "permission" in str(e).lower()

    @staticmethod
    def objekt_weg(e):
        """Code 100 (Objekt gelöscht, unsichtbar oder nicht lesbar): nur dieses Medium überspringen."""
        return isinstance(e, InstagramError) and e.code == 100

    # --- Token ---
    def refresh_token(self):
        if not self.ig_token:
            raise InstagramError("Systemnutzer-Token läuft nicht ab, keine Erneuerung nötig")
        body = self._request("GET", f"{HOST_IG}/refresh_access_token", params={"grant_type": "ig_refresh_token"})
        self._token = body["access_token"]
        return body["access_token"], body.get("expires_in")

    def me(self):
        if self.ig_token:
            return self._get("me", {"fields": "user_id,username,account_type"})
        return self._get(self.user_id, {"fields": "id,username"})
