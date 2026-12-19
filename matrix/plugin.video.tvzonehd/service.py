# -*- coding: utf-8 -*-
"""Local HLS proxy for Kodi's TVZoneHD add-on."""

import re
import json
import os
import threading
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, HTTPCookieProcessor, Request, build_opener

import xbmc

from resources.lib.tvz_cloak import unmask_playlist, unmask_segment, unmask_url

HOST = "127.0.0.1"
PORT = 17893
WORKER_HOST = "akamaisqli.app"
SITE_HOSTS = ("www.tvzonehd.com", "tvzonehd.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/151.0.0.0 Safari/537.36"
)


def _allowed_upstream(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname == WORKER_HOST


def _with_cloak_flag(url):
    parsed = urlparse(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if not any(key == "c" and value == "1" for key, value in query):
        query.append(("c", "1"))
    return parsed._replace(query=urlencode(query)).geturl()


class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed_upstream(newurl):
            raise HTTPError(newurl, code, "Redirect outside TVZoneHD stream host", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


UPSTREAM = build_opener(SameHostRedirect())


def _resolve_channel(page_url):
    parsed = urlparse(page_url)
    if parsed.scheme != "https" or parsed.hostname not in SITE_HOSTS:
        raise ValueError("Invalid TVZoneHD channel page")

    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    page_request = Request(page_url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ro-RO,ro;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://www.tvzonehd.com/",
    })
    with opener.open(page_request, timeout=20) as response:
        page_html = response.read().decode(
            response.headers.get_content_charset() or "utf-8", "replace"
        )
        final_page = response.geturl()

    slug_match = re.search(r"\bvar\s+_slug\s*=\s*['\"]([^'\"]+)['\"]", page_html, re.I)
    token_match = re.search(r"\b_pageToken\s*=\s*['\"]([^'\"]+)['\"]", page_html, re.I)
    if not slug_match or not token_match:
        raise ValueError("TVZoneHD page has no player token")

    body = urlencode({
        "s": slug_match.group(1),
        "pt": token_match.group(1),
    }).encode("utf-8")
    api_request = Request(
        "https://www.tvzonehd.com/api/epg-state",
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Accept-Language": "ro-RO,ro;q=0.9,en-US;q=0.8,en;q=0.7",
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://www.tvzonehd.com",
            "Referer": final_page,
        },
        method="POST",
    )
    with opener.open(api_request, timeout=20) as response:
        payload = response.read().decode(
            response.headers.get_content_charset() or "utf-8", "replace"
        )
    upstream = unmask_url(json.loads(payload))
    if not _allowed_upstream(upstream):
        raise ValueError("TVZoneHD returned no usable stream URL")
    return upstream, final_page


def _local_resource(url, referer, suffix=None):
    if suffix is None:
        suffix = os.path.splitext(urlparse(url).path)[1].lower()
    allowed_suffixes = {
        ".m3u8", ".m3u", ".ts", ".m4s", ".mp4", ".aac", ".mp3",
        ".key", ".vtt", ".webvtt", ".cmfv", ".cmfa"
    }
    if suffix not in allowed_suffixes:
        suffix = ".ts"
    url = _with_cloak_flag(url)
    return "/resource{}?".format(suffix) + urlencode({"u": url, "r": referer})


def _rewrite_playlist(text, source_url, referer):
    lines = []
    next_line_is_variant = False
    for line in text.splitlines():
        if line.startswith("#"):
            is_variant_tag = line.startswith(("#EXT-X-STREAM-INF", "#EXT-X-I-FRAME-STREAM-INF"))
            if "URI=" in line.upper():
                force_suffix = None
                if line.startswith(("#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-RENDITION-REPORT")):
                    force_suffix = ".m3u8"
                elif line.startswith("#EXT-X-KEY"):
                    force_suffix = ".key"
                elif line.startswith("#EXT-X-MAP"):
                    force_suffix = ".mp4"

                def rewrite_attr(match):
                    old = match.group(3).strip()
                    target = urljoin(source_url, old)
                    local = _local_resource(target, referer, force_suffix)
                    return match.group(1) + match.group(2) + local + match.group(2)

                line = re.sub(r'(URI\s*=\s*)(["\']?)([^"\',]+)\2',
                              rewrite_attr, line, flags=re.I)
            if is_variant_tag and not line.startswith("#EXT-X-I-FRAME-STREAM-INF"):
                next_line_is_variant = True
        elif line.strip():
            suffix = ".m3u8" if next_line_is_variant else None
            line = _local_resource(urljoin(source_url, line.strip()), referer, suffix)
            next_line_is_variant = False
        lines.append(line)
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # Upstream URLs contain temporary session tokens; never write request paths to Kodi's log.
        xbmc.log("TVZoneHD proxy request completed", xbmc.LOGDEBUG)

    def _send(self, status, body=b"", content_type="text/plain; charset=utf-8", head=False):
        if status >= 400:
            xbmc.log(
                "[TVZoneHD] local proxy {} returned HTTP {} ({} bytes)".format(
                    urlparse(self.path).path, status, len(body)
                ),
                xbmc.LOGWARNING,
            )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if not head and body:
            self.wfile.write(body)

    def do_HEAD(self):
        self._route(head=True)

    def do_GET(self):
        self._route(head=False)

    def _route(self, head=False):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, b"ok", head=head)
            return

        params = parse_qs(parsed.query)
        is_channel = parsed.path == "/channel"
        is_playlist = parsed.path == "/playlist"
        is_resource = bool(re.fullmatch(r"/resource(?:\.[A-Za-z0-9]+)?", parsed.path))
        if is_channel:
            page_url = params.get("page", [""])[0]
            try:
                upstream, referer = _resolve_channel(page_url)
            except Exception:
                xbmc.log("TVZoneHD could not resolve the PVR channel", xbmc.LOGWARNING)
                self._send(502, b"Could not resolve TVZoneHD channel", head=head)
                return
        elif is_playlist:
            upstream = params.get("u", [""])[0]
            referer = params.get("r", [""])[0]
        elif is_resource:
            upstream = params.get("u", [""])[0]
            referer = params.get("r", [""])[0]
        else:
            self._send(404, b"Not found", head=head)
            return

        if not _allowed_upstream(upstream):
            self._send(400, b"Invalid TVZoneHD stream URL", head=head)
            return
        upstream = _with_cloak_flag(upstream)
        if urlparse(referer).hostname not in ("www.tvzonehd.com", "tvzonehd.com"):
            self._send(400, b"Invalid channel page", head=head)
            return

        request = Request(upstream, headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Referer": referer,
            "Origin": "https://www.tvzonehd.com",
            "Cache-Control": "no-cache",
        })
        try:
            with UPSTREAM.open(request, timeout=25) as response:
                final_url = response.geturl()
                if not _allowed_upstream(final_url):
                    self._send(502, b"Stream redirected outside TVZoneHD host", head=head)
                    return
                raw = response.read()
                content_type = response.headers.get("Content-Type", "")
                micro_cache = response.headers.get("X-Micro-Cache", "")
        except HTTPError as exc:
            xbmc.log(
                "[TVZoneHD] upstream returned HTTP {} for local {}".format(
                    exc.code, parsed.path
                ),
                xbmc.LOGWARNING,
            )
            self._send(502, ("TVZoneHD stream returned HTTP {}".format(exc.code)).encode(), head=head)
            return
        except (URLError, OSError, TimeoutError) as exc:
            xbmc.log(
                "[TVZoneHD] upstream request failed for local {}: {}".format(
                    parsed.path, type(exc).__name__
                ),
                xbmc.LOGWARNING,
            )
            self._send(502, b"Could not reach the TVZoneHD stream", head=head)
            return

        try:
            text = unmask_playlist(raw.decode("utf-8-sig", "replace"))
            if "#EXTM3U" in text[:128]:
                output = _rewrite_playlist(text, final_url, referer).encode("utf-8")
                xbmc.log(
                    "[TVZoneHD] local {} received HLS playlist ({} bytes)".format(
                        parsed.path, len(output)
                    ),
                    xbmc.LOGINFO,
                )
                self._send(200, output, "application/vnd.apple.mpegurl", head=head)
                return
        except Exception:
            xbmc.log("[TVZoneHD] playlist decode failed for local {}".format(parsed.path), xbmc.LOGWARNING)
            if is_playlist or is_channel:
                self._send(502, b"Could not decode the TVZoneHD playlist", head=head)
                return

        if is_playlist or is_channel:
            self._send(502, b"The TVZoneHD response is not an HLS playlist", head=head)
            return

        if "application/octet-stream" in content_type.lower() or micro_cache:
            raw = unmask_segment(raw, final_url, micro_cache)
        self._send(200, raw, content_type or "application/octet-stream", head=head)


def main():
    server = None
    thread = None
    monitor = xbmc.Monitor()
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
        server.daemon_threads = True
        xbmc.log("TVZoneHD local HLS proxy listening on {}:{}".format(HOST, PORT), xbmc.LOGINFO)
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.5},
            name="TVZoneHD-HLS-Proxy",
            daemon=True,
        )
        thread.start()
        while not monitor.abortRequested():
            if monitor.waitForAbort(1):
                break
    except Exception as exc:
        xbmc.log("TVZoneHD local proxy could not start: {}".format(exc), xbmc.LOGERROR)
    finally:
        if server is not None and thread is not None and thread.is_alive():
            server.shutdown()
        if server is not None:
            server.server_close()
        if thread is not None:
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
