# AiRogue

Экспериментальный roguelike на Python: TCOD отвечает за окно и события, ECS — за игровые сущности, а LangChain и LLM — за генерацию темы, названия, сюжета, механик и предметов.

Проект находится на стадии прототипа. Сгенерированный мир сейчас определяет название, сюжет, механики (как текст) и предметы на карте; исполняемые «механики» (сигналы/слоты, `Action`/`Pipeline`) остаются незавершённой заготовкой и новым движком `game/engine.py` не используются.

## Подготовка окружения

Нужны Python, совместимый с `^3.10` (>=3.10,<4.0), и Poetry. Для воспроизведения старого набора зависимостей разумно начать с Python 3.10; на Python 3.13 `poetry install` не собирается (для `pydantic-core 2.16.3` из lock-файла нет wheel), поэтому берите 3.10–3.12 (проверено на 3.10 и 3.11). Зависимости описаны в [pyproject.toml](pyproject.toml), версии зафиксированы в [poetry.lock](poetry.lock).

Из корня репозитория:

```bash
poetry env use python3.10
poetry install --no-root
poetry run python -m llm.generators.cli --help
```

`--no-root` устанавливает зависимости без упаковки самого проекта: исходники лежат в каталогах `game/` и `llm/`, отдельного пакета `airogue/` нет. `poetry run` использует виртуальное окружение без ручной активации. Не обновляйте lock-файл только ради установки.

## Быстрый старт

```bash
poetry run python cli.py play      # локальное окно TCOD (нужен дисплей)
poetry run python cli.py serve     # веб-сервер + веб-клиент, по умолчанию http://127.0.0.1:8765/
poetry run python cli.py config show
```

Без ключей и сети игра использует встроенный пример мира (`llm/offline.py`). Управление: стрелки / `hjklyubn` / цифровой блок — ход в 8 направлениях, `.` или пробел — пропуск хода, `Esc` — выход (в вебе — те же клавиши и экранный джойстик). Цель — собрать все предметы на карте.

## Конфигурация

Все настройки описаны одной типизированной схемой (`config/schema.py`) и собираются слоями: значения по умолчанию → `~/.config/airogue/config.yaml` → `./airogue.yaml` → `--config`/`$AIROGUE_CONFIG` → переменные `AIROGUE_<РАЗДЕЛ>__<КЛЮЧ>` → `--set раздел.ключ=значение`. Неизвестные ключи — ошибка. Секреты не печатаются (`cli.py config show`). `poetry run python cli.py config init` создаёт пример `airogue.yaml`. Подробности — в [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Генерация мира

Источник контента задаётся `llm.provider`: `offline` (встроенный мир), `openai` (нужен `OPENAI_API_KEY` в окружении, `.env` или `~/.airogue.env`) или `acp` (любой агент по [Agent Client Protocol](https://agentclientprotocol.com), в том числе Claude через `claude-agent-acp`).

```bash
poetry run python cli.py generate --set llm.provider=acp --output world_model.json
```

Это реальные запросы к внешнему сервису (OpenAI — платно, Claude — расходует подписку). Сгенерированный файл `world_model.json` игнорируется Git; при `game.world_source: auto` игра берёт его, если он есть. Прежний `python -m llm.generators.cli` остаётся рабочим для OpenAI. Настройка ACP и ограничения — в [docs/CONFIGURATION.md](docs/CONFIGURATION.md#acp).

## Клиент-сервер и веб-клиент

`game/engine.py` — безголовые правила игры; TCOD-окно и сервер обращаются к ним одинаково. `server/` — HTTP-сервер на стандартной библиотеке: JSON API, поток обновлений SSE и статический веб-клиент из `web/`. Адрес привязки — `server.host` (`127.0.0.1`, конкретный IP, `tailscale` или `all`). Описание API — [docs/SERVER.md](docs/SERVER.md).

```bash
poetry run python cli.py serve --set server.host=tailscale --set server.port=8765
```

Сервер без `server.auth_token` не защищён: привязывайте его только к доверенному интерфейсу.

## Карта проекта

| Путь | Назначение |
| --- | --- |
| `cli.py` | Единая командная строка: `play`, `serve`, `generate`, `config`, `acp-check` |
| `config/` | Схема и слоёное чтение конфигурации |
| `main.py`, `g.py` | Цикл TCOD и общее состояние |
| `game/` | `engine.py` (правила), `protocol.py` (команды и снимки), `world_tools.py` (мир из `WorldModel`), `world_source.py`, `mapgen.py`, ECS-компоненты, состояния TCOD |
| `server/` | HTTP/SSE-сервер, сессии, разрешение адреса привязки |
| `web/` | Веб-клиент (`client.js` — протокол, `app.js` — интерфейс) и его тесты на Node |
| `llm/generators/` | Специализированные генераторы, оркестратор `WorldGenerator`, старый CLI |
| `llm/backends/` | ACP-клиент (`acp_client.py`) и LangChain-модель поверх него (`acp_chat.py`) |
| `llm/offline.py` | Встроенный пример мира |
| `llm/world.py` | Обёртка `World` для совместимости со старым интерфейсом |
| `llm/models.py` | Pydantic-модели данных |
| `tests/` | Тесты и моки; `fake_acp_agent.py` — скриптовый ACP-агент |
| `docs/` | Конфигурация, сервер, архитектура, контракты, планы и ревью |

## Проверки и дальнейшая разработка

Проверка без файла с реальными API-тестами:

```bash
poetry run python -m pytest tests/ -v --ignore=tests/test_world_generator_e2e.py
```

Обычный набор блокирует внешние сетевые соединения (loopback разрешён для тестов локального сервера) и не использует API-ключ. Тесты реального OpenAI требуют `--run-requires-openai-api`, тесты реального ACP-агента — `--run-requires-acp` (использует настроенного на хосте агента). Тесты веб-клиента запускают `node --test web/tests`; без Node они явно пропускаются. Подробности — в [руководстве по тестированию](tests/README.md).

GitHub Actions запускает `tests` и `lint` при push в любую ветку и при PR в `main`, поэтому ветки Looper не требуют отдельного имени или фильтра. Для запуска checks, созданных Looper, его учётные данные должны создавать обычные GitHub события `push`/`pull_request`; push, сделанный встроенным `GITHUB_TOKEN` другого workflow, GitHub намеренно не каскадирует.

`lint` проверяет синтаксис и фатальные ошибки (`flake8 --select=E9,F63,F7,F82`). Незавершённые заготовки `scratch.py`, `game/pipeline.py`, `game/slots.py` и action-классы в `llm/models.py` исключены: их неопределённые ссылки не относятся к покрытому сценарию.

Перед изменениями прочитайте [AGENTS.md](AGENTS.md) и [первичное ревью](docs/INITIAL_REVIEW.md). [Архитектура](docs/ARCHITECTURE.md), [контракты](docs/MODULE_CONTRACTS.md), [план работ](docs/NEXT_STEPS.md), [troubleshooting](docs/TROUBLESHOOTING.md) и [старый анализ](project_analysis.md) содержат полезный контекст, но частично описывают желаемое состояние. Расхождения перечислены в ревью; фактические интерфейсы проверяйте по коду.
