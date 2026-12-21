from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle

from services.pdf_saida import (
    CORPO,
    LARGURA_UTIL,
    PEQUENO,
    SECAO,
    _aviso,
    _cabecalho,
    _construir,
    _Marca,
    _t,
)
from services.plano_estudos import FASES, Plano

CARD_NUM = ParagraphStyle("card_num", parent=CORPO, fontName="Helvetica-Bold", fontSize=18,
                          leading=22, alignment=TA_CENTER, textColor=colors.HexColor("#1f3a5f"))
CARD_ROT = ParagraphStyle("card_rot", parent=CORPO, fontSize=8.5, leading=11,
                          alignment=TA_CENTER, textColor=colors.HexColor("#555555"))
CAB_TAB = ParagraphStyle("cab_tab", parent=CORPO, fontName="Helvetica-Bold", fontSize=8.5,
                         leading=11, textColor=colors.white)
CEL = ParagraphStyle("cel", parent=CORPO, fontSize=8.5, leading=11)

NOTA = ("Cronograma calculado a partir da data-alvo e da carga horária informadas; ajuste conforme "
        "sua rotina. Os marcos vêm do resumo do edital: confirme as datas no edital oficial.")

COL_WIDTHS = [1.5 * cm, 3.4 * cm, 3.1 * cm, 1.3 * cm, 6.5 * cm, 1.2 * cm]  # soma = 17 cm


class _BarraFases(Flowable):

    def __init__(self, segmentos: list[tuple[float, str]], largura: float, altura: float = 14):
        super().__init__()
        self.segmentos, self.largura, self.altura = segmentos, largura, altura

    def wrap(self, largura, altura):
        return self.largura, self.altura

    def draw(self):
        c, x = self.canv, 0.0
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.5)
        for fracao, cor in self.segmentos:
            largura = self.largura * fracao
            c.setFillColor(colors.HexColor(cor))
            c.rect(x, 0, largura, self.altura, fill=1, stroke=1)
            x += largura


def _fmt(d: date, ano_ref: int) -> str:
    return f"{d:%d/%m}" + (f"/{d:%y}" if d.year != ano_ref else "")


def _cartoes(plano: Plano) -> Table:
    itens = [
        (str(plano.dias), "dias restantes"),
        (f"{plano.horas_totais} h", "horas de estudo"),
        (f"{plano.horas_por_dia} h/dia", "carga diária"),
        (f"{plano.data_alvo:%d/%m/%Y}", "data-alvo"),
    ]
    celulas = [[Paragraph(_t(n), CARD_NUM), Paragraph(_t(r), CARD_ROT)] for n, r in itens]
    tabela = Table([celulas], colWidths=[LARGURA_UTIL / 4] * 4)
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef3fa")),
        ("LINEAFTER", (0, 0), (-2, -1), 4, colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tabela


def _barra_e_legenda(plano: Plano) -> list:
    ativas = [(i, plano.horas_da_fase(i), len(plano.semanas_da_fase(i)))
              for i in range(len(FASES)) if plano.semanas_da_fase(i)]
    total = plano.horas_totais
    barra = _BarraFases([(h / total, FASES[i]["cor"]) for i, h, _ in ativas], LARGURA_UTIL)

    celulas = []
    for i, horas, n in ativas:
        pct = round(100 * horas / total)
        celulas.append(Paragraph(
            f"<b>Fase {i + 1}</b> · {_t(FASES[i]['nome'])}<br/>"
            f"{horas} h ({pct}%) · {n} semana{'s' if n != 1 else ''}", CEL))
    legenda = Table([celulas], colWidths=[LARGURA_UTIL / len(celulas)] * len(celulas))
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 2),
    ]
    for col, (i, _, _) in enumerate(ativas):
        estilo.append(("LINEABOVE", (col, 0), (col, 0), 3, colors.HexColor(FASES[i]["cor"])))
    legenda.setStyle(TableStyle(estilo))
    return [Spacer(1, 4), barra, legenda]


def _tabela_fase(plano: Plano, i: int) -> Table:
    semanas = plano.semanas_da_fase(i)
    n, ano = len(semanas), plano.data_alvo.year
    titulo = (f"Fase {i + 1} · {FASES[i]['nome']}  |  "
              f"{n} semana{'s' if n != 1 else ''}  |  {plano.horas_da_fase(i)} h")
    linhas = [
        [Paragraph(_t(titulo), CAB_TAB)] + [""] * 5,
        [Paragraph(h, CAB_TAB) for h in ("Semana", "Período", "Foco", "Horas", "Meta", "Feito")],
    ]
    destaque = []
    for s in semanas:
        periodo = (_fmt(s.inicio, ano) if s.inicio == s.fim
                   else f"{_fmt(s.inicio, ano)} a {_fmt(s.fim, ano)}")
        meta = _t(s.meta)
        for d, texto in s.marcos:
            meta += f"<br/><b><font color='#8a5a00'>Marco {_fmt(d, ano)}:</font></b> {_t(texto)}"
        linhas.append([
            Paragraph(f"<b>{s.numero}</b>", CEL), Paragraph(periodo, CEL),
            Paragraph(_t(s.foco), CEL), Paragraph(f"{s.horas} h", CEL),
            Paragraph(meta, CEL), _Marca("vazia", "#444444", 9),
        ])
        if s.marcos:
            destaque.append(len(linhas) - 1)

    borda = colors.HexColor("#d5dae1")
    estilo = [
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(FASES[i]["cor"])),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#44546a")),
        ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#f4f6f9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (5, 2), (5, -1), "CENTER"),
        ("LINEBELOW", (0, 2), (-1, -1), 0.25, borda),
        ("BOX", (0, 0), (-1, -1), 0.5, borda),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    estilo += [("BACKGROUND", (0, r), (-1, r), colors.HexColor("#fff6d6")) for r in destaque]
    tabela = Table(linhas, colWidths=COL_WIDTHS, repeatRows=2)
    tabela.setStyle(TableStyle(estilo))
    return tabela


def _secao_marcos(plano: Plano) -> list:
    if not plano.marcos:
        return []
    linhas = [[Paragraph(f"<b>{d:%d/%m/%Y}</b>", CEL), Paragraph(_t(texto), CEL)]
              for d, texto in plano.marcos]
    tabela = Table(linhas, colWidths=[3 * cm, LARGURA_UTIL - 3 * cm])
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff6d6")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e0c36a")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return [Spacer(1, 6), Paragraph("Marcos do edital no período", SECAO), tabela]


def gerar_pdf_plano(plano: Plano, edital: str, nivel: str = "Mestrado") -> bytes:
    story = _cabecalho("Plano de Estudos Personalizado", edital, nivel)
    story += [_aviso(), Spacer(1, 10), _cartoes(plano), Spacer(1, 10)]
    story += _barra_e_legenda(plano)
    if plano.topicos:
        story += [Spacer(1, 6), Paragraph(f"<b>Tópicos de estudo:</b> {_t(plano.topicos)}", CORPO)]
    story += [Spacer(1, 6), Paragraph(_t(NOTA), PEQUENO)]
    for i in range(len(FASES)):
        if plano.semanas_da_fase(i):
            story += [Spacer(1, 12), _tabela_fase(plano, i)]
    story += _secao_marcos(plano)
    return _construir(story, f"Plano de Estudos - {Path(edital).stem}")