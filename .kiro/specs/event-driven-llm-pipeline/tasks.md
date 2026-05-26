# Implementation Plan: Event-Driven LLM Pipeline

## Overview

Implementação do pipeline LLM event-driven serverless na AWS usando Step Functions Express Workflows como orquestrador nativo. A estrutura é composta por quatro Lambdas (Start, Status, LLM, Callback), modelos de dados compartilhados e a definição ASL do workflow. Sem SQS, DynamoDB nem DLQ.

## Tasks

- [ ] 1. Estrutura base do projeto e modelos de dados
  - [ ] 1.1 Criar estrutura de diretórios e modelos de dados compartilhados
    - Criar `src/models/pipeline_input.py` com os dataclasses `PipelineInput` e `StepDefinition`
    - `StepDefinition`: campos `stepIndex: int`, `llmUrl: str`, `headers: dict`, `bodyTemplate: str`
    - `PipelineInput`: campos `executionId: str`, `steps: list[StepDefinition]`, `callbackUrl: str`, `initialInput: str`
    - Criar `src/__init__.py`, `src/models/__init__.py` e demais `__init__.py` necessários
    - _Requirements: 1.3, 2.1_

  - [ ] 1.2 Criar definição ASL do Step Functions Workflow
    - Criar `src/step_functions/workflow_definition.json` com a definição completa do Express Workflow
    - Incluir state `ExecuteSteps` (Map/Iterator) invocando LLM Lambda por step
    - Incluir state `SendCallback` (Task) invocando Callback Lambda com `status=COMPLETED`
    - Incluir state `ErrorCallback` (Task) invocando Callback Lambda com `status=FAILED`
    - Configurar Retry no state LLM: `ErrorEquals: ["LLMHTTPError", "States.TaskFailed"]`, `IntervalSeconds: 2`, `MaxAttempts: 3`, `BackoffRate: 2.0`
    - Configurar Catch global: `ErrorEquals: ["States.ALL"]` → `ErrorCallback`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

- [ ] 2. Start Lambda
  - [ ] 2.1 Implementar `validator.py` da Start Lambda
    - Criar `src/lambdas/start/validator.py`
    - Função `validate_payload(payload: dict) -> None` que valida: `steps` (lista não vazia, cada item com `llmUrl`, `headers`, `bodyTemplate`), `callbackUrl` (string não vazia, URL válida), `initialInput` (campo presente)
    - Lançar `ValueError` com mensagem descritiva para qualquer campo inválido
    - _Requirements: 1.6_

  - [ ]* 2.2 Escrever testes unitários para `validator.py`
    - Testar payload válido, `steps` vazio, `callbackUrl` ausente/inválida, `initialInput` ausente
    - _Requirements: 1.6_

  - [ ] 2.3 Implementar `sf_client.py` da Start Lambda
    - Criar `src/lambdas/start/sf_client.py` com classe `StepFunctionsClient`
    - Método `start_execution(state_machine_arn: str, execution_name: str, input_payload: dict) -> str` — chama `boto3` `start_execution` e retorna o `executionArn`
    - _Requirements: 1.4, 1.5_

  - [ ] 2.4 Implementar `start_handler.py`
    - Criar `src/lambdas/start/start_handler.py` com função `handler(event, context) -> dict`
    - Chamar `validate_payload`, gerar `executionId = str(uuid.uuid4())`, injetar `stepIndex` (0-based) em cada step
    - Construir input do Step Functions com `executionId`, `steps`, `callbackUrl`, `initialInput`
    - Chamar `sf_client.start_execution` com `STATE_MACHINE_ARN` (env var), `executionId` como nome
    - Retornar HTTP 202 `{ "executionId": executionArn }` ou HTTP 400/500 conforme o erro
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

  - [ ]* 2.5 Escrever property test — Unicidade de executionId (Property 1)
    - **Property 1: Unicidade de executionId**
    - Gerar N payloads válidos aleatórios via Hypothesis; verificar que todos os `executionId` gerados são únicos e conformes ao formato UUID v4
    - **Validates: Requirements 1.2**

  - [ ]* 2.6 Escrever property test — Preservação do input no Step Functions (Property 2)
    - **Property 2: Preservação do input no Step Functions**
    - Para qualquer payload válido gerado via Hypothesis, verificar que o input passado ao `startExecution` contém exatamente os mesmos `steps`, `callbackUrl` e `initialInput` fornecidos, além do `executionId` gerado
    - **Validates: Requirements 1.3**

  - [ ]* 2.7 Escrever testes unitários para `start_handler.py`
    - Testar HTTP 202 com payload válido, HTTP 400 com payload inválido, HTTP 500 quando `startExecution` falha
    - Mockar `StepFunctionsClient` e `uuid.uuid4`
    - _Requirements: 1.1, 1.5, 1.6, 1.7_

