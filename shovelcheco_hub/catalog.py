import enum
from dataclasses import dataclass
from pathlib import Path

OWNER = "shovelcheco2"
ICONS = Path(__file__).parent / "icones"


class Kind(enum.Enum):
    LOCAL = "local"
    EXTENSION = "extension"
    PACKAGE = "package"
    PHONE = "phone"


@dataclass(frozen=True)
class App:
    repo: str
    name: str
    summary: str
    description: str
    platform: str
    kind: Kind
    screenshot: str = ""
    marker: str | None = None
    version_key: str | None = None
    desktop_id: str | None = None
    open_action: str | None = None
    usage: str = ""
    package: str | None = None
    asset: str | None = None
    url: str | None = None
    features: tuple[str, ...] = ()
    license: str = "MIT"

    @property
    def page(self) -> str:
        return f"https://github.com/{OWNER}/{self.repo}"

    @property
    def scripted(self) -> bool:
        return self.kind in (Kind.LOCAL, Kind.EXTENSION)

    @property
    def tracked(self) -> bool:
        return self.scripted or self.kind is Kind.PACKAGE

    @property
    def phone_app(self) -> bool:
        return self.asset == ".apk"

    @property
    def uuid(self) -> str:
        return f"{self.repo}@{OWNER}.github.io"

    @property
    def icon(self) -> Path:
        svg = ICONS / f"{self.repo}.svg"
        return svg if svg.is_file() else ICONS / f"{self.repo}.png"

    def screenshot_url(self, path: str) -> str:
        return f"https://raw.githubusercontent.com/{OWNER}/{self.repo}/main/{path}"


def extension(repo: str, name: str, summary: str, description: str, features: tuple[str, ...],
              shell: str = "50", screenshot: str = "") -> App:
    return App(repo, name, summary, description, f"Extensão do GNOME {shell}", Kind.EXTENSION, screenshot,
               marker=f"gnome-shell/extensions/{repo}@{OWNER}.github.io/metadata.json", features=features)


APPS = (
    App("nexo", "Nexo", "Busca rápida",
        "Um atalho abre uma barra no meio da tela para abrir apps, achar arquivos, mudar "
        "configurações e fazer contas sem tirar as mãos do teclado.",
        "GNOME", Kind.LOCAL, "docs/nexo.jpg", marker="nexo/nexo/__init__.py", version_key="__version__",
        desktop_id="io.github.shovelcheco2.Nexo.desktop", open_action="toggle",
        features=("Apps, arquivos, pastas e configurações do sistema num lugar só",
                  "Busca dentro de PDFs, textos e planilhas, com o trecho encontrado",
                  "Calculadora no formato brasileiro, conversão de unidades e contas com datas",
                  "Notas rápidas em ~/Notes, compatíveis com o NotePlain",
                  "Aprende com o uso: o que você abre mais sobe na lista")),
    App("unveil", "Unveil", "Prévia de arquivos",
        "Selecione um arquivo no Nautilus e aperte Espaço: o conteúdo aparece numa janela leve, "
        "sem abrir o aplicativo dele. Espaço de novo fecha.",
        "GNOME", Kind.LOCAL, "docs/janela.png", marker="unveil/unveil/__init__.py", version_key="VERSION",
        usage="Para usar, selecione um arquivo no Nautilus e aperte Espaço.",
        features=("Abre e fecha com Espaço; as setas passam para o arquivo ao lado",
                  "Imagens, PDFs, vídeos, áudio, textos, código e documentos do Office",
                  "Lista o conteúdo de ZIP, TAR, RAR, 7z e imagens ISO",
                  "Janela no tamanho do conteúdo, sem moldura")),
    App("mosaico", "Mosaico", "Slideshow em mosaico",
        "Mostra várias fotos e vídeos de uma pasta ao mesmo tempo, lado a lado, sem cortar nenhuma.",
        "Linux", Kind.LOCAL, "docs/mosaico.jpg", marker="mosaico/mosaico.py",
        desktop_id="io.github.shovelcheco2.Mosaico.desktop",
        features=("Fotos e vídeos na mesma sequência",
                  "De 1 a 16 mídias na tela, em quantidade automática ou fixa",
                  "Ordem por nome ou aleatória, com subpastas",
                  "Tela cheia sem controles nem cursor")),
    App("linuxtosh", "Linuxtosh", "Visual do macOS",
        "Aproxima o visual e o uso do macOS no Ubuntu com GNOME. Cada parte é opcional e pode ser desfeita; "
        "ao remover o app, tudo volta como estava.",
        "GNOME 50", Kind.LOCAL, "docs/mesa.jpg", marker="linuxtosh/linuxtosh/__init__.py", version_key="__version__",
        desktop_id="io.github.shovelcheco2.Linuxtosh.desktop",
        usage="Escolha as partes, revise e aplique. Depois saia da sessão e entre de novo.",
        features=("Barra no alto com os menus do programa e Central de controle",
                  "Dock que aumenta os ícones e grade de programas em janela",
                  "Botões de janela, ícones, seta, fonte e cores, em claro e escuro",
                  "Tela de bloqueio com o relógio no alto",
                  "Restaurar devolve tudo como estava")),
    extension("retomada", "Retomada", "Reabre suas janelas",
              "Ao sair ou desligar, marque a opção: no próximo login os apps abrem de novo, cada janela "
              "no lugar em que estava.",
              ("Opção Reabrir janelas ao entrar novamente na tela de sair",
               "Cada janela volta no monitor, posição e tamanho em que estava",
               "Pastas abertas no Nautilus e abas do terminal Ptyxis voltam também"),
              screenshot="docs/sair.png"),
    extension("dock-dodger", "Dock Dodger", "Janelas longe do dock",
              "Quando uma janela abre atrás do dock ou fora da tela, ela é reduzida e movida o mínimo "
              "necessário para caber na área útil.",
              ("Só mexe em janelas novas que não cabem na tela",
               "Move o mínimo necessário e só reduz quando precisa",
               "Funciona com o Ubuntu Dock sempre visível"), shell="45 a 50"),
    extension("show-desktop-corner", "Show Desktop Corner", "Canto da área de trabalho",
              "Leve o mouse ao canto inferior direito para ver a área de trabalho. Leve de novo e as "
              "janelas voltam.",
              ("Minimiza só as janelas da área de trabalho atual",
               "Devolve as janelas com a que estava na frente em foco",
               "Não reage enquanto um app está em tela cheia")),
    App("duplex", "Duplex", "Celular e computador",
        "Conecta o celular Android ao computador pela rede local para trocar arquivos, textos e links "
        "nos dois sentidos, sem conta, servidor externo ou telemetria.",
        "GNOME e Android 14", Kind.LOCAL, "docs/janela.png",
        marker="../lib/duplex/duplex_ui/__main__.py", version_key="VERSION",
        desktop_id="io.github.shovelcheco2.Duplex.desktop", asset=".apk",
        features=("Pareamento por código QR, sem criar conta",
                  "Copiar num aparelho e colar no outro",
                  "Mandar fotos pelo menu Compartilhar do Android",
                  "Bateria do celular no computador")),
    App("waytempo", "Waytempo", "Rotas de estudo",
        "Rotas de estudo de programação a partir de currículos abertos, como o OSSU, com metas diárias "
        "que se ajustam à sua rotina de trabalho.",
        "GNOME", Kind.LOCAL, "docs/inicio.png", marker="waytempo/app/waytempo/__init__.py",
        version_key="__version__", desktop_id="io.github.shovelcheco2.Waytempo.desktop",
        features=("Rotas prontas do OSSU, Universidade Livre, Coding Interview University e The Odin Project",
                  "Meta diária diferente para cada tipo de dia da sua escala",
                  "Tela de estudo com vídeo, timer e anotação lado a lado",
                  "Revisão espaçada, Pomodoro e previsão de conclusão")),
    App("noteplain", "NotePlain", "Notas em texto puro",
        "Cada nota é um arquivo .txt numa pasta comum, salvo automaticamente enquanto você digita.",
        "Linux e Windows", Kind.PACKAGE, "docs/editor.png", desktop_id="NotePlain.desktop",
        package="note-plain", asset="_amd64.deb",
        url=f"https://github.com/{OWNER}/noteplain/releases/latest",
        features=("O título da nota é o nome do arquivo",
                  "Lista de notas com busca por título e conteúdo",
                  "Localizar e substituir",
                  "Tema claro e escuro, fonte e largura do texto ajustáveis")),
    App("lume", "Lume", "Fotos e memórias",
        "Mostra as fotos e vídeos do próprio celular, com coleções, memórias, mapa e busca. Tudo é "
        "processado no aparelho: sem conta, sem servidor, sem nuvem.",
        "Android 14 ou mais novo", Kind.PHONE,
        "fastlane/metadata/android/pt-BR/images/phoneScreenshots/1_fototeca_claro.jpg",
        asset=".apk", url=f"https://github.com/{OWNER}/lume/releases/latest", license="Apache-2.0",
        features=("Memórias e coleções montadas automaticamente",
                  "Busca pelo texto que aparece dentro das fotos",
                  "Rostos, mapa e editor de fotos",
                  "Tudo processado no aparelho, sem conta")),
    App("verso", "Verso", "Letras do Spotify",
        "Letra sincronizada da música que está tocando no Spotify, com fila, busca e playlists. No carro, "
        "funciona no Android Auto com o app para Android.",
        "GNOME e Android Auto", Kind.LOCAL, "docs/janela.png", marker="verso/verso.py", version_key="VERSION",
        desktop_id="io.github.shovelcheco2.Verso.desktop", asset=".apk",
        usage="Abre numa janela do Brave ou do Google Chrome. O app para Android é para usar no carro.",
        features=("Letra sincronizada com a música que está tocando",
                  "Fila, busca e playlists do Spotify",
                  "Janela estreita no canto da tela ou tela cheia",
                  "App para Android Auto, para usar no carro")),
)


HUB = App("shovelcheco-hub", "Shovelcheco Hub", "Vitrine dos apps",
          "Instala, atualiza e remove os apps de Linux e GNOME.", "GNOME", Kind.LOCAL)
