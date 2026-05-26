# Design Document — Event-Driven LLM Pipeline

## Overview

Este documento descreve a arquitetura e o design de implementação do pipeline LLM event-driven serverless na AWS, utilizando **AWS Step Functions Express Workflows** como orquestrador nativo. A arquitetura elimina SQS, DynamoDB e DLQ em favor de componentes gerenciados pelo Step Functions: retry nativo por step, encadeamento de input/output entre states, e consulta de status via `describeExecution`. Cada Lambda tem uma única responsabilidade.

---

## Architecture

### High-Level Architecture

```
Client
  │
  ▼
API Gateway
  │  POST /executions          GET /executions/{executionId}
  ▼
Start Lambda                  Status Lambda
  │                                │
  ├── Valida payload            describeExecution
  ├── Inicia Step Functions ──►  Step Functions
  └── Retorna HTTP 202            └── Mapeia status → HTTP 200/404
         com executionId

Step Functions Express Workflow:
  ├── State: ExecuteSteps (Iterator sobre steps sequencialmente)
  │     └── LLM Lambda — HTTP POST ao LLM para cada step
  ├── State: SendCallback — Callback Lambda com status COMPLETED
  ├── Catch (global) → ErrorCallback State
  │     └── Callback Lambda com status FAILED
  └── Retry por step: maxAttempts=3, backoffRate=2.0
```

### Event Flow

1. **Criação**: Cliente → `POST /executions` → Start Lambda → `startExecution` no Step Functions → HTTP 202 com `executionId`
2. **Execução**: Step Functions itera sobre os steps sequencialmente → LLM Lambda por step → output vira input do próximo
3. **Conclusão**: Último step concluído → Callback Lambda com `status=COMPLETED` e output final
4. **Falha**: LLM Lambda lança exceção → Step Functions retenta (até `maxAttempts`) → Catch → Callback Lambda com `status=FAILED`
5. **Consulta**: Cliente → `GET /executions/{executionId}` → Status Lambda → `describeExecution` → HTTP 200 com status mapeado

---

## Components and Interfaces

### 1. API Gateway

Ponto de entrada HTTP. Roteia:
- `POST /executions` → Start Lambda
- `GET /executions/{executionId}` → Status Lambda

Configuração: proxy integration com Lambda, sem transformação de payload.

### 2. Start Lambda

Função Lambda responsável por validar o payload de entrada e iniciar a execução do Step Functions.

**Responsabilidades:**
- Validar campos obrigatórios: `steps` (não vazio), `callbackUrl` (URL válida), `initialInput` (presente)
- Gerar `executionId` = `uuid.uuid4()` (UUID v4)
- Chamar `stepfunctions.start_execution` com o input estruturado
- Retornar HTTP 202 com `{ "executionId": executionId }`

**Módulos:**

| Módulo | Responsabilidade |
|---|---|
| `start_handler.py` | Handler principal — validação, geração de ID, invocação do SF |
| `validator.py` | Validação do payload de entrada |
| `sf_client.py` | Abstração do cliente boto3 Step Functions |

### 3. Status Lambda

Função Lambda responsável por consultar o status de uma execução via `describeExecution`.

**Responsabilidades:**
- Extrair `executionId` do path parameter
- Chamar `stepfunctions.describe_execution` com o ARN da execução
- Mapear o status do Step Functions para o formato da API
- Retornar HTTP 200 com os campos obrigatórios ou HTTP 404 se não encontrado

**Módulos:**

| Módulo | Responsabilidade |
|---|---|
| `status_handler.py` | Handler principal — consulta e mapeamento de status |
| `sf_client.py` | Abstração do cliente boto3 Step Functions |

### 4. Step Functions Express Workflow

Orquestrador nativo que gerencia o ciclo de vida completo da execução do pipeline.

**Input esperado:**
```json
{
  "executionId": "uuid-v4",
  "steps": [
    {
      "stepIndex": 0,
      "llmUrl": "https://api.example.com/v1/chat",
      "headers": { "Authorization": "Bearer token" },
      "bodyTemplate": "{\"prompt\": \"{{input}}\"}"
    }
  ],
  "callbackUrl": "https://client.example.com/webhook",
  "initialInput": "texto inicial do pipeline"
}
```

**States:**

