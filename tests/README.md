# Проверка AiRogue

Тесты запускаются из корня репозитория после `poetry install --no-root`:

```bash
poetry run python -m pytest tests/ -v --ignore=tests/test_world_generator_e2e.py
poetry run python -m pytest tests/test_theme_generator.py -v
poetry run python -m pytest tests/test_cli.py -v
poetry run python -m llm.generators.cli --help
poetry run flake8 . --select=E9,F63,F7,F82 --exclude=.git,.venv,scratch.py,game/pipeline.py,game/slots.py,llm/models.py
```

Обычный набор запрещает внешние socket-соединения до collection (loopback и Unix-сокеты разрешены для тестов локального сервера) и не использует API-ключ. Реальные API-проверки в `test_world_generator_e2e.py` помечены `requires_openai_api` и выполняются только при явном `--run-requires-openai-api`; это ручной, потенциально платный запуск, не часть CI.

`test_game_startup.py` запускает настоящий `main.main()` с реальными `InGame` и offscreen `Console`, подменяя загрузку мира, оконный context и очередь событий; отдельный тест проходит реальный `new_world()` → ввод → кадр.

## Что есть в репозитории

| Файлы | Область проверки |
| --- | --- |
| `test_cli.py` | Импорт CLI, вызов генератора и разбор аргументов с моками |
| `test_theme_generator.py` | Генерация тем с моками |
| `test_world_methods.py` | Методы обёртки `World` |
| `test_world_generation_isolation.py` | Модели, JSON и изолированная обёртка `World` |
| `test_import_debugging.py` | Импорты модулей |
| `test_openai_key_requirement.py` | Поведение без ключа |
| `test_game_startup.py` | Игровой цикл без дисплея и LLM |
| `test_config.py` | Слои конфигурации, ошибки, секреты |
| `test_engine.py` | Правила игры, карта, источники мира |
| `test_acp.py` | ACP-клиент и модель LangChain против `fake_acp_agent.py`, генерация мира по ACP |
| `test_acp_live.py` | Реальный ACP-агент хоста (`--run-requires-acp`) |
| `test_server.py` | HTTP/SSE-сервер на loopback-порту |
| `test_web_client.py` | `node --test web/tests` против живого сервера (нужен Node) |
| `test_world_generator_e2e.py` | Реальные API-вызовы и сохранение результата |
| `conftest.py` | Общие фикстуры и маркеры |

## Ограничения и безопасный запуск

- `test_world_generator_e2e.py` явно исключён из CI, чтобы не обращаться к API при наличии ключа. Для ручного запуска его требуется `--run-requires-openai-api`.
- Не используйте `-m "not llm"` как замену изоляции: доступ к сети в обычном наборе запрещён независимо от имени теста.
- Обёртка `World` проверяется через подмену `llm.world.WorldGenerator`: это проверяет делегирование без создания клиента. Для проверки отсутствующего ключа есть отдельный тест без подмены клиента.
- Исполняемые «механики» (сигналы/слоты, `Action`/`Pipeline`) — заготовка и движком не используются: из `WorldModel` в игру попадают название, лор и предметы. Генерация через ACP проверяется скриптовым агентом (`fake_acp_agent.py`), реальные ответы Claude — только живыми тестами `--run-requires-acp`.
- Веб-интерфейс проверен эмуляцией DOM в Node, не в браузере.
- CI запускает тесты с coverage XML/JUnit и отдельный узкий Flake8 lint. Порога покрытия, pre-commit и форматирования пока нет.

Для новых тестов подменяйте внешние вызовы, проверяйте наблюдаемое поведение и ошибки данных. Сверяйте доступные фикстуры с `conftest.py`. Не отключайте падающие тесты ради зелёного отчёта.

Результат первичной проверки окружения и приоритеты исправлений — в [ревью документации](../docs/INITIAL_REVIEW.md). Правила внесения изменений — в [AGENTS.md](../AGENTS.md).
