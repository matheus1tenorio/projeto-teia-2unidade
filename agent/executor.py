from datetime import date

import config
from agent.ferramentas import (
    ACOES_COM_EFEITO,
    FERRAMENTAS_SCHEMA,
    executar_ferramenta,
)
from core.rag import _get_llm

MAX_ITERACOES = 6
JANELA_MEMORIA = 8

SYSTEM_AGENTE = f"""Voce e o assistente do BolsaCheck (data atual: {date.today():%d/%m/%Y}).
Ajude candidatos de pos-graduacao a consultar editais, verificar requisitos, calcular prazos, montar planos de estudo, gerar PDFs e enviar por e-mail.

Regras:
1. Use 'buscar_no_edital' para consultar datas, regras ou conteudo do edital.
2. Use 'verificar_elegibilidade' quando o candidato informar seu perfil.
3. Use 'calcular_prazo_e_estudos' para calcular dias restantes e montar cronogramas.
4. Use 'gerar_documentos_candidato' para salvar checklist e plano de estudos em PDF.
5. Use 'enviar_dossie_email' quando o usuario informar um e-mail para envio (execute depois de gerar os PDFs).
6. Ao finalizar, apresente um resumo claro com a elegibilidade, a contagem de dias, o plano de estudos e os arquivos gerados.
7. Responda somente com base no edital e nao invente informacoes.
"""

def executar_agente(
    historico_mensagens: list[dict],
    colecao: str,
    nome_edital: str,
    acao_aprovada: dict | None = None,
) -> dict:
    trajetoria = list()

    mensagens = [{"role": "system", "content": SYSTEM_AGENTE}]
    for m in historico_mensagens[-JANELA_MEMORIA:]:
        mensagens.append({"role": m["role"], "content": m["content"]})

    if acao_aprovada:
        nome_fn = acao_aprovada["nome"]
        args_str = acao_aprovada["argumentos"]
        try:
            resultado = executar_ferramenta(nome_fn, args_str, colecao, nome_edital)
        except Exception as e:
            resultado = f"Erro ao executar {nome_fn}: {e}"

        trajetoria.append({
            "passo": 1,
            "ferramenta": nome_fn,
            "argumentos": args_str,
            "resultado": resultado,
            "confirmado_humano": True,
        })
        mensagens.append({
            "role": "assistant",
            "content": f"Acao '{nome_fn}' aprovada pelo usuario e executada com sucesso. Resultado: {resultado}. Continue atendendo ao restante do pedido do usuario.",
        })

    client = _get_llm()
    passo_inicial = len(trajetoria) + 1

    for passo in range(passo_inicial, MAX_ITERACOES + 1):
        kwargs = dict(
            model=config.LLM_MODEL,
            messages=mensagens,
            tools=FERRAMENTAS_SCHEMA,
            tool_choice="auto",
            temperature=0.1,
            max_tokens=config.MAX_TOKENS_RESPOSTA,
        )
        if config.DESATIVAR_RACIOCINIO:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}

        resp = client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message

        if not msg.tool_calls:
            return {
                "resposta": (msg.content or "").strip() or "Concluido.",
                "trajetoria": trajetoria,
                "pendente": None,
            }

        mensagens.append(msg.model_dump(exclude_none=True))

        for tool_call in msg.tool_calls:
            nome_fn = tool_call.function.name
            args_str = tool_call.function.arguments

            if nome_fn in ACOES_COM_EFEITO:
                trajetoria.append({
                    "passo": passo,
                    "ferramenta": nome_fn,
                    "argumentos": args_str,
                    "resultado": "Aguardando confirmacao do usuario",
                })
                return {
                    "resposta": None,
                    "trajetoria": trajetoria,
                    "pendente": {
                        "nome": nome_fn,
                        "argumentos": args_str,
                    },
                }

            try:
                resultado = executar_ferramenta(nome_fn, args_str, colecao, nome_edital)
            except Exception as e:
                resultado = f"Erro na ferramenta: {e}"

            trajetoria.append({
                "passo": passo,
                "ferramenta": nome_fn,
                "argumentos": args_str,
                "resultado": resultado,
            })

            mensagens.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": resultado,
            })

    return {
        "resposta": "Limite de passos atingido. Tente dividir o pedido em partes menores.",
        "trajetoria": trajetoria,
        "pendente": None,
    }
