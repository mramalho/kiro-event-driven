# ECS Reference App

Template de referência para aplicações containerizadas no **Amazon ECS**, desenvolvido pelo System Team da Petrobras. O objetivo é servir como base reutilizável para novos projetos, demonstrando boas práticas de desenvolvimento, segurança e CI/CD.

---

## Arquitetura

```
┌─────────────────────────────────────────────────────┐
│                    Navegador                        │
└────────────────────┬────────────────────────────────┘
                     │ HTTP :8080
┌────────────────────▼────────────────────────────────┐
│              Frontend (Nginx)                       │
│   Serve HTML/CSS/JS estático                        │
│   Proxy reverso /api/* → backend                   │
└────────────────────┬────────────────────────────────┘
                     │ HTTP :8000
┌────────────────────▼────────────────────────────────┐
│              Backend (FastAPI / Uvicorn)             │
│   GET /api/health  — health check ECS               │
│   GET /api/info    — metadados do container         │
└────────────────────┬────────────────────────────────┘
                     │ AWS SDK
┌────────────────────▼────────────────────────────────┐
│         LocalStack (desenvolvimento local)          │
│         Amazon ECS (produção)                       │
└─────────────────────────────────────────────────────┘
```

Ambas as aplicações rodam em containers Docker independentes. Em produção, cada uma é executada como uma **ECS Task** separada atrás de um **Application Load Balancer** provisionado pelo time de DevOps via AWS CDK.

---

## Estrutura do Projeto

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                 # Entry point FastAPI
│   │   ├── config.py               # Settings via variáveis de ambiente
│   │   ├── logging_config.py       # Logging estruturado JSON (structlog)
│   │   ├── routers/
│   │   │   ├── health.py           # GET /api/health
│   │   │   └── info.py             # GET /api/info
│   │   └── services/
│   │       └── container_info.py   # Coleta de metadados do container/ECS
│   ├── Dockerfile                  # Multi-stage, non-root, HEALTHCHECK
│   ├── .dockerignore
│   ├── requirements.txt
│   └── README.md
│
├── frontend/
│   ├── html/index.html             # Dashboard responsivo
│   ├── css/style.css               # Tema escuro, CSS Grid
│   ├── js/app.js                   # Fetch + render + retry (Vanilla JS)
│   ├── nginx.conf                  # Proxy reverso, security headers, gzip
│   ├── Dockerfile                  # Multi-stage (node validator + nginx:alpine)
│   ├── .dockerignore
│   └── README.md
│
├── .github/
│   └── workflows/
│       └── ci.yml                  # Pipeline GitHub Actions (7 jobs)
│
├── docker-compose.yml              # Ambiente completo local
├── .env.example                    # Variáveis de ambiente (template)
├── Makefile                        # Comandos de conveniência
├── .editorconfig
├── .gitignore
├── LICENSE
└── README.md
```

---

## Requisitos

| Ferramenta | Versão mínima | Observação |
|---|---|---|
| Docker | 24.x | Com plugin Compose v2 |
| Docker Compose | 2.x | `docker compose` (sem hífen) |
| GNU Make | 3.81 | Opcional, mas recomendado |
| Python | 3.13 | Apenas para lint/security local |
| curl | qualquer | Para smoke tests via Makefile |

---

## Execução Local

### 1. Clone e configure o ambiente

```bash
git clone <url-do-repositorio>
cd ecs-reference-app

# Cria o arquivo .env a partir do template
make env-setup
# ou manualmente:
cp .env.example .env
```

### 2. Suba o ambiente completo

```bash
# Foreground (vê os logs diretamente)
make up

# Ou em background
make up-detached
```

O Docker Compose irá:
1. Iniciar o **LocalStack** e aguardar o health check
2. Construir e iniciar o **backend** (aguarda LocalStack estar saudável)
3. Construir e iniciar o **frontend** (aguarda backend estar saudável)

### 3. Acesse a aplicação

| Serviço | URL |
|---|---|
| Frontend (dashboard) | http://localhost:8080 |
| Backend API docs (Swagger) | http://localhost:8000/docs |
| Backend API docs (ReDoc) | http://localhost:8000/redoc |
| LocalStack | http://localhost:4566 |

### 4. Verifique os endpoints

```bash
make api-health   # GET /api/health
make api-info     # GET /api/info
```

---

## Docker Compose

```bash
# Subir todos os serviços
make up

# Subir em background
make up-detached

# Ver status dos containers
make ps

# Acompanhar logs de todos os serviços
make logs

# Logs de um serviço específico
make logs-backend
make logs-frontend
make logs-localstack

