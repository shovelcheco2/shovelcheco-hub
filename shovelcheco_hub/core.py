import asyncio
import contextlib
import enum
import io
import json
import os
import re
import shutil
import signal
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup  # noqa: E402

from shovelcheco_hub.catalog import OWNER, App, Kind  # noqa: E402

TAG = re.compile(r"v(\d+(?:\.\d+){0,3})")
UNKNOWN_VERSION = ""
MAX_DOWNLOAD = 64 * 1024 * 1024
SCRIPT_TIMEOUT_S = 300
PACKAGE_TIMEOUT_S = 900
PKEXEC_DECLINED = (126, 127)


class Status(enum.Enum):
    MISSING = "missing"
    CURRENT = "current"
    OUTDATED = "outdated"
    UNKNOWN = "unknown"


class InstallError(Exception):
    pass


class Cancelled(Exception):
    pass


def data_dir() -> Path:
    return Path(GLib.get_user_data_dir())


def records_path() -> Path:
    return Path(GLib.get_user_state_dir()) / "shovelcheco-hub" / "instalados.json"


def read_records(path: Path | None = None) -> dict[str, str]:
    try:
        records = json.loads((path or records_path()).read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in records.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(records, dict) else {}


def write_record(repo: str, version: str | None, path: Path | None = None) -> None:
    path = path or records_path()
    records = read_records(path)
    if version is None:
        records.pop(repo, None)
    else:
        records[repo] = version
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2, sort_keys=True))
    tmp.replace(path)


def installed_version(app: App, data: Path | None = None, records: dict[str, str] | None = None) -> str | None:
    if app.kind is Kind.PACKAGE:
        return package_version(app.package)
    if not app.scripted:
        return None
    marker = (data or data_dir()) / app.marker
    try:
        text = marker.read_text()
    except OSError:
        return None
    if app.kind is Kind.EXTENSION:
        try:
            version = json.loads(text).get("version-name")
        except ValueError:
            version = None
        if isinstance(version, str):
            return version
    elif app.version_key:
        match = re.search(rf'^{re.escape(app.version_key)}\s*=\s*"([^"]+)"', text, re.M)
        if match:
            return match.group(1)
    return (records if records is not None else read_records()).get(app.repo, UNKNOWN_VERSION)


def package_version(package: str) -> str | None:
    if not GLib.find_program_in_path("dpkg-query"):
        return None
    try:
        proc = Gio.Subprocess.new(["dpkg-query", "-W", "-f=${Status}\t${Version}", package],
                                  Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        _ok, out, _err = proc.communicate_utf8(None, None)
    except GLib.Error:
        return None
    status, _, version = (out or "").partition("\t")
    return version.strip() or UNKNOWN_VERSION if proc.get_successful() and status.endswith(" installed") else None


def desktop_info(desktop_id: str) -> Gio.DesktopAppInfo | None:
    try:
        return Gio.DesktopAppInfo.new(desktop_id)
    except TypeError:  # o PyGObject lança em vez de devolver None quando o atalho não existe
        return None


def can_install_packages() -> bool:
    return all(GLib.find_program_in_path(p) for p in ("pkexec", "apt-get", "dpkg-query"))


def version_tuple(version: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version)
    return tuple(int(n) for n in match.group(1).split(".")) if match else None


def status(installed: str | None, latest: str | None) -> Status:
    if installed is None:
        return Status.MISSING
    if not latest:
        return Status.CURRENT if installed else Status.UNKNOWN
    have, want = version_tuple(installed), version_tuple(latest)
    if have is None or want is None:
        return Status.UNKNOWN
    return Status.OUTDATED if have < want else Status.CURRENT


def tag_from_location(location: str | None, app: App) -> str:
    prefix = f"https://github.com/{OWNER}/{app.repo}/releases/tag/"
    tag = location.removeprefix(prefix) if location and location.startswith(prefix) else ""
    if not TAG.fullmatch(tag):
        raise InstallError("o GitHub devolveu uma versão inválida")
    return tag


def hub_command() -> str:
    return shutil.which("shovelcheco-hub") or str(Path.home() / ".local" / "bin" / "shovelcheco-hub")


def release_url(app: App) -> str:
    return f"https://github.com/{OWNER}/{app.repo}/releases/latest"


async def latest_tag(session: Soup.Session, app: App) -> str:
    # A página redireciona para a tag; a API limitaria a 60 consultas por hora sem login.
    message = Soup.Message.new("HEAD", release_url(app))
    message.add_flags(Soup.MessageFlags.NO_REDIRECT)
    message.get_request_headers().append("User-Agent", "shovelcheco-hub")
    try:
        await session.send_async(message, GLib.PRIORITY_DEFAULT, None)
    except GLib.Error as error:
        raise InstallError("sem conexão com o GitHub") from error
    return tag_from_location(message.get_response_headers().get_one("Location"), app)


def tarball_url(app: App, tag: str) -> str:
    if not TAG.fullmatch(tag):
        raise InstallError("versão inválida")
    return f"https://github.com/{OWNER}/{app.repo}/archive/refs/tags/{tag}.tar.gz"


def extract(tarball: bytes, dest: Path) -> Path:
    try:
        with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tar:
            tar.extractall(dest, filter="data")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise InstallError(f"pacote corrompido: {error}") from error
    scripts = [p for p in dest.glob("*/instalar.sh") if p.is_file()]
    if len(scripts) != 1:
        raise InstallError("o pacote não tem instalar.sh")
    return scripts[0]


async def run_script(script: Path, args: list[str]) -> str:
    return await run_command(["bash", str(script), *args], SCRIPT_TIMEOUT_S)


async def run_command(argv: list[str], timeout_s: float) -> str:
    # Grupo próprio: matar só o bash deixaria filhos (curl, sleep) segurando os pipes.
    proc = Gio.Subprocess.new(["setsid", *argv],
                              Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
    timed_out = False

    def kill() -> None:
        nonlocal timed_out
        timed_out = True
        with contextlib.suppress(ProcessLookupError, TypeError, ValueError):
            os.killpg(int(proc.get_identifier()), signal.SIGKILL)

    timer = asyncio.get_running_loop().call_later(timeout_s, kill)
    try:
        _ok, out, err = await proc.communicate_utf8_async(None)
    finally:
        timer.cancel()
    if timed_out:
        raise InstallError("o instalador demorou demais e foi interrompido")
    if proc.get_if_exited() and proc.get_exit_status() in PKEXEC_DECLINED and argv[0] == "pkexec":
        raise Cancelled()
    if not proc.get_successful():
        raise InstallError((err or out or "").strip() or "o instalador falhou")
    lines = [line for line in (out or "").splitlines() if line.strip()]
    return lines[0] if lines else "Pronto."


async def apply(tarball: bytes, args: list[str]) -> str:
    with tempfile.TemporaryDirectory(prefix="shovelcheco-hub-") as tmp:
        script = await asyncio.to_thread(extract, tarball, Path(tmp))
        return await run_script(script, args)


async def fetch(session: Soup.Session, url: str) -> bytes:
    message = Soup.Message.new("GET", url)
    message.get_request_headers().append("User-Agent", "shovelcheco-hub")
    try:
        body = await session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, None)
    except GLib.Error as error:
        raise InstallError("sem conexão com o GitHub") from error
    if message.get_status() != Soup.Status.OK:
        raise InstallError(f"o GitHub respondeu {message.get_status()}")
    data = body.get_data() or b""
    if len(data) > MAX_DOWNLOAD:
        raise InstallError("pacote grande demais")
    return data


def pick_asset(html: str, app: App, tag: str) -> str:
    prefix = f"/{OWNER}/{app.repo}/releases/download/{tag}/"
    names = {name for name in re.findall(rf'href="{re.escape(prefix)}([^"/?#]+)"', html) if name.endswith(app.asset)}
    if len(names) != 1:
        problem = "não tem" if not names else "tem mais de um"
        raise InstallError(f"a versão {tag} {problem} arquivo {app.asset}")
    return f"https://github.com{prefix}{names.pop()}"


async def asset_url(session: Soup.Session, app: App, tag: str) -> str:
    # Escolhe pelo tipo de arquivo para que mudar o nome do arquivo na release não quebre o download.
    if not TAG.fullmatch(tag):
        raise InstallError("versão inválida")
    html = await fetch(session, f"https://github.com/{OWNER}/{app.repo}/releases/expanded_assets/{tag}")
    return pick_asset(html.decode(errors="replace"), app, tag)


async def install_package(session: Soup.Session, app: App, tag: str) -> None:
    data = await fetch(session, await asset_url(session, app, tag))
    with tempfile.TemporaryDirectory(prefix="shovelcheco-hub-") as tmp:
        deb = Path(tmp) / "pacote.deb"
        deb.write_bytes(data)
        deb.chmod(0o644)
        Path(tmp).chmod(0o755)
        await run_command(["pkexec", "apt-get", "install", "-y", "--allow-downgrades", str(deb)], PACKAGE_TIMEOUT_S)


async def remove_package(app: App) -> None:
    await run_command(["pkexec", "apt-get", "remove", "-y", app.package], PACKAGE_TIMEOUT_S)


async def extension_loaded(app: App) -> bool:
    try:
        bus = await Gio.bus_get(Gio.BusType.SESSION)
        reply = await bus.call("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                               "org.gnome.Shell.Extensions", "GetExtensionInfo",
                               GLib.Variant("(s)", (app.uuid,)), GLib.VariantType("(a{sv})"),
                               Gio.DBusCallFlags.NONE, 3000)
    except GLib.Error:
        return True
    return bool(reply.unpack()[0])


MONTHS = ("jan.", "fev.", "mar.", "abr.", "maio", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez.")


@dataclass(frozen=True)
class Block:
    kind: str
    markup: str


@dataclass(frozen=True)
class Release:
    tag: str
    date: str
    notes: tuple[Block, ...]


def format_date(iso: str) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not match:
        return ""
    year, month, day = (int(n) for n in match.groups())
    return f"{day} de {MONTHS[month - 1]} de {year}" if 1 <= month <= 12 else ""


def inline_markup(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    parts = re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)
    out = []
    for part in parts:
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append(f"<b>{GLib.markup_escape_text(part[2:-2])}</b>")
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            out.append(f'<span font_family="monospace" size="90%">{GLib.markup_escape_text(part[1:-1])}</span>')
        else:
            out.append(GLib.markup_escape_text(part))
    return "".join(out)


def notes_blocks(body: str) -> tuple[Block, ...]:
    # As notas trazem português e inglês separados por ---; só a primeira parte interessa.
    portuguese = re.split(r"^---\s*$", body or "", maxsplit=1, flags=re.MULTILINE)[0]
    blocks: list[Block] = []
    for raw in portuguese.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            blocks.append(Block("heading", inline_markup(line.lstrip("#").strip())))
        elif line.startswith(("- ", "* ")):
            blocks.append(Block("item", inline_markup(line[2:])))
        else:
            blocks.append(Block("text", inline_markup(line)))
    return tuple(blocks)


def release_from_json(data: bytes) -> Release:
    try:
        info = json.loads(data)
        tag = info["tag_name"]
    except (ValueError, KeyError, TypeError) as error:
        raise InstallError("o GitHub devolveu notas inválidas") from error
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise InstallError("o GitHub devolveu uma versão inválida")
    body = info.get("body") if isinstance(info.get("body"), str) else ""
    published = info.get("published_at") if isinstance(info.get("published_at"), str) else ""
    return Release(tag, format_date(published), notes_blocks(body))


async def latest_release(session: Soup.Session, app: App) -> Release:
    data = await fetch(session, f"https://api.github.com/repos/{OWNER}/{app.repo}/releases/latest")
    return release_from_json(data)


@dataclass(frozen=True)
class Readme:
    description: str
    features: tuple[str, ...]
    screenshot: str


LINK_ONLY = re.compile(r"^(\[!\[.*|\[[^\]]+\]\([^)]+\))$")
IMAGE = re.compile(r"^!\[[^\]]*\]\(([\w./-]+)\)")


def readme_intro(text: str) -> Readme:
    # Segue o modelo dos READMEs: parágrafo, captura e lista de recursos antes do primeiro "## ".
    top = re.split(r"^## ", text.replace("\r\n", "\n"), maxsplit=1, flags=re.MULTILINE)[0]
    paragraphs: list[str] = []
    features: list[str] = []
    screenshot = ""
    current: list[str] = []
    for raw in [*top.splitlines(), ""]:
        line = raw.strip()
        prose = line and not line.startswith(("#", "!", "<", "|", ">", "- ", "* ", "```")) \
            and not LINK_ONLY.match(line)
        if prose:
            current.append(line)
            continue
        if current:
            paragraphs.append(inline_markup(" ".join(current)))
            current = []
        if line.startswith(("- ", "* ")):
            features.append(inline_markup(line[2:]))
        elif (image := IMAGE.match(line)) and not screenshot and ".." not in image[1] \
                and not image[1].startswith("/"):
            screenshot = image[1]
    return Readme("\n\n".join(paragraphs), tuple(features), screenshot)


async def latest_readme(session: Soup.Session, app: App) -> Readme:
    data = await fetch(session, f"https://raw.githubusercontent.com/{OWNER}/{app.repo}/main/README.md")
    return readme_intro(data.decode(errors="replace"))
