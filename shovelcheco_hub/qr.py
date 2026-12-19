from gi.repository import Gtk

try:
    import qrcode
except ImportError:
    qrcode = None

QUIET_ZONE = 2


def available() -> bool:
    return qrcode is not None


def matrix(text: str) -> list[list[bool]]:
    code = qrcode.QRCode(border=QUIET_ZONE, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(text)
    code.make(fit=True)
    return code.get_matrix()


class QrCode(Gtk.DrawingArea):
    def __init__(self, text: str, size: int = 220) -> None:
        super().__init__(content_width=size, content_height=size, halign=Gtk.Align.CENTER,
                         css_classes=["qr"])
        self.cells = matrix(text)
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"Código QR para {text}"])
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, width: int, height: int) -> None:
        count = len(self.cells)
        side = min(width, height)
        step = side // count
        offset_x = (width - step * count) / 2
        offset_y = (height - step * count) / 2
        # O QR precisa de fundo claro e módulos escuros em qualquer tema para a câmera ler.
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(offset_x, offset_y, step * count, step * count)
        cr.fill()
        cr.set_source_rgb(0, 0, 0)
        for y, row in enumerate(self.cells):
            for x, dark in enumerate(row):
                if dark:
                    cr.rectangle(offset_x + x * step, offset_y + y * step, step, step)
        cr.fill()
