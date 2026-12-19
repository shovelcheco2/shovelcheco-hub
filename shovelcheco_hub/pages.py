from collections.abc import Callable
from dataclasses import dataclass

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from shovelcheco_hub import qr
from shovelcheco_hub.catalog import App, Kind
from shovelcheco_hub.core import Block, Release, Status

SCREENSHOT_HEIGHT = 380
VERBS = {"install": "Instalando…", "update": "Atualizando…", "remove": "Removendo…"}


@dataclass(frozen=True)
class View:
    state: Status
    installed: str | None
    latest: str | None
    checking: bool
    busy: bool
    working: str | None
    can_open: bool
    needs_login: bool
    can_install: bool


@dataclass(frozen=True)
class Action:
    label: str
    run: Callable[[], object]
    online: bool = False


def app_icon(app: App, size: int) -> Gtk.Image:
    icon = Gio.FileIcon.new(Gio.File.new_for_path(str(app.icon)))
    return Gtk.Image(gicon=icon, pixel_size=size, accessible_role=Gtk.AccessibleRole.PRESENTATION)


def caption(app: App, view: View) -> str:
    if view.working:
        return VERBS[view.working]
    if app.kind is Kind.PHONE:
        return "Para Android"
    if app.kind is Kind.WEB:
        return "No navegador"
    return {
        Status.MISSING: "Não instalado",
        Status.OUTDATED: "Atualização disponível",
        Status.CURRENT: "Instalado",
        Status.UNKNOWN: "Instalado",
    }[view.state]


def where_installed(app: App) -> str:
    if app.kind is Kind.PACKAGE:
        return "No sistema, pelo pacote .deb"
    if app.kind is Kind.PHONE:
        return "No celular, pelo arquivo .apk"
    if app.kind is Kind.WEB:
        return "No navegador; no celular, pelo .apk"
    if app.kind is Kind.EXTENSION:
        return "Na pasta pessoal, como extensão do GNOME"
    if app.phone_app:
        return "No computador, na pasta pessoal; no celular, pelo .apk"
    return "Na pasta pessoal (~/.local), sem senha"


def section(title: str, *children: Gtk.Widget) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.append(Gtk.Label(label=title, css_classes=["title-4"], xalign=0, wrap=True))
    for child in children:
        box.append(child)
    return box


def property_row(title: str, value: str = "") -> Adw.ActionRow:
    return Adw.ActionRow(title=title, subtitle=value, css_classes=["property"], subtitle_selectable=True)


def link_row(title: str, icon: str, run: Callable[[], object]) -> Adw.ActionRow:
    row = Adw.ActionRow(title=title, activatable=True)
    row.add_prefix(Gtk.Image(icon_name=icon))
    row.connect("activated", lambda *_: run())
    return row


def note_widget(block: Block) -> Gtk.Widget:
    label = Gtk.Label(wrap=True, xalign=0, hexpand=True, selectable=True)
    label.set_markup(block.markup)
    if block.kind == "heading":
        label.add_css_class("heading")
        label.set_margin_top(8)
        return label
    if block.kind != "item":
        return label
    item = Gtk.Box(spacing=10)
    item.append(Gtk.Label(label="•", valign=Gtk.Align.START, css_classes=["dim-label"]))
    item.append(label)
    return item


def badge(icon_name: str, style: str, tooltip: str) -> Gtk.Image:
    image = Gtk.Image(icon_name=icon_name, pixel_size=14, css_classes=["badge", style],
                      halign=Gtk.Align.END, valign=Gtk.Align.END, tooltip_text=tooltip)
    image.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
    return image


def quick_action(app: App, view: View, window) -> Action | None:
    if view.working:
        return None
    if app.kind is Kind.PHONE:
        return Action("No celular", lambda: window.show_phone(app))
    if app.kind is Kind.WEB:
        return Action("Abrir", lambda: window.open_uri(app.url))
    if view.state is Status.MISSING:
        if view.can_install:
            return Action("Instalar", lambda: window.start(window.install(app)), online=True)
        return Action("Baixar", lambda: window.open_uri(app.url))
    if view.state is Status.OUTDATED and view.can_install:
        return Action("Atualizar", lambda: window.start(window.install(app)), online=True)
    if view.can_open:
        return Action("Abrir", lambda: window.launch(app))
    return None


