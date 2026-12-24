import asyncio
import logging

from gi.repository import Adw, Gio, GLib, Gtk, Soup

from shovelcheco_hub import NAME, VERSION, core
from shovelcheco_hub.catalog import APPS, HUB, OWNER, App, Kind
from shovelcheco_hub.core import Cancelled, InstallError, Status
from shovelcheco_hub.pages import VERBS, AppCard, DetailPage, PhoneDialog, StatusBar, View

log = logging.getLogger(__name__)

SECTIONS = (
    ("todos", "Todos", "view-grid-symbolic", (Kind.LOCAL, Kind.PACKAGE, Kind.EXTENSION, Kind.PHONE)),
    ("computador", "Computador", "computer-symbolic", (Kind.LOCAL, Kind.PACKAGE)),
    ("extensoes", "Extensões", "application-x-addon-symbolic", (Kind.EXTENSION,)),
    ("celular", "Celular", "phone-symbolic", (Kind.PHONE,)),
)


class Window(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title=NAME,
                         default_width=1120, default_height=760, width_request=360, height_request=420)
        self.session = Soup.Session(timeout=20)
        self.checking = False
        self.working: tuple[str, str] | None = None
        self.tags: dict[str, str] = {}
        self.installed: dict[str, str | None] = {}
        self.unloaded: set[str] = set()
        self.screenshots: dict[str, bytes | None] = {}
        self.readmes: dict[str, core.Readme | None] = {}
        self.releases: dict[str, core.Release] = {}
        self.detail: DetailPage | None = None
        self.can_install_packages = core.can_install_packages()

        self.status_bar = StatusBar()
        self.checked_at: GLib.DateTime | None = None
        self.login = Adw.Banner(title="Extensões novas ativam depois de sair e entrar de novo na sessão.",
                                button_label="Sair agora")
        self.login.connect("button-clicked", lambda *_: self.log_out())
        self.hub_tag: str | None = None
        self.updating_self = False
        self.self_update = Adw.Banner(button_label="Atualizar")
        self.self_update.connect("button-clicked", lambda *_: self.start(self.update_self()))

        self.cards: list[AppCard] = []
        self.stack = Adw.ViewStack(vexpand=True)
        self.stack_pages: dict[str, tuple[Adw.ViewStackPage, tuple[Kind, ...]]] = {}
        for name, title, icon, kinds in SECTIONS:
            page = self.stack.add_titled_with_icon(self.build_grid(title, sorted((a for a in APPS if a.kind in kinds), key=lambda a: kinds.index(a.kind))),
                                                   name, title, icon)
            self.stack_pages[name] = (page, kinds)
        self.refresh_button = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Procurar atualizações",
                                         action_name="win.check")
        self.refresh_spinner = Adw.Spinner(visible=False, tooltip_text="Procurando atualizações…")
        menu = Gio.Menu()
        menu.append("Procurar atualizações", "win.check")
        menu.append(f"Sobre o {NAME}", "win.about")
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self.stack,
                                                             policy=Adw.ViewSwitcherPolicy.WIDE))
        header.pack_start(self.refresh_button)
        header.pack_start(self.refresh_spinner)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                       tooltip_text="Menu principal"))

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for widget in (self.self_update, self.login, self.stack, self.status_bar):
            body.append(widget)
        self.toasts = Adw.ToastOverlay(child=body)
        home = Adw.ToolbarView(content=self.toasts)
        home.add_top_bar(header)
        bottom_switcher = Adw.ViewSwitcherBar(stack=self.stack)
        home.add_bottom_bar(bottom_switcher)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        narrow.add_setter(header, "title-widget", Gtk.Label(label=NAME, css_classes=["title"]))
        narrow.add_setter(bottom_switcher, "reveal", True)
        self.add_breakpoint(narrow)

        self.navigation = Adw.NavigationView()
        self.navigation.add(Adw.NavigationPage(title=NAME, tag="inicio", child=home))
        self.navigation.connect("popped", lambda *_: self.forget_detail())
        self.set_content(self.navigation)

        for name, callback in (("check", lambda *_: self.start(self.check())), ("about", lambda *_: self.about()),
                               ("open-app", lambda _a, param: self.launch_repo(param.get_string()))):
            action = Gio.SimpleAction.new(name, GLib.VariantType("s") if name == "open-app" else None)
            action.connect("activate", callback)
            self.add_action(action)
        application.set_accels_for_action("win.check", ["<Control>r", "F5"])

        self.read_installed()
        self.refresh()
        self.start(self.check())

    @property
    def busy(self) -> bool:
        return self.working is not None or self.updating_self

    def start(self, coro) -> None:
        asyncio.ensure_future(coro)

    def state(self, app: App) -> Status:
        return core.status(self.installed.get(app.repo), self.tags.get(app.repo))

    def view(self, app: App) -> View:
        working = self.working[1] if self.working and self.working[0] == app.repo else None
        return View(
            state=self.state(app), installed=self.installed.get(app.repo), latest=self.tags.get(app.repo),
            checking=self.checking, busy=self.busy, working=working,
            can_open=self.installed.get(app.repo) is not None and self.app_info(app) is not None,
            needs_login=app.repo in self.unloaded,
            can_install=app.scripted or (app.kind is Kind.PACKAGE and self.can_install_packages))

    def read_installed(self) -> None:
        records = core.read_records()
        self.installed = {app.repo: core.installed_version(app, records=records) for app in APPS if app.tracked}

    async def read_extensions(self) -> None:
        unloaded = set()
        for app in APPS:
            if app.kind is Kind.EXTENSION and self.installed.get(app.repo) is not None \
                    and not await core.extension_loaded(app):
                unloaded.add(app.repo)
        self.unloaded = unloaded
        self.refresh()

    def build_grid(self, title: str, apps: list[App]) -> Gtk.Widget:
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1,
                           max_children_per_line=4, column_spacing=12, row_spacing=12, valign=Gtk.Align.START,
                           margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        grid.update_property([Gtk.AccessibleProperty.LABEL], [title])
        grid.connect("child-activated", lambda _grid, card: self.show_detail(card.app))
        for app in apps:
            card = AppCard(app, self)
            self.cards.append(card)
            grid.append(card)
        return Gtk.ScrolledWindow(child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def refresh(self) -> None:
        for card in self.cards:
            card.refresh(self.view(card.app))
        if self.detail:
            self.detail.refresh(self.view(self.detail.app))
        self.refresh_status()
        self.login.set_revealed(bool(self.unloaded))
        self.refresh_button.set_visible(not self.checking)
        self.refresh_spinner.set_visible(self.checking)
        self.lookup_action("check").set_enabled(not self.checking and not self.busy)

    def refresh_status(self) -> None:
        installed = sum(1 for app in APPS if app.tracked and self.state(app) is not Status.MISSING)
        count = "1 instalado" if installed == 1 else f"{installed} instalados"
        outdated = self.outdated()
        for page, kinds in self.stack_pages.values():
            pending = sum(1 for app in outdated if app.kind in kinds)
            page.set_badge_number(pending)
            page.set_needs_attention(pending > 0)
        if self.working:
            app = next(a for a in APPS if a.repo == self.working[0])
            self.status_bar.show(f"{VERBS[self.working[1]].removesuffix('…')} {app.name}…", count, "busy")
        elif self.checking:
            self.status_bar.show("Procurando atualizações…", count, "busy")
        elif not self.tags:
            self.status_bar.show("Sem conexão com o GitHub: dá para abrir e remover, mas não instalar", count,
                                 "warning", "Tentar de novo", lambda: self.start(self.check()))
        elif outdated:
            label = "1 atualização" if len(outdated) == 1 else f"{len(outdated)} atualizações"
            self.status_bar.show(f"{label}: {', '.join(app.name for app in outdated)}", count, "accent",
                                 "Atualizar tudo", lambda: self.start(self.update_all()))
            self.status_bar.button.set_sensitive(not self.busy)
        else:
            when = f"Verificado às {self.checked_at.format('%H:%M')}" if self.checked_at else "Verificado"
            self.status_bar.show(f"{when} · tudo em dia", count, "success")

    def outdated(self) -> list[App]:
        return [app for app in APPS if self.view(app).can_install and self.state(app) is Status.OUTDATED]

    def show_detail(self, app: App) -> None:
        self.detail = DetailPage(app, self)
        self.refresh()
        self.navigation.push(self.detail)
        self.start(self.load_readme(self.detail))
        self.start(self.load_release(self.detail))

    def forget_detail(self) -> None:
        if self.navigation.get_visible_page() is not self.detail:
            self.detail = None

    async def load_readme(self, page: DetailPage) -> None:
        app = page.app
        if app.repo not in self.readmes:
            try:
                self.readmes[app.repo] = await core.latest_readme(self.session, app)
            except InstallError as error:
                log.info("README de %s: %s", app.repo, error)
                self.readmes[app.repo] = None
        readme = self.readmes[app.repo]
        page.show_readme(readme)
        path = readme.screenshot if readme and readme.screenshot else app.screenshot
        if path:
            await self.load_screenshot(page, path)
        else:
            page.show_screenshot(None)

    async def load_screenshot(self, page: DetailPage, path: str) -> None:
        app = page.app
        if app.repo not in self.screenshots:
            try:
                self.screenshots[app.repo] = await core.fetch(self.session, app.screenshot_url(path))
            except InstallError as error:
                log.info("captura de %s: %s", app.repo, error)
                self.screenshots[app.repo] = None
        page.show_screenshot(self.screenshots[app.repo])

    async def load_release(self, page: DetailPage) -> None:
        app = page.app
        if app.repo not in self.releases:
            try:
                self.releases[app.repo] = await core.latest_release(self.session, app)
            except InstallError as error:
                log.info("notas de %s: %s", app.repo, error)
                return
        page.show_release(self.releases[app.repo])

    def toast(self, title: str, app: App | None = None) -> None:
        toast = Adw.Toast(title=title, timeout=4)
        if app and self.view(app).can_open:
            toast.set_button_label("Abrir")
            toast.set_action_name("win.open-app")
            toast.set_action_target_value(GLib.Variant("s", app.repo))
        self.toasts.add_toast(toast)

    def copy(self, text: str, message: str) -> None:
        self.get_clipboard().set(text)
        self.toast(message)

    def open_uri(self, uri: str) -> None:
        Gtk.UriLauncher(uri=uri).launch(self, None, None, None)

    def app_info(self, app: App) -> Gio.DesktopAppInfo | None:
        return core.desktop_info(app.desktop_id) if app.desktop_id else None

    def launch_repo(self, repo: str) -> None:
        self.launch(next(app for app in APPS if app.repo == repo))

    def launch(self, app: App) -> None:
        context = self.get_display().get_app_launch_context()
        try:
            if app.open_action:
                Gio.DBusActionGroup.get(Gio.bus_get_sync(Gio.BusType.SESSION), app.desktop_id.removesuffix(".desktop"),
                                        "/" + app.desktop_id.removesuffix(".desktop").replace(".", "/")) \
                    .activate_action(app.open_action, None)
            elif info := self.app_info(app):
                info.launch([], context)
            else:
                self.show_error(f"Não foi possível abrir {app.name}", "O atalho do app não foi encontrado.")
        except GLib.Error as error:
            self.show_error(f"Não foi possível abrir {app.name}", str(error))

    def log_out(self) -> None:
        try:
            Gio.Subprocess.new(["gnome-session-quit", "--logout"], Gio.SubprocessFlags.NONE)
        except GLib.Error as error:
            self.show_error("Não foi possível sair da sessão", str(error))

    def show_phone(self, app: App) -> None:
        self.start(self.present_phone(app))

    async def present_phone(self, app: App) -> None:
        # a versão mais nova pode ser só do computador; a lista mostra a última com .apk
        url = f"{app.page}/releases"
        if tag := self.tags.get(app.repo):
            try:
                url = await core.asset_url(self.session, app, tag)
            except InstallError as error:
                log.info("APK de %s: %s", app.repo, error)
        PhoneDialog(app, url, self).present(self)

    def about(self) -> None:
        Adw.AboutDialog(application_name=NAME, application_icon="io.github.shovelcheco2.Hub", version=VERSION,
                        developer_name=OWNER, website=f"https://github.com/{OWNER}/shovelcheco-hub",
                        license_type=Gtk.License.MIT_X11).present(self)

    async def check(self) -> None:
        if self.checking or self.busy:
            return
        self.checking = True
        self.refresh()
        watched = [app for app in APPS if app.tracked or app.asset] + [HUB]
        replies = await asyncio.gather(*(core.latest_tag(self.session, app) for app in watched),
                                       return_exceptions=True)
        tags = {}
        for app, reply in zip(watched, replies):
            if isinstance(reply, InstallError):
                log.info("%s: %s", app.repo, reply)
            elif isinstance(reply, BaseException):
                raise reply
            else:
                tags[app.repo] = reply
        self.hub_tag = tags.pop(HUB.repo, None)
        self.tags = tags
        self.show_self_update()
        if tags:
            self.checked_at = GLib.DateTime.new_now_local()
        self.checking = False
        self.read_installed()
        self.refresh()
        await self.read_extensions()

    def show_self_update(self) -> None:
        outdated = core.status(VERSION, self.hub_tag) is Status.OUTDATED
        if outdated:
            self.self_update.set_title(f"O {NAME} {self.hub_tag.removeprefix('v')} está disponível. Você usa a {VERSION}.")
        self.self_update.set_revealed(outdated)

    async def update_self(self) -> None:
        if self.busy or not self.hub_tag:
            return
        self.updating_self = True
        self.self_update.set_sensitive(False)
        self.self_update.set_title(f"Atualizando o {NAME}…")
        try:
            await core.apply(await core.fetch(self.session, core.tarball_url(HUB, self.hub_tag)), [])
        except InstallError as error:
            self.updating_self = False
            self.self_update.set_sensitive(True)
            self.show_self_update()
            self.show_error(f"Não foi possível atualizar o {NAME}", str(error))
            return
        # O código novo já está no disco; abrir de novo carrega a versão nova.
        Gio.Subprocess.new(["setsid", core.hub_command()], Gio.SubprocessFlags.NONE)
        self.get_application().quit()

    async def install(self, app: App) -> bool:
        if self.busy or app.repo not in self.tags:
            return False
        before = self.state(app)
        verb = "install" if before is Status.MISSING else "update"
        self.working = (app.repo, verb)
        self.refresh()
        tag = self.tags[app.repo]
        ok = False
        try:
            if app.kind is Kind.PACKAGE:
                await core.install_package(self.session, app, tag)
            else:
                await core.apply(await core.fetch(self.session, core.tarball_url(app, tag)), [])
                core.write_record(app.repo, tag.removeprefix("v"))
            ok = True
        except Cancelled:
            pass
        except InstallError as error:
            action = "instalar" if verb == "install" else "atualizar"
            self.show_error(f"Não foi possível {action} {app.name}", str(error))
        finally:
            self.working = None
            self.read_installed()
            self.refresh()
        if ok:
            self.toast(f"{app.name} {'instalado' if verb == 'install' else 'atualizado'}", app)
            if app.kind is Kind.EXTENSION:
                await self.read_extensions()
        return ok

    async def update_all(self) -> None:
        for app in self.outdated():
            if not await self.install(app):
                break

    def confirm_remove(self, app: App) -> None:
        where = ("O pacote sai do sistema; pede a senha de administrador." if app.kind is Kind.PACKAGE
                 else "Os arquivos do app saem de ~/.local.")
        dialog = Adw.AlertDialog(heading=f"Remover {app.name}?",
                                 body=f"{where} Preferências e dados ficam guardados.")
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("remove", "Remover")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: response == "remove" and self.start(self.remove(app)))
        dialog.present(self)

    async def remove(self, app: App) -> None:
        if self.busy:
            return
        self.working = (app.repo, "remove")
        self.refresh()
        try:
            if app.kind is Kind.PACKAGE:
                await core.remove_package(app)
            else:
                tag = self.tags.get(app.repo) or f"v{self.installed.get(app.repo)}"
                if not core.TAG.fullmatch(tag):
                    raise InstallError("é preciso internet para baixar o desinstalador desta versão")
                await core.apply(await core.fetch(self.session, core.tarball_url(app, tag)), ["--remover"])
                core.write_record(app.repo, None)
            self.toast(f"{app.name} removido")
        except Cancelled:
            pass
        except InstallError as error:
            self.show_error(f"Não foi possível remover {app.name}", str(error))
        finally:
            self.working = None
            self.read_installed()
            self.unloaded.discard(app.repo)
            self.refresh()

    def show_error(self, heading: str, detail: str) -> None:
        dialog = Adw.AlertDialog(heading=heading, body=self.explain(detail))
        if detail.strip() and "\n" in detail.strip():
            label = Gtk.Label(label=detail.strip(), selectable=True, wrap=True, xalign=0, css_classes=["monospace"])
            dialog.set_extra_child(Gtk.Expander(label="Detalhes", child=label))
        dialog.add_response("close", "Fechar")
        dialog.present(self)

    @staticmethod
    def explain(detail: str) -> str:
        lines = [line for line in detail.strip().splitlines() if line.strip()]
        first = lines[-1] if lines else "Erro desconhecido."
        return first[:1].upper() + first[1:] + ("" if first.endswith(".") else ".")
