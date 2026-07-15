# Frontend

Dashboard web que exibe em tempo real os metadados do container retornados pelo backend. Implementado com HTML5, CSS3 e JavaScript puro (sem frameworks).

---

## Interface

A dashboard é dividida em quatro seções:

| Seção | Campos |
|---|---|
| **Identity** | Application, Hostname, Container ID |
| **Image** | Image, Image Tag, Python Version |
| **Resources** | CPU, Memory, Task Family |
| **Infrastructure** | Region, Availability Zone, Execution Environment |
| **Runtime** | Current Time, Environment, Last Refreshed |

Comportamentos:
- **Skeleton loader** exibido durante o carregamento inicial
- **Status indicator** no header (Connecting / Connected / Offline)
- **Retry button** em caso de falha na comunicação com o backend
- Campos com valor `"Not Available"` são exibidos em estilo diferenciado (itálico, cor atenuada)
- Layout totalmente **responsivo** (CSS Grid, breakpoints em 480px, 768px)

---

## Estrutura

```
frontend/
├── html/
│   └── index.html    # Estrutura semântica HTML5, acessível (ARIA)
├── css/
│   └── style.css     # Design tokens, tema escuro, componentes
├── js/
│   └── app.js        # Fetch, render, estado, retry (Vanilla JS ES2020+)
├── nginx.conf        # Proxy reverso, headers de segurança, gzip
├── Dockerfile        # Multi-stage: node validator + nginx:alpine
├── .dockerignore
└── README.md
```

---

## Tecnologias

| Tecnologia | Uso |
|---|---|
| HTML5 | Estrutura semântica, ARIA, meta CSP |
| CSS3 | Custom properties, CSS Grid, animações |
| JavaScript ES2020+ | `fetch`, `AbortController`, `Intl.DateTimeFormat` |
| Nginx 1.27 Alpine | Servidor HTTP, proxy reverso, headers de segurança |

Sem dependências externas de JavaScript ou CSS.

---

## Nginx

O Nginx serve os arquivos estáticos e atua como **proxy reverso** para o backend:

```
GET /            → /usr/share/nginx/html/index.html
GET /css/*       → arquivos estáticos
GET /js/*        → arquivos estáticos
GET /api/*       → http://backend:8000
GET /health      → 200 {"status":"UP"}  (health check do ALB)
```

### Headers de segurança aplicados

```
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: geolocation=(), microphone=()
Content-Security-Policy: default-src 'self'; ...
Cache-Control: no-store
```

### Configuração via variáveis de ambiente

O `nginx.conf` usa `envsubst` (processado automaticamente pela imagem oficial do Nginx) para injetar variáveis em tempo de execução:

| Variável | Padrão | Descrição |
|---|---|---|
| `NGINX_PORT` | `8080` | Porta de escuta |
| `BACKEND_HOST` | `backend` | Hostname do backend |
| `BACKEND_PORT` | `8000` | Porta do backend |

---

## Execução via Docker

```bash
cd frontend

# Build
docker build -t ecs-ref-frontend:local .

# Run (aponta para backend local)
docker run --rm -p 8080:8080 \
  -e BACKEND_HOST=host.docker.internal \
  -e BACKEND_PORT=8000 \
  ecs-ref-frontend:local
```

Acesse: http://localhost:8080

---

## Execução em Desenvolvimento (sem Docker)

Para iterar rapidamente no HTML/CSS/JS sem reconstruir a imagem, use qualquer servidor HTTP estático:

```bash
cd frontend/html

# Python (incluso em qualquer instalação Python 3)
python -m http.server 8080
```

**Atenção:** neste modo as chamadas a `/api/*` falharão pois não há proxy reverso. Use o ambiente completo via `make up` para testar a integração.

---

## Acessibilidade

- Elementos semânticos (`<header>`, `<main>`, `<footer>`, `<article>`, `<section>`)
- Atributos `role`, `aria-label`, `aria-live`, `aria-hidden` onde aplicável
- Foco visível para navegação por teclado (`:focus-visible`)
- Suporte a `prefers-reduced-motion` (desativa animações)
- Texto alternativo em elementos decorativos (`aria-hidden="true"`)

---

## Segurança

- **Content Security Policy** via meta tag e header Nginx — bloqueia scripts e estilos externos
- **Sem inline scripts** — o JavaScript está em arquivo separado (`app.js`)
- **Sem `eval()`** ou execução dinâmica de código
- **Timeout no fetch** (8 segundos) — evita que a UI fique bloqueada
- Nginx com `server_tokens off` — não expõe a versão do servidor
- Arquivos `.` (dotfiles) bloqueados pelo Nginx
