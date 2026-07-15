# Backend

Aplicação FastAPI que expõe dois endpoints REST para uso pelo frontend e pelo ECS health check.

---

## Endpoints

### `GET /api/health`

Utilizado pelo ECS Health Check e pelo ALB Target Group.

```json
{
  "status": "UP"
}
```

### `GET /api/info`

Retorna metadados do container em execução.

```json
{
  "application": "backend",
  "hostname": "ip-10-0-1-42",
  "container_id": "a1b2c3d4e5f6...",
  "image": "123456789.dkr.ecr.us-east-1.amazonaws.com/backend",
  "image_tag": "abc1234",
  "task_family": "backend-task",
  "cpu": "512",
  "memory": "1024 MB",
  "availability_zone": "us-east-1a",
  "region": "us-east-1",
  "execution_environment": "AWS_ECS_FARGATE",
  "python_version": "3.13.1",
  "current_time": "2026-07-15T14:30:00+00:00",
  "environment": "production"
}
```

Campos não disponíveis (ex: fora do ECS) retornam `"Not Available"`.

---

## Estrutura

```
backend/
├── app/
│   ├── main.py               # FastAPI app, middleware, routers
│   ├── config.py             # Settings (pydantic-settings + env vars)
│   ├── logging_config.py     # Logging estruturado JSON via structlog
│   ├── routers/
│   │   ├── health.py         # GET /api/health
│   │   └── info.py           # GET /api/info
│   └── services/
│       └── container_info.py # Coleta dados do ECS Metadata Endpoint v4
├── Dockerfile
├── .dockerignore
├── requirements.txt
└── README.md
```

---

## Tecnologias

| Pacote | Versão | Uso |
|---|---|---|
| FastAPI | 0.115.6 | Web framework |
| Uvicorn | 0.32.1 | ASGI server |
| httpx | 0.28.1 | Cliente HTTP assíncrono (ECS metadata) |
| structlog | 24.4.0 | Logging estruturado JSON |
| pydantic-settings | 2.7.0 | Configuração via env vars |

---

## Execução Local (sem Docker)

```bash
cd backend

# Criar e ativar virtualenv
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
# ou: .venv\Scripts\activate  # Windows

# Instalar dependências
pip install -r requirements.txt

# Variáveis mínimas para desenvolvimento
export ENVIRONMENT=development
export LOG_LEVEL=DEBUG

# Iniciar o servidor
uvicorn app.main:app --reload --port 8000
```

Acesse:
- API: http://localhost:8000/api/info
- Swagger UI: http://localhost:8000/docs

---

## Execução via Docker

```bash
# Build
docker build -t ecs-ref-backend:local .

# Run
docker run --rm -p 8000:8000 \
  -e ENVIRONMENT=development \
  -e LOG_LEVEL=INFO \
  ecs-ref-backend:local
```

---

## Lint e Formatação

```bash
# A partir da raiz do projeto
make lint          # ruff check
make format        # ruff format (aplica correções)
make format-check  # ruff format --check (sem alterar arquivos)
make security      # bandit + pip-audit
```

---

## Variáveis de Ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `APP_NAME` | `backend` | Nome da aplicação |
| `ENVIRONMENT` | `development` | Ambiente (development/staging/production) |
| `LOG_LEVEL` | `INFO` | Nível de log |
| `HOST` | `0.0.0.0` | Endereço de bind do Uvicorn |
| `PORT` | `8000` | Porta do Uvicorn |
| `IMAGE_NAME` | `Not Available` | Nome da imagem Docker (injetado no build) |
| `IMAGE_TAG` | `Not Available` | Tag da imagem Docker (injetado no build) |
| `AWS_DEFAULT_REGION` | `Not Available` | Região AWS |
| `AWS_ENDPOINT_URL` | *(vazio)* | Endpoint customizado (usar `http://localstack:4566` em dev) |
| `ECS_CONTAINER_METADATA_URI_V4` | *(vazio)* | Injetado automaticamente pelo ECS runtime |

---

## ECS Task Metadata Endpoint

Quando executado dentro do ECS, a variável `ECS_CONTAINER_METADATA_URI_V4` é injetada automaticamente. O serviço `container_info.py` consulta dois endpoints:

| Endpoint | Dados obtidos |
|---|---|
| `{URI}` | `container_id`, `image`, `image_tag`, `cpu`, `memory`, `execution_environment` |
| `{URI}/task` | `task_family`, `availability_zone` |

Em ambiente local a variável é vazia e todos os campos ECS retornam `"Not Available"`.

---

## Logging

Todos os logs são emitidos em **JSON** para `stdout`, compatíveis com CloudWatch Logs Insights:

```json
{
  "event": "request",
  "method": "GET",
  "path": "/api/info",
  "status_code": 200,
  "client": "10.0.1.5",
  "level": "info",
  "timestamp": "2026-07-15T14:30:00.000000Z",
  "logger": "app.main"
}
```
