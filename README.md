# Shovelcheco Hub

[![Versão](https://img.shields.io/github/v/release/shovelcheco2/shovelcheco-hub?label=vers%C3%A3o)](https://github.com/shovelcheco2/shovelcheco-hub/releases/latest)
[![Plataforma](https://img.shields.io/badge/plataforma-GNOME-informational)](#requisitos)
[![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)](LICENSE)

Vitrine dos meus apps. Os de Linux e GNOME instalam, atualizam e saem com um
clique; os de outras plataformas levam à página de download.

![Tela inicial com os dez apps em grade, abas Todos, Computador, Extensões e Celular e web no topo, cada cartão com estado, versão e botão Abrir, e a barra de status no rodapé](docs/janela.png)

- Barra de status no rodapé: tudo em dia, atualizações disponíveis ou sem conexão
- Todos os apps numa grade, com abas por tipo, estado, versão instalada e versão nova em cada cartão
- Botão no próprio cartão para abrir, instalar ou atualizar
- Página de cada app com captura de tela, recursos, notas da última versão e botão para abrir
- Apps de Android instalados no celular por código QR
- Atualizar tudo de uma vez, pela barra de status
- Avisa quando há versão nova do próprio Hub e se atualiza com um clique
- Instala sempre a última versão publicada, não o código em desenvolvimento
- Remove pelo próprio instalador de cada app, mantendo preferências e dados

| Página de um app | Instalar no celular |
|---|---|
| ![Página do Dock Dodger no tema escuro: recursos e notas da versão à esquerda, detalhes da instalação à direita](docs/detalhe.png) | ![Código QR para baixar o Lume, com a explicação de como instalar e o botão Copiar link](docs/celular.png) |

## Instalação

```bash
curl -fsSL https://raw.githubusercontent.com/shovelcheco2/shovelcheco-hub/main/instalar.sh | bash
```

Instala em `~/.local`, sem `sudo`. Também dá para baixar o código de uma
[release](https://github.com/shovelcheco2/shovelcheco-hub/releases/latest) e
rodar `./instalar.sh` dentro da pasta.

Rodar sem instalar:

```bash
git clone https://github.com/shovelcheco2/shovelcheco-hub.git
cd shovelcheco-hub
python3 -m shovelcheco_hub
```

Desinstalar: `./instalar.sh --remover`. Os apps instalados por ele continuam no
lugar.

### Requisitos

Python 3.10+, GTK 4.14+, libadwaita 1.6+ e libsoup 3. No Ubuntu:
`sudo apt install python3-gi gir1.2-adw-1 gir1.2-soup-3.0`. Para o código QR,
`python3-qrcode` (opcional; sem ele, o Hub oferece copiar o link). Testado no GNOME 50
(Ubuntu 26.04).

## Uso

Um selo verde no ícone marca o que está instalado; um selo na cor de destaque
marca versão nova. O botão do cartão faz a ação mais comum direto. Clique no
cartão para abrir a página do app, com os botões **Instalar**, **Atualizar** ou
**Abrir**, a lixeira para remover e o ícone do GitHub para o código. Abaixo vêm os recursos, as notas da última versão e os detalhes:
versão instalada, onde instala e licença.

- Nexo, Unveil, Mosaico, Duplex, Waytempo, Verso e as extensões instalam em
  `~/.local`, sem senha. As extensões ativam depois de sair e entrar de novo; o Hub avisa e
  oferece **Sair agora**.
- NotePlain instala pelo pacote `.deb` da última versão, com a senha de
  administrador. Fora do Ubuntu e do Debian, o botão leva à página de download.
- Lume e os apps de celular do Verso (para o Android Auto) e do Duplex mostram um
  código QR: aponte a câmera do celular, baixe o `.apk` e permita a instalação
  quando o Android perguntar.

| Atalho | Ação |
|---|---|
| `Ctrl+R` ou `F5` | Procurar atualizações |
| `Ctrl+W` | Fechar a janela |
| `Ctrl+Q` | Sair |

## Privacidade

O Hub só conversa com o GitHub: consulta a última versão de cada app, baixa o
pacote dela e, ao abrir a página de um app, o README, a captura de tela e as
notas da versão. Não há conta, telemetria nem outro servidor. As versões instaladas por
ele ficam em `~/.local/state/shovelcheco-hub/instalados.json`.

Instalar um app roda o `instalar.sh` dele, da versão publicada, com as suas
permissões de usuário. Só o NotePlain usa a senha de administrador, para o
`apt-get` instalar o pacote `.deb` baixado da release.

## Desenvolvimento

```bash
python3 -m shovelcheco_hub     # roda do repositório
python3 -m pytest              # testes
SHOVELCHECO_HUB_DEBUG=1 python3 -m shovelcheco_hub
```

A lista de apps fica em `shovelcheco_hub/catalog.py` e os ícones em
`shovelcheco_hub/icones/`, com o nome do repositório.

A descrição, os recursos e a captura da página de cada app vêm do `README.md`
do repositório, do trecho antes do primeiro `##`: os parágrafos de texto, os
itens de lista e a primeira imagem. O que faltar ali sai do catálogo. O
arquivo baixado da release é escolhido pelo final do nome (`.apk`,
`_amd64.deb`), então publicar uma versão nova não exige mexer no Hub.

## Créditos

Desenvolvido com auxílio de ferramentas de IA.

Ícone do GitHub: marca do [Octicons](https://github.com/primer/octicons), licença MIT.

## Licença

[MIT](LICENSE)
