# BolsaCheck 🎓

Assistente de IA (RAG + agente) que ajuda candidatos a mestrado e doutorado a entender editais de pós-graduação e conferir requisitos formais de elegibilidade.

> **Aviso:** o BolsaCheck **não estima chances de aprovação nem de bolsa**. O resultado é preliminar, pode conter erros e não substitui a leitura do edital oficial.

Projeto da disciplina de TEIA (IFPE – Campus Paulista), professor Rodrigo Cesar Lira.
Desenvolvedores: Luciano Gomes da Silva e Matheus Tenório de Farias.

Assista a um vídeo demonstrando o projeto pelo link (coloque a qualidade em 1080p para melhor experiência): https://drive.google.com/file/d/1OPcSp_8oSFzSn5405mWHD41dPKjD0jGj/view?usp=sharing


## O que ele faz

**1ª unidade (LLM que responde)**
- Indexa editais em PDF (chunks por tokens, embeddings locais, ChromaDB) sem reindexar o mesmo arquivo.
- Resume o edital (Mestrado ou Doutorado).
- Compara o perfil do candidato com os requisitos: ✅ atende, ❌ não atende, ⚠️ confirmar, ➖ não se aplica, com justificativa e página.
- Chat com um ou todos os editais, citando edital e página.
- Baixa o resumo e o checklist em PDF.

**2ª unidade (LLM que age)**
- Aba **Assistente**: um pedido em linguagem natural e o agente escolhe as ferramentas, na ordem que achar necessária.
- Calcula prazos e monta um **plano de estudos semanal** (calculado por código, não pelo LLM).
- Gera PDFs (checklist e plano) e **envia o dossiê por e-mail**.
- Toda ação com efeito pede **confirmação humana**.

## O agente

| Ferramenta | Tipo | Função |
|---|---|---|
| `buscar_no_edital` | consulta (RAG agêntico) | Busca trechos do edital ativo |
| `verificar_elegibilidade` | consulta | Compara o perfil com os requisitos |
| `calcular_prazo_e_estudos` | consulta | Dias restantes e cronograma semanal |
| `gerar_documentos_candidato` | **ação** | Salva checklist e plano em PDF (`saidas/`) |
| `enviar_dossie_email` | **ação** | Envia os PDFs por e-mail (SMTP) |

Requisitos da 2ª unidade:
- **R1 – Laço de decisão:** function calling com 5 ferramentas e schemas Pydantic, duas delas com efeito.
- **R2 – Memória:** janela deslizante de 8 mensagens (`JANELA_MEMORIA`), para manter a conversa sem estourar tokens; o RAG virou ferramenta.
- **R3 – Rastreabilidade:** painel "Ver passos executados" com passo, ferramenta, argumentos e resultado.
- **R4 – Segurança:** limite de 6 iterações, validação Pydantic, sem `eval`, confirmação antes de gerar arquivos ou enviar e-mail, credenciais só no `.env`.

**Plano de estudos:** divide o tempo até a data-alvo em semanas com datas reais e três fases (~60% base teórica, ~25% pré-projeto e documentos, ~15% revisão), inclui os prazos do edital como marcos e gera um PDF com tabelas por fase.

## Tecnologias

Python 3.10+, Streamlit, API da NVIDIA (`nvidia/nemotron-3.5-lightning-30b-a3b`, cliente `openai`), `intfloat/multilingual-e5-small` (embeddings locais), ChromaDB, PyMuPDF, ReportLab, Pydantic, SMTP. Hospedagem: AWS EC2 ou máquina local.

## Estrutura

```
projeto-teia/
├── app.py                  # interface Streamlit (Resumo, Compatibilidade, Chat, Assistente)
├── config.py               # configurações (lê o .env)
├── agent/
│   ├── executor.py         # laço do agente, memória, limite de passos, confirmação
│   └── ferramentas.py      # schemas Pydantic e ferramentas
├── core/                   # tokenização, PDF -> chunks, embeddings, RAG
├── services/
│   ├── analisador_edital.py   # resumo e compatibilidade
│   ├── pdf_saida.py           # PDFs de resumo e checklist
│   ├── plano_estudos.py       # cálculo do plano semanal
│   └── pdf_plano.py           # PDF do plano
├── editais/   data/   saidas/   # PDFs, base vetorial e arquivos gerados
└── teste_*.py
```

## Como executar

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Use `reportlab<5` no `requirements.txt` (a série 5 conflita com o Streamlit via Pillow). Na primeira execução, defina `HF_OFFLINE=0` para baixar o modelo de embeddings.

### `.env`

```env
NVIDIA_API_KEY=sua-chave-aqui      # obrigatória
LLM_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
DESATIVAR_RACIOCINIO=1             # recomendado para o Nemotron 3.5
MAX_TOKENS_ANALISE=8192
MAX_TOKENS_RESPOSTA=2048
LLM_TIMEOUT=120
HF_OFFLINE=0
APP_PASSWORD=                      # opcional: pede senha ao abrir o app

# E-mail (sem isso, o agente salva um .eml em saidas/)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=seu-email@gmail.com
SMTP_PASS=senha-de-app
```

O `.env` deve estar no `.gitignore`. Os testes usam editais públicos e perfis fictícios.


## Limitações

- Um LLM pode errar; confirme tudo no edital oficial.
- Sem OCR: PDFs escaneados não são lidos.
- O chat com todos os editais recupera poucos trechos (8) e pode vir incompleto.
- O RAG não treina o modelo; o LLM consulta os trechos a cada pergunta.
- Depende da API da NVIDIA (limites de uso e disponibilidade) e o function calling pode variar entre execuções.
- Os marcos do plano vêm do resumo gerado pelo LLM; datas erradas no resumo passam para o plano.
- `saidas/` é compartilhada entre sessões, então não é indicada para uso por várias pessoas.