| State | Tipo | Descrição |
|---|---|---|
| `ExecuteSteps` | Map/Iterator | Itera sobre os steps sequencialmente, passando output como input do próximo |
| `SendCallback` | Task | Invoca Callback Lambda com `status=COMPLETED` e output final |
| `ErrorCallback` | Task (Catch) | Invoca Callback Lambda com `status=FAILED` em qualquer falha |

**Retry por step (LLM Lambda):**
```json
{
  "Retry": [
    {
      "ErrorEquals": ["LLMHTTPError", "States.TaskFailed"],
      "IntervalSeconds": 2,
      "MaxAttempts": 3,
      "BackoffRate": 2.0
    }
  ]
}
```

**Catch global:**
```json
{
  "Catch": [
    {
      "ErrorEquals": ["States.ALL"],
      "Next": "ErrorCallback"
    }
  ]
}
```

### 5. LLM Lambda

Função Lambda simples que executa uma única chamada REST ao LLM para um step.

**Responsabilidades:**
- Receber `{ "step": StepDefinition, "input": string }`
- Renderizar o `bodyTemplate` substituindo `{{input}}` pelo input recebido
- Fazer HTTP POST ao `llmUrl` com os `headers` configurados
- Retornar o output como string
- Lançar `LLMHTTPError` para respostas 4xx/5xx (aciona retry do Step Functions)

**Módulos:**

| Módulo | Responsabilidade |
|---|---|
| `llm_handler.py` | Handler principal — renderização de template e chamada HTTP |
| `llm_client.py` | Cliente HTTP para chamadas REST ao LLM |

### 6. Callback Lambda

Função Lambda simples que envia a notificação final ao cliente.

**Responsabilidades:**
- Receber `{ "callbackUrl": string, "executionId": string, "status": string, "output": string }`
- Fazer HTTP POST à `callbackUrl` com o payload de notificação
- Logar erro em caso de falha HTTP, mas **não propagar a exceção** (falha de callback não deve falhar o pipeline)

**Módulos:**

| Módulo | Responsabilidade |
|---|---|
| `callback_handler.py` | Handler principal — envio do webhook |
| `webhook_client.py` | Cliente HTTP para envio de callbacks |

---

## Data Models

### Step Functions Input

```python
@dataclass
class PipelineInput:
    executionId: str          # UUID v4 — gerado pela Start Lambda
    steps: list[StepDefinition]  # definição dos passos (ordenados por stepIndex)
    callbackUrl: str          # URL para notificação final
    initialInput: str         # input do primeiro step
```

### Step Definition

```python
@dataclass
class StepDefinition:
    stepIndex: int    # índice do passo (0-based)
    llmUrl: str       # URL do endpoint REST do LLM
    headers: dict     # headers HTTP para autenticação/configuração
    bodyTemplate: str # template do body (placeholder {{input}} para o input)
```

### API Request — POST /executions

```json
{
  "steps": [
    {
      "llmUrl": "https://api.example.com/v1/chat",
      "headers": { "Authorization": "Bearer token" },
      "bodyTemplate": "{\"prompt\": \"{{input}}\"}"
    }
  ],
  "callbackUrl": "https://client.example.com/webhook",
  "initialInput": "texto inicial do pipeline"
}
```

### API Response — POST /executions (202)

```json
{
  "executionId": "arn:aws:states:us-east-1:123456789:execution:pipeline-sf:uuid-v4"
}
```

> O `executionId` retornado é o ARN da execução do Step Functions, que serve diretamente como identificador para `describeExecution`.

### API Response — GET /executions/{executionId} (200)

```json
{
  "executionId": "arn:aws:states:us-east-1:123456789:execution:pipeline-sf:uuid-v4",
  "status": "RUNNING",
  "startDate": "2024-01-01T00:00:00Z",
  "stopDate": null
}
```

### Status Mapping — Step Functions → API

| Step Functions Status | API Status |
|---|---|
| `RUNNING` | `RUNNING` |
| `SUCCEEDED` | `COMPLETED` |
| `FAILED` | `FAILED` |
| `TIMED_OUT` | `FAILED` |
| `ABORTED` | `FAILED` |

### Callback Payload — POST callbackUrl

