"""Ferramentas (Tools) do Agente BolsaCheck com validação Pydantic (R1 e R4)."""

import json
import os
import smtplib
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

import config
from core.rag import buscar
from services.analisador_edital import analisar_compatibilidade, resumir_edital
from services.pdf_saida import (
    _aviso,
    _cabecalho,
    _construir,
    _secao_lista,
    _secao_texto,
    gerar_pdf_checklist,
    nome_pdf,
    salvar_pdf,
)
from services.pdf_plano import gerar_pdf_plano
from services.plano_estudos import gerar_plano, marcos_do_resumo, parse_data, resumo_semanal


class BuscaEditalArgs(BaseModel):
    pergunta: str = Field(..., description="Pergunta ou termo específico para buscar no edital ativo.")


class ElegibilidadeArgs(BaseModel):
    nivel: str = Field(default="Mestrado", description="Nível pretendido: Mestrado ou Doutorado.")
    curso_graduacao: str = Field(default="não informado", description="Curso de graduação do candidato.")
    situacao_graduacao: str = Field(default="Concluída", description="Concluída, Cursando ou Não concluída.")
    vinculo_empregaticio: str = Field(default="Sem vínculo", description="Sem vínculo, CLT ou Servidor público.")
    dedicacao_exclusiva: str = Field(default="Sim", description="Sim, Não ou Não sei.")
    documentos_que_possui: str = Field(default="não informado", description="Lista de documentos que o candidato já tem.")


class PrazoEstudosArgs(BaseModel):
    data_alvo: str = Field(..., description="Data limite de inscrição ou da prova no formato DD/MM/AAAA.")
    horas_por_dia: int = Field(default=2, ge=1, le=12, description="Horas diárias disponíveis para estudo (1 a 12).")
    topicos_edital: str = Field(default="Conteúdo programático do edital", description="Principais assuntos cobrados.")


class GerarDocumentosArgs(BaseModel):
    nivel: str = Field(default="Mestrado", description="Mestrado ou Doutorado.")
    curso_graduacao: str = Field(default="não informado", description="Curso de graduação.")
    situacao_graduacao: str = Field(default="Concluída", description="Situação da graduação.")
    vinculo_empregaticio: str = Field(default="Sem vínculo", description="Vínculo empregatício.")
    documentos_que_possui: str = Field(default="não informado", description="Documentos que já possui.")
    plano_estudos_texto: str = Field(default="", description="(Legado) Texto livre de plano de estudos. Prefira informar data_alvo: o sistema calcula o cronograma.")
    data_alvo: str = Field(default="", description="Data-alvo DD/MM/AAAA (fim da inscrição ou prova). Se informada, o SISTEMA calcula o plano de estudos semanal em PDF; não escreva o cronograma.")
    horas_por_dia: int = Field(default=2, ge=1, le=12, description="Horas diárias de estudo (1 a 12), usadas no plano de estudos.")
    topicos_edital: str = Field(default="", description="Assuntos de estudo. Preencha somente com o que aparece no edital ou foi dito pelo usuário; senão deixe vazio.")

    @field_validator("data_alvo")
    @classmethod
    def _validar_data_alvo(cls, valor: str) -> str:
        valor = (valor or "").strip()
        if valor:
            parse_data(valor)  # ValueError vira erro de validação do Pydantic
        return valor


class EnviarEmailArgs(BaseModel):
    destinatario: str = Field(..., description="Endereço de e-mail do candidato.")
    assunto: str = Field(default="BolsaCheck - Seu Dossiê e Plano de Estudos", description="Assunto do e-mail.")
    resumo_mensagem: str = Field(default="Segue em anexo o dossiê gerado pelo BolsaCheck.", description="Texto principal do corpo do e-mail.")
    anexar_ultimos_pdfs: bool = Field(default=True, description="Se True, anexa os PDFs gerados na pasta saidas/.")


def tool_buscar_no_edital(colecao: str, args: BuscaEditalArgs) -> str:
    trechos = buscar(colecao, args.pergunta, k=5)
    if not trechos:
        return "Nenhum trecho relevante encontrado no edital."
    saida = list()
    for t in trechos:
        saida.append(f"[Página {t['pagina']}] {t['texto']}")
    return "\n\n".join(saida)


