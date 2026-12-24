# Установка

Есть два пути: на свой компьютер или в Docker. Для сервера без интернета есть [отдельная инструкция](offline.md).

## На компьютер

Нужен Python 3.12 с [python.org](https://www.python.org/downloads/). Версия из Microsoft Store не подходит: она прячет папки программы.

```bash
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM
./run-demo.sh
```

В Windows запустите `run-demo.bat` двойным щелчком. Файл создаст папку `backend/.venv`, поставит туда библиотеки, проверит компьютер и откроет отчёт по учебному дому. В системе ничего не меняется: чтобы удалить программу, достаточно удалить папку.

Проверить свою папку: `./run-demo.sh "папка с проектом"`.

## Страница в браузере

Дополнительно нужен [Node 22.22.2+](https://nodejs.org).

```bash
./start.sh
```

В Windows: `start.bat`. Страница откроется на `http://127.0.0.1:5173`, сервер отвечает на `http://127.0.0.1:8080`. Оба адреса доступны только с этого компьютера. Остановить: Ctrl+C.

Отчёты хранятся в `.local/review-stand`.

## Docker

Нужен Docker 24 или новее.

```bash
docker compose -f docker-compose.demo.yml up --build -d
```

Поднимется только сервер, без страницы. Проверить: `http://127.0.0.1:8080/health`. Что включено: `http://127.0.0.1:8080/v1/system/capabilities`.

```bash
docker compose -f docker-compose.demo.yml down
```

С ключом `-v` вместе с контейнером удалятся и отчёты.

Для рабочего сервера есть `docker-compose.production.yml`. Он требует ключ доступа и Redis, вход без ключа в нём выключен ([настройки](configuration.md), [безопасность](security.md)).

## Дополнения

| Дополнение | Что даёт | Команда в папке `backend` |
|---|---|---|
| `raster` | распознавание надписей на картинках, ставится сразу | `.venv/bin/pip install -e ".[raster]"` |
| `cad` | чтение DXF | `.venv/bin/pip install -e ".[cad]"` |
| `clash` | пересечения элементов в модели | `.venv/bin/pip install -e ".[clash]"` |
| `enterprise` | PostgreSQL, S3, Redis, вход через OIDC | `.venv/bin/pip install -e ".[enterprise]"` |

Точные версии с контрольными суммами: `requirements-lock.txt` для Linux и `requirements-win-lock.txt` для Windows.

## Частые трудности

| Что видно | Что делать |
|---|---|
| `python3.12: command not found` | Поставьте Python 3.12. Версии 3.13 и новее не подойдут |
| В Windows не загружается `ifcopenshell` | Поставьте Microsoft Visual C++ 2015–2022 (x64) |
| Ошибка из-за русских букв в пути | Перенесите папку, например в `C:\AeroBIM` |
| Порт 8080 занят | Закройте прежний запуск или задайте другой порт: `./start.sh --backend-port 8081` |
| Docker пишет `permission denied: /data/reports` | Удалите старый том: `docker compose -f docker-compose.demo.yml down -v` |
| Хочется понять, что не так с компьютером | `backend/.venv/bin/python -m aerobim.tools.check_local_launch` |