```json
{
  "executionId": "arn:aws:states:...",
  "status": "COMPLETED",
  "output": "resultado final do pipeline"
}
```

### LLM Lambda Input/Output

**Input:**
```json
{
  "step": {
    "stepIndex": 0,
    "llmUrl": "https://api.example.com/v1/chat",
    "headers": { "Authorization": "Bearer token" },
    "bodyTemplate": "{\"prompt\": \"{{input}}\"}"
  },
  "input": "texto de entrada para este step"
}
```

**Output:**
```json
{
  "output": "resposta do LLM para este step"
}
```

### Callback Lambda Input

```json
{
  "callbackUrl": "https://client.example.com/webhook",
  "executionId": "arn:aws:states:...",
  "status": "COMPLETED",
  "output": "resultado final do pipeline"
}
```

---

## Interfaces

### StartLambda Interface

```python
def handler(event: dict, context) -> dict:
    """
    Valida o payload, gera executionId, inicia Step Functions execution.
    Retorna HTTP 202 com executionId ou HTTP 400/500 em caso de erro.
    """
```

### StatusLambda Interface

```python
def handler(event: dict, context) -> dict:
    """
    Extrai executionId do path, chama describeExecution,
    mapeia status e retorna HTTP 200 ou HTTP 404.
    """
```

### LLMClient Interface

```python
class LLMClient:
    def call(self, step: StepDefinition, input_text: str) -> str:
        """
        Realiza chamada REST ao LLM configurado no step.
        Renderiza bodyTemplate substituindo {{input}} pelo input_text.
        Retorna o output como string.
        Lança LLMHTTPError para respostas 4xx/5xx.
        """
```

### WebhookClient Interface

```python
class WebhookClient:
    def send(
        self, callback_url: str, execution_id: str, status: str, output: str
    ) -> None:
        """
        Envia HTTP POST à callbackUrl com o payload de conclusão.
        Loga erro em caso de falha HTTP mas não propaga exceção.
        """
```

### StepFunctionsClient Interface

```python
class StepFunctionsClient:
    def start_execution(
        self, state_machine_arn: str, execution_name: str, input_payload: dict
    ) -> str:
        """
        Inicia uma execução do Step Functions Express Workflow.
        Retorna o executionArn da execução iniciada.
        """

    def describe_execution(self, execution_arn: str) -> dict | None:
        """
        Consulta o status de uma execução pelo ARN.
        Retorna dict com status, startDate, stopDate.
        Retorna None se a execução não for encontrada.
        """
```

---

## Start Lambda Flow

### POST /executions

```
1. Validar payload:
   - steps: lista não vazia com llmUrl, headers, bodyTemplate por item
   - callbackUrl: string não vazia (URL válida)
   - initialInput: string presente (pode ser vazia)
   └── SE inválido → retornar HTTP 400 com mensagem descritiva

2. Gerar executionId = str(uuid.uuid4())

3. Construir input do Step Functions:
   {
     "executionId": executionId,
     "steps": steps com stepIndex injetado (0-based),
     "callbackUrl": callbackUrl,
     "initialInput": initialInput
   }

4. sf_client.start_execution(STATE_MACHINE_ARN, executionId, input)
   └── SE falhar → retornar HTTP 500

5. Retornar HTTP 202 { "executionId": executionArn }
```

### GET /executions/{executionId}

```
1. Extrair executionId (= executionArn) do path parameter

2. result = sf_client.describe_execution(executionId)
   └── SE None → retornar HTTP 404

3. Mapear status:
   RUNNING     → "RUNNING"
   SUCCEEDED   → "COMPLETED"
   FAILED      → "FAILED"
   TIMED_OUT   → "FAILED"
   ABORTED     → "FAILED"

4. Retornar HTTP 200 com: executionId, status, startDate, stopDate
```

---

## LLM Lambda Flow

```
1. Extrair step e input do evento

2. Renderizar body: bodyTemplate.replace("{{input}}", input)

3. Fazer HTTP POST ao step.llmUrl com step.headers e body renderizado
   └── SE resposta 4xx/5xx → lançar LLMHTTPError(status_code, response_body)
   └── SE timeout → lançar LLMTimeoutError

4. Extrair output da resposta do LLM

5. Retornar { "output": output_string }
```

---

## Callback Lambda Flow

