import os
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import _settings
from app.web import WEB


class WebTests(TestCase):
    def test_public_shell_and_private_sources(self):
        client = TestClient(app)
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        for path in ("app.js", "api.js", "views.js", "voice.js", "styles.css", "assets/genie.webp"):
            self.assertEqual(client.get("/static/" + path).status_code, 200)
        self.assertEqual(WEB.name, "frontend")
        for path in ("app/main.py", "backend/app/main.py", ".env", "render.yaml", "requirements.txt"):
            self.assertEqual(client.get("/static/" + path).status_code, 404)
        self.assertEqual(client.get("/api/orders").status_code, 401)
        self.assertEqual(client.get("/api/restaurants/picks").status_code, 401)

    def test_render_origin_is_explicit(self):
        with patch.dict(os.environ, RENDER_EXTERNAL_HOSTNAME="twiggy-test.onrender.com"):
            config = _settings()
            self.assertIn("twiggy-test.onrender.com", config.allowed_hosts)
            self.assertIn("https://twiggy-test.onrender.com", config.allowed_origins)
            self.assertNotIn("https://untrusted.onrender.com", config.allowed_origins)
