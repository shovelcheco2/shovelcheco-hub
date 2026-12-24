import asyncio
import io
import json
import tarfile

import gi
import pytest

gi.require_version("Pango", "1.0")
from gi.events import GLibEventLoopPolicy  # noqa: E402
from gi.repository import Pango  # noqa: E402

from shovelcheco_hub import core  # noqa: E402
from shovelcheco_hub.catalog import APPS, Kind, extension  # noqa: E402
from shovelcheco_hub.core import InstallError, Status  # noqa: E402

NEXO = next(a for a in APPS if a.repo == "nexo")
UNVEIL = next(a for a in APPS if a.repo == "unveil")
MOSAICO = next(a for a in APPS if a.repo == "mosaico")
CORNER = next(a for a in APPS if a.repo == "show-desktop-corner")


def run(coro):
    loop = GLibEventLoopPolicy().new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def tarball(files: dict[str, str], top: str = "app-1.0.0") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}" if top else name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def put(base, relative, text):
    path = base / relative
    path.parent.mkdir(parents=True)
    path.write_text(text)


def test_python_versions(tmp_path):
    put(tmp_path, NEXO.marker, '"""x"""\nAPP_ID = "a"\n__version__ = "0.6.1"\n')
    put(tmp_path, UNVEIL.marker, 'NAME = "Unveil"\nVERSION = "0.3.1"\n')
    assert core.installed_version(NEXO, tmp_path, {}) == "0.6.1"
    assert core.installed_version(UNVEIL, tmp_path, {}) == "0.3.1"


def test_duplex_version_comes_from_the_install_not_the_record(tmp_path):
    duplex = next(a for a in APPS if a.repo == "duplex")
    data = tmp_path / "share"
    data.mkdir()
    assert core.installed_version(duplex, data, {"duplex": "0.8.0"}) is None
    put(tmp_path, "lib/duplex/duplex_ui/__main__.py", 'VERSION = "0.9.0"\n')
    assert core.installed_version(duplex, data, {"duplex": "0.8.0"}) == "0.9.0"


def test_extension_version(tmp_path):
    put(tmp_path, CORNER.marker, json.dumps({"uuid": "x", "version-name": "1.0.0"}))
    assert CORNER.marker == "gnome-shell/extensions/show-desktop-corner@shovelcheco2.github.io/metadata.json"
    assert core.installed_version(CORNER, tmp_path, {}) == "1.0.0"


def test_missing_and_unknown(tmp_path):
    assert core.installed_version(MOSAICO, tmp_path, {"mosaico": "1.0.0"}) is None
    put(tmp_path, MOSAICO.marker, "print()")
    assert core.installed_version(MOSAICO, tmp_path, {}) == core.UNKNOWN_VERSION
    assert core.installed_version(MOSAICO, tmp_path, {"mosaico": "1.0.0"}) == "1.0.0"


def test_broken_metadata_falls_back_to_record(tmp_path):
    put(tmp_path, CORNER.marker, "{")
    assert core.installed_version(CORNER, tmp_path, {"show-desktop-corner": "1.0.0"}) == "1.0.0"


@pytest.mark.parametrize(("installed", "latest", "expected"), [
    (None, "v1.0.0", Status.MISSING),
    (None, None, Status.MISSING),
    ("0.6.1", "v0.6.1", Status.CURRENT),
    ("0.6.1", "v0.7.0", Status.OUTDATED),
    ("0.10.0", "v0.9.9", Status.CURRENT),
    ("1.0", "v1.0.1", Status.OUTDATED),
    ("", "v1.0.0", Status.UNKNOWN),
    ("", None, Status.UNKNOWN),
    ("0.6.1", None, Status.CURRENT),
    ("dev", "v1.0.0", Status.UNKNOWN),
])
def test_status(installed, latest, expected):
    assert core.status(installed, latest) is expected


def test_records_round_trip(tmp_path):
    path = tmp_path / "estado" / "instalados.json"
    assert core.read_records(path) == {}
    core.write_record("mosaico", "1.0.0", path)
    core.write_record("nexo", "0.6.1", path)
    core.write_record("nexo", None, path)
    assert core.read_records(path) == {"mosaico": "1.0.0"}
    path.write_text("[1, 2]")
    assert core.read_records(path) == {}


APP = APPS[0]
BASE = f"https://github.com/shovelcheco2/{APP.repo}/releases/tag/"


def test_tag_from_location():
    assert core.tag_from_location(BASE + "v1.2.3", APP) == "v1.2.3"


