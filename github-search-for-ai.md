---
date: 2026-03-14
title: "Как внедрять GitHub поиск для AI, чтобы безопасно подтягивать чужой код"
---

# Как внедрять GitHub поиск для AI, чтобы безопасно подтягивать чужой код

## Короткий вывод

Лучший практический подход: не давать LLM напрямую "гулять по GitHub", а сделать отдельный retrieval-layer, который:

1. строит поисковые запросы к GitHub Code Search,
2. забирает только нужные файлы и фрагменты,
3. фильтрует результаты по лицензии, размеру и качеству,
4. ранжирует кандидатов без LLM,
5. передает модели только короткие, размеченные, цитируемые сниппеты с provenance.

Иначе система быстро ломается по четырем причинам: шумный поиск, переполнение контекста, лицензии и отсутствие воспроизводимости.

## Что реально стоит строить

Нужна не "интеграция GitHub в промпт", а маленький сервис-посредник:

`User Query -> Query Planner -> GitHub Search -> Metadata/License Filter -> Snippet Extractor -> Reranker -> Context Budgeter -> LLM`

### Почему это лучший вариант

- GitHub search хорош как discovery layer, но слаб как финальный контекст для модели.
- LLM плохо ранжирует сырые десятки файлов; ей лучше давать уже сжатый shortlist.
- Лицензию, provenance и лимиты токенов удобнее контролировать до вызова модели.
- Такой слой потом легко подключить и к Gemini, и к OpenAI, и к Claude, и к локальным моделям.

## Рекомендованная архитектура

### 1. Query Planner

Преобразует запрос пользователя в 3-8 GitHub search запросов.

Что он должен уметь:

- добавлять `language:`
- добавлять `path:`
- добавлять `repo:` или `org:` если скоуп известен
- использовать `symbol:` для поиска по API/имени функции, если вопрос про конкретную сущность
- исключать шум через `NOT path:test`, `NOT path:vendor`, `NOT path:dist`, `NOT path:node_modules`
- при необходимости искать по нескольким вариантам одной идеи: `auth middleware`, `jwt verifier`, `token validator`

Практика:

- не отправляйте в GitHub один длинный natural-language запрос
- разбивайте запрос на несколько узких вариантов
- храните шаблоны под типовые intents: "middleware", "SDK usage", "parser", "CLI", "React component", "database migration"

### 2. Candidate Retrieval

После search не надо сразу слать результат модели.

Сначала для каждого хита соберите:

- `repo`
- `owner`
- `path`
- `sha`
- `html_url`
- лицензию репозитория
- размер файла
- язык
- соседний контекст вокруг совпавших строк

Правило:

- не подгружать целый репозиторий
- не подгружать целые большие файлы по умолчанию
- брать только релевантный window вокруг совпадения, например 20-80 строк вверх/вниз
- если найден точный `symbol`, расширять фрагмент до границ функции, класса или компонента

### 3. License Gate

Это обязательный слой.

Минимум, который стоит сделать:

- allowlist permissive-лицензий: `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`
- отдельно рассматривать `MPL-2.0`
- не слать в AI без отдельной политики код из `GPL`, `AGPL`, `LGPL` и репозиториев без понятной лицензии
- всегда прикладывать license + repo URL + commit SHA к каждому сниппету

Если продукт коммерческий, safest default:

- по умолчанию пропускать только permissive repos
- все остальные либо скрывать, либо показывать пользователю без отправки в модель

## Как ранжировать результаты

Лучший pipeline ранжирования такой:

1. GitHub search достает 30-100 кандидатов
2. rule-based фильтры выкидывают мусор
3. простой scorer считает итоговый балл
4. только top 5-10 сниппетов попадают в prompt

### Что должно влиять на score

- точное совпадение по символу или имени API
- совпадение по пути (`src/auth/`, `middleware/`, `hooks/`, `sdk/`)
- совпадение языка
- компактность и читаемость файла
- наличие README/examples/tests рядом
- свежесть репозитория
- число звезд как слабый, а не главный сигнал
- совпадение лицензии с вашей policy

### Что должно понижать score

- `dist`, `build`, `vendor`, `generated`, `minified`
- огромные файлы
- auto-generated code
- форки без явной пользы
- тестовые фикстуры вместо production usage
- устаревшие API

### Что не надо делать

- не давайте модели самой решать из 50 сырых кусков, что важно
- не ранжируйте только по stars
- не тащите top N файлов целиком

## Как упаковывать код для модели

Правильный unit контекста:

```json
{
  "id": "snippet_07",
  "repo": "owner/repo",
  "path": "src/auth/jwt.ts",
  "sha": "abc123",
  "license": "MIT",
  "url": "https://github.com/owner/repo/blob/abc123/src/auth/jwt.ts#L10-L62",
  "reason": "JWT verification middleware with explicit audience and issuer checks",
  "code": "..."
}
```

### Правила для snippet packaging