# Parar e remover containers
make down

# Parar, remover containers E volumes (perde estado do LocalStack)
make clean-volumes
```

Os serviços se comunicam pela rede Docker interna `ecs-ref-net`. O frontend acessa o backend pelo hostname `backend:8000` — resolvido automaticamente pelo Docker DNS.

---

## LocalStack

O [LocalStack](https://localstack.cloud) emula os serviços AWS localmente. Neste projeto ele é usado para que o backend possa realizar chamadas AWS sem precisar de credenciais reais.

**Serviços habilitados por padrão** (configurável via `LOCALSTACK_SERVICES` no `.env`):

```
s3, ssm, secretsmanager, sts
```

**Health check:**

```bash
make localstack-health
# ou
curl http://localhost:4566/_localstack/health | python3 -m json.tool
```

**Adicionar serviços:**

Edite o `.env`:
```
LOCALSTACK_SERVICES=s3,ssm,secretsmanager,sts,sqs,sns
```

**Estado persistente:** O LocalStack usa um volume Docker nomeado (`ecs-ref-localstack-data`), então o estado sobrevive a `docker compose restart`. Para limpar o estado: `make clean-volumes`.

**Nota:** O backend aponta para o LocalStack via `AWS_ENDPOINT_URL=http://localstack:4566`. Quando executado no ECS, essa variável deve ser removida para que o SDK use os endpoints reais da AWS.

---

## Pipeline CI/CD

A pipeline é definida em `.github/workflows/ci.yml` e executada no **GitHub Actions**.

### Fluxo

```
lint-and-format
      │
   security
      │
    build ──────────────────────────────────────┐
      │                                         │
     scan                                  (artefatos)
      │
   publish  (somente push em main)
      │
  artifact
      │
   deploy   (somente push em main) [PLACEHOLDER]
```

### Jobs

| # | Job | Ferramenta | Descrição |
|---|-----|-----------|-----------|
| 1 | lint-and-format | ruff | Lint e verificação de formatação |
| 2 | security | bandit + pip-audit | SAST e auditoria de CVEs |
| 3 | build | docker buildx | Build das imagens com cache GHA |
| 4 | scan | trivy | Scan de vulnerabilidades (CRITICAL/HIGH) |
| 5 | publish | docker push | Push para o registry [placeholder] |
| 6 | artifact | - | Geração de manifesto e sumário |
| 7 | deploy | - | Deploy no ECS [placeholder] |

### Executar a pipeline

A pipeline é disparada automaticamente em:
- Push para `main` ou `develop`
- Pull requests com destino `main`
- Disparo manual via `Actions → Run workflow`

### Configurar secrets e variáveis

No repositório GitHub: **Settings → Secrets and variables → Actions**

| Secret | Descrição |
|---|---|
| `REGISTRY_USERNAME` | Usuário do registry de containers |
| `REGISTRY_PASSWORD` | Senha/token do registry |

| Variável | Descrição | Exemplo |
|---|---|---|
| `REGISTRY` | Endereço do registry | `123456789.dkr.ecr.us-east-1.amazonaws.com` |
| `IMAGE_BACKEND` | Nome da imagem do backend | `myorg/backend` |
| `IMAGE_FRONTEND` | Nome da imagem do frontend | `myorg/frontend` |

---

## Publicação de Imagens

### Manualmente (local)

```bash
# Build com tag específica
IMAGE_TAG=v1.2.3 make build

# Tag e push manual
docker tag ecs-ref-backend:v1.2.3 <registry>/backend:v1.2.3
docker push <registry>/backend:v1.2.3

docker tag ecs-ref-frontend:v1.2.3 <registry>/frontend:v1.2.3
docker push <registry>/frontend:v1.2.3
```

### Via pipeline (CI)

1. Configure os secrets e variáveis descritos acima
2. Descomente o bloco de login no job `publish` do `ci.yml`
3. Adapte para o seu registry (ECR, GHCR, etc.)
4. Faça push para `main`

---

## Deploy (Placeholder)

O deploy real no ECS é executado pelo **processo interno da Petrobras** e deve ser integrado no job `deploy` do `ci.yml`. O passo atual é um placeholder que imprime as instruções.

**Implementação recomendada com Amazon ECS:**

