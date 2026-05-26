# Requirements Document

## Introduction

Esta feature migra uma aplicação de pipeline sequencial bloqueante — onde cada passo realiza uma chamada REST a um LLM e aguarda a resposta antes de prosseguir — para uma arquitetura event-driven serverless na AWS. O pipeline é orquestrado pelo **AWS Step Functions Express Workflow**, que gerencia o encadeamento sequencial dos passos, retry nativo por step e tratamento de falhas via Catch global. A Start Lambda valida o payload, gera o `executionId` e inicia a execução do Step Functions. A Status Lambda consulta o status via `describeExecution`. A LLM Lambda executa uma única chamada REST ao LLM por step. A Callback Lambda notifica o cliente ao término do pipeline. Não há SQS, DynamoDB nem DLQ nesta arquitetura.

## Glossary

- **Pipeline**: Sequência ordenada de passos de processamento onde o output de cada passo é o input do próximo.
- **Step (Passo)**: Unidade atômica de processamento dentro do Pipeline que realiza uma chamada REST a um LLM externo.
- **Pipeline Execution**: Instância de execução de um Pipeline, identificada por um `executionId` único (ARN da execução do Step Functions).
- **API Gateway**: Ponto de entrada HTTP da solução, responsável por receber requisições dos clientes e encaminhá-las à Start Lambda ou à Status Lambda.
- **Start Lambda**: Função AWS Lambda responsável por validar o payload de entrada, gerar o `executionId` (UUID v4), iniciar a execução do Step Functions e retornar HTTP 202 ao cliente.
- **Status Lambda**: Função AWS Lambda responsável por consultar o status de uma Pipeline Execution via `describeExecution` do Step Functions e retornar HTTP 200 ou HTTP 404 ao cliente.
- **Step Functions**: Serviço AWS Step Functions Express Workflow que orquestra a execução sequencial dos steps do Pipeline, gerencia retry nativo por step e aciona o Catch global em caso de falha persistente.
- **Express Workflow**: Tipo de Step Functions utilizado nesta arquitetura, que suporta execuções de alta frequência e curta duração com retry e Catch nativos.
- **LLM Lambda**: Função AWS Lambda com responsabilidade única de executar uma chamada REST ao LLM para um step específico, retornando o output ou lançando `LLMHTTPError` para respostas 4xx/5xx.
- **Callback Lambda**: Função AWS Lambda responsável por enviar uma notificação HTTP POST à `callbackUrl` do cliente ao término do Pipeline, com status `COMPLETED` ou `FAILED`.
- **LLM**: Modelo de linguagem externo acessado via chamada REST durante cada Step.
- **Callback URL**: URL fornecida pelo cliente no momento da criação da execução, para a qual a Callback Lambda envia uma notificação HTTP ao término do Pipeline.
- **LLMHTTPError**: Exceção lançada pela LLM Lambda quando o LLM retorna uma resposta HTTP 4xx ou 5xx, acionando o mecanismo de retry nativo do Step Functions.
- **executionId**: Identificador único de uma Pipeline Execution, correspondente ao ARN da execução do Step Functions, gerado pela Start Lambda como UUID v4 e utilizado como nome da execução.

## Requirements

### Requirement 1 — Criação de Pipeline Execution

**User Story:** Como cliente da API, quero submeter um pipeline com seus passos e uma URL de callback, para que o sistema processe o pipeline de forma assíncrona e me notifique ao final.

#### Acceptance Criteria

1. WHEN o cliente envia uma requisição POST ao API Gateway com a definição dos passos do Pipeline, uma `callbackUrl` válida e um `initialInput`, THE API Gateway SHALL encaminhar a requisição à Start Lambda.
2. WHEN a Start Lambda recebe uma requisição de criação com payload válido, THE Start Lambda SHALL gerar um `executionId` único no formato UUID v4.
3. WHEN a Start Lambda gera um `executionId`, THE Start Lambda SHALL construir o input do Step Functions contendo: `executionId`, lista de steps com `stepIndex` injetado (0-based), `callbackUrl` e `initialInput`.
4. WHEN o input do Step Functions é construído com sucesso, THE Start Lambda SHALL iniciar uma execução do Express Workflow via `startExecution`, utilizando o `executionId` como nome da execução.
5. WHEN a execução do Step Functions é iniciada com sucesso, THE Start Lambda SHALL retornar ao cliente uma resposta HTTP 202 contendo o `executionId` (ARN da execução).
6. IF o payload de entrada não contiver `steps` (lista não vazia), `callbackUrl` (URL válida) ou `initialInput` (campo presente), THEN THE Start Lambda SHALL retornar ao cliente uma resposta HTTP 400 com uma mensagem de erro descritiva e não iniciar nenhuma execução do Step Functions.
7. IF a chamada `startExecution` ao Step Functions falhar, THEN THE Start Lambda SHALL retornar ao cliente uma resposta HTTP 500 com uma mensagem de erro descritiva.

---

### Requirement 2 — Execução de Passos pelo LLM Lambda

**User Story:** Como sistema, quero que a LLM Lambda execute uma única chamada REST ao LLM por step, para que cada step tenha responsabilidade única e o Step Functions gerencie o encadeamento.

#### Acceptance Criteria

1. WHEN o Step Functions invoca a LLM Lambda para um step, THE LLM Lambda SHALL extrair do evento de entrada o `step` (definição do passo) e o `input` (texto de entrada para aquele step).
2. WHEN a LLM Lambda extrai o `step` e o `input`, THE LLM Lambda SHALL renderizar o `bodyTemplate` do step substituindo o placeholder `{{input}}` pelo valor do `input` recebido.
3. WHEN o `bodyTemplate` é renderizado, THE LLM Lambda SHALL realizar uma chamada HTTP POST ao `llmUrl` configurado no step, utilizando os `headers` definidos no step e o body renderizado.
4. WHEN a chamada HTTP POST ao LLM retorna com status 2xx, THE LLM Lambda SHALL extrair o output da resposta e retornar `{ "output": output_string }` ao Step Functions.
5. IF a chamada HTTP POST ao LLM retornar um status HTTP 4xx ou 5xx, THEN THE LLM Lambda SHALL lançar uma exceção `LLMHTTPError` contendo o status code e o body da resposta, para que o mecanismo de retry nativo do Step Functions seja acionado.

---

### Requirement 3 — Encadeamento de Steps pelo Step Functions

**User Story:** Como sistema, quero que o Step Functions gerencie nativamente o encadeamento sequencial dos steps, passando o output de cada step como input do próximo, para que o pipeline processe dados de forma coerente sem lógica de roteamento manual.

#### Acceptance Criteria

1. THE Step Functions SHALL executar os steps do Pipeline sequencialmente, na ordem definida pelo `stepIndex`, sem paralelismo entre steps de um mesmo Pipeline Execution.
2. WHEN o Step Functions conclui a execução de um step com sucesso, THE Step Functions SHALL passar o `output` retornado pela LLM Lambda como `input` para a invocação da LLM Lambda do step seguinte.
3. WHEN o Step Functions inicia a execução do primeiro step (índice 0), THE Step Functions SHALL utilizar o `initialInput` fornecido no input da execução como `input` para a LLM Lambda.
4. WHEN todos os steps do Pipeline são concluídos com sucesso, THE Step Functions SHALL invocar a Callback Lambda com `status=COMPLETED` e o output do último step como output final do Pipeline.

---

### Requirement 4 — Conclusão do Pipeline e Notificação via Webhook

**User Story:** Como cliente, quero ser notificado via webhook quando o pipeline finalizar, para que minha aplicação possa consumir o resultado sem precisar fazer polling.

#### Acceptance Criteria

1. WHEN a Callback Lambda é invocada pelo Step Functions com `status=COMPLETED`, THE Callback Lambda SHALL realizar uma chamada HTTP POST à `callbackUrl` fornecida pelo cliente, contendo os campos `executionId`, `status` (`COMPLETED`) e `output` (resultado final do Pipeline).
2. WHEN a Callback Lambda é invocada pelo Step Functions com `status=FAILED`, THE Callback Lambda SHALL realizar uma chamada HTTP POST à `callbackUrl` fornecida pelo cliente, contendo os campos `executionId`, `status` (`FAILED`) e `output` (informação sobre o erro).
3. IF a chamada HTTP POST à `callbackUrl` retornar um erro ou lançar uma exceção, THEN THE Callback Lambda SHALL registrar o erro no log com o `executionId` correspondente e retornar sem propagar a exceção, para que a falha de callback não cause falha no Step Functions Workflow.

---

### Requirement 5 — Retry Automático e Tratamento de Falhas

**User Story:** Como operador do sistema, quero que falhas transitórias sejam retentadas automaticamente e que falhas persistentes acionem a notificação de falha ao cliente, para que nenhuma execução seja perdida silenciosamente.

#### Acceptance Criteria

1. WHEN a LLM Lambda lança `LLMHTTPError` ou `States.TaskFailed` durante a execução de um step, THE Step Functions SHALL retentar a invocação da LLM Lambda para aquele step com intervalo inicial de 2 segundos e fator de backoff de 2.0, até o máximo de 3 tentativas.
2. WHEN o número máximo de tentativas de retry para um step é esgotado sem sucesso, THE Step Functions SHALL acionar o Catch global e transitar para o estado `ErrorCallback`.
3. WHEN o Step Functions aciona o estado `ErrorCallback`, THE Step Functions SHALL invocar a Callback Lambda com `status=FAILED` e o `executionId` da execução que falhou.
4. IF qualquer exceção não tratada ocorrer em qualquer state do Step Functions Workflow, THEN THE Step Functions SHALL acionar o Catch global (`States.ALL`) e transitar para o estado `ErrorCallback`.

---

### Requirement 6 — Consulta de Status da Execução

**User Story:** Como cliente da API, quero consultar o status atual de uma execução do pipeline, para que eu possa monitorar o progresso sem depender exclusivamente do webhook.

#### Acceptance Criteria

1. WHEN o cliente envia uma requisição GET ao API Gateway com um `executionId` válido no path, THE API Gateway SHALL encaminhar a requisição à Status Lambda.
2. WHEN a Status Lambda recebe uma requisição de consulta de status, THE Status Lambda SHALL chamar `describeExecution` no Step Functions utilizando o `executionId` (ARN da execução) fornecido no path parameter.
3. WHEN `describeExecution` retorna com sucesso, THE Status Lambda SHALL mapear o status do Step Functions para o status da API conforme a tabela: `RUNNING` → `RUNNING`, `SUCCEEDED` → `COMPLETED`, `FAILED` → `FAILED`, `TIMED_OUT` → `FAILED`, `ABORTED` → `FAILED`.
4. WHEN o status é mapeado com sucesso, THE Status Lambda SHALL retornar ao cliente uma resposta HTTP 200 contendo: `executionId`, `status` (mapeado), `startDate` e `stopDate`.
5. IF `describeExecution` não encontrar uma execução correspondente ao `executionId` fornecido, THEN THE Status Lambda SHALL retornar ao cliente uma resposta HTTP 404 com uma mensagem de erro descritiva.

---

### Requirement 7 — Definição do Step Functions Workflow

**User Story:** Como engenheiro de plataforma, quero que o Step Functions Workflow seja definido com states, retry e Catch configurados corretamente, para que o pipeline seja orquestrado de forma confiável e auditável sem lógica de roteamento manual nas Lambdas.

#### Acceptance Criteria

1. THE Step Functions Workflow Definition SHALL conter um state do tipo Map ou Iterator (`ExecuteSteps`) que itera sobre a lista de steps do Pipeline sequencialmente, invocando a LLM Lambda para cada step.
2. THE Step Functions Workflow Definition SHALL conter um state `SendCallback` do tipo Task que invoca a Callback Lambda com `status=COMPLETED` e o output final do Pipeline, executado após a conclusão bem-sucedida de todos os steps.
3. THE Step Functions Workflow Definition SHALL conter um state `ErrorCallback` do tipo Task que invoca a Callback Lambda com `status=FAILED`, configurado como destino do Catch global (`States.ALL`).
4. THE Step Functions Workflow Definition SHALL configurar Retry no state que invoca a LLM Lambda com os parâmetros: `ErrorEquals: ["LLMHTTPError", "States.TaskFailed"]`, `IntervalSeconds: 2`, `MaxAttempts: 3`, `BackoffRate: 2.0`.
5. THE Step Functions Workflow Definition SHALL configurar um Catch global com `ErrorEquals: ["States.ALL"]` apontando para o state `ErrorCallback`, garantindo que qualquer falha não tratada resulte em notificação ao cliente.