- [ ] 3. Checkpoint — Start Lambda
  - Garantir que todos os testes da Start Lambda passam. Verificar que `executionId` é UUID v4, que o input do Step Functions está correto e que os status HTTP estão corretos. Perguntar ao usuário se houver dúvidas.

- [ ] 4. LLM Lambda
  - [ ] 4.1 Implementar `llm_client.py`
    - Criar `src/lambdas/llm/llm_client.py` com classe `LLMClient` e exceção `LLMHTTPError`
    - `LLMHTTPError(status_code: int, response_body: str)` — exceção customizada
    - Método `call(step: StepDefinition, input_text: str) -> str`:
      - Renderizar `bodyTemplate` substituindo `{{input}}` por `input_text`
      - HTTP POST ao `step.llmUrl` com `step.headers` e body renderizado
      - Retornar output como string para respostas 2xx
      - Lançar `LLMHTTPError` para respostas 4xx/5xx
    - _Requirements: 2.2, 2.3, 2.4, 2.5_

  - [ ]* 4.2 Escrever property test — Exceção em erro HTTP do LLM (Property 4)
    - **Property 4: Exceção em erro HTTP do LLM**
    - Para qualquer status code 4xx ou 5xx gerado via Hypothesis, verificar que `LLMClient.call` lança `LLMHTTPError` e nunca retorna sucesso
    - **Validates: Requirements 2.5**

  - [ ] 4.3 Implementar `llm_handler.py`
    - Criar `src/lambdas/llm/llm_handler.py` com função `handler(event, context) -> dict`
    - Extrair `step` e `input` do evento; instanciar `StepDefinition` a partir do dict
    - Chamar `LLMClient().call(step, input)` e retornar `{ "output": output_string }`
    - Propagar `LLMHTTPError` para que o Step Functions acione o retry
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [ ]* 4.4 Escrever property test — Encadeamento input/output entre steps (Property 3)
    - **Property 3: Encadeamento de input/output entre steps**
    - Para qualquer sequência de N steps gerada via Hypothesis, verificar que o input do step `i` (i > 0) é igual ao output do step `i - 1`, e que o input do step 0 é o `initialInput`
    - Mockar `LLMClient.call` para retornar outputs controláveis
    - **Validates: Requirements 2.2, 2.3, 3.4**

  - [ ]* 4.5 Escrever testes unitários para LLM Lambda
    - Testar renderização de template, chamada HTTP com headers corretos, retorno de output 2xx, lançamento de `LLMHTTPError` para 4xx/5xx
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

- [ ] 5. Callback Lambda
  - [ ] 5.1 Implementar `webhook_client.py`
    - Criar `src/lambdas/callback/webhook_client.py` com classe `WebhookClient`
    - Método `send(callback_url: str, execution_id: str, status: str, output: str) -> None`
    - HTTP POST à `callback_url` com payload `{ "executionId": execution_id, "status": status, "output": output }`
    - Capturar qualquer exceção, logar com `log.error` e retornar sem propagar
    - _Requirements: 4.1, 4.2, 4.3_

  - [ ]* 5.2 Escrever property test — Payload do callback contém campos obrigatórios (Property 5)
    - **Property 5: Payload do callback contém campos obrigatórios**
    - Para qualquer combinação de `executionId`, `status` (COMPLETED/FAILED) e `output` gerada via Hypothesis, verificar que o payload enviado à `callbackUrl` contém exatamente os campos `executionId`, `status` e `output`
    - **Validates: Requirements 3.1, 3.2, 4.1**

  - [ ] 5.3 Implementar `callback_handler.py`
    - Criar `src/lambdas/callback/callback_handler.py` com função `handler(event, context) -> dict`
    - Extrair `callbackUrl`, `executionId`, `status`, `output` do evento
    - Chamar `WebhookClient().send(...)` e retornar `{ "statusCode": 200 }`
    - _Requirements: 4.1, 4.2, 4.3_

  - [ ]* 5.4 Escrever testes unitários para Callback Lambda
    - Testar envio bem-sucedido, falha HTTP (sem propagar exceção), log de erro com `executionId`
    - _Requirements: 4.1, 4.2, 4.3_

