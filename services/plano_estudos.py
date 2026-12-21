import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

FASES = [
    {"nome": "Leitura do edital e base teórica", "cor": "#2f6db5"},
    {"nome": "Pré-projeto e documentação", "cor": "#d98324"},
    {"nome": "Revisão final e preparação", "cor": "#2e9e6b"},
]
CORTE_FASE_1 = 0.60   # as semanas até 60% das horas ficam na fase 1
CORTE_FASE_2 = 0.85   # de 60% a 85% na fase 2; o restante (15%) na fase 3
TOPICOS_PADRAO = "conteúdo programático do edital"
MAX_CHARS_TOPICOS = 140

_RE_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


@dataclass
class Semana:
    numero: int
    inicio: date
    fim: date
    fase: int            # 0, 1 ou 2 (índice em FASES)
    horas: int
    foco: str = ""
    meta: str = ""
    marcos: list[tuple[date, str]] = field(default_factory=list)


@dataclass
class Plano:
    hoje: date
    data_alvo: date
    dias: int
    horas_por_dia: int
    horas_totais: int
    semanas: list[Semana]
    marcos: list[tuple[date, str]]
    topicos: str = ""

    def semanas_da_fase(self, fase: int) -> list[Semana]:
        return [s for s in self.semanas if s.fase == fase]

    def horas_da_fase(self, fase: int) -> int:
        return sum(s.horas for s in self.semanas_da_fase(fase))


def parse_data(texto: str) -> date:
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        raise ValueError(f"Data '{texto}' inválida. Use o formato DD/MM/AAAA.") from None


def _limpar_topicos(topicos: str) -> str:
    topicos = " ".join((topicos or "").split())
    if not topicos or topicos.lower() == TOPICOS_PADRAO:
        return ""
    if len(topicos) > MAX_CHARS_TOPICOS:
        topicos = topicos[:MAX_CHARS_TOPICOS - 3].rstrip() + "..."
    return topicos


def _textos_semana(fase: int, pos: int, total: int, topicos: str) -> tuple[str, str]:
    primeira, ultima = pos == 0, pos == total - 1
    if fase == 0:
        if primeira:
            return ("Leitura do edital",
                    "Ler o edital completo e anotar prazos, critérios e documentos exigidos.")
        estudo = (f"Estudar: {topicos}." if topicos
                  else "Estudar o conteúdo e a bibliografia indicados no edital.")
        return "Base teórica", f"{estudo} Fazer resumos."
    if fase == 1:
        if primeira:
            return ("Esboço do pré-projeto",
                    "Definir o tema e escrever o esboço do pré-projeto; listar os documentos exigidos.")
        if ultima:
            return "Finalização", "Finalizar o pré-projeto e conferir toda a documentação."
        return ("Redação e documentos",
                "Redigir e refinar o pré-projeto; reunir e organizar os documentos.")
    if ultima:
        return ("Conferência final",
                "Revisão geral e conferência de prazos, documentos e envio conforme o edital oficial.")
    return "Revisão", "Revisar o material estudado e ensaiar a apresentação ou a entrevista."


def gerar_plano(
    data_alvo: date,
    horas_por_dia: int = 2,
    topicos: str = "",
    marcos: list[tuple[date, str]] | None = None,
    hoje: date | None = None,
) -> Plano:
    hoje = hoje or date.today()
    if not 1 <= horas_por_dia <= 12:
        raise ValueError("horas_por_dia deve estar entre 1 e 12.")
    dias = (data_alvo - hoje).days
    if dias < 1:
        raise ValueError(
            f"A data-alvo ({data_alvo:%d/%m/%Y}) precisa ser posterior a hoje ({hoje:%d/%m/%Y})."
        )

    ultimo_dia = data_alvo - timedelta(days=1)
    periodos: list[list[date]] = []
    inicio = hoje
    while inicio <= ultimo_dia:
        fim = min(inicio + timedelta(days=6), ultimo_dia)
        periodos.append([inicio, fim])
        inicio = fim + timedelta(days=1)
    if len(periodos) > 1 and (periodos[-1][1] - periodos[-1][0]).days + 1 < 3:
        ultimo = periodos.pop()
        periodos[-1][1] = ultimo[1]

    horas = [((fim - ini).days + 1) * horas_por_dia for ini, fim in periodos]
    total = sum(horas)

    fases, acumulado = [], 0
    for h in horas:
        meio = (acumulado + h / 2) / total
        fases.append(0 if meio < CORTE_FASE_1 else 1 if meio < CORTE_FASE_2 else 2)
        acumulado += h
    n = len(periodos)
    if n >= 3:
        fases[0], fases[-1] = 0, 2
        if 1 not in fases:
            fases[n // 2] = 1

    semanas = [
        Semana(numero=i + 1, inicio=ini, fim=fim, fase=fases[i], horas=horas[i])
        for i, (ini, fim) in enumerate(periodos)
    ]

    topicos = _limpar_topicos(topicos)
    for fase in range(len(FASES)):
        da_fase = [s for s in semanas if s.fase == fase]
        for pos, semana in enumerate(da_fase):
            semana.foco, semana.meta = _textos_semana(fase, pos, len(da_fase), topicos)

    marcos_validos = sorted(
        {(d, t) for d, t in (marcos or []) if hoje <= d <= data_alvo},
        key=lambda m: (m[0], m[1]),
    )
    for d, texto in marcos_validos:
        semana = next((s for s in semanas if s.inicio <= d <= s.fim), semanas[-1])
        semana.marcos.append((d, texto))

    return Plano(
        hoje=hoje, data_alvo=data_alvo, dias=dias, horas_por_dia=horas_por_dia,
        horas_totais=total, semanas=semanas, marcos=marcos_validos, topicos=topicos,
    )


def marcos_do_resumo(resumo: dict) -> list[tuple[date, str]]:
    marcos = []
    for p in resumo.get("prazos") or []:
        if isinstance(p, dict):
            evento, texto = str(p.get("evento", "")).strip(), str(p.get("data", ""))
        else:
            texto = str(p)
            evento = _RE_DATA.sub("", texto).strip(" -:|")
        datas = []
        for dd, mm, aaaa in _RE_DATA.findall(texto):
            try:
                datas.append(date(int(aaaa), int(mm), int(dd)))
            except ValueError:
                continue
        if not datas or not evento:
            continue
        marcos.append((datas[0], evento) if len(datas) == 1
                      else (datas[-1], f"{evento} (prazo final)"))
    return marcos


def resumo_semanal(plano: Plano, limite: int = 10) -> str:
    linhas = []
    for s in plano.semanas[:limite]:
        linha = (f"Semana {s.numero} ({s.inicio:%d/%m} a {s.fim:%d/%m}) | "
                 f"Fase {s.fase + 1} | {s.horas}h | {s.foco}")
        if s.marcos:
            linha += " | Marcos: " + "; ".join(f"{d:%d/%m} {t}" for d, t in s.marcos)
        linhas.append(linha)
    if len(plano.semanas) > limite:
        linhas.append(f"... (+{len(plano.semanas) - limite} semanas; {len(plano.semanas)} no total)")
    return "\n".join(linhas)