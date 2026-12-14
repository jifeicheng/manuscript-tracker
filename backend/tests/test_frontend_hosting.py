from app import create_app


def test_bundle_assets_and_client_routes_preserve_api_routing(tmp_path):
    dist = tmp_path / "frontend_dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    html = '<div id="app"></div><script src="/assets/index-abc123.js"></script>'
    (dist / "index.html").write_text(html)
    (dist / "favicon.svg").write_text("<svg />")
    (assets / "index-abc123.js").write_text("console.log('from bundle')")
    (tmp_path / "private.txt").write_text("outside frontend bundle")
    app = create_app({"DB_PATH": tmp_path / "tracker.db", "FRONTEND_DIST": dist,
                      "START_SCHEDULER": False, "TESTING": True})
    client = app.test_client()

    for url in ("/", "/login", "/setup", "/settings", "/submissions/42"):
        page = client.get(url)
        assert page.status_code == 200 and page.get_data(as_text=True) == html
        assert page.cache_control.no_cache

    js = client.get("/assets/index-abc123.js")
    assert js.status_code == 200 and b"from bundle" in js.data
    assert js.cache_control.max_age == 31536000 and js.cache_control.immutable
    assert client.get("/favicon.svg").data == b"<svg />"
    for url in ("/assets/absent.js", "/absent.css", "/%2e%2e/private.txt"):
        assert client.get(url).status_code == 404

    assert client.get("/api/setup/status").json == {"initialized": False}
    assert client.get("/api/submissions").status_code == 401
    assert client.get("/api/unknown").status_code == 404
    assert client.get("/api/unknown").is_json
    assert client.get("/api/setup").status_code == 405

    (dist / "index.html").unlink()
    assert client.get("/").status_code == 404
    assert client.get("/api/setup/status").status_code == 200
    app.extensions["sync"].stop()
    app.extensions["db"].engine.dispose()
