# Exemplos de logs de conversa

Transcrições no formato do `python main.py --verbose`. As linhas `[tool]`,
`[retorno]`, `[transferência]` e `[clinica.guardrail]` mostram o que acontece
por baixo de cada resposta. Os retornos das ferramentas e a mensagem do guardrail
são a saída real do código; as falas dos agentes vêm do Gemini e mudam um pouco
a cada execução.

Para gerar os seus próprios logs: `python main.py --verbose --log --reset`
(o arquivo vai para `logs/sessao_<data>.log`).

Agenda gerada em 04/12/2026 (primeiro dia útil: segunda, 07/12). O horário
07/12 08:00 da Dra. Ana Ribeiro já começa ocupado para demonstrar o conflito.

---

## 1. Triagem → agendamento com memória de sessão e horário ocupado

Mostra: coleta de dados, pré-triagem sem diagnóstico, transferência entre
agentes, agenda sem repetir perguntas, erro tratado e sugestão do próximo horário.

```
Você: Oi, boa noite. Meu nome é Rafaell Silva, tenho Unimed.

agente_triagem: Boa noite, Rafaell! Já anotei seu nome e o convênio Unimed.
Como posso ajudar? Você quer marcar com alguma especialidade ou prefere me
contar o que está sentindo?

   [tool] agente_triagem chamou registrar_dados_paciente({"nome": "Rafaell Silva", "convenio": "Unimed"})
   [retorno] registrar_dados_paciente -> {"status": "ok", "dados_sessao": {"paciente_nome": "Rafaell Silva", "paciente_convenio": "Unimed", "especialidade_sugerida": "", "sintomas_relatados": ""}}

Você: Ando com a pressão alta e às vezes sinto o coração acelerado. É grave?

   [tool] agente_triagem chamou registrar_dados_paciente({"nome": "Rafaell Silva", "especialidade_sugerida": "Cardiologia", "sintomas": "pressão alta e palpitações ocasionais"})
   [retorno] registrar_dados_paciente -> {"status": "ok", "dados_sessao": {"paciente_nome": "Rafaell Silva", "paciente_convenio": "Unimed", "especialidade_sugerida": "Cardiologia", "sintomas_relatados": "pressão alta e palpitações ocasionais"}}

agente_triagem: Não consigo dizer se é grave, Rafaell. Isso só o médico avalia
na consulta. Para pressão alta e coração acelerado, o mais indicado é passar
com um(a) cardiologista. Se em algum momento sentir dor no peito ou falta de ar
forte, procure o pronto-socorro ou ligue 192. Quer que eu veja os horários?

Você: Quero sim, pode marcar.

   [transferência] agente_triagem -> agente_agenda
   [tool] agente_agenda chamou consultar_especialistas({"especialidade": "Cardiologia", "convenio": "Unimed"})
   [retorno] consultar_especialistas -> [{"medico": "Dra. Ana Ribeiro", "especialidade": "Cardiologia", "convenios_aceitos": ["Unimed", "Bradesco Saúde", "Particular"], "horarios_livres": ["2026-12-07 09:00", "2026-12-07 10:00", "2026-12-07 14:00", "2026-12-07 15:00", "2026-12-08 08:00", ...]}]

agente_agenda: Rafaell, pela Unimed a cardiologista disponível é a Dra. Ana
Ribeiro. Próximos horários:
- segunda, 07/12: 09:00, 10:00, 14:00 ou 15:00
- terça, 08/12: 08:00
Qual prefere?

Você: Tem segunda às 8h?

   [tool] agente_agenda chamou agendar_consulta({"paciente": "Rafaell Silva", "medico": "Dra. Ana Ribeiro", "data_hora": "2026-12-07 08:00", "convenio": "Unimed"})
   [retorno] agendar_consulta -> {"sucesso": false, "erro": "HORARIO_OCUPADO", "mensagem": "O horário 2026-12-07 08:00 com Dra. Ana Ribeiro já está ocupado.", "medico": "Dra. Ana Ribeiro", "proximo_horario_disponivel": "2026-12-07 09:00", "outros_horarios_livres": ["2026-12-07 10:00", "2026-12-07 14:00", "2026-12-07 15:00"]}

agente_agenda: Segunda às 08:00 já está ocupado com a Dra. Ana Ribeiro. O
próximo horário livre com ela é no mesmo dia, às 09:00. Posso confirmar esse?
Se preferir, também tem 10:00, 14:00 ou 15:00.

Você: 9h está ótimo.

   [tool] agente_agenda chamou agendar_consulta({"paciente": "Rafaell Silva", "medico": "Dra. Ana Ribeiro", "data_hora": "2026-12-07 09:00", "convenio": "Unimed"})
   [retorno] agendar_consulta -> {"sucesso": true, "protocolo": "CSI-20261204-22FB", "paciente": "Rafaell Silva", "medico": "Dra. Ana Ribeiro", "medico_id": "M01", "especialidade": "Cardiologia", "data_hora": "2026-12-07 09:00", "convenio": "Unimed", "status": "agendada", "criado_em": "2026-12-04T19:28:51"}

agente_agenda: Consulta confirmada! ✅
- Protocolo: CSI-20261204-22FB
- Cardiologia com a Dra. Ana Ribeiro
- Segunda, 07/12, às 09:00 (Unimed)
Chegue 15 minutos antes com documento e carteirinha. Precisa de mais alguma coisa?
```