```
1. Extrair callbackUrl, executionId, status, output do evento

2. Construir payload:
   {
     "executionId": executionId,
     "status": status,
     "output": output
   }

3. Fazer HTTP POST à callbackUrl com o payload
   └── SE falhar (qualquer exceção):
         log.error(f"Callback failed for {executionId}: {error}")
         retornar sem propagar exceção
   └── SE sucesso:
         log.info(f"Callback sent for {executionId} with status {status}")
```

---

## Error Handling

| Cenário | Comportamento |
|---|---|
| Payload inválido na criação | HTTP 400 com mensagem descritiva |
| `startExecution` falha | HTTP 500 |
| LLM retorna 4xx/5xx | `LLMHTTPError` → Step Functions retry (até `maxAttempts`) |
| LLM timeout | `LLMTimeoutError` → Step Functions retry |
| Retries esgotados | Step Functions Catch → Callback Lambda com `status=FAILED` |
| Callback URL falha | Log error, sem propagar exceção, pipeline não falha |
| `executionId` não encontrado no GET | HTTP 404 |
| `describeExecution` falha | HTTP 500 |

---

## Configuration (Environment Variables)

| Variável | Lambda | Descrição |
|---|---|---|
| `STATE_MACHINE_ARN` | Start Lambda | ARN do Step Functions Express Workflow |
| `STATE_MACHINE_ARN` | Status Lambda | ARN do Step Functions Express Workflow |
| `LLM_TIMEOUT_SECONDS` | LLM Lambda | Timeout para chamadas ao LLM (padrão: 25) |

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Unicidade de executionId

*For any* conjunto de requisições de criação de Pipeline Execution, todos os `executionId` gerados pela Start Lambda devem ser únicos e conformes ao formato UUID v4.

**Validates: Requirements 1.2**

---

### Property 2: Preservação do input no Step Functions

*For any* requisição de criação válida com `steps`, `callbackUrl` e `initialInput`, o input passado ao `startExecution` do Step Functions deve conter exatamente os mesmos `steps`, `callbackUrl` e `initialInput` fornecidos pelo cliente, além do `executionId` gerado.

**Validates: Requirements 1.3**

---

### Property 3: Encadeamento de input/output entre steps

*For any* Pipeline Execution com `N` steps (N > 1), o input recebido pela LLM Lambda para o step de índice `i` (i > 0) deve ser igual ao output retornado pela LLM Lambda para o step de índice `i - 1`. Para o step de índice 0, o input deve ser o `initialInput` original.

**Validates: Requirements 2.2, 2.3, 3.4**

---

### Property 4: Exceção em erro HTTP do LLM

*For any* resposta HTTP com status code 4xx ou 5xx retornada pelo LLM, a LLM Lambda deve lançar uma exceção (`LLMHTTPError`) em vez de retornar sucesso, garantindo que o mecanismo de retry nativo do Step Functions seja acionado.

**Validates: Requirements 2.4**

---

### Property 5: Payload do callback contém campos obrigatórios

*For any* Pipeline Execution que atinge um estado final (COMPLETED ou FAILED), a chamada HTTP POST à `callbackUrl` deve conter os campos `executionId`, `status` (correspondente ao estado final) e `output`. Para execuções COMPLETED, `output` é o resultado do último step; para execuções FAILED, `output` contém informação sobre o erro.

**Validates: Requirements 3.1, 3.2, 4.1**

---

### Property 6: Mapeamento correto de status do Step Functions

