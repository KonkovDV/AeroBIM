# Закрытый контур

Как поставить AeroBIM на сервер без интернета. Поддержан один путь: образ Docker, который собирают на машине с интернетом и переносят файлом.

## Собрать

На машине с интернетом и Docker, из папки `backend`:

```bash
python -m aerobim.tools.offline_bundle build
```

```bash
python -m aerobim.tools.offline_bundle verify
```

В `artifacts/offline-bundle/` появятся:

| Файл | Зачем |
|---|---|
| `aerobim-backend-image.tar` | образ, около 900 МБ |
| `BUNDLE_MANIFEST.json` | контрольные суммы всех файлов |
| `sbom-spdx-lite.json` | состав: библиотеки, версии, лицензии |
| `INSTALL_OFFLINE.md`, `install_offline.sh`, `install_offline.ps1` | установка на месте |
| `MIRROR_CHECKLIST.md` | что проверить при переносе через зеркало |
| `requirements-lock.txt`, `Dockerfile` | из чего образ собран |

## Поставить

Перенесите папку, сверьте суммы и запустите `install_offline.sh` (в Windows `install_offline.ps1`). Скрипт загрузит образ командой `docker load` и запустит контейнер. Обязательно задайте `AEROBIM_API_BEARER_TOKEN`: без ключа сервер в рабочем режиме не стартует.

Для постоянной работы возьмите `docker-compose.production.yml`. Ему нужен Redis (`AEROBIM_REDIS_URL`, `AEROBIM_REDIS_PASSWORD`), его образ переносится так же. Без Redis комплекты проверяются по одному, а перезапуск сервера прерывает идущую проверку.

## Убедиться, что наружу ничего не уходит

```bash
python -m aerobim.tools.offline_bundle closed-contour --smoke
```

Команда запускает контейнер с `--network none` и проверяет, что сервер отвечает и разбирает учебный комплект. Прогон от 15 сентября 2026 года: [offline-bundle-trial-latest.json](evidence/offline-bundle-trial-latest.json).

Языковая модель, проверка модели на сайте buildingSMART и отправка замечаний на внешний сервер BCF по умолчанию выключены. Их включают явно, переменными из [настроек](configuration.md).

## Чего здесь нет

- Установки без Docker. Команда `offline_bundle wheelhouse` честно отвечает, что этот путь не поддержан.
- Готового зеркала в российском хранилище. Перечень того, что нужно перенести, есть, самого зеркала нет.
- Аттестации по требованиям ФСТЭК. Образ не проходил проверку в аккредитованной лаборатории.