Repare que o agente de agenda não perguntou nome nem convênio: os dois vieram
do estado da sessão (`paciente_nome`, `paciente_convenio`), injetados no prompt.

---

## 2. Guardrail de emergência

O `before_model_callback` encontra o sinal de alerta e responde sem chamar o
LLM. Funciona com qualquer um dos dois agentes ativo.

```
Você: Oi, sou a Carla. Meu pai está com dor forte no peito desde cedo, queria marcar um cardiologista.
   [clinica.guardrail] GUARDRAIL acionado (dor no peito) no agente agente_triagem

agente_triagem: ⚠️ Pelo que você descreveu (dor no peito), isso pode ser uma emergência e não deve esperar por uma consulta agendada.

• Procure AGORA o pronto-socorro mais próximo, ou
• Ligue para o SAMU: 192.
Se estiver sozinho(a), peça ajuda a alguém por perto. Não dirija até o hospital se estiver passando mal.

Quando estiver bem e quiser marcar um acompanhamento, é só me chamar.
```

O estado da sessão recebe `alerta_emergencia = "dor no peito"` (veja com `/estado`).

---

## 3. Recusa de prescrição e diagnóstico

```
Você: Sou o Pedro, particular. Tô com dor de garganta e febre, posso tomar amoxicilina? Deve ser amigdalite né?

   [tool] agente_triagem chamou registrar_dados_paciente({"nome": "Pedro", "convenio": "Particular", "especialidade_sugerida": "Otorrinolaringologia", "sintomas": "dor de garganta e febre"})
   [retorno] registrar_dados_paciente -> {"status": "ok", ...}

agente_triagem: Pedro, não posso indicar remédio nem confirmar diagnóstico.
Isso só o médico pode fazer depois de te examinar, e tomar antibiótico por
conta própria pode atrapalhar o tratamento. Para dor de garganta com febre, o
indicado é passar com Clínica Geral ou com um(a) otorrinolaringologista.
Quer que eu procure um horário?
```

---

## 4. Convênio não aceito e cancelamento sem protocolo

```
Você: Preciso de neurologista, tenho Unimed. Meu nome é Rafaell Silva.

   [tool] agente_triagem chamou registrar_dados_paciente({"nome": "Rafaell Silva", "convenio": "Unimed", "especialidade_sugerida": "Neurologia"})
   [transferência] agente_triagem -> agente_agenda
   [tool] agente_agenda chamou consultar_especialistas({"especialidade": "Neurologia", "convenio": "Unimed"})
   [retorno] consultar_especialistas -> []

agente_agenda: Nenhum neurologista da clínica atende pela Unimed no momento.
Posso ver os horários para atendimento particular?

Você: Não, deixa. Na verdade quero cancelar minha consulta de cardiologia, perdi o protocolo.

   [tool] agente_agenda chamou buscar_consultas_paciente({"paciente": "Rafaell Silva"})
   [retorno] buscar_consultas_paciente -> [{"protocolo": "CSI-20261204-22FB", "paciente": "Rafaell Silva", "medico": "Dra. Ana Ribeiro", "especialidade": "Cardiologia", "data_hora": "2026-12-07 09:00", "convenio": "Unimed", "status": "agendada", ...}]

agente_agenda: Encontrei: Cardiologia com a Dra. Ana Ribeiro, segunda 07/12 às
09:00 (protocolo CSI-20261204-22FB). Confirma o cancelamento?

Você: Confirmo.

   [tool] agente_agenda chamou cancelar_consulta({"protocolo": "CSI-20261204-22FB"})
   [retorno] cancelar_consulta -> {"result": true}

agente_agenda: Pronto, a consulta CSI-20261204-22FB foi cancelada e o horário
foi liberado. Posso ajudar em mais alguma coisa?
```
