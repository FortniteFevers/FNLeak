"""Local dashboard for FNLeak V2."""
from contextlib import ExitStack
import json
import logging
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from backend import ROOT, creator, epic, epic_changes, explore, monitors, weapon_workbench
from backend.cosmetics import service as cosmetics
from backend.dashboard.service import SOURCES, cover, covers

from backend.rendering.exports import save_merge, share_merge
from backend.shop import service as shop
from backend.maps import service as maps

DIST = ROOT / "dist"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(DIST))

    def end_headers(self):
        if urlsplit(self.path).path in ("/", "/index.html"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_POST(self):
        if self.headers.get("Origin") != url or self.headers.get("X-FNLeak") != "dashboard":
            return self.send_error(403)
        if self.path in ("/api/player-stats", "/api/explore/tournament-card", "/api/explore/mode-folder") or self.path.startswith(("/api/monitors/", "/api/epic/", "/api/weapons/")):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4096:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(size))
                action = self.path.rsplit("/", 1)[-1]
                if self.path == "/api/player-stats":
                    result = explore.stats(data)
                elif action == "tournament-card":
                    result = explore.tournament_card(data["region"], data["session"])
                elif action == "mode-folder":
                    folder = ROOT / explore.game_modes.IMAGE_DIR
                    folder.mkdir(parents=True, exist_ok=True)
                    shop.open_path(folder)
                    result = {}
                elif self.path.startswith("/api/monitors/"):
                    result = monitors.command(action, data)
                elif self.path.startswith("/api/weapons/"):
                    command = {"card": weapon_workbench.make_card, "simulate": weapon_workbench.simulate,
                               "loadout": weapon_workbench.loadout, "export": weapon_workbench.export}.get(action)
                    if not command:
                        return self.send_error(404)
                    result = command(data)
                else:
                    result = epic.command(action, data)
                return self.reply(json.dumps(result).encode())
            except ValueError as exc:
                payload = json.dumps({"error": str(exc)}).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            except Exception:
                logging.warning("Request failed: %s", self.path)
                return self.send_error(502)
        if self.path.startswith("/api/shop/") or self.path in ("/api/merger/save", "/api/merger/compose", "/api/merger/post", "/api/maps/save"):
            try:
                size = int(self.headers.get("Content-Length", 0))
                merger = self.path.endswith("/save")
                limit = 32_000_000 if merger else 6_700_000 if self.path == "/api/merger/post" else 4096
                if not 0 < size <= limit:
                    return self.send_error(413)
                body = self.rfile.read(size)
                if merger:
                    result = save_merge(body, map_image=self.path == "/api/maps/save")
                elif self.path.startswith("/api/merger/"):
                    result = share_merge(self.path.rsplit("/", 1)[-1], json.loads(body))
                else:
                    result = shop.command(self.path[10:], json.loads(body))
                return self.reply(json.dumps(result).encode())
            except (ValueError, KeyError, TypeError) as exc:
                content = json.dumps({"error": str(exc)}).encode()
                self.send_response(400)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception:
                logging.exception("Shop or merger request failed")
                return self.send_error(502)
        if self.path.startswith("/api/cards/"):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4000000:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(size))
                result = cosmetics.command(self.path[11:], data)
                return self.reply(json.dumps(result).encode())
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            except Exception:
                logging.exception("Cosmetic command failed")
                return self.send_error(500)
        if self.path != "/api/clear-images":
            return self.send_error(404)
        cover.cache_clear()
        cosmetics.cosmetic_tiles.thumbnail.cache_clear()
        cosmetics.image_gen._icon_cache.clear()
        self.send_response(204)
        self.end_headers()

    def reply(self, content, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "private, max-age=900" if mime.startswith("image/") else "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/api/merger/share":
            return self.reply(json.dumps({"canPost": cosmetics.twitter.ready}).encode())
        if self.path.startswith(("/api/explore/", "/api/epic/", "/api/monitors/", "/api/weapons/")):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            region = query.get("region", ["NAC"])[0]
            session = query.get("session", [""])[0]
            if url.path == "/api/explore/mode-art":
                try:
                    return self.reply(explore.mode_art(query.get("name", [""])[0]), "image/jpeg")
                except (KeyError, OSError):
                    return self.send_error(404)
            routes = {"/api/explore/playlists": explore.playlists,
                      "/api/explore/weapons": explore.weapons,
                      "/api/explore/modes": lambda: explore.game_modes.MODES,
                      "/api/explore/mode-stats": lambda: explore.mode_stats(query.get("code", [""])[0]),
                      "/api/explore/mode-island": lambda: explore.mode_island(query.get("code", [""])[0]),
                      "/api/explore/tournaments": lambda: explore.tournaments(region),
                      "/api/explore/leaderboard": lambda: explore.leaderboard(region, session, query.get("window", [""])[0]),
                      "/api/explore/tournament-rewards": lambda: explore.tournament_rewards(region, session),
                      "/api/epic/state": epic.state, "/api/epic/public": epic.public,
                      "/api/epic/changes": epic_changes.snapshot,
                      "/api/weapons/options": weapon_workbench.options,
                      "/api/weapons/catalog": lambda: weapon_workbench.build(
                          query.get("scope", ["battle-royale"])[0], query.get("all") == ["1"]),
                      "/api/monitors/state": monitors.snapshot}
            try:
                call = routes.get(url.path)
                if call is None:
                    return self.send_error(404)
                return self.reply(json.dumps(call()).encode())
            except Exception:
                logging.exception("Data unavailable: %s", url.path)
                return self.send_error(502)
        if self.path.startswith("/api/maps/"):
            url = urlsplit(self.path)
            args = parse_qs(url.query)
            try:
                if url.path == "/api/maps/archive":
                    result = maps.archive()
                elif url.path == "/api/maps/view":
                    result = maps.view(args.get("mode", ["Battle Royale"])[0],
                                       args.get("version", [""])[0], args.get("refresh") == ["1"])
                elif url.path.startswith("/api/maps/image/"):
                    return self.reply(maps.image(url.path.rsplit("/", 1)[-1]), "image/webp")
                else:
                    return self.send_error(404)
                return self.reply(json.dumps(result).encode())
            except KeyError:
                return self.send_error(404)
            except Exception:
                logging.exception("Could not load map")
                return self.send_error(502)
        if self.path.startswith("/api/creator/"):
            url = urlsplit(self.path)
            lookup = {"/api/creator/code": creator.creator, "/api/creator/island": creator.island}.get(url.path)
            if not lookup:
                return self.send_error(404)
            try:
                result = lookup(parse_qs(url.query).get("q", [""])[0])
            except ValueError:
                return self.send_error(400)
            except Exception:
                logging.exception("Creator lookup failed")
                return self.send_error(502)
            return self.reply(json.dumps(result).encode())
        if self.path == "/api/jobs":
            return self.reply(json.dumps({"cards": cosmetics.job, "shop": shop.job}).encode())
        if self.path.startswith("/api/shop/"):
            action, _, day = self.path[10:].partition("/")
            try:
                if action == "art":
                    return self.reply(shop.tile_art(day), "image/webp")
                if action == "tracks":
                    result = shop.tracks()
                elif action == "wishlist":
                    result = cosmetics.wishlist.load()
                elif action == "archives":
                    result = shop.archives()
                elif action == "job":
                    result = shop.job
                elif action == "view":
                    result = shop.view(day)
                else:
                    return self.send_error(404)
                return self.reply(json.dumps(result).encode())
            except KeyError:
                return self.send_error(404)
            except Exception:
                logging.exception("Shop request failed")
                return self.send_error(502)
        if self.path.startswith("/api/cards/"):
            action, _, key = self.path[11:].partition("/")
            try:
                if action == "source":
                    return self.reply(json.dumps(cosmetics.pool(key)).encode())
                if action == "thumb":
                    return self.reply(cosmetics.thumb(unquote(key)), "image/png")
                if action == "file":
                    file = cosmetics.files[key.partition("?")[0]]
                    return self.reply(file.read_bytes(), {".jpg": "image/jpeg", ".webp": "image/webp"}.get(file.suffix, "image/png"))
                if action == "watchlist":
                    return self.reply(json.dumps(list(cosmetics.wishlist.load())).encode())
                if action == "job":
                    return self.reply(json.dumps(cosmetics.job).encode())
                return self.send_error(404)
            except (KeyError, FileNotFoundError):
                return self.send_error(404)
            except (ConnectionResetError, BrokenPipeError):
                return
            except Exception:
                logging.exception("Cosmetic request failed")
                return self.send_error(502)
        if self.path in covers:
            try:
                kind, image = cover(covers[self.path])
            except Exception:
                return self.send_error(502)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(image)))
            self.end_headers()
            self.wfile.write(image)
            return
        if not self.path.startswith("/api/"):
            return super().do_GET()
        source = SOURCES.get(self.path[5:])
        if not source:
            return self.send_error(404)
        try:
            body = json.dumps(source()).encode()
        except Exception as exc:
            if self.path == "/api/modes":
                logging.warning("Optional modes unavailable: %s", type(exc).__name__)
                self.send_response(503)
                self.end_headers()
                return
            logging.exception("Unable to load %s", self.path)
            return self.send_error(502)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    os.chdir(DIST.parent)
    if not (DIST / "index.html").exists():
        sys.exit("Run npm run build first.")
    browser = "--browser" in sys.argv
    try:
        local = ThreadingHTTPServer(("127.0.0.1", 48761), Handler)
    except OSError:
        local = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    with local as server, ExitStack() as cleanup:
        cleanup.callback(epic.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        print(url, flush=True)
        if browser:
            server.serve_forever()
        else:
            import webview
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                width, height = 1200, 780
                if sys.platform == "darwin":
                    from AppKit import NSScreen
                    screen = NSScreen.mainScreen()
                    if screen:
                        visible = screen.visibleFrame().size
                        width = max(760, min(width, int(visible.width) - 32))
                        height = max(550, min(height, int(visible.height) - 48))
                window = webview.create_window("FNLeak V2", url, width=width, height=height,
                                              min_size=(760, 550), background_color="#141414")
                def show_when_ready():
                    # Activate once WebKit has loaded, after Cocoa finishes initial setup.
                    window.events.loaded.wait(timeout=5)
                    window.show()

                on_start = show_when_ready if sys.platform == "darwin" else None
                webview.start(on_start, debug="--debug" in sys.argv, private_mode=False,
                               storage_path=str(DIST.parent / "cache" / "webview"))
            finally:
                server.shutdown()