*For any* status retornado pelo Step Functions (`RUNNING`, `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `ABORTED`), a Status Lambda deve mapeá-lo para o status correspondente da API (`RUNNING`, `COMPLETED`, `FAILED`, `FAILED`, `FAILED`) e retornar HTTP 200 com os campos obrigatórios: `executionId`, `status`, `startDate` e `stopDate`.

**Validates: Requirements 5.1, 5.2**

---

### Property 7: Falha após retries esgotados dispara callback FAILED

*For any* Pipeline Execution onde todos os retries configurados para um step são esgotados (Step Functions Catch acionado), a Callback Lambda deve ser invocada com `status=FAILED` e o `executionId` correto.

**Validates: Requirements 4.1**

---

## Testing Strategy

### Dual Testing Approach

A estratégia combina testes baseados em exemplos (unit tests) e testes baseados em propriedades (property-based tests) para cobertura abrangente.

**Unit Tests** — focados em:
- Exemplos específicos de comportamento correto (ex: HTTP 202 na criação, HTTP 404 para executionId inexistente)
- Casos de borda e condições de erro (ex: `startExecution` falha, callback URL com erro)
- Mapeamento de status (todos os 5 valores do Step Functions)

**Property-Based Tests** — focados em:
- Propriedades universais que devem valer para qualquer input válido
- Cobertura ampla via geração aleatória de dados (steps, inputs, outputs, URLs)
- Mínimo de 100 iterações por propriedade

### Property Test Configuration

- **Framework:** [Hypothesis](https://hypothesis.readthedocs.io/) (Python)
- **Iterações mínimas:** 100 por propriedade
- **Mocking:** `unittest.mock` para boto3 Step Functions client e HTTP calls (LLM e webhook)
- **Tag format:** `Feature: event-driven-llm-pipeline, Property {N}: {property_text}`

### Test Scope by Layer

| Camada | Tipo de Teste | Ferramenta |
|---|---|---|
| Start Lambda — validação e geração de ID | Unit + Property | pytest + Hypothesis |
| Start Lambda — preservação de input no SF | Property | pytest + Hypothesis |
| LLM Lambda — renderização de template | Unit + Property | pytest + Hypothesis |
| LLM Lambda — tratamento de erros HTTP | Unit + Property | pytest + Hypothesis |
| Callback Lambda — envio de webhook | Unit + Property | pytest + Hypothesis |
| Status Lambda — mapeamento de status | Unit + Property | pytest + Hypothesis |
| Encadeamento input/output entre steps | Property | pytest + Hypothesis |
| Integração API Gateway → Start Lambda | Integration | pytest + moto |
| Integração Step Functions → LLM Lambda | Integration | pytest + moto |
| End-to-end pipeline completo | Integration | pytest + AWS real (staging) |

---

## Cost Estimation

Estimativa baseada nos preços oficiais da AWS para a região **us-east-1 (N. Virginia)**, válidos em maio de 2026. Todos os valores são em USD.

### Tabela de Preços de Referência

| Serviço | Métrica | Preço |
|---|---|---|
| **Step Functions Express** | Requests | $1.00 / 1M execuções |
| **Step Functions Express** | Duration | $0.00001667 / GB-segundo |
| **Lambda** | Requests | $0.20 / 1M invocações |
| **Lambda** | Duration (x86, 128 MB) | $0.0000020833 / segundo |
| **Lambda** | Duration (x86, 256 MB) | $0.0000041667 / segundo |
| **API Gateway REST** | Requests | $3.50 / 1M chamadas |
| **Free Tier Lambda** | Requests | 1M req/mês (permanente) |
| **Free Tier Lambda** | Duration | 400.000 GB-s/mês (permanente) |

> Fontes: [AWS Step Functions Pricing](https://aws.amazon.com/step-functions/pricing/), [AWS Lambda Pricing](https://aws.amazon.com/lambda/pricing/), [AWS API Gateway Pricing](https://aws.amazon.com/api-gateway/pricing/)

---

### Premissas do Cenário de Referência

Para calcular o custo por execução e projeções mensais, adotamos as seguintes premissas:

| Parâmetro | Valor |
|---|---|
| Steps por pipeline | 5 |
| Duração média por LLM call | 10 segundos |
| Duração total do workflow SF | ~55 segundos (5 steps × 10s + overhead) |
| Memória Step Functions (billed) | 64 MB (mínimo, workflow simples < 10 KB ASL) |
| Memória Start Lambda | 128 MB, duração ~200 ms |
| Memória Status Lambda | 128 MB, duração ~200 ms |
| Memória LLM Lambda | 256 MB, duração ~10 s por invocação |
| Memória Callback Lambda | 128 MB, duração ~500 ms |
| Lambdas invocadas por execução | Start (1) + LLM (5) + Callback (1) = 7 |
| API Gateway calls por execução | 1 POST + N GETs (estimado: 2 GETs) = 3 |

---

### Custo por Execução (pipeline de 5 steps)

#### Step Functions Express Workflow

```
Request:  1 execução × $1.00 / 1.000.000          = $0.000001
Duration: 55s × 64 MB / 1024 × $0.00001667/GB-s   = $0.0000569
                                                   ──────────────
Subtotal Step Functions                            ≈ $0.0000579
```

#### AWS Lambda

```
Start Lambda:    1 inv × 0.2s × 128 MB/1024 × $0.0000166667/GB-s = $0.000000417
LLM Lambda:      5 inv × 10s  × 256 MB/1024 × $0.0000166667/GB-s = $0.000208333
Callback Lambda: 1 inv × 0.5s × 128 MB/1024 × $0.0000166667/GB-s = $0.000001042
Status Lambda:   2 inv × 0.2s × 128 MB/1024 × $0.0000166667/GB-s = $0.000000833
                                                                   ──────────────
Subtotal Lambda (duration)                                        ≈ $0.000210625
Subtotal Lambda (requests: 9 inv × $0.20/1M)                      ≈ $0.0000018
                                                                   ──────────────
Subtotal Lambda total                                             ≈ $0.000212425
```

> Nota: o custo dominante é a LLM Lambda, pois aguarda a resposta do LLM externo (~10s por step).

#### API Gateway REST

```
3 chamadas × $3.50 / 1.000.000 = $0.0000105
```

#### Custo Total por Execução

| Componente | Custo por execução |
|---|---|
| Step Functions Express | ~$0.0000579 |
| Lambda (duration + requests) | ~$0.0000212 |
| API Gateway | ~$0.0000105 |
| **Total** | **~$0.0000896 (~$0.00009)** |

---

### Projeções Mensais

| Volume mensal | Custo estimado | Custo por execução |
|---|---|---|
| 1.000 execuções | ~$0.09 | ~$0.00009 |
| 10.000 execuções | ~$0.90 | ~$0.00009 |
| 100.000 execuções | ~$8.96 | ~$0.00009 |
| 1.000.000 execuções | ~$89.60 | ~$0.00009 |

> O free tier da Lambda (1M requests + 400K GB-s/mês) cobre aproximadamente **1.900 execuções completas por mês** sem custo de Lambda.

---

### Comparativo com Arquitetura Anterior (SQS + DynamoDB)

| Componente | Arquitetura SQS+DynamoDB | Arquitetura Step Functions |
|---|---|---|
| Orquestração | SQS: ~$0.0000004/msg × 5 msgs | SF Express: ~$0.0000579 |
| Estado | DynamoDB on-demand: ~$0.0000125/write × 10 writes | Incluído no SF |
| DLQ | SQS: ~$0.0000004/msg | Incluído no SF (Catch) |
| Idempotência | DynamoDB reads: ~$0.0000025/read × 5 | Incluído no SF |
| **Total infra (excl. Lambda)** | **~$0.000016** | **~$0.0000579** |
| **Complexidade de código** | Alta (roteamento, idempotência manual) | Baixa (Lambdas simples) |

> A arquitetura Step Functions tem custo de infraestrutura ~3.6× maior que SQS+DynamoDB para este cenário, mas elimina toda a complexidade de orquestração manual. Para volumes abaixo de 1M execuções/mês, a diferença absoluta é inferior a $50/mês — justificada pela redução de código e operação.

---

### Fatores que Impactam o Custo

**Aumentam o custo:**
- Mais steps por pipeline → mais invocações da LLM Lambda (custo dominante)
- LLM com latência alta → maior duração da LLM Lambda e do workflow SF
- Muitas consultas de status (GET) → mais invocações da Status Lambda e API Gateway
- Retries frequentes → mais invocações da LLM Lambda

**Reduzem o custo:**
- Usar **ARM/Graviton2** nas Lambdas → 20% mais barato na duration
- Usar **HTTP API** no API Gateway em vez de REST API → $1.00/1M vs $3.50/1M (71% mais barato)
- Reduzir memória da LLM Lambda para 128 MB se o processamento for leve
- Consolidar Status Lambda e Start Lambda em uma única Lambda (reduz cold starts)

**Otimização recomendada para produção:**
Substituir API Gateway REST por **HTTP API** reduz o custo do API Gateway de $3.50 para $1.00 por milhão de chamadas, economizando ~$2.50/M requests sem impacto funcional para este caso de uso.