@pytest.mark.parametrize("location", [
    BASE + "v1.0;rm -rf", BASE + "../main", BASE + "1.0.0", BASE, None, "",
    "https://github.com/outro/nexo/releases/tag/v1.0.0",
    f"https://github.com/shovelcheco2/{APP.repo}/releases",
])
def test_bad_locations_are_refused(location):
    with pytest.raises(InstallError):
        core.tag_from_location(location, APP)


def test_urls_stay_inside_the_owner():
    assert core.tarball_url(NEXO, "v0.6.1") == "https://github.com/shovelcheco2/nexo/archive/refs/tags/v0.6.1.tar.gz"
    with pytest.raises(InstallError):
        core.tarball_url(NEXO, "main")


def test_extract_finds_the_script(tmp_path):
    script = core.extract(tarball({"instalar.sh": "echo oi", "a/b.txt": "x"}), tmp_path)
    assert script == tmp_path / "app-1.0.0" / "instalar.sh"


def test_extract_refuses_path_traversal(tmp_path):
    with pytest.raises(InstallError):
        core.extract(tarball({"../fora.sh": "x", "app/instalar.sh": "x"}, top=""), tmp_path / "dentro")
    assert not (tmp_path / "fora.sh").exists()


def test_extract_needs_a_script(tmp_path):
    with pytest.raises(InstallError):
        core.extract(tarball({"README.md": "x"}), tmp_path)
    with pytest.raises(InstallError):
        core.extract(b"nao e tar", tmp_path)


def test_apply_runs_script_with_arguments(tmp_path):
    out = tmp_path / "args"
    script = f'#!/bin/bash\nprintf "%s|" "$@" > "{out}"\necho\necho "App instalado."\necho segunda linha\n'
    message = run(core.apply(tarball({"instalar.sh": script}), ["--remover"]))
    assert message == "App instalado."
    assert out.read_text() == "--remover|"


def test_apply_reports_script_errors(tmp_path):
    script = 'echo "Faltam dependências: instale com:" >&2\necho "  sudo apt install x" >&2\nexit 1\n'
    with pytest.raises(InstallError, match="sudo apt install x"):
        run(core.apply(tarball({"instalar.sh": script}), []))


def test_apply_times_out(monkeypatch):
    monkeypatch.setattr(core, "SCRIPT_TIMEOUT_S", 0.3)
    with pytest.raises(InstallError, match="demorou"):
        run(core.apply(tarball({"instalar.sh": "sleep 5"}), []))


def test_catalog_is_consistent():
    repos = [a.repo for a in APPS]
    assert len(repos) == len(set(repos))
    for app in APPS:
        assert app.icon.is_file(), app.repo
        assert app.scripted == (app.marker is not None), app.repo
        assert app.kind is not Kind.PACKAGE or (app.package and app.asset and app.url), app.repo
        assert app.kind is not Kind.PHONE or app.asset, app.repo
        assert app.page == f"https://github.com/shovelcheco2/{app.repo}"
        assert app.asset in (None, ".apk", "_amd64.deb"), app.repo
        assert app.screenshot_url("docs/a.png") == \
            f"https://raw.githubusercontent.com/shovelcheco2/{app.repo}/main/docs/a.png"
    assert extension("x", "X", "y", "d", ()).marker.startswith("gnome-shell/extensions/x@")


def test_pick_asset_by_type():
    lume = next(a for a in APPS if a.repo == "lume")
    noteplain = next(a for a in APPS if a.repo == "noteplain")
    base = "/shovelcheco2/noteplain/releases/download/v0.2.1/"
    html = "".join(f'<a href="{base}{name}">' for name in
                   ("NotePlain-0.2.1-1.x86_64.rpm", "NotePlain_0.2.1_amd64.AppImage", "NotePlain_0.2.1_amd64.deb"))
    assert core.pick_asset(html, noteplain, "v0.2.1") == f"https://github.com{base}NotePlain_0.2.1_amd64.deb"
    apk = '<a href="/shovelcheco2/lume/releases/download/v1.2.0/qualquer-nome.apk">'
    assert core.pick_asset(apk, lume, "v1.2.0").endswith("/v1.2.0/qualquer-nome.apk")
    with pytest.raises(InstallError, match="não tem"):
        core.pick_asset(html, lume, "v1.2.0")
    with pytest.raises(InstallError, match="mais de um"):
        core.pick_asset(apk + apk.replace("qualquer", "outro"), lume, "v1.2.0")
    with pytest.raises(InstallError):
        core.pick_asset(apk.replace("shovelcheco2/lume", "outro/lume"), lume, "v1.2.0")


