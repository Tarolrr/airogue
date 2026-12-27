# Конфигурация

Схема — `config/schema.py` (единственный источник правды: типы, значения по умолчанию, описания). Загрузка — `config/loader.py`.

## Слои (от меньшего приоритета к большему)

1. значения по умолчанию из схемы;
2. пользовательский файл `$XDG_CONFIG_HOME/airogue/config.yaml` (по умолчанию `~/.config/airogue/config.yaml`);
3. проектный файл `./airogue.yaml` (в `.gitignore`: хранит настройки конкретного хоста);
4. явный файл: `--config PATH` или `$AIROGUE_CONFIG` (если указан, но не найден — ошибка);
5. переменные окружения `AIROGUE_<РАЗДЕЛ>__<КЛЮЧ>=значение` (двойное подчёркивание — вложенность; значение разбирается как YAML), например `AIROGUE_LLM__ACP__MODEL=sonnet`;
6. `--set раздел.ключ=значение` (повторяемый).

Файлы — YAML, словари объединяются рекурсивно, списки заменяются целиком. В строках работает `${VAR}` и `${VAR:-по_умолчанию}`. Перед чтением конфигурации загружаются `./.env` и `~/.airogue.env` (уже заданные переменные не перезаписываются). Неизвестные ключи и недопустимые значения — `ConfigError` с понятным текстом.

Команды: `python cli.py config show` (итог, секреты замаскированы), `config paths` (какие файлы ищутся, `*` — найден), `config init` (записать пример `airogue.yaml`).

## Разделы

| Раздел | Ключевые настройки |
| --- | --- |
| `llm` | `provider` (`offline`/`openai`/`acp`), `model`, `temperature`, `api_key_env`, `api_key` (лучше не использовать), `base_url`, `acp.*` |
| `game` | `world_source` (`auto`/`file`/`generate`/`offline`), `world_file`, `seed`, `map_width`, `map_height`, `item_count`, `wall_density`, `message_log_size` |
| `server` | `host` (`127.0.0.1`, IP, `tailscale`, `all`), `port`, `auth_token`, `max_sessions`, `session_ttl_seconds` |
| `client` | `tileset`, `columns`, `rows`, `debug_events` |
| `logging` | `level` |

`world_source: auto` — берёт `world_file`, если он существует; иначе генерирует мир (и сохраняет в `world_file`), если `llm.provider` не `offline`; иначе встроенный мир.

## ACP

`llm.provider: acp` запускает подпроцесс-агента и общается с ним по [Agent Client Protocol](https://agentclientprotocol.com) (JSON-RPC по stdio). Реализация — `llm/backends/acp_client.py` (без сторонних зависимостей) и `llm/backends/acp_chat.py` (модель LangChain, поэтому генераторы работают без изменений).

Что реализовано и проверено: `initialize` с проверкой версии протокола; `authenticate` (метод `ACPClient.authenticate`); `session/new`; `session/prompt` с потоком `session/update` (текст, мысли, вызовы инструментов); `session/cancel` (в том числе по таймауту хода); `session/set_config_option` для `mode` и `model` с проверкой допустимых значений; ответы на запросы агента: `session/request_permission` по политике `permission_policy`, остальные методы (`fs/*`, `terminal/*`) отклоняются как неподдерживаемые — возможности `fs` и `terminal` клиент не объявляет. Каждый вызов модели открывает новую сессию (без накопления контекста); процесс агента запускается один раз и закрывается при выходе.

```yaml
llm:
  provider: acp
  acp:
    command: [claude-agent-acp]          # npm: @agentclientprotocol/claude-agent-acp
    path_prepend: [/path/to/node/bin]    # если `node` нет в PATH
    mode: default                        # см. предупреждение ниже
    permission_policy: reject
    model: sonnet                        # необязательно; допустимые значения сообщает агент
```

**Безопасность.** У `claude-agent-acp` режим сессии по умолчанию — `auto`, в нём агент выполняет инструменты (например, shell) без запроса разрешения. Генерации мира инструменты не нужны, поэтому клиент по умолчанию выставляет `mode: default` (агент спрашивает) и `permission_policy: reject` (клиент отказывает), а рабочий каталог сессии — пустой временный. Живой тест `tests/test_acp_live.py` проверяет, что команда агента не выполняется. Не ставьте `mode: auto|bypassPermissions` или `permission_policy: allow` без необходимости.

Проверка агента: `python cli.py acp-check`. Живые тесты (используют подписку Claude): `pytest tests/test_acp_live.py --run-requires-acp`.

### Установка агента Claude (как сделано на этом хосте)

`claude-agent-acp` — Node-пакет; на хосте нет системного Node/npm, поэтому использован Node из `~/.happier/tools/js-runtime`, а npm получен из реестра и запущен через `node`. Агент использует уже выполненный вход Claude Code (`~/.claude`).

```bash
mkdir ~/acp-tools && cd ~/acp-tools && npm init -y && npm install @agentclientprotocol/claude-agent-acp
# затем в airogue.yaml: command: [/home/<user>/acp-tools/node_modules/.bin/claude-agent-acp]
```