class AppCard(Gtk.FlowBoxChild):
    def __init__(self, app: App, window) -> None:
        super().__init__(css_classes=["card", "activatable", "app-card"], width_request=300)
        self.app = app
        self.window = window
        self.action: Action | None = None
        self.installed_badge = badge("object-select-symbolic", "installed", "Instalado")
        self.update_badge = badge("software-update-available-symbolic", "update", "Atualização disponível")
        self.spinner = Adw.Spinner(width_request=28, height_request=28, halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.CENTER)
        self.icon = app_icon(app, 64)
        overlay = Gtk.Overlay(child=self.icon, valign=Gtk.Align.CENTER)
        for widget in (self.installed_badge, self.update_badge, self.spinner):
            overlay.add_overlay(widget)
        if app.kind in (Kind.PHONE, Kind.WEB):
            platform = "phone-symbolic" if app.kind is Kind.PHONE else "web-browser-symbolic"
            overlay.add_overlay(badge(platform, "platform", app.platform))

        self.status = Gtk.Label(css_classes=["caption", "tile-status"], xalign=0, max_width_chars=1,
                                ellipsize=Pango.EllipsizeMode.END)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        # max_width_chars baixo: a largura natural do cartão não depende do texto, e as colunas batem.
        text.append(Gtk.Label(label=app.name, css_classes=["heading"], xalign=0, max_width_chars=1,
                              ellipsize=Pango.EllipsizeMode.END))
        text.append(Gtk.Label(label=app.summary, css_classes=["dim-label"], xalign=0, max_width_chars=1,
                              ellipsize=Pango.EllipsizeMode.END))
        text.append(self.status)

        self.button = Gtk.Button(css_classes=["pill", "small-pill"], valign=Gtk.Align.CENTER)
        self.button.connect("clicked", lambda *_: self.action and self.action.run())

        box = Gtk.Box(spacing=14)
        box.append(overlay)
        box.append(text)
        box.append(self.button)
        self.set_child(box)

    def refresh(self, view: View) -> None:
        text = caption(self.app, view)
        installed = self.app.tracked and view.state is not Status.MISSING and not view.working
        outdated = installed and view.state is Status.OUTDATED
        style = "update" if outdated else "installed" if installed else "dim-label"
        self.status.set_label(text)
        self.status.set_css_classes(["caption", "tile-status", style])
        self.installed_badge.set_visible(installed and not outdated)
        self.update_badge.set_visible(outdated)
        self.spinner.set_visible(bool(view.working))
        self.icon.set_opacity(0.4 if view.working else 1)

        self.action = quick_action(self.app, view, self.window)
        self.button.set_visible(self.action is not None)
        if self.action:
            self.button.set_label(self.action.label)
            self.button.set_sensitive(not view.busy and (view.latest is not None or not self.action.online))
            suggested = self.action.label in ("Instalar", "Atualizar")
            (self.button.add_css_class if suggested else self.button.remove_css_class)("suggested-action")
            self.button.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.action.label} {self.app.name}"])
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.app.name}, {self.app.summary}, {text}"])


class StatusCard(Gtk.Box):
    def __init__(self) -> None:
        super().__init__(spacing=16, css_classes=["card", "status-card"])
        self.icon = Gtk.Image(pixel_size=28, valign=Gtk.Align.CENTER, css_classes=["status-icon"])
        self.spinner = Adw.Spinner(width_request=28, height_request=28, valign=Gtk.Align.CENTER, visible=False)
        self.title = Gtk.Label(css_classes=["title-3"], xalign=0, wrap=True)
        self.subtitle = Gtk.Label(css_classes=["dim-label"], xalign=0, wrap=True)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        text.append(self.title)
        text.append(self.subtitle)
        self.button = Gtk.Button(css_classes=["pill"], valign=Gtk.Align.CENTER, visible=False)
        self.button.connect("clicked", lambda *_: self.run and self.run())
        self.run: Callable[[], object] | None = None
        circle = Gtk.Box(css_classes=["status-circle"], valign=Gtk.Align.CENTER)
        circle.append(self.icon)
        circle.append(self.spinner)
        self.circle = circle
        for widget in (circle, text, self.button):
            self.append(widget)

    def show(self, title: str, subtitle: str, mood: str, icon: str | None,
             button: str | None = None, run: Callable[[], object] | None = None, suggested: bool = False) -> None:
        self.title.set_label(title)
        self.subtitle.set_label(subtitle)
        self.circle.set_css_classes(["status-circle", mood])
        self.icon.set_visible(icon is not None)
        self.spinner.set_visible(icon is None)
        if icon:
            self.icon.set_from_icon_name(icon)
        self.run = run
        self.button.set_visible(button is not None)
        if button:
            self.button.set_label(button)
        (self.button.add_css_class if suggested else self.button.remove_css_class)("suggested-action")