- один сниппет = одна законченная идея
- лучше 5 хороших сниппетов по 40 строк, чем 1 файл на 600 строк
- убирайте повторы
- дедуплицируйте почти одинаковые форки
- храните line numbers
- всегда включайте explanation, почему кусок вообще был выбран

### Что давать LLM вместе с кодом

- вопрос пользователя
- краткий task type
- список сниппетов
- явную инструкцию: отвечай только на основе этих сниппетов и цитируй `snippet_id`

Пример системного правила:

```text
Use only the provided GitHub snippets as evidence.
For every recommendation, cite snippet IDs.
If the snippets conflict or are incomplete, say so explicitly.
Do not reproduce long copyrighted code blocks verbatim.
```

## Контекст и токены

Главная ошибка в таких системах: "нашли 20 файлов и просто сунули их в модель".

Правильнее так:

1. собрать 30-100 кандидатов
2. сократить до 10-15
3. сжать до 5-8 лучших сниппетов
4. уложиться в жесткий token budget

### Хороший budget

- `30-40%` окна: пользовательский запрос, системные инструкции, формат ответа
- `50-60%` окна: retrieval context
- `10-20%` окна: запас на reasoning и финальный ответ

### Практические правила

- режьте по symbol boundaries, а не по случайным 1k символов
- если символ слишком длинный, делайте summary + 1-2 ключевых блока
- если найдено много однотипных кусков, оставляйте самый чистый и самый популярный
- кэшируйте snippets по `blob sha`, чтобы не гонять один и тот же код по кругу

## Что показывать пользователю, а не только AI

Если хотите, чтобы системе доверяли, UI тоже важен.

Показывайте:

- repo
- path
- license
- commit/sha
- lines
- почему этот результат выбран

Лучший UX:

- сначала пользователь видит shortlist источников
- потом AI строит ответ с опорой на эти источники
- в ответе есть цитаты вида `snippet_03`, `snippet_05`

Тогда вы получаете не "магический ответ", а объяснимую систему.

## Практический MVP

### Этап 1. Retrieval service

Сделать сервис, который:

- принимает user query
- строит 3-8 search queries
- вызывает GitHub search
- тянет file metadata + license
- режет файл в snippet windows
- сохраняет provenance

### Этап 2. Reranking

Добавить простой score:

- lexical match
- path quality
- symbol exactness
- file size penalty
- license bonus/penalty
- repo quality bonus

### Этап 3. LLM handoff

Передавать модели только:

- top 5-8 snippets
- короткое объяснение по каждому
- строгий output contract с citation IDs

### Этап 4. Safety

Добавить:

- denylist лицензий
- denylist путей (`vendor`, `dist`, `generated`)
- max snippet size
- max total tokens
- audit log: какой код и почему попал в prompt

## Самая сильная рекомендация

Если нужен production-grade результат, то лучший design не "GitHub search -> LLM", а:

`GitHub search -> controlled retrieval pipeline -> filtered snippets -> LLM with citations`

Именно этот middle layer дает:

- управляемое качество
- управляемые лицензии
- меньше токенов
- меньше hallucinations
- воспроизводимость результата

## Чего делать не стоит

- не передавать модели целые репозитории
- не подмешивать код без license metadata
- не полагаться на один признак качества вроде stars
- не позволять модели самой решать, что из GitHub ей отправлять без фильтров
- не терять provenance
- не сохранять "голый" финальный ответ без списка источников

## Практический выбор по умолчанию

Если нужен один дефолтный рецепт, я бы делал так:

1. GitHub Code Search для candidate generation
2. локальный retrieval service для фильтров, лицензий и chunking
3. lightweight reranker без LLM
4. top 5-8 snippets в модель
5. обязательные citations и provenance в ответе

Это самый устойчивый способ кормить AI чужим кодом без хаоса.

## Полезные официальные ссылки

- GitHub Code Search syntax: [docs.github.com/en/search-github/github-code-search/understanding-github-code-search-syntax](https://docs.github.com/en/search-github/github-code-search/understanding-github-code-search-syntax)
- GitHub REST Search API: [docs.github.com/en/rest/search/search?apiVersion=2022-11-28#search-code](https://docs.github.com/en/rest/search/search?apiVersion=2022-11-28#search-code)
- GitHub rate limits: [docs.github.com/en/rest/rate-limit/rate-limit?apiVersion=2022-11-28](https://docs.github.com/en/rest/rate-limit/rate-limit?apiVersion=2022-11-28)
- Repository contents API: [docs.github.com/en/rest/repos/contents?apiVersion=2022-11-28](https://docs.github.com/en/rest/repos/contents?apiVersion=2022-11-28)
- Git blobs API: [docs.github.com/en/rest/git/blobs?apiVersion=2022-11-28#get-a-blob](https://docs.github.com/en/rest/git/blobs?apiVersion=2022-11-28#get-a-blob)
- Licenses API: [docs.github.com/en/rest/licenses/licenses?apiVersion=2022-11-28](https://docs.github.com/en/rest/licenses/licenses?apiVersion=2022-11-28)
