# 🌐 Portal Um Futuro Próximo

> Portal de notícias e artigos especializados em **Inteligência Artificial**, **Robôs Humanoides**, **Biotecnologia** e **Tecnologias Emergentes**, com autoria editorial de **Riccardo Malfer**.

🔗 **Site Oficial:** [https://umfuturoproximo.vercel.app](https://umfuturoproximo.vercel.app)  
🔐 **Painel Administrativo:** `/futuroadmin`

---

## 🏗️ Arquitetura do Sistema

O portal opera em uma arquitetura híbrida de alta performance e custo zero:

```mermaid
graph LR
    A[Google Sheets<br>IA e Robôs] -->|Leitura de Notícias| B(Pipeline Python<br>main_supabase.py)
    C[Ollama Local<br>Gemma 4:12b] -->|Geração de Conteúdo| B
    D[Web Scraping] -->|Imagens Open Graph| B
    B -->|Gravação REST API| E[(Supabase<br>PostgreSQL)]
    B -->|Marca 'Sim' e Link| A
    E -->|Leitura em Tempo Real| F[Next.js 15<br>Vercel]
```

1. **Fontes de Dados (Google Sheets)**: Planilhas no Google Drive monitoram notícias de Inteligência Artificial e Robôs Humanoides.
2. **Inteligência Local (Ollama + Gemma 4:12b)**: Expande resumos curtos em artigos jornalísticos aprofundados, analíticos e formatados em HTML com a voz editorial de Riccardo Malfer.
3. **Extração de Mídia**: Busca e associa automaticamente a imagem principal de cada matéria via Open Graph / Twitter Cards.
4. **Banco de Dados (Supabase PostgreSQL)**: Armazena artigos com metadados, categorias, contagem de leitura, status e datas sincronizadas.
5. **Frontend (Next.js 15 na Vercel)**: Interface ultra-rápida, responsiva, com SEO otimizado, JSON-LD Schema.org e sitemap dinâmico. As notícias aparecem no site **imediatamente** após serem inseridas no Supabase (não requer novo deploy na Vercel).

---

## 📋 Estrutura da Planilha Google Sheets

O sistema consome duas planilhas oficiais configuradas em `config/settings.yaml`:
- **IA**: `sheet_ia` (Categoria: *Inteligência Artificial*)
- **Robôs**: `sheet_robos` (Categoria: *Robôs Humanoides*)

| Coluna | Campo | Descrição | Exemplo |
| :---: | :--- | :--- | :--- |
| **A** | **Data de Inclusão** | Data da notícia no formato `YYYY-MM-DD` | `2026-08-05` |
| **B** | **Título** | Título principal da reportagem | *OpenAI anuncia novos agentes...* |
| **C** | **Matéria** | Resumo ou texto base *(se vazio ou curto, o Ollama expande)* | *Texto descritivo...* |
| **D** | **Link** | URL da matéria de referência original | `https://techcrunch.com/...` |
| **E** | **Status / Blogger** | Preenchido automaticamente pelo sistema | Vazio = Pendente / `Sim` = Publicado |
| **F** | **PortalUrl** | Link público gerado para a notícia no portal | `https://umfuturoproximo.com.br/noticia/slug` |
| **G** | **Instagram** | Status da publicação em `@umfuturoproximonews` | `Sim` = Publicado |
| **H** | **InstagramUrl** | Permalink do Reel / Carrossel publicado | `https://www.instagram.com/reel/...` |
| **I** | **TikTok** | Status no TikTok `@umfuturoproximonews` | `Sim` (Direct Post) ou `Inbox` (Rascunho) |
| **J** | **TikTokUrl** | `publish_id` retornado pela API oficial do TikTok | `v_pub_file~v2...` |
| **K** | **VideoFonte** *(Opcional)* | Link de vídeo (YouTube/X/MP4) ou arquivo para recorte prioritário | `https://youtube.com/watch?v=...` |

---

## 🚀 Guia de Execução Diária

Para processar novas notícias das planilhas, gerar os artigos com IA e publicá-los no portal online:

### Método 1: Execução com 1 Clique (Recomendado)
Basta dar um duplo clique no arquivo:
```cmd
run_daily.bat
```
ou no terminal:
```bash
python main_supabase.py run
```
*O script verificará o Ollama, lerá até 5 notícias pendentes de cada planilha, gerará os artigos, subirá no Supabase e preencherá as URLs na planilha.*

---

### Método 2: Agendamento Automático Diário (Windows Task Scheduler)
Para que o computador execute o processo sozinho todos os dias (ex: às 09:00):

```bash
# 1. Criar a tarefa diária às 09:00
python setup_scheduler.py create --time 09:00

# 2. Verificar se a tarefa está ativa
python setup_scheduler.py check

# 3. Remover a tarefa (quando quiser desativar)
python setup_scheduler.py remove
```

---

### Método 3: Simulação (Dry Run)
Para ver o que seria publicado sem alterar o banco de dados nem as planilhas:
```bash
python main_supabase.py run --dry-run
```

---

## 🛠️ Comandos da CLI (`main_supabase.py`)

| Comando | Descrição |
| :--- | :--- |
| `python main_supabase.py run` | Executa o pipeline diário incremental (lê notícias pendentes e publica). |
| `python main_supabase.py run --max 10` | Executa o pipeline processando até 10 notícias por planilha. |
| `python main_supabase.py run --dry-run` | Modo simulação: testa a leitura e geração sem gravar no banco. |
| `python main_supabase.py sync-dates` | Sincroniza retroativamente as datas de publicação de todos os artigos no Supabase com base na coluna "Data de Inclusão". |
| `python main_supabase.py reprocess` | Reprocessa com o Ollama todas as notícias já publicadas que estejam resumidas, preservando links (slugs) e datas/horas originais. |
| `python main_supabase.py import-all` | Importa todas as linhas da planilha de uma só vez para o Supabase. |
| `python main_supabase.py test` | Testa a conexão com Google Sheets, Ollama Local e Supabase API. |

---

## 📱 Automação de Redes Sociais (`@umfuturoproximonews` — Instagram & TikTok)

Além da publicação no portal, o projeto possui o motor `main_social.py` (`run_social.bat`) para gerar vídeos verticais **9:16 (`1080x1920`)**, recortes de vídeos reais com título acima, animações com voz neural `pt-BR` + legendas dinâmicas, pacotes para **Google Flow** e carrosséis **4:5 (`1080x1350`)**, publicando via **Instagram Graph API** e **TikTok Content Posting API v2**:

| Comando | Descrição |
| :--- | :--- |
| `python main_social.py status` | Verifica FFmpeg, Edge-TTS, Voicebox (voz clonada), Ollama e tokens ativos do Instagram e TikTok. |
| `python main_social.py test-voice --model-size both` | Gera áudios de teste na sua voz clonada (`Minha Voz` via Voicebox Qwen3-TTS) para validação local. |
| `python main_social.py generate --max 2` | Gera vídeos 9:16, carrossel, legendas e pacote Google Flow localmente em `data/social/output/`. |
| `python main_social.py generate --slug <slug> --mode clip --video-url <URL>` | Recorta um vídeo real (YouTube/X/MP4) e monta o short 9:16 com título da matéria acima. |
| `python main_social.py flow-pack --max 3` | Exporta prompts e PNGs de referência real para gerar animações no **Google Flow**. |
| `python main_social.py set-token --platform instagram --token <TOKEN>` | Salva e valida o token da Graph API do Instagram `@umfuturoproximonews`. |
| `python main_social.py auth --platform tiktok --client-key <K> --client-secret <S>` | Executa login OAuth2 + PKCE no navegador para o TikTok `@umfuturoproximonews`. |
| `python main_social.py run --max 2` | Gera e publica automaticamente nas contas `@umfuturoproximonews` e marca colunas `G..J` na planilha. |

🔗 **Link na Bio Oficial do Portal:** `https://umfuturoproximo.com.br/links` (lista em tempo real as matérias comentadas nos vídeos para clique em 1 toque).

---

## 🎙️ Podcast Oficial (Apple Podcasts & Spotify), Feeds RSS & Audiobooks (`main_podcast.py`)

O portal gera feeds dinâmicos e episódios de áudio masterizados em `-16 LUFS` com a voz clonada (`Minha Voz` via Voicebox Qwen3-TTS GPU), hospedados com banda gratuita ilimitada no **Cloudflare R2** (`umfuturoproximo`):

- **Feed do Podcast (Apple Podcasts & Spotify):** `https://umfuturoproximo.com.br/podcast/feed.xml`
- **Feed de Dossiês Técnicos:** `https://umfuturoproximo.com.br/podcast/dossies/feed.xml`
- **Central Pública do Podcast:** `https://umfuturoproximo.com.br/podcast`
- **Feed RSS Geral de Notícias:** `https://umfuturoproximo.com.br/feed.xml` (e `/categoria/<slug>/feed.xml`)
- **Sitemap Google News:** `https://umfuturoproximo.com.br/news-sitemap.xml`

| Comando | Descrição |
| :--- | :--- |
| `python main_podcast.py status` | Verifica bucket Cloudflare R2, feeds, episódios publicados e artigos com áudio. |
| `python main_podcast.py preselect` | Pré-seleciona matérias inéditas para o próximo **Radar (3 Dias)**, **Dossiês** e **Audiobooks**. |
| `python main_podcast.py upload-covers` | Envia as capas `3000x3000` e os assets do Canal Apple Podcasts para o Cloudflare R2. |
| `python main_podcast.py generate-trailer` | Gera e publica o Trailer Oficial (`#00`) no R2 e no feed do podcast. |
| `python main_podcast.py generate-radar --max-articles 3` | Gera e publica um episódio **Radar** (giro de 3–4 notícias) no R2 + Supabase. |
| `python main_podcast.py generate-deepdive --slug <slug>` | Gera e publica um **Dossiê Técnico** individual no R2 + Supabase. |
| `python main_podcast.py narrate-articles --max 5` | Gera o áudio **"Ouvir esta Matéria"** nos artigos publicados e ativa o player na página. |
| `python main_podcast.py set-r2 --access-key <ID> --secret-key <SECRET>` | Salva chaves permanentes S3 do Cloudflare R2 em `data/r2_credentials.json`. |

---

## 🔐 Painel Administrativo (`/futuroadmin`)

O portal conta com um painel administrativo protegido por senha no caminho:
👉 **`https://umfuturoproximo.vercel.app/futuroadmin`**

- **Criar Matéria Manualmente** (`/futuroadmin/novo`)
- **Editar e Excluir Artigos** (`/futuroadmin/editar/[id]`)
- **Marcar Artigo como Destaque (Hero)**
- **Central de Sincronização** (`/futuroadmin/sync`)
- **Segurança**: Rota oculta de rastreadores via `robots.txt` e desvinculada de menus públicos.

---

## 📁 Estrutura de Diretórios

```
blog/
├── app/                        # Rotas e páginas do Next.js 15 (App Router)
│   ├── categoria/[slug]/       # Páginas por categoria (IA, Robôs, Saúde, Startups)
│   ├── futuroadmin/            # Painel administrativo restrito
│   │   ├── editar/[id]/        # Edição de artigos existentes
│   │   ├── novo/               # Criação manual de artigos
│   │   ├── sync/               # Central de sincronização
│   │   └── page.tsx            # Dashboard administrativo
│   ├── noticia/[slug]/         # Página de leitura da matéria (SEO + JSON-LD)
│   ├── layout.tsx              # Layout global com Header e Footer
│   ├── page.tsx                # Página inicial (Home) com Hero e Feed
│   ├── robots.ts               # Diretivas do robots.txt para motores de busca
│   └── sitemap.ts              # Sitemap XML dinâmico gerado via Supabase
├── components/                 # Componentes React (Header, Footer, ArticleCard, HeroStory)
├── config/
│   ├── client_secret.json      # Credenciais OAuth do Google Cloud Console
│   └── settings.yaml           # Configurações do Supabase, Ollama, Planilhas e Agendador
├── data/
│   └── token.json              # Token OAuth persistido do Google
├── lib/
│   ├── supabase.ts             # Cliente do Supabase para o frontend Next.js
│   ├── types.ts                # Definições de tipos TypeScript
│   └── utils.ts                # Utilitários de formatação de datas e texto
├── logs/                       # Histórico detalhado de sincronização
├── src/                        # Núcleo do Pipeline Python
│   ├── auth.py                 # Autenticação Google OAuth2
│   ├── image_fetcher.py        # Web scraper de imagens Open Graph
│   ├── ollama_client.py        # Integração com LLM local (Gemma 4:12b)
│   ├── pipeline_supabase.py    # Orquestrador do fluxo Sheets -> Ollama -> Supabase
│   ├── sheets_reader.py        # Leitor e atualizador do Google Sheets
│   └── supabase_publisher.py   # Publicador e sincronizador REST no Supabase
├── supabase/
│   └── schema.sql              # Estrutura do banco de dados PostgreSQL e políticas RLS
├── main_supabase.py            # CLI principal do pipeline de notícias
├── run_daily.bat               # Script Windows executável com 1 clique
├── setup_scheduler.py          # Utilitário de agendamento no Windows Task Scheduler
├── package.json                # Dependências e scripts do Next.js
└── requirements.txt            # Dependências Python (requests, pyyaml, google-api, etc.)
```

---

## ⚙️ Configuração Inicial do Ambiente

### 1. Python (Pipeline de Ingestão)
```bash
pip install -r requirements.txt
```

### 2. Ollama (Geração Local de Matérias)
Certifique-se de que o Ollama está instalado e com o modelo Gemma baixado:
```bash
ollama pull gemma4:12b
ollama serve
```

### 3. Frontend Next.js (Desenvolvimento Local)
```bash
npm install
npm run dev
```
O portal local estará disponível em `http://localhost:3000`.

---

## ❓ Perguntas Frequentes (FAQ)

### As notícias sobem na Vercel automaticamente?
**Sim!** O portal na Vercel lê os dados em tempo real do banco de dados Supabase na nuvem. Assim que o script Python insere a notícia no Supabase, ela fica imediatamente visível para todos os visitantes do site sem necessidade de novo deploy na Vercel.

### E se o Ollama estiver desligado durante a execução?
O pipeline detecta automaticamente a ausência do Ollama e usa o resumo original presente na coluna "Matéria" da planilha, publicando normalmente sem interromper o fluxo.

### O que fazer se uma notícia foi publicada com data errada?
Basta rodar `python main_supabase.py sync-dates` para sincronizar as datas do banco com as planilhas em segundos.