def tool_verificar_elegibilidade(colecao: str, args: ElegibilidadeArgs) -> str:
    perfil = {
        "nivel": args.nivel,
        "curso_graduacao": args.curso_graduacao,
        "situacao_graduacao": args.situacao_graduacao,
        "vinculo_empregaticio": args.vinculo_empregaticio,
        "dedicacao_exclusiva": args.dedicacao_exclusiva,
        "documentos_que_possui": args.documentos_que_possui,
    }
    resultado = analisar_compatibilidade(colecao, perfil)
    return json.dumps(resultado, ensure_ascii=False)


def tool_calcular_prazo_e_estudos(args: PrazoEstudosArgs) -> str:
    hoje = date.today()
    try:
        alvo = datetime.strptime(args.data_alvo.strip(), "%d/%m/%Y").date()
    except ValueError:
        return f"Erro: data '{args.data_alvo}' inválida. Use o formato DD/MM/AAAA."

    dias_restantes = (alvo - hoje).days
    if dias_restantes < 0:
        return f"A data {args.data_alvo} já passou há {abs(dias_restantes)} dias (hoje é {hoje:%d/%m/%Y})."

    horas_totais = dias_restantes * args.horas_por_dia
    semanas = max(1, dias_restantes // 7)
    texto = (
        f"Data de hoje: {hoje:%d/%m/%Y} | Data alvo: {alvo:%d/%m/%Y}.\n"
        f"Faltam exatamente {dias_restantes} dias ({semanas} semanas aproximadas).\n"
        f"Com {args.horas_por_dia}h/dia, você terá {horas_totais} horas líquidas de estudo.\n"
        f"Sugestão de divisão para '{args.topicos_edital}':\n"
        f"- 60% do tempo ({int(horas_totais * 0.6)}h): Leitura do edital, teoria e bibliografia base.\n"
        f"- 25% do tempo ({int(horas_totais * 0.25)}h): Elaboração do pré-projeto e organização documental.\n"
        f"- 15% do tempo ({int(horas_totais * 0.15)}h): Revisão final e simulados/entrevista."
    )
    try:
        plano = gerar_plano(alvo, args.horas_por_dia)
        texto += "\n\nCronograma semanal calculado pelo sistema:\n" + resumo_semanal(plano)
        texto += "\n(Para gerar o PDF do plano, use gerar_documentos_candidato informando data_alvo e horas_por_dia.)"
    except ValueError:
        pass
    return texto


def _gerar_pdf_plano_estudos(texto_plano: str, nome_edital: str, nivel: str) -> bytes:
    story = _cabecalho("Plano de Estudos Personalizado", nome_edital, nivel) + [_aviso()]
    linhas = [linha.strip() for linha in texto_plano.split("\n") if linha.strip()]
    story += _secao_lista("Cronograma e Metas", linhas) if linhas else _secao_texto("Plano", texto_plano)
    return _construir(story, f"Plano de Estudos - {Path(nome_edital).stem}")


def tool_gerar_documentos_candidato(colecao: str, nome_edital: str, args: GerarDocumentosArgs) -> str:
    """AÇÃO COM EFEITO: Grava PDFs na pasta saidas/ (exige confirmação humana)."""
    alvo = None
    if args.data_alvo:
        alvo = parse_data(args.data_alvo)
        if (alvo - date.today()).days < 1:
            return (f"Erro: a data-alvo {args.data_alvo} precisa ser futura (hoje é {date.today():%d/%m/%Y}). "
                    "Nenhum arquivo foi gerado.")

    arquivos_gerados = list()
    perfil = {
        "nivel": args.nivel,
        "curso_graduacao": args.curso_graduacao,
        "situacao_graduacao": args.situacao_graduacao,
        "vinculo_empregaticio": args.vinculo_empregaticio,
        "documentos_que_possui": args.documentos_que_possui,
    }
    compat = analisar_compatibilidade(colecao, perfil)
    resumo = resumir_edital(colecao, args.nivel)

    pdf_check = gerar_pdf_checklist(compat, nome_edital, args.nivel, resumo=resumo)
    caminho_check = salvar_pdf(pdf_check, nome_pdf("checklist_agente", nome_edital, args.nivel))
    arquivos_gerados.append(str(caminho_check.name))

    if alvo is not None:
        plano = gerar_plano(alvo, args.horas_por_dia, topicos=args.topicos_edital,
                            marcos=marcos_do_resumo(resumo))
        pdf_plano = gerar_pdf_plano(plano, nome_edital, args.nivel)
        caminho_plano = salvar_pdf(pdf_plano, nome_pdf("plano_estudos", nome_edital, args.nivel))
        arquivos_gerados.append(str(caminho_plano.name))
    elif args.plano_estudos_texto.strip():
        pdf_plano = _gerar_pdf_plano_estudos(args.plano_estudos_texto, nome_edital, args.nivel)
        caminho_plano = salvar_pdf(pdf_plano, nome_pdf("plano_estudos", nome_edital, args.nivel))
        arquivos_gerados.append(str(caminho_plano.name))

    return f"Arquivos salvos com sucesso na pasta saidas/: {', '.join(arquivos_gerados)}"


def tool_enviar_dossie_email(args: EnviarEmailArgs) -> str:
    msg = EmailMessage()
    msg["Subject"] = args.assunto
    msg["From"] = (os.getenv("SMTP_USER") or "bolsacheck@ifpe.edu.br").strip()
    msg["To"] = args.destinatario
    msg.set_content(args.resumo_mensagem)

    anexados = list()
    if args.anexar_ultimos_pdfs and config.SAIDAS_DIR.exists():
        pdfs = sorted(config.SAIDAS_DIR.glob("*.pdf"), key=os.path.getmtime, reverse=True)[:2]
        for pdf_path in pdfs:
            msg.add_attachment(
                pdf_path.read_bytes(),
                maintype="application",
                subtype="pdf",
                filename=pdf_path.name,
            )
            anexados.append(pdf_path.name)

    smtp_host = (os.getenv("SMTP_HOST") or "").replace("https://", "").replace("http://", "").strip().rstrip("/")
    if smtp_host == "gmail.com":
        smtp_host = "smtp." + "gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = (os.getenv("SMTP_USER") or "").strip()
    smtp_pass = (os.getenv("SMTP_PASS") or "").replace(" ", "").strip()

    if smtp_host and smtp_user and smtp_pass:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return f"E-mail enviado para {args.destinatario} com anexos: {anexados}."

    config.SAIDAS_DIR.mkdir(parents=True, exist_ok=True)
    eml_path = config.SAIDAS_DIR / f"email_para_{args.destinatario.replace('@', '_')}.eml"
    eml_path.write_bytes(msg.as_bytes())
    return f"Arquivo de e-mail salvo em saidas/{eml_path.name} com anexos: {anexados}."


FERRAMENTAS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "buscar_no_edital",
            "description": "Busca informações, datas, regras, bibliografia ou critérios dentro do PDF do edital ativo (RAG).",
            "parameters": BuscaEditalArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verificar_elegibilidade",
            "description": "Compara o perfil do candidato com os requisitos formais do edital.",
            "parameters": ElegibilidadeArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calcular_prazo_e_estudos",
            "description": "Calcula quantos dias faltam até uma data (DD/MM/AAAA) e estrutura um plano de estudos.",
            "parameters": PrazoEstudosArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerar_documentos_candidato",
            "description": "AÇÃO COM EFEITO: Gera e salva PDFs (checklist e plano de estudos semanal) na pasta saidas/. Para o plano de estudos, informe data_alvo (DD/MM/AAAA) e horas_por_dia: o sistema calcula o cronograma; não escreva o cronograma você mesmo.",
            "parameters": GerarDocumentosArgs.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enviar_dossie_email",
            "description": "AÇÃO COM EFEITO: Envia os documentos e o resumo por e-mail para o candidato.",
            "parameters": EnviarEmailArgs.model_json_schema(),
        },
    },
]

ACOES_COM_EFEITO = {"gerar_documentos_candidato", "enviar_dossie_email"}


def executar_ferramenta(nome: str, argumentos_json: str, colecao: str, nome_edital: str) -> str:
    dados = json.loads(argumentos_json or "{}")
    if nome == "buscar_no_edital":
        return tool_buscar_no_edital(colecao, BuscaEditalArgs(**dados))
    if nome == "verificar_elegibilidade":
        return tool_verificar_elegibilidade(colecao, ElegibilidadeArgs(**dados))
    if nome == "calcular_prazo_e_estudos":
        return tool_calcular_prazo_e_estudos(PrazoEstudosArgs(**dados))
    if nome == "gerar_documentos_candidato":
        return tool_gerar_documentos_candidato(colecao, nome_edital, GerarDocumentosArgs(**dados))
    if nome == "enviar_dossie_email":
        return tool_enviar_dossie_email(EnviarEmailArgs(**dados))
    raise ValueError(f"Ferramenta desconhecida: {nome}")