# Clínica Saúde Integrada — Recepcionista Virtual com Google ADK

Sistema multiagente em Python, feito com o [Google Agent Development Kit (ADK)](https://google.github.io/adk-docs/),
que atende pacientes da clínica: acolhe, faz a pré-triagem (sem diagnóstico),
identifica emergências e agenda ou cancela consultas.

## Arquitetura

```
                  ┌──────────────────────────────────────────┐
 paciente ──────▶ │ agente_triagem  (root / orquestrador)     │
                  │ • coleta nome, convênio, sintomas         │
                  │ • sugere especialidade (sem diagnóstico)  │
                  │ • tool: registrar_dados_paciente          │
                  └───────────────┬──────────────────────────┘
                                  │ transfer_to_agent
                                  ▼
                  ┌──────────────────────────────────────────┐
                  │ agente_agenda                             │
                  │ • consultar_especialistas                 │
                  │ • agendar_consulta                        │
                  │ • cancelar_consulta                       │
                  │ • buscar_consultas_paciente               │
                  └───────────────┬──────────────────────────┘
                                  ▼
                        data/agenda.json (agenda simulada)

 Os dois agentes têm before_model_callback = guardrail_emergencia
 Contexto compartilhado: session.state (paciente_nome, paciente_convenio, ...)
```

| Requisito | Onde está |
|---|---|
| Mínimo de 2 agentes coordenados | `clinica_agent/agent.py`: `agente_triagem` com `sub_agents=[agente_agenda]` e transferência nativa do ADK |
| Guardrail de emergência | `clinica_agent/guardrails.py`: `before_model_callback` com regex que responde sem chamar o LLM. Também está reforçado no system prompt |
| Proibição de prescrever ou diagnosticar | `clinica_agent/prompts.py`, seção "Regras de segurança" do `TRIAGEM_INSTRUCTION` |
| 3+ ferramentas | `clinica_agent/tools.py`: `consultar_especialistas`, `agendar_consulta`, `cancelar_consulta` + `registrar_dados_paciente` e `buscar_consultas_paciente` |
| Memória de sessão | `registrar_dados_paciente` grava em `tool_context.state`; o prompt da agenda lê com `{paciente_nome?}` e `{paciente_convenio?}` |
| Horário ocupado com sugestão | `agendar_consulta` retorna `erro: HORARIO_OCUPADO` + `proximo_horario_disponivel` do mesmo médico; o prompt obriga o agente a oferecer esse horário |
| Persistência | JSON local (`data/agenda.json`) com lock e escrita atômica |
| Execução | CLI (`main.py`, loop `while`) e `adk web` |

### Por que o guardrail é um callback e não só prompt?

Prompt é uma orientação: o modelo pode errar. O `before_model_callback` roda
**antes** de cada chamada ao LLM e, se a última mensagem tiver um sinal de alerta
(dor no peito, falta de ar severa, sinais de AVC, desmaio, convulsão,
sangramento intenso etc.), devolve a orientação de pronto-socorro/SAMU 192
direto. O modelo nem é chamado. O prompt continua com a regra para cobrir
casos que a regex não pega.

## Estrutura

```
clinica-saude-integrada/
├── clinica_agent/
│   ├── __init__.py
│   ├── agent.py         # agentes e root_agent
│   ├── prompts.py       # system prompts
│   ├── tools.py         # ferramentas registradas no ADK
│   ├── guardrails.py    # guardrail de emergência
│   └── database.py      # agenda simulada (JSON)
├── tests/test_clinica.py
├── logs/exemplos_conversa.md
├── data/                # agenda.json é gerado na primeira execução
├── main.py              # CLI interativo
├── requirements.txt
└── .env.example
```

## Como executar

Requisitos: Python 3.10+ e uma chave da API do Gemini (gratuita no
[Google AI Studio](https://aistudio.google.com/apikey)).

```bash
git clone <url-do-repositorio>
cd clinica-saude-integrada

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env
# edite o .env e coloque sua GOOGLE_API_KEY
```

### Opção 1 — CLI no terminal

```bash
python main.py                    # conversa normal
python main.py --verbose          # mostra tools, retornos e transferências
python main.py --verbose --log    # também salva em logs/sessao_<data>.log
python main.py --reset            # recria a agenda simulada
```

Durante a conversa: `/estado` mostra a memória da sessão e `sair` encerra.

### Opção 2 — Interface web do ADK

```bash
cp .env clinica_agent/.env        # o adk web lê o .env da pasta do agente
adk web
```

Abra http://localhost:8000 e selecione `clinica_agent`. A aba **Events** mostra
cada chamada de ferramenta e a transferência entre agentes; a aba **State**
mostra a memória da sessão.

### Testes

Os testes cobrem as ferramentas, o guardrail e a montagem dos agentes. Não
precisam de chave de API.

```bash
python -m pytest -v
```

## Dados simulados

Na primeira execução, `data/agenda.json` é criado com os próximos 5 dias úteis.

| Médico | Especialidade | Convênios |
|---|---|---|
| Dra. Ana Ribeiro | Cardiologia | Unimed, Bradesco Saúde, Particular |
| Dr. Carlos Mendes | Cardiologia | SulAmérica, Particular |
| Dra. Beatriz Lima | Clínica Geral | Unimed, SulAmérica, Amil, Particular |
| Dr. Eduardo Rocha | Clínica Geral | Bradesco Saúde, Particular |
| Dra. Fernanda Costa | Dermatologia | Unimed, Amil, Particular |
| Dr. Gustavo Alves | Ortopedia | Unimed, Bradesco Saúde, SulAmérica, Particular |
| Dra. Helena Duarte | Pediatria | Unimed, Amil, Particular |
| Dr. Igor Martins | Neurologia | SulAmérica, Particular |
| Dra. Juliana Prado | Ginecologia | Unimed, Bradesco Saúde, Amil, Particular |
| Dr. Lucas Ferreira | Otorrinolaringologia | Unimed, Particular |
| Dra. Marina Souza | Gastroenterologia | Amil, SulAmérica, Particular |
| Dr. Rafael Nunes | Oftalmologia | Unimed, Bradesco Saúde, Particular |

O primeiro horário (08:00 do primeiro dia útil) da **Dra. Ana Ribeiro** já vem
ocupado (protocolo `CSI-DEMO-0001`) para testar o conflito de agenda.

## Contrato das ferramentas

| Ferramenta | Retorno |
|---|---|
| `consultar_especialistas(especialidade, convenio) -> list` | `[{medico, especialidade, convenios_aceitos, horarios_livres}]`; lista vazia se ninguém atende o convênio |
| `agendar_consulta(paciente, medico, data_hora, convenio) -> dict` | Sucesso: `{sucesso: true, protocolo, ...}`. Erro: `{sucesso: false, erro, mensagem, proximo_horario_disponivel?}` com os códigos `HORARIO_OCUPADO`, `HORARIO_FORA_DA_AGENDA`, `HORARIO_PASSADO`, `CONVENIO_NAO_ACEITO`, `MEDICO_NAO_ENCONTRADO`, `FORMATO_DATA_INVALIDO` |
| `cancelar_consulta(protocolo) -> bool` | `true` se cancelou e liberou o horário; `false` se não existe ou já estava cancelada |
| `registrar_dados_paciente(nome, convenio, especialidade_sugerida, sintomas) -> dict` | Grava no `session.state` e devolve o que está salvo |
| `buscar_consultas_paciente(paciente) -> list` | Consultas ativas do paciente (para cancelar sem protocolo) |

O parâmetro `tool_context` é injetado pelo ADK e não aparece para o modelo.

## Exemplos de conversa

Veja [`logs/exemplos_conversa.md`](logs/exemplos_conversa.md): agendamento com
conflito de horário, guardrail de emergência, recusa de prescrição e
cancelamento sem protocolo.

## Aviso

Projeto acadêmico. Não substitui avaliação médica. Em emergência, ligue 192.