- [ ] 6. Status Lambda
  - [ ] 6.1 Implementar `sf_client.py` da Status Lambda
    - Criar `src/lambdas/status/sf_client.py` com classe `StepFunctionsClient`
    - Método `describe_execution(execution_arn: str) -> dict | None` — chama `boto3` `describe_execution`; retorna dict com `status`, `startDate`, `stopDate`; retorna `None` se não encontrado (`ExecutionDoesNotExist`)
    - _Requirements: 6.2, 6.5_

  - [ ] 6.2 Implementar `status_handler.py`
    - Criar `src/lambdas/status/status_handler.py` com função `handler(event, context) -> dict`
    - Extrair `executionId` do path parameter (`event["pathParameters"]["executionId"]`)
    - Chamar `sf_client.describe_execution(executionId)`; retornar HTTP 404 se `None`
    - Mapear status: `RUNNING` → `RUNNING`, `SUCCEEDED` → `COMPLETED`, `FAILED`/`TIMED_OUT`/`ABORTED` → `FAILED`
    - Retornar HTTP 200 com `{ "executionId", "status", "startDate", "stopDate" }`
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [ ]* 6.3 Escrever property test — Mapeamento correto de status do Step Functions (Property 6)
    - **Property 6: Mapeamento correto de status do Step Functions**
    - Para qualquer status do Step Functions (`RUNNING`, `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `ABORTED`) gerado via Hypothesis, verificar que o mapeamento para o status da API é correto e que a resposta HTTP 200 contém os campos `executionId`, `status`, `startDate` e `stopDate`
    - **Validates: Requirements 6.3, 6.4**

  - [ ]* 6.4 Escrever testes unitários para Status Lambda
    - Testar HTTP 200 com cada status do Step Functions, HTTP 404 para execução inexistente, HTTP 500 para falha do `describeExecution`
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

- [ ] 7. Checkpoint — Lambdas individuais
  - Garantir que todos os testes unitários e de propriedade das Lambdas individuais passam. Verificar mapeamento de status, payload do callback e tratamento de erros HTTP. Perguntar ao usuário se houver dúvidas.

- [ ] 8. Property test de falha após retries esgotados
  - [ ] 8.1 Escrever property test — Falha após retries esgotados dispara callback FAILED (Property 7)
    - **Property 7: Falha após retries esgotados dispara callback FAILED**
    - Para qualquer `executionId` e configuração de step gerados via Hypothesis, simular esgotamento de retries (Step Functions Catch acionado) e verificar que a Callback Lambda é invocada com `status=FAILED` e o `executionId` correto
    - Mockar `LLMClient.call` para sempre lançar `LLMHTTPError`
    - **Validates: Requirements 4.1, 5.2, 5.3**

- [ ] 9. Configuração de testes e infraestrutura de projeto
  - [ ] 9.1 Configurar ambiente de testes
    - Criar `tests/__init__.py`, `tests/unit/__init__.py`, `tests/property/__init__.py`
    - Criar `pytest.ini` ou `pyproject.toml` com configuração do pytest e Hypothesis (min_examples=100)
    - Criar `requirements-dev.txt` com `pytest`, `hypothesis`, `pytest-mock`, `moto`
    - _Requirements: (infraestrutura de testes)_

- [ ] 10. Checkpoint final — Garantir que todos os testes passam
  - Executar toda a suite de testes (`pytest tests/`). Garantir que todos os testes unitários e de propriedade passam sem erros. Perguntar ao usuário se houver dúvidas antes de finalizar.

## Notes

- Tasks marcadas com `*` são opcionais e podem ser puladas para um MVP mais rápido
- Cada task referencia os requisitos específicos para rastreabilidade
- Os property tests usam Hypothesis com mínimo de 100 iterações por propriedade
- Mocking via `unittest.mock` para boto3 e chamadas HTTP (LLM e webhook)
- A definição ASL (`workflow_definition.json`) deve ser validada manualmente no console AWS ou via `aws stepfunctions create-state-machine --dry-run`
- `LLMHTTPError` deve ser definida em `llm_client.py` e importada pelo `llm_handler.py`
- O `executionId` retornado ao cliente é o ARN da execução do Step Functions (não apenas o UUID)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["2.1", "2.3", "4.1", "5.1", "6.1", "9.1"] },
    { "id": 2, "tasks": ["2.2", "2.4", "4.3", "5.3", "6.2"] },
    { "id": 3, "tasks": ["2.5", "2.6", "2.7", "4.2", "4.4", "4.5", "5.2", "5.4", "6.3", "6.4"] },
    { "id": 4, "tasks": ["8.1"] }
  ]
}
```