class DetailPage(Adw.NavigationPage):
    def __init__(self, app: App, window) -> None:
        super().__init__(title=app.name, tag=app.repo)
        self.app = app
        self.window = window
        self.actions: list[Action | None] = [None, None]
        self.loaded_release: Release | None = None

        name = Gtk.Label(label=app.name, css_classes=["title-1"], xalign=0, wrap=True)
        summary = Gtk.Label(label=app.summary, css_classes=["title-4", "dim-label"], xalign=0, wrap=True)
        self.state_icon = Gtk.Image(pixel_size=16)
        self.state_label = Gtk.Label(xalign=0, wrap=True)
        state = Gtk.Box(spacing=6, margin_top=6)
        state.append(self.state_icon)
        state.append(self.state_label)

        self.buttons = [Gtk.Button(css_classes=["pill"]), Gtk.Button(css_classes=["pill"])]
        for index, button in enumerate(self.buttons):
            button.connect("clicked", lambda _b, i=index: self.actions[i] and self.actions[i].run())
        self.progress = Gtk.Box(spacing=10, visible=False, valign=Gtk.Align.CENTER)
        self.progress_label = Gtk.Label(css_classes=["dim-label"])
        self.progress.append(Adw.Spinner(width_request=20, height_request=20))
        self.progress.append(self.progress_label)
        self.remove_button = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Remover",
                                        css_classes=["circular", "flat"], valign=Gtk.Align.CENTER)
        self.remove_button.update_property([Gtk.AccessibleProperty.LABEL], [f"Remover {app.name}"])
        self.remove_button.connect("clicked", lambda *_: window.confirm_remove(app))
        page_button = Gtk.Button(icon_name="github-symbolic", tooltip_text="Código no GitHub",
                                 css_classes=["circular", "flat"], valign=Gtk.Align.CENTER)
        page_button.update_property([Gtk.AccessibleProperty.LABEL], [f"Código do {app.name} no GitHub"])
        page_button.connect("clicked", lambda *_: window.open_uri(app.page))

        row = Gtk.Box(spacing=10, margin_top=14, css_classes=["app-actions"])
        for widget in (*self.buttons, self.progress, self.remove_button, page_button):
            row.append(widget)
        self.hint = Gtk.Label(css_classes=["caption", "dim-label"], xalign=0, wrap=True, margin_top=6)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER, hexpand=True)
        for widget in (name, summary, state, row, self.hint):
            info.append(widget)
        top = Gtk.Box(spacing=28)
        top.append(app_icon(app, 128))
        top.append(info)

        self.login_banner = Adw.Banner(title="Saia e entre de novo na sessão para ativar a extensão.",
                                       button_label="Sair agora")
        self.login_banner.connect("button-clicked", lambda *_: window.log_out())

        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True,
                                   css_classes=["screenshot"], overflow=Gtk.Overflow.HIDDEN)
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], [f"Captura de tela do {app.name}"])
        loading = Gtk.Box(css_classes=["screenshot"])
        loading.append(Adw.Spinner(hexpand=True, vexpand=True))
        self.shots = Gtk.Stack(height_request=SCREENSHOT_HEIGHT, visible=bool(app.screenshot),
                               transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.shots.add_named(loading, "loading")
        self.shots.add_named(self.picture, "picture")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=32,
                          margin_top=24, margin_bottom=36, margin_start=24, margin_end=24)
        for widget in (top, self.shots, self.build_columns()):
            content.append(widget)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.login_banner)
        body.append(Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=960, child=content),
                                       hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(Adw.HeaderBar())

        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        narrow.add_setter(self.columns, "orientation", Gtk.Orientation.VERTICAL)
        narrow.add_setter(self.side, "width-request", -1)
        bin_ = Adw.BreakpointBin(child=view, width_request=360, height_request=320)
        bin_.add_breakpoint(narrow)
        self.set_child(bin_)

    def build_columns(self) -> Gtk.Box:
        app, window = self.app, self.window
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=32, hexpand=True)
        main.append(section("Sobre", Gtk.Label(label=app.description, wrap=True, xalign=0)))
        if app.features:
            features = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            for text in app.features:
                item = Gtk.Box(spacing=12)
                item.append(Gtk.Image(icon_name="object-select-symbolic", css_classes=["feature-check"],
                                      valign=Gtk.Align.START, margin_top=2))
                item.append(Gtk.Label(label=text, wrap=True, xalign=0, hexpand=True))
                features.append(item)
            main.append(section("Recursos", features))

        self.release_title = Gtk.Label(css_classes=["title-4"], xalign=0, wrap=True)
        self.release_date = Gtk.Label(css_classes=["caption", "dim-label"], xalign=0)
        self.release_notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.release = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, visible=False)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        heading.append(self.release_title)
        heading.append(self.release_date)
        self.release.append(heading)
        self.release.append(self.release_notes)
        main.append(self.release)

        self.installed_row = property_row("Versão instalada")
        self.latest_row = property_row("Versão mais nova")
        details = Adw.PreferencesGroup(title="Detalhes")
        for row in (self.installed_row, self.latest_row, property_row("Plataforma", app.platform),
                    property_row("Onde instala", where_installed(app)), property_row("Licença", app.license)):
            details.add(row)

        links = Adw.PreferencesGroup(title="Links")
        if app.phone_app and app.kind not in (Kind.PHONE, Kind.WEB):
            links.add(link_row("Instalar no celular", "phone-symbolic", lambda: window.show_phone(app)))
        links.add(link_row("Todas as versões", "view-list-bullet-symbolic",
                           lambda: window.open_uri(f"{app.page}/releases")))
        links.add(link_row("Relatar um problema", "dialog-question-symbolic",
                           lambda: window.open_uri(f"{app.page}/issues")))

        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, width_request=300)
        self.side.append(details)
        self.side.append(links)

        self.columns = Gtk.Box(spacing=40)
        self.columns.append(main)
        self.columns.append(self.side)
        return self.columns

    def show_release(self, release: Release | None) -> None:
        self.loaded_release = release
        if release is None or not release.notes:
            self.release.set_visible(False)
        else:
            self.release_title.set_label(f"Notas da versão {release.tag.removeprefix('v')}")
            self.release_date.set_label(f"Publicada em {release.date}" if release.date else "")
            self.release_date.set_visible(bool(release.date))
            while child := self.release_notes.get_first_child():
                self.release_notes.remove(child)
            for block in release.notes:
                self.release_notes.append(note_widget(block))
            self.release.set_visible(True)
        self.refresh(self.window.view(self.app))

    def show_screenshot(self, data: bytes | None) -> None:
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)) if data else None
        except GLib.Error:
            texture = None
        if texture is None:
            self.shots.set_visible(False)
            return
        if texture.get_height() > texture.get_width():
            self.picture.set_halign(Gtk.Align.CENTER)
            self.picture.set_size_request(SCREENSHOT_HEIGHT * texture.get_width() // texture.get_height(),
                                          SCREENSHOT_HEIGHT)
        self.picture.set_paintable(texture)
        self.shots.set_visible_child_name("picture")

    def set_state(self, text: str, icon: str | None = None, style: str = "dim-label") -> None:
        self.state_label.set_label(text)
        self.state_label.set_css_classes([style])
        self.state_icon.set_css_classes([style])
        self.state_icon.set_visible(icon is not None)
        if icon:
            self.state_icon.set_from_icon_name(icon)

    def set_actions(self, main: Action | None, second: Action | None, suggested: bool, view: View) -> None:
        self.actions = [main, second]
        for button, action in zip(self.buttons, self.actions):
            button.set_visible(action is not None and not view.working)
            if action:
                button.set_label(action.label)
                button.set_sensitive(not view.busy and (view.latest is not None or not action.online))
        (self.buttons[0].add_css_class if suggested else self.buttons[0].remove_css_class)("suggested-action")

    def refresh_details(self, view: View) -> None:
        self.installed_row.set_visible(self.app.tracked)
        if view.state is Status.MISSING:
            self.installed_row.set_subtitle("Não instalado")
        else:
            self.installed_row.set_subtitle(view.installed or "Desconhecida")
        release = self.loaded_release
        tag = view.latest or (release.tag if release else None)
        latest = tag.removeprefix("v") if tag else None
        self.latest_row.set_visible(latest is not None)
        if latest:
            dated = release is not None and release.tag.removeprefix("v") == latest and release.date
            self.latest_row.set_subtitle(f"{latest} · {release.date}" if dated else latest)

    def refresh(self, view: View) -> None:
        app, window = self.app, self.window
        self.refresh_details(view)
        self.login_banner.set_revealed(view.needs_login)
        self.progress.set_visible(bool(view.working))
        self.progress_label.set_label(VERBS.get(view.working or "", ""))
        self.remove_button.set_visible(app.tracked and view.can_install and not view.working
                                       and view.state is not Status.MISSING)
        self.remove_button.set_sensitive(not view.busy)

        if app.kind is Kind.PHONE:
            self.set_state(app.platform, "phone-symbolic")
            self.set_actions(Action("Instalar no celular", lambda: window.show_phone(app)), None, True, view)
            self.hint.set_label("Mostra um código para baixar o app direto no celular.")
            return
        if app.kind is Kind.WEB:
            self.set_state(app.platform, "web-browser-symbolic")
            self.set_actions(Action("Abrir no navegador", lambda: window.open_uri(app.url)),
                             Action("Instalar no celular", lambda: window.show_phone(app)), True, view)
            self.hint.set_label("O app para Android só é preciso para usar no carro, com o Android Auto.")
            return

        latest = view.latest.removeprefix("v") if view.latest else None
        if view.state is Status.MISSING:
            self.set_state(f"Não instalado · versão {latest} disponível" if latest else "Não instalado")
        elif view.state is Status.OUTDATED:
            self.set_state(f"Versão {view.installed} instalada · {latest} disponível",
                           "software-update-available-symbolic", "accent")
        else:
            self.set_state(f"Instalado · versão {view.installed or 'desconhecida'}", "object-select-symbolic",
                           "success")

        open_ = Action("Abrir", lambda: window.launch(app)) if view.can_open else None
        install = Action("Instalar", lambda: window.start(window.install(app)), online=True)
        update = Action("Atualizar", lambda: window.start(window.install(app)), online=True)
        reinstall = Action("Reinstalar", lambda: window.start(window.install(app)), online=True)
        download = Action("Baixar", lambda: window.open_uri(app.url))

        if not view.can_install and view.state is Status.MISSING:
            self.set_actions(download, None, True, view)
        elif not view.can_install:
            self.set_actions(open_, None, False, view)
        elif view.state is Status.MISSING:
            self.set_actions(install, None, True, view)
        elif view.state is Status.OUTDATED:
            self.set_actions(update, open_, True, view)
        elif view.state is Status.UNKNOWN:
            self.set_actions(open_ or reinstall, reinstall if open_ else None, False, view)
        else:
            self.set_actions(open_, None, False, view)

        self.hint.set_label(self.hint_text(view))
        self.hint.set_visible(bool(self.hint.get_label()))

    def hint_text(self, view: View) -> str:
        app = self.app
        pending = view.state is not Status.CURRENT and view.can_install
        if pending and view.latest is None:
            return "Procurando a versão mais nova…" if view.checking else "Precisa de internet para instalar."
        if app.kind is Kind.PACKAGE and view.state is not Status.CURRENT:
            return ("Instala o pacote .deb no sistema. Pede a senha de administrador." if view.can_install
                    else "Abre a página com os pacotes para Linux e Windows.")
        if view.state is Status.UNKNOWN:
            return "Instalado antes do Hub. Reinstale para o Hub acompanhar a versão."
        if view.state is Status.MISSING:
            where = "Instala em ~/.local, sem senha."
            return f"{where} Ativa no próximo login." if app.kind is Kind.EXTENSION else where
        return app.usage


