# Сервер и веб-клиент

`python cli.py serve` (или `python -m server`) поднимает HTTP-сервер на стандартной библиотеке (`server/app.py`, `ThreadingHTTPServer`). Мир (`WorldModel`) выбирается один раз при старте по `game.world_source`; каждая сессия получает собственную карту (`seed` — в запросе или случайный).

Адрес: `server.host` — IP, `127.0.0.1` (по умолчанию), `tailscale` (IPv4 хоста из `tailscale ip -4`, запасной вариант — адрес 100.64.0.0/10 из `ip addr`) или `all` (`0.0.0.0`). Если `server.auth_token` задан, `/api/*` требует `Authorization: Bearer <token>` или `?token=`; веб-страница открывается без токена и принимает его из `?token=` в адресе. Транспорт без TLS: токен защищает от случайных посетителей сети, не от перехвата.

## API

| Запрос | Ответ |
| --- | --- |
| `GET /api/health` | `{"status","title","sessions"}` |
| `POST /api/sessions` `{"seed"?: int}` | `201 {"id","snapshot"}`; `503`, если достигнут `max_sessions` |
| `GET /api/sessions/<id>` | `Snapshot` |
| `POST /api/sessions/<id>/commands` | команда → `Snapshot`; `400` при неверной команде |
| `GET /api/sessions/<id>/events?since=<version>` | поток SSE: `data: <Snapshot>` при каждом изменении, `: keepalive` раз в 15 с |

Команды (`game/protocol.py`): `{"type":"move","dx":-1..1,"dy":-1..1}`, `{"type":"wait"}`. `Snapshot` содержит размеры карты, видимые клетки (`x`, `y`, `ch`, `fg`), позицию игрока, лор мира, сообщения, инвентарь, счётчики, `finished` и монотонно растущий `version` (клиент отбрасывает устаревшие кадры). Бездействующие сессии удаляются через `session_ttl_seconds`; клиент при `404` создаёт новую игру. Ошибки — JSON `{"error": "..."}`.

## Веб-клиент

`web/index.html`, `style.css`, `client.js` (протокол, без DOM), `app.js` (canvas, клавиши `hjklyubn`/стрелки/цифры, `.` — пропуск хода, экранный джойстик на сенсорных экранах, возобновление сессии через `localStorage`). Проверки: `node --test web/tests` с переменной `AIROGUE_URL` (их запускает `tests/test_web_client.py`).

Ограничения: нет TLS и учётных записей; мир общий для сервера (смена — перезапуск); вывод canvas проверялся только эмуляцией DOM в Node, не в реальном браузере.
