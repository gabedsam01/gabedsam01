<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.svg" />
    <img width="840" src="./assets/hero-dark.svg" alt="Gabriel Sampaio — Desenvolvedor de Software" />
  </picture>
</p>

<p align="center">
  <a href="https://sampaiodev.com.br">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="./assets/link-portfolio-dark.svg" />
      <source media="(prefers-color-scheme: light)" srcset="./assets/link-portfolio-light.svg" />
      <img height="36" src="./assets/link-portfolio-dark.svg" alt="Portfólio sampaiodev.com.br" />
    </picture>
  </a>
  &nbsp;
  <a href="https://www.linkedin.com/in/gabrielsampaiodesouza/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="./assets/link-linkedin-dark.svg" />
      <source media="(prefers-color-scheme: light)" srcset="./assets/link-linkedin-light.svg" />
      <img height="36" src="./assets/link-linkedin-dark.svg" alt="LinkedIn de Gabriel Sampaio" />
    </picture>
  </a>
  &nbsp;
  <a href="https://www.instagram.com/sampaiodev_/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="./assets/link-instagram-dark.svg" />
      <source media="(prefers-color-scheme: light)" srcset="./assets/link-instagram-light.svg" />
      <img height="36" src="./assets/link-instagram-dark.svg" alt="Instagram @sampaiodev_" />
    </picture>
  </a>
</p>

---

Desenvolvedor de software focado em **APIs, integrações, automações de produção, agentes de IA/MCP e infraestrutura Linux containerizada**, trabalhando no dia a dia com **Python, TypeScript e Go**. Cursando Análise e Desenvolvimento de Sistemas · Inglês avançado · Itaquaquecetuba, SP.

## Em produção — impacto mensurável (2026)

**Automações, Agentes & Self-Hosted · MEI (Abr/2026 – atual)**
- Integrações REST, webhooks e automações de atendimento via Instagram e WhatsApp: **14+ workflows n8n** operando com **20.798 execuções**, **2,8% de falhas** e **1,43 s de tempo médio** (recorte de 2026).
- Construção de agentes de IA e RAG, incluindo **pipeline editorial de 5 agentes e 42 nós** com deduplicação, filas, retries, validação e cache.
- Operação self-hosted em VPS Linux com Docker/Compose, PostgreSQL, Redis, Dokploy, logs e healthchecks.

**Auditoria, CI/CD, Performance & Arquitetura · MVP Builders (Mai – Jul/2026)**
- Auditoria e estabilização de app Flutter/Firestore: **10 achados no diagnóstico inicial (6 críticos)**, 16 pacotes de trabalho, 122 arquivos alterados e **177/177 testes aprovados**.
- Migração de **12 repositórios** GitHub → GitLab CE self-hosted (runners, registry e CI/CD), contribuindo para reduzir o pipeline de **~35 min para < 5 min**.
- Arquitetura de migração Bubble → AWS e testes de carga com **k6/Locust** (**~2,5 milhões de requisições em 30 min**, cenários de 15–30 mil VUs); latência de arquivos via **Cloudflare R2** reduzida de **~1 s para 5–20 ms**.
- Especificação técnica de portal acessível (**Next.js, NestJS, Prisma, PostgreSQL, PgBouncer, Redis, Docker**) e documentação de arquitetura, segurança e IaC (**Terraform/AWS**).

## Sistemas em destaque

| Repositório | O que resolve | Stack |
|---|---|---|
| [`meet-transcription`](https://github.com/gabedsam01/meet-transcription) | Pipeline multiusuário de transcrição de gravações do Google Meet com API/worker, fila Redis, PostgreSQL, OAuth, retries e deploy CPU-only (x86_64/ARM64). | `Python` `FastAPI` `PostgreSQL` `Redis` `Deepgram` `Whisper` `Docker` |
| [`excalidash-v2`](https://github.com/gabedsam01/excalidash-v2) | Dashboard self-hosted para Excalidraw com colaboração, autenticação OIDC, API keys, servidor MCP e instalação rápida via GHCR. | `TypeScript` `PostgreSQL` `OIDC` `MCP` `Docker` |
| [`gabe-whats`](https://github.com/gabedsam01/gabe-whats) | Gateway pessoal de WhatsApp desacoplado (`whatsmeow`, OpenAPI 3.1, SSE, webhooks HMAC-SHA256) + servidor **MCP stateless** com 22 tools e 3 resources. | `Go` `Huma v2` `Chi` `SQLite` `MCP` `Docker` |

**Outros projetos selecionados (privados / em desenvolvimento)**
- **ResisCore** *(em desenvolvimento)* — Aplicação industrial em `Go`, `Vue 3` e `PostgreSQL` com motor de cálculo e emissão de ordens de fabricação.
- **NotebookLM API** *(repositório privado · case em [sampaiodev.com.br](https://sampaiodev.com.br))* — API REST não oficial em `FastAPI` com jobs assíncronos, autenticação default-deny e isolamento de sessões e artefatos por conta.

## Arquitetura de referência

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/architecture-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="./assets/architecture-light.svg" />
    <img width="840" src="./assets/architecture-dark.svg" alt="Pipeline de produção — arquitetura de referência" />
  </picture>
</p>

## Stack por camada

| Camada | Tecnologias |
|---|---|
| **Backend & Dados** | `Python` `FastAPI` `Go` `TypeScript` `Node.js` `NestJS` `PostgreSQL` `Prisma` `Redis` `SQL` `REST / OpenAPI` `JWT` `OAuth / OIDC` |
| **IA, Agentes & Automações** | `n8n` `MCP` `Agentes` `LLMs` `RAG` `pgvector` `Webhooks` `OpenRouter` `Gemini` `Whisper` `Deepgram` |
| **Infraestrutura & CI/CD** | `Docker / Compose` `Linux` `Dokploy` `GitHub Actions` `GitLab CI/CD` `AWS` `Terraform` `Cloudflare R2` `Git` |
| **Qualidade & Interfaces** | `k6` `Locust` `pytest` `Testes automatizados` `Next.js` `Vue 3` |

## GitHub Telemetry & Linguagens

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/telemetry-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="./assets/telemetry-light.svg" />
    <img width="840" src="./assets/telemetry-dark.svg" alt="GitHub Telemetry e Linguagens" />
  </picture>
</p>

<details>
  <summary>Como esses dados são atualizados (zero serviços de terceiros)</summary>

  Os SVGs acima são gerados pelo script [`scripts/generate_assets.py`](./scripts/generate_assets.py) (apenas stdlib do Python 3) consultando diretamente a API GraphQL do GitHub via [`.github/workflows/update-profile.yml`](./.github/workflows/update-profile.yml), com execução diária e commit automático somente quando os números mudam. Por padrão usa o `GITHUB_TOKEN`; para incluir contribuições privadas, basta configurar o secret opcional `GH_STATS_TOKEN`.
</details>

---

<p align="center">
  <a href="https://sampaiodev.com.br">sampaiodev.com.br</a> &nbsp;·&nbsp;
  <a href="https://www.linkedin.com/in/gabrielsampaiodesouza/">LinkedIn</a> &nbsp;·&nbsp;
  <a href="https://www.instagram.com/sampaiodev_/">Instagram</a>
</p>
<p align="center"><sub>Sistemas que rodam, registram erro e sobrevivem fora da máquina local.</sub></p>