README = """# App

[![Versão](https://img.shields.io/x)](https://github.com/x)
[English](README.en.md)

Busca rápida para o GNOME, com
`atalho` e [NotePlain](https://x) <juntos>.

Segundo parágrafo.

<p align="center"><b>HTML fica de fora</b></p>
<!-- Captura: ainda não há. -->
![Janela](docs/janela.png)
![Outra](docs/outra.png)

- Calculadora: `1 + 1`
- **Forte** e fraco

| A | B |
| --- | --- |
| ![x](docs/x.png) | ![y](docs/y.png) |

## Instalação

Texto que não entra.
- Nem este item
"""


def test_readme_intro():
    readme = core.readme_intro(README.replace("\n", "\r\n"))
    assert readme.description == ('Busca rápida para o GNOME, com <span font_family="monospace" size="90%">atalho'
                                  '</span> e NotePlain &lt;juntos&gt;.\n\nSegundo parágrafo.')
    assert readme.features == ('Calculadora: <span font_family="monospace" size="90%">1 + 1</span>',
                               "<b>Forte</b> e fraco")
    assert readme.screenshot == "docs/janela.png"
    for markup in (readme.description, *readme.features):
        assert Pango.parse_markup(markup, -1, "\0")[0]


def test_readme_outside_the_model():
    assert core.readme_intro("# Retomada\n\n![Sair](docs/sair.png)\n\n## Como funciona\n\nTexto") == \
        core.Readme("", (), "docs/sair.png")
    assert core.readme_intro("# X\n![a](../fora.png)\n![b](/raiz.png)\n![c](https://x/y.png)").screenshot == ""


def test_package_version_reads_dpkg(monkeypatch):
    noteplain = next(a for a in APPS if a.repo == "noteplain")
    if core.GLib.find_program_in_path("dpkg-query"):
        assert core.package_version("pacote-que-nao-existe-xyz") is None
    monkeypatch.setattr(core, "package_version", lambda name: "0.2.1" if name == "note-plain" else None)
    assert core.installed_version(noteplain) == "0.2.1"
    assert core.installed_version(next(a for a in APPS if a.repo == "lume")) is None


def test_format_date():
    assert core.format_date("2026-12-18T18:36:51Z") == "18 de dez. de 2026"
    assert core.format_date("2026-05-01") == "1 de maio de 2026"
    assert core.format_date("") == ""
    assert core.format_date("2026-13-01") == ""


def test_notes_keep_portuguese_and_escape():
    body = ("## Novidades\r\n\r\n- **Ícone novo.** Usa `<b>` & [link](https://x)\n\n"
            "Texto <i>solto</i>.\n\n---\n\n## What's new\n- English")
    blocks = core.notes_blocks(body)
    assert [b.kind for b in blocks] == ["heading", "item", "text"]
    assert blocks[0].markup == "Novidades"
    assert blocks[1].markup.startswith("<b>Ícone novo.</b> Usa <span")
    assert "&lt;b&gt;</span> &amp; link" in blocks[1].markup
    assert blocks[2].markup == "Texto &lt;i&gt;solto&lt;/i&gt;."
    for block in blocks:
        assert Pango.parse_markup(block.markup, -1, "\0")[0]


def test_release_from_json():
    data = json.dumps({"tag_name": "v0.6.1", "published_at": "2026-12-18T18:36:51Z",
                       "body": "## Correções\n- Uma"}).encode()
    release = core.release_from_json(data)
    assert release == core.Release("v0.6.1", "18 de dez. de 2026",
                                   (core.Block("heading", "Correções"), core.Block("item", "Uma")))


@pytest.mark.parametrize("data", [b"nada", b"{}", b'{"tag_name": "../x"}', b'[]'])
def test_bad_release_json(data):
    with pytest.raises(InstallError):
        core.release_from_json(data)


def test_hub_confere_a_propria_release():
    from shovelcheco_hub import VERSION
    from shovelcheco_hub.catalog import APPS, HUB

    assert HUB not in APPS
    assert core.release_url(HUB) == "https://github.com/shovelcheco2/shovelcheco-hub/releases/latest"
    assert core.tarball_url(HUB, "v9.0.0").endswith("/shovelcheco-hub/archive/refs/tags/v9.0.0.tar.gz")
    assert core.status(VERSION, "v9.0.0") is core.Status.OUTDATED
    assert core.status(VERSION, f"v{VERSION}") is not core.Status.OUTDATED


def test_atalho_ausente_nao_derruba():
    assert core.desktop_info("io.github.shovelcheco2.NaoExiste.desktop") is None