```yaml
# Exemplo de implementação no job deploy do ci.yml
- name: Configure AWS credentials
  uses: aws-actions/configure-aws-credentials@v4
  with:
    role-to-assume: arn:aws:iam::ACCOUNT_ID:role/github-actions-deploy
    aws-region: us-east-1

- name: Update ECS task definition
  uses: aws-actions/amazon-ecs-render-task-definition@v1
  with:
    task-definition: task-def.json
    container-name: backend
    image: ${{ vars.REGISTRY }}/${{ vars.IMAGE_BACKEND }}:${{ env.IMAGE_TAG }}

- name: Deploy to ECS
  uses: aws-actions/amazon-ecs-deploy-task-definition@v2
  with:
    cluster: my-cluster
    service: backend-service
    wait-for-service-stability: true
```

---

## Variáveis de Ambiente

### Backend

| Variável | Padrão | Descrição |
|---|---|---|
| `ENVIRONMENT` | `development` | Ambiente atual |
| `LOG_LEVEL` | `INFO` | Nível de log (DEBUG, INFO, WARNING, ERROR) |
| `IMAGE_NAME` | `backend` | Nome da imagem (injetado no build) |
| `IMAGE_TAG` | `Not Available` | Tag da imagem (injetado no build) |
| `AWS_DEFAULT_REGION` | `Not Available` | Região AWS |
| `AWS_ENDPOINT_URL` | *(vazio)* | Endpoint customizado (LocalStack em dev) |
| `ECS_CONTAINER_METADATA_URI_V4` | *(vazio)* | Injetado automaticamente pelo ECS |

### Frontend / Nginx

| Variável | Padrão | Descrição |
|---|---|---|
| `NGINX_PORT` | `8080` | Porta de escuta do Nginx |
| `BACKEND_HOST` | `backend` | Hostname do backend (Docker DNS) |
| `BACKEND_PORT` | `8000` | Porta do backend |

### LocalStack

| Variável | Padrão | Descrição |
|---|---|---|
| `LOCALSTACK_SERVICES` | `s3,ssm,secretsmanager,sts` | Serviços AWS a emular |
| `LOCALSTACK_AUTH_TOKEN` | *(vazio)* | Licença Pro (opcional) |

---

## Makefile — Referência Rápida

```bash
make help             # Lista todos os targets
make env-setup        # Cria .env a partir de .env.example
make up               # Sobe o ambiente (foreground)
make up-detached      # Sobe o ambiente (background)
make down             # Para e remove containers
make logs             # Acompanha logs de todos os serviços
make build            # Constrói as imagens Docker
make lint             # Executa ruff check
make format           # Formata o código com ruff
make security         # Executa bandit + pip-audit
make api-health       # Smoke test: GET /api/health
make api-info         # Smoke test: GET /api/info
make clean-all        # Remove containers, volumes e imagens
```

---

## Troubleshooting

**`docker compose up` falha com "port already in use"**
> Algum processo já usa a porta 8080, 8000 ou 4566. Verifique com `netstat -tlnp | grep -E '8080|8000|4566'` e encerre o processo conflitante.

**Frontend exibe "Could not reach the backend API"**
> O backend ainda pode estar inicializando. Aguarde o health check passar (`make ps`) e clique em "Retry" na interface.

**LocalStack não responde**
> Execute `make logs-localstack` para verificar os logs. O LocalStack pode levar ~20s para inicializar na primeira execução.

**Campos exibem "Not Available" no dashboard**
> É o comportamento esperado em ambiente local. O ECS Task Metadata Endpoint só está disponível dentro de uma task ECS real. Campos como `container_id`, `task_family`, `cpu`, `memory`, `availability_zone` e `execution_environment` só são preenchidos em produção.

**Erro de permissão no Docker socket (LocalStack)**
> Em alguns sistemas é necessário adicionar seu usuário ao grupo `docker`: `sudo usermod -aG docker $USER` (requer logout/login).

**Pipeline falha no job `scan` com vulnerabilidades**
> Verifique o relatório Trivy na aba "Security" do repositório ou no artefato do workflow. Atualize as imagens base e dependências para versões sem CVEs conhecidos.

---

## Segurança

- Containers executam como usuário **não-root** (`appuser` UID 1001 no backend, `nginx` UID 101 no frontend)
- Imagens baseadas em `python:3.13-slim` e `nginx:1.27-alpine` — superfície mínima de ataque
- Dependências com versões fixadas em `requirements.txt`
- Headers HTTP de segurança aplicados no Nginx e no middleware FastAPI
- Content-Security-Policy configurado para bloquear recursos externos
- Secrets nunca hardcoded — sempre via variáveis de ambiente
- Pipeline com SAST (bandit), auditoria de dependências (pip-audit) e scan de imagem (trivy)

---

## Licença

MIT — veja [LICENSE](LICENSE).