class PhoneDialog(Adw.Dialog):
    def __init__(self, app: App, url: str, window) -> None:
        super().__init__(title=f"{app.name} no celular", content_width=380)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                      margin_top=6, margin_bottom=24, margin_start=24, margin_end=24)
        how = ("O arquivo .apk é baixado e o Android pergunta se pode instalar apps do navegador: "
               "permita uma vez.")
        if qr.available():
            box.append(qr.QrCode(url))
            box.append(Gtk.Label(label=f"Aponte a câmera do celular para o código e abra o link. {how}",
                                 wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=42))
        else:
            box.append(Gtk.Label(label=f"Copie o link e abra no celular. {how}",
                                 wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=42))
        requirement = app.platform if app.kind is Kind.PHONE else "Android com Android Auto"
        box.append(Gtk.Label(label=f"Requer {requirement}.", css_classes=["caption", "dim-label"]))

        copy = Gtk.Button(label="Copiar link", css_classes=["pill"])
        copy.connect("clicked", lambda *_: window.copy(url, "Link copiado"))
        page = Gtk.Button(label="Ver página de download", css_classes=["pill", "flat"])
        page.connect("clicked", lambda *_: window.open_uri(f"{app.page}/releases/latest"))
        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        buttons.append(copy)
        buttons.append(page)
        box.append(buttons)

        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
