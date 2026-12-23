<!-- claims-lint: allow-file reason="Claims-boundary doc citing forbidden phrases as non-claims per pilot-claim-boundary / Claims Lock" -->
<p align="center">
  <img src="AeroBIM.png" alt="AeroBIM" width="420">
  <br><br>
  <b>Презентация · 7 слайдов</b>
  <br><br>
  <a href="submission/03-presentation/AeroBIM.pptx"><img src="https://img.shields.io/badge/PowerPoint-.pptx-D24726?style=for-the-badge&logo=microsoftpowerpoint&logoColor=white" alt="PowerPoint"></a>
  &nbsp;
  <a href="submission/03-presentation/AeroBIM.pdf"><img src="https://img.shields.io/badge/PDF-.pdf-B30B00?style=for-the-badge&logo=adobeacrobatreader&logoColor=white" alt="PDF"></a>
  <br><br>
  <a href="submission/03-presentation/demo_day_slides.md"><b>Текст слайдов</b></a>
  <br><br>
  <b>Полная версия · 43 слайда</b>
  <br><br>
  <a href="submission/03-presentation/AeroBIM-full.pptx"><img src="https://img.shields.io/badge/PowerPoint-full-D24726?style=for-the-badge&logo=microsoftpowerpoint&logoColor=white" alt="PowerPoint full"></a>
  &nbsp;
  <a href="submission/03-presentation/AeroBIM-full.pdf"><img src="https://img.shields.io/badge/PDF-full-B30B00?style=for-the-badge&logo=adobeacrobatreader&logoColor=white" alt="PDF full"></a>
  <br><br>
  <a href="submission/03-presentation/AeroBIM-full.md"><b>Текст полной версии</b></a>
</p>

# AeroBIM

[English version](README.md)

[![CI](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/ci.yml?branch=main&event=push&label=CI)](https://github.com/KonkovDV/AeroBIM/actions/workflows/ci.yml?query=branch%3Amain)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/KonkovDV/AeroBIM/codeql.yml?branch=main&label=CodeQL)](https://github.com/KonkovDV/AeroBIM/actions/workflows/codeql.yml?query=branch%3Amain)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Cite: CITATION.cff](https://img.shields.io/badge/cite-CITATION.cff-orange.svg)](CITATION.cff)

**AeroBIM** — автоматическая проверка проектной и рабочей документации. Ловит шов между файлами. Код открытый, лицензия MIT.

Модель чистая. Лист чистый. Ведомость сходится сама с собой. А на площадке всплывают десять миллиметров: защитный слой 30 мм в модели и 40 мм на листе. Программа достаёт их сама. В карточке — пункт нормы, этаж или ось, GUID. Эксперт решает. Наружу уходят HTML, JSON, PDF и BCF.

Три полки. AeroBIM — та, где файлы встречаются.

| Полка | Что делает | Своё дело |
|---|---|---|
| СОД (10D, Pilot-BIM, Sarex) | Наличие, маршрут, версии | Ведёт комплект по жизни проекта |
| Проверка модели (Tangl, Solibri) | Модель, атрибуты, коллизии в среде автора | Смотрит внутрь модели |
| **Шлюз комплекта (AeroBIM)** | Сверка между файлами; профиль приёмки — IDS | Держит шов: модель, лист, ведомость, расчёт |

Один комплект — один флаг. Модель формулировок выключена или включена, вердикт тот же.

**Как выглядит находка.** Десять миллиметров выше — схема со слайда. В учебном комплекте из git посажен свой дефект, и одна команда его находит: требование `REQ-FIRE-001` ждёт противопожарную стену REI60, а у стены `1XYVUKGoDDbREfVxRKsHkl` в модели REI30. В карточке — требование, GUID и значение с каждой стороны. Человек решает. Наружу уходит BCF 2.1 или 3.0.

## Содержание

- [Куда смотреть](#куда-смотреть)
- [Ответы комплекта](#ответы-комплекта)
- [Рядом](#рядом)
- [Что принимает AeroBIM](#что-принимает-aerobim)
- [Стадия](#стадия)
- [Быстрый старт](#быстрый-старт)
- [Как устроен прогон](#как-устроен-прогон)
- [Числа, марки, штампы и расчёты](#числа-марки-штампы-и-расчёты)
- [Откуда взяты решения](#откуда-взяты-решения)
- [Возможности](#возможности)
- [HTTP API](#http-api)
- [Архитектура](#архитектура)
- [Configuration](#configuration)
- [Документация](#документация)
- [Цитирование](#цитирование)
- [Структура репозитория](#структура-репозитория)
- [Стек](#стек)
- [Участие и безопасность](#участие-и-безопасность)
- [Лицензия](#лицензия)

## Куда смотреть

1. Находка — [быстрый старт](#быстрый-старт), одна команда на учебном комплекте.
2. Стол эксперта — `.\start.bat` из корня клона: модель, лист и решение рядом.
3. Ядро — [числа, марки, штампы и расчёты](#числа-марки-штампы-и-расчёты). Выражения — [здесь](#выражения).
4. Откуда приёмы 2025–2026 — [таблица решений](#откуда-взяты-решения).
5. Как присоединиться — [участие и безопасность](#участие-и-безопасность).

## Ответы комплекта

Сомнение не становится прохождением. Обязательная возможность в `NOT_VERIFIED` держит комплект. Строки проверяются сверху вниз, побеждает первая подошедшая (`package_outcome.py`). Порядок — fail-closed редьюсер [Mushkani, Bérard, Koseki](https://arxiv.org/abs/2607.29058) (arXiv:2607.29058): нарушение старше нехватки данных, а неполные данные прохождением не становятся.

| Ответ | Когда |
|---|---|
| Не прошёл | `failed`. Находка уровня ошибки или жёсткая коллизия при включённой политике |
| Стоит | `blocked`. Вход закрыт или обязательная возможность не в `OK` |
| На разбор | `review_required`. Чтение листа, пропавший источник или низкая уверенность ждут эксперта |
| Прошёл, предупреждения живы | `pass_with_warnings`. Предупреждения флаг не гасят |
| Прошёл | `pass`. Фатальных находок нет, обязательные возможности в `OK` |

`summary.passed` горит на двух последних.

Пять эвристических полос раскладки на одном листе сходятся в одну заметку. Это заметка к чертежу, а не противоречие между документами, и сама она пакет не роняет.

## Рядом

Свои репозитории, своё дело.

| | |
|---|---|
| [OpenRebar](https://github.com/KonkovDV/OpenRebar) | Кладёт стержни плиты и пишет объявленный отчёт. AeroBIM сверяет его с комплектом по SHA-256 |
| [Контур](https://github.com/KonkovDV/Kontur) | Сверяет тома ПД, РД и ИД. Карточку подтверждает инспектор |
| **AeroBIM** | Держит шов модели, листа, ведомости и расчёта. Флаг ставит программа |

## Что принимает AeroBIM

| | |
|---|---|
| Вход | IFC 2x3 / 4 / 4x3, IDS 1.0, PDF вектор/растр, текст спецификации |
| Сверка | IFC, IDS и остальные файлы комплекта. Допуск на число — десятичный |
| Рабочее место | Браузер: модель, лист и зона из отчёта, по-русски и по-английски. Рамка — доля превью, поэтому масштаб листа не уводит её за край. Эксперт нажимает решение. Чертёж остаётся чертежом |
| Отчёт | HTML + JSON + PDF + структурный архив BCF 2.1 / 3.0 |
| Вердикт | `summary.passed` ставит программа. В ISO 19650 это Shared-gate: комплект прошёл включённые правила ([ADR-001](docs/architecture/ADR-001-verdict-ownership-2026.md)) |

Прохождение начинается там, где обязательная проверка дошла до конца.

## Стадия

Регуляторно-измерительный MVP. Одна команда показывает находку с доказательствами на учебном комплекте из `samples/`. Прогон уже живой.

## Быстрый старт

Python 3.12 и venv в `backend/.venv`. Для демо-прогона в командной строке Node не нужен. Оболочка ревью — Node 22.22.2+ и npm. Кавычки у `".[dev,raster]"` в PowerShell обязательны.

**Windows (PowerShell).** Если `Activate.ps1` режет ExecutionPolicy, venv не активируйте — зовите `python.exe` напрямую.

```powershell
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM\backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,raster]"
.\.venv\Scripts\python.exe -m aerobim.tools.run_kt3_jury
```

Либо из **корня клона** двойной щелчок `run-jury.bat` (кавычки extras уже внутри файла; Node не нужен). Не `python -m aerobim...` системным Python — не найдёт пакет. Диагностика: `.\check-launch.bat`.

`summary.passed=false` на учебном комплекте — программа нашла посаженные дефекты. Последняя строка вывода — JSON с `"passed": false`, `"jury_rule_id": "REQ-FIRE-001"` и `"jury_ifc_guid": "1XYVUKGoDDbREfVxRKsHkl"`. Не задавайте `AEROBIM_SIGNOFF_PROFILE=customer_pilot` на первом клоне. `requirements-lock.txt` — lock Linux/CI, на Windows его не ставить.

**Linux / macOS**

```bash
git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM/backend

python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,raster]"
```

Демо-прогон — из `backend/`. В учебном комплекте посажены дефекты, команда их находит (`summary.passed=false`). Либо из корня клона: `./run-jury.sh`.

```bash
python -m aerobim.tools.run_kt3_jury
python -m aerobim.tools.run_demo_ifc_acceptance_gate
python -m aerobim.tools.run_demo_vertical_slice

pytest tests -q
python -m aerobim.main   # http://127.0.0.1:8080/health
```

Оболочка ревью — из **корня клона** (не из `frontend/`). FastAPI `http://127.0.0.1:8080`, Vite/React `http://127.0.0.1:5173`. Эксперт сидит в браузере, вердикт остаётся у программы. Нужны уже созданный `backend/.venv` и Node 22.22.2+.

- Linux/macOS: `./start.sh`
- Windows PowerShell: `.\start.bat` (префикс `.\` обязателен; `start` без префикса — это Start-Process и запросит FilePath)
- из `backend/`: `python -m aerobim.tools.run_review_stand`

Если 8080 или 5173 заняты — остановите контейнер `aerobim-backend` или прошлый `.\start.bat` и запустите снова. Подробности: [`frontend/README.md`](frontend/README.md). Закрытый контур без pip: Docker-образ, не голый wheelhouse — [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md). Ошибки TLS у pip — прокси контура, не рецепт wheelhouse.

Опциональные наборы `.[clash]`, `.[docling]`, `.[enterprise]`, `.[pdf-agpl]` для команд выше не нужны.

Если `py -3.12` нет, поставьте CPython 3.12 с python.org, не из Microsoft Store. Голый `py` может схватить 3.13. Клонируйте git, не скачивайте ZIP с GitHub. Если IfcOpenShell на Windows не импортируется, поставьте Microsoft VC++ 2015-2022 x64. Проверка окружения — `.\check-launch.bat` из корня клона. Предупреждение демо-прогон не останавливает. Код выхода 2 останавливает. Клон лучше положить в короткий путь латиницей, например `C:\AeroBIM`.

<details>
<summary>uv, hashed Windows lock, Dev Container, закрытый контур</summary>

**uv** быстрее, если он уже стоит. Без него ставьте так, как в примере выше: `python.exe -m pip`.

```powershell
cd AeroBIM\backend
uv venv --python 3.12
uv pip install -e ".[dev,raster]"
.\.venv\Scripts\python.exe -m aerobim.tools.run_kt3_jury
```

Hashed Windows-зависимости (онлайн, не air-gap): [`backend/requirements-win-lock.txt`](backend/requirements-win-lock.txt), затем `.\.venv\Scripts\python.exe -m pip install -e . --no-deps`. Linux [`requirements-lock.txt`](backend/requirements-lock.txt) на Windows не ставить (`uvloop`). Это не wheelhouse.

Закрытый контур без pip — Docker-образ: [`docs/offline-deployment-2026.md`](docs/offline-deployment-2026.md). `install_offline.ps1` грузит tar, не lock.

Dev Container / Codespaces — окружение для разработки, не демо-прогон: [`.devcontainer/`](.devcontainer/). Python 3.12, Node 22.22.2+, `.[dev,raster]`. Не `customer_pilot`.
</details>

## Как устроен прогон

```mermaid
flowchart LR
  pack["IFC + IDS + чертежи + тексты"] --> checks["Детерминированные проверки"]
  checks --> report["Отчёт с доказательствами"]
  report --> reviewer["Решает эксперт"]
```

| Шаг | Что делает | Куда смотреть |
|---|---|---|
| 1. Модель | Проверяет свойства и величины через IfcOpenShell 0.9. `IFC2x3` (схема buildingSMART; публикации ISO нет), `IFC4 ADD2` (ISO 16739-1:2018) и `IFC4x3` (ISO 16739-1:2024) открываются через единую точку входа (`open_ifc_model` / `open_ifc_file` / `open_ifc_session`). `ISO/PAS 16739:2005` — это IFC2x Platform, не `IFC2x3`. Предфинальные заголовки `IFC4x3` (`IFC4X3`, `ADD1`, `TC1`) приводятся к `IFC4X3_ADD2` во временной копии со сверкой числа сущностей SPF; модели свыше 256 МиБ до 1,5 ГБ открываются через RocksDB со сверкой числа сущностей против SPF. Расхождение имён наборов свойств между релизами даёт `ValidationIssue`, а не молчаливый пропуск | [`docs/ifc-compatibility-matrix.md`](docs/ifc-compatibility-matrix.md) |
| 2. Правила | Проверяет IDS 1.0 через IfcTester 0.9. Базовые схемы W3C отображаются на локальные копии `xmlschema` (`allow="local"`), поэтому `ifctester.ids.open` не делает сетевых запросов. В CI прогоняются 290 официальных тестовых пар buildingSMART IDS 1.0. Опубликованные наборы Мособлгосэкспертизы и СПб ГАУ ЦГЭ (ЦИМ ОКС ред. 3.1.0 + ЦИМ РИИ ред. 1.1.0) лежат в `samples/`; профиль ЦГЭ ([`samples/profiles/spb-cge/`](samples/profiles/spb-cge/)) — опубликованный набор, не подписанный профиль приёмки. Незагруженный запрошенный набор роняет проверку | [`samples/profiles/spb-cge/`](samples/profiles/spb-cge/) |
| 3. Документы | Сверяет модель с пометками на чертеже, ведомостями, спецификациями и расчётными таблицами. Числа, марки стали, списки стояков, штампы и расчётные ведомости разбираются по правилам следующего раздела | [`docs/calculation-evidence-boundary-2026.md`](docs/calculation-evidence-boundary-2026.md) |
| 4. Отчёт и решение | У каждой находки есть `finding_id`, `source_id` и `evidence_refs`; без них находка не сохраняется. Эксперт может принять замечание, отклонить его, пометить ложным срабатыванием или запросить уточнение; отказ, ложное срабатывание и запрос уточнения требуют заметку и никогда не меняют `summary.passed`. Людям — HTML, машинам — JSON, для обмена замечаниями — структурный архив BCF 2.1 или 3.0. В браузере (web-ifc + Three.js) видны модель и превью листа с зоной из отчёта; рамка — доля превью. Чертёж остаётся чертежом. Отдельная команда наложения на учебной фикстуре остаётся | [`docs/architecture/ADR-001-verdict-ownership-2026.md`](docs/architecture/ADR-001-verdict-ownership-2026.md) |

`summary.passed` собирает программа из своих ошибок и таблицы возможностей ([ADR-001](docs/architecture/ADR-001-verdict-ownership-2026.md)). Языковая модель, когда она включена, пишет черновик формулировки; на профилях заказчика наружу она не ходит. Каждая необязательная проверка отвечает `ok`, `skipped` или `failed`; любой `FAILED` гасит прохождение. Та же картина — в `GET /v1/system/capabilities`. Это Shared-gate по включённым правилам.

## Числа, марки, штампы и расчёты

- **Десятичная полоса допуска.** Строительные величины приводятся к СИ (`quantity.py`), а разность считается в `Decimal` (`measured_delta` / `within_epsilon`): $\delta(a, b) = \mathrm{Decimal}(\mathrm{str}(a)) - \mathrm{Decimal}(\mathrm{str}(b))$, совпадение при $\lvert\delta(a, b)\rvert \le \mathrm{Decimal}(\mathrm{str}(\varepsilon))$. Граница допуска остаётся внутри полосы: `1.1` и `1.0` при допуске `0.1` совпадают без двоичного хвоста плавающей точки. Разбираются числа с русской (`1 254,30`) и европейской (`1.254,30`) группировкой разрядов; неоднозначная запись вроде `1.254` (одна цифра до трёх цифр) отвергается, а не угадывается.
- **Марки стали и инженерных систем.** Кириллические и латинские омоглифы в марке стали сворачиваются к одному коду (`label_identity.py`: `С345` и `C345` — одна марка), при этом римская `I` остаётся `I`. Короткий список или диапазон стояков в ведомости (`В2.7,8,9`, `В2.4–В2.6`) совпадает с любой отдельной маркой из этого списка в `target_ref` (`target_ref.py`). Размер решётки со звёздочкой (`П300*300`) остаётся размером и в список марок не разворачивается. `IfcRoot.GlobalId` (22 символа, ISO 10303-21) сверяется посимвольно с учётом регистра; `ALL`, `*`, `ANY` или пустой `target_ref` означает все экземпляры сущности. Совпадение марки — не вердикт коллизии систем.
- **Текстовый слой PDF.** Пометки на листе и проверка целостности читают слой через PDFium. pdfminer.six запускается только если PDFium не открыл файл. Процесс API лист не разбирает: пометки собирает дочерний процесс с предельным временем и пределом размера. Символ остаётся в открытой строке, если его рамка пересекает эту строку, расширенную на 1 пункт, поэтому дефис с нижним краем выше полосы букв не отрывается от марки. Сама строка растёт не больше чем на этот 1 пункт, поэтому одна высокая рамка не затягивает следующую строку. Скрытый текст — кегль не выше 0,05 пункта (`FPDFText_GetFontSize`), а не низкая рамка глифа. Цифровой ряд — уникальные ряды не короче трёх цифр; равенство обходу pdfminer не заявлено. Кириллический слой (не меньше 40 кириллических букв и больше чем вдвое против латиницы) во встроенную модель OCR не отдаётся. Это не пишет `summary.passed` и не является сверкой отрисовки со слоем. Определения: [`docs/extraction-integrity-2026.md`](docs/extraction-integrity-2026.md).
- **Основная надпись и чтение чертежа.** Напечатанное имя поля (`Лист`, `Стадия`, `Изм.`, `Разраб.`, `Н.контр.`, `Шифр`, `Наименование`) связывается с одной строкой под ним, если рамки пересекаются по горизонтали, зазор не больше 18 пунктов и на листе известного размера центр строки лежит в правом нижнем штампе видимого листа, 190×70 мм (`stamp_caption_above.py`). Поворот `/Rotate` 90, 180 или 270 применяется до этой проверки. Ссылка на ГОСТ или СП шифром не является. Размер вида `500×300` не читается как одна толщина. Другая толщина, записанная рядом с этим проёмом, читается. Одно измерение, напечатанное двумя числами на двух листах, — одно предупреждение по чертежу, и ни одно число не считается нормой. Две клетки под одной подписью или две подписи над одной клеткой пары не дают. Чтение хранится как `stamp-caption-above` и не закрывает и не роняет правило чертежа. Шифр и стадия сверяются по комплекту: два значения — одно предупреждение по чертежу, не противоречие между документами. Ни одно не считается нормой, а похожие буквы (`С` и `C`) и разное тире — один знак. Номера листов могут различаться. Один и тот же номер на двух листах — одно предупреждение по чертежу. `Наименование` — имя листа, не поле комплекта. Единственная самая высокая короткая строка из букв вне штампа — подпись на поле. Если она и имя в штампе расходятся, это одно предупреждение по чертежу, и ни одно чтение не считается нормой. Две одинаково высокие разные строки подписи не дают. Если номера листов прочитаны, а шифра и номера изменения нет, это одно предупреждение по чертежу: редакции комплекта не различить. Короткий знак исполнения (`ITEM-A исполнение T`) — измерение. Два знака на двух листах — то же предупреждение, что и два числа, и ни одно не считается нормой. Количество (`ITEM-A 28 шт` или `ITEM-A 27 pcs`) — одно измерение, и `pcs` та же единица, что `шт`. Ссылка `см. узел 1` или `see detail 1` без строки `Узел 1` или `Detail 1` — одно предупреждение по чертежу. Ссылка не доказывает, что узла нет в подписанном комплекте. Само предупреждение пакет не роняет. На штампах 2D (`stamp_dual_read.py`) текстовый слой PDF и чтение OCR должны совпасть после нормализации: Unicode NFKC, затем `ё` и `Ё` заменяются на `е` и `Е`, подряд идущие пробелы схлопываются в один, края обрезаются, затем casefold. Уверенность OCR должна быть известна и не ниже `0.5`. Расхождение, неизвестная или слишком низкая уверенность возвращают `ABSTAIN` (или `NOT_VERIFIED`, если пусты оба источника) и выставляется `requires_hitl=true`. Для опционального чтения листа через VLM словесная оценка уверенности — только порог воздержания (`abstention_sweep.py`, $\tau \in \lbrace 0.35, 0.45, 0.60, 0.75 \rbrace$). С ростом порога доля `hitl_required` не убывает. Без меток исхода ECE и оценка Брайера остаются `null`.
- **Объявленные расчётные таблицы.** Таблицы `xlsx` и `docx` (`spreadsheet_load_evidence_adapter.py`) сверяются с таблицами РД/BIM по объявленным значениям в десятичной полосе допуска (`calculation_table_compare.py`, безразмерный допуск $\varepsilon = 10^{-3}$). Цитируемая единица наблюдения — тройка `element_id`, `section_id`, `parameter_id`. Когда с обеих сторон заполнена одна и та же непустая тройка, `observation_status` равен `COMPLETE`. Пустое поле, отсутствие стороны, дубликат `field_id` или разные тройки оставляют `NOT_VERIFIED`. `MATCH` означает совпадение напечатанных чисел; прочностной расчёт заново не выполняется.

## Откуда взяты решения

Практики 2025–2026 легли в ядро. Слово за программой.

| Наблюдение из практики 2025–2026 | Решение в AeroBIM |
|---|---|
| Плотный чертёж обманывает глаз модели ([AECV-Bench](https://arxiv.org/abs/2601.04819), arXiv:2601.04819), а работы 2026 года ставят модель на маршрут проверки ([Iversen & Huang](https://doi.org/10.1016/j.autcon.2025.106707), *Automation in Construction* 182; [Fuchs, Hellin, Borrmann](https://doi.org/10.35490/ec3.2026.318), EC3) | Вердикт зажигают `EvidenceAssembler` и `DeterminismGate` ([ADR-001](docs/architecture/ADR-001-verdict-ownership-2026.md)). Черновик формулировки живёт с меткой `origin="advisory"`, и при выключенной модели вердикт тот же: `OFF == ON` |
| Словесная уверенность VLM любит казаться точнее, чем она есть ([VL-Calibration](https://aclanthology.org/2026.acl-long.2074/), ACL 2026) | Уверенность ведёт зону к эксперту: порог `hitl_required` и живая калибровка |
| Малая выборка и обычная $\kappa$ на перекосе классов рисуют слишком ровную картину | Доли живут в 95% интервале Уилсона. Объём разметки (`study_design.py`, `plan_adjudication_corpus.py`, `n_labeled=0`) — большее из 62 и 111, то есть `recommended_n = 111`. Согласие экспертов считает $\kappa$ Коэна, $\alpha$ Криппендорфа и $\mathrm{AC}_1$ Гвета. Калибровка считает equal-mass ECE и оценку Брайера (`compute_reliability_report.py`, `eval_statistics.py`). В свет она выходит на корпусе заказчика при $n \ge 100$. Выражения — ниже |
| Фиксированное $\alpha$ на каждом коммите со временем поднимает шум | Последовательный мониторинг (`sequential_inference.py`, `e_process_simulation.py`) переводит $p$ в $e$ калибраторами Вовка–Ванга либо ведёт усечённый мартингал aGRAPA. Неравенство Вилля держит долю траекторий. Выражения — ниже |
| Число, переписанное рукой, отрывается от прогона | `manuscript_tables.py` берёт ячейку из пина, когда `attested_by="ci"` и `claim_level` заполнен |

### Выражения

$$
V(\mathcal{P}) = \mathbb{I}\bigl(\lvert E_{\mathrm{det}}\rvert = 0 \quad\land\quad \forall c \in C_{\mathrm{req}}: \mathrm{state}(c) = \mathrm{OK}\bigr)
$$

Прохождение зажигается, когда фатальных находок нет и обязательные возможности стоят в $\mathrm{OK}$. Закрытый вход, чертёж, который ждёт эксперта, и жёсткая коллизия держат комплект. Предупреждения оставляют проход живым.

$$
\mathrm{hitl}(c, \tau) = \mathbb{I}\bigl(c < \tau \quad\lor\quad \neg\mathrm{calibrated}\bigr)
$$

$$
\mathrm{AC}_1 = \frac{p_o - p_e^{(\gamma)}}{1 - p_e^{(\gamma)}}
$$

$$
\mathrm{ECE} = \sum_{m=1}^{K} \frac{\lvert B_m\rvert}{n}\bigl\lvert\mathrm{acc}(B_m) - \mathrm{conf}(B_m)\bigr\rvert, \qquad \mathrm{BS} = \frac{1}{n}\sum_{i=1}^{n}(f_i - o_i)^2
$$

$$
f_\kappa(p) = \kappa p^{\kappa - 1}, \qquad F(p) = \frac{1 - p + p\ln p}{p(\ln p)^2}
$$

$$
W_T = \prod_{t=1}^{T}\bigl(1 + \lambda_t(x_t - \tfrac{1}{2})\bigr)
$$

Здесь $x_t = (d_t + 1) / 2$, а $d_t$ — разность шага от $-1$ до $1$.

$$
\mathbb{P}_0\bigl(\sup_{t \ge 1} E_t \ge 1/\alpha\bigr) \le \alpha
$$

## Возможности

- Проверка свойств и величин IFC; IDS 1.0 открывается с живым набором правил и целой схемой
- Междокументные противоречия и сверка пометок на чертеже с IFC
- Десятичная полоса допуска в пространстве СИ; омоглифы марки стали и короткий список марок систем — одна идентичность; извлечение требований из текста по шаблонам; итог подписывает программа
- Каждая проверка отчитывается `ok` / `skipped` / `failed`; ACL к артефактам на профилях `customer_pilot` / `production` (в development выключено); HTML/JSON; PDF; структурный архив BCF 2.1 / 3.0
- Текстовый слой и кадр PDF через pypdfium2; pdfminer.six — запасной путь, если PDFium не открыл файл; по умолчанию `AEROBIM_PDF_BACKEND=pdfium`
- В браузере — модель и превью листа с зоной из отчёта. Рамка — доля превью. Чертёж остаётся чертежом
- Паки нормативных правил из опубликованных наборов в `samples/` и опциональный инвентарь комплектности
- Протокол измерения качества (интервалы Уилсона, точный биномиальный планировщик выборки, equal-mass ECE, оценка Брайера, $\mathrm{AC}_1$ Гвета, e-процессы регрессионного контроля)

Опционально: геометрические коллизии `.[clash]`; OCR `.[raster]`; PyMuPDF `pdf-agpl`; черновики формулировок LLM/VLM; отправка OpenCDE BCF (эксперимент, не импорт в СОД); DXF через ezdxf.

## HTTP API

`GET /health` и `GET /ready` работают без токена. `/v1/*` требует `AEROBIM_API_BEARER_TOKEN`, если не задано `AEROBIM_ALLOW_ANONYMOUS_DEV=true` (только development; loopback или `AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK=true`).

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/health` | Процесс жив |
| `GET` | `/ready` | Готовность: хранилище, вне development ещё Redis. Ответ `503` называет, чего не хватает |
| `GET` | `/v1/system/capabilities` | Граница возможностей |
| `POST` | `/v1/uploads` | Приём файлов |
| `POST` | `/v1/validate/ifc` | IFC против требований и IDS |
| `POST` | `/v1/analyze/project-package` | Полный анализ комплекта |
| `POST` | `/v1/analyze/project-package/reinforcement-digest` | Дайджест SHA-256 отчёта OpenRebar |
| `POST` | `/v1/analyze/project-package/submit` | Постановка комплекта в очередь: в Redis для отдельного `aerobim.worker`, а при локальном запуске без Redis – в самом процессе API |
| `GET` | `/v1/analyze/project-package/jobs/{job_id}` | Статус задания |
| `POST` | `/v1/analyze/project-package/jobs/{job_id}/cancel` | Отмена |
| `GET` | `/v1/reports` | Список отчётов |
| `GET` | `/v1/reports/{id}` | Один отчёт |
| `GET` | `/v1/reports/{id}/coverage` | Карта покрытия |
| `GET` | `/v1/reports/{id}/source/ifc` | IFC отчёта для вьюера |
| `GET` | `/v1/reports/{id}/drawing-assets/{asset_id}/preview` | Сохранённое превью листа |
| `GET` | `/v1/reports/{id}/revision-diff` | Дельта находок между двумя отчётами |
| `GET` | `/v1/reports/{id}/export/{json,html,pdf,bcf}` | Выгрузка; `?version=3` — BCF 3.0 |
| GET | /v1/reports/{id}/export/bundle | ZIP с выгрузками JSON, HTML, PDF и BCF по одному чтению журнала решений и манифест SHA-256 |
| `POST` | `/v1/reports/{id}/export/bcf-api/push` | Экспериментальная отправка в хаб OpenCDE BCF API |
| `POST` | `/v1/reports/{id}/review-events` | Решение эксперта ложится в журнал. Общий токен API только открывает, сортирует и эскалирует. Решение и любое событие по уже решённой находке требуют ревьюера |
| `GET` | `/v1/reports/{id}/review-events` | История HITL |
| `GET` | `/v1/reports/{id}/review-kpi` | Сводка разбора на столе эксперта |
| `POST` | `/v1/norm-packs/{pack_id}/rule-events` | Правка правила становится новой версией пака норм. `customer_approved` ставит только человек, вошедший через OIDC |
| `GET` | `/v1/norm-packs/{pack_id}/versions` | Версии пака норм |
| `GET` | `/v1/auth/bff` | Обнаружение входа. По умолчанию **501**. Лабораторный `200 LAB` зажигает стенд |
| `GET` | `/v1/auth/login` · `/v1/auth/callback` · `/v1/auth/session` | Лабораторный вход OIDC с сессионной cookie HttpOnly. **501**, пока лаборатория не настроена |
| `POST` | `/v1/auth/logout` | Закрывает лабораторную сессию |

В development `POST /v1/demo/seed-fixture` загружает учебный комплект из git для репетиции. В OpenAPI его нет, другие окружения его не поднимают.

Анализ комплекта принимает отчёт OpenRebar (контракт v1 или v2) с дайджестом SHA-256 и сверяет объявленные источники. Отчёт v2 всегда просит проверки ответственным инженером, поэтому исход пакета не выше `REVIEW_REQUIRED`. Частичный результат тоже даёт находку, а при строгой проверке происхождения пакет не проходит.

## Архитектура

**48 Protocol ports** связаны с **77 adapter modules** через **63 DI tokens** в `bootstrap_container()`. Счётчики: [`docs/evidence/runtime-baseline-latest.json`](docs/evidence/runtime-baseline-latest.json).

Пять слоёв, зависимости только внутрь:

```text
core/            DI-контейнер, токены, конфигурация
domain/          Неизменяемые модели, порты-Protocol, контракт логирования
application/     Сведение требований, поиск противоречий
infrastructure/  IfcOpenShell, IfcTester, BCF, хранилище; IfcClash и Docling — опциональные наборы
presentation/    FastAPI
```

Артефакты за портом `ObjectStore`: локальный диск или бакет, совместимый с S3. Это один порт и два адаптера. При `AEROBIM_DB_URL` сводки отчётов индексируются в Postgres. Тяжёлые задания `/v1/analyze/project-package/submit` ставятся в очередь Redis и выполняются отдельным воркером `aerobim.worker` через `BLMOVE` с арендой, heartbeat, fencing-токенами и очередью `DEAD_LETTER` (доставка at-least-once). При локальном запуске без Redis комплекты проверяются в процессе API, по одному.

Локальный клон работает на значениях по умолчанию. Таблица ниже на английском: CI сверяет её с `settings.py` в обе стороны. Та же таблица — в [README.md](README.md).

## Configuration

<details>
<summary>Таблица <code>AEROBIM_*</code></summary>

| Variable | Default | Description |
|---|---|---|
| `AEROBIM_HOST` | `127.0.0.1` | Bind address |
| `AEROBIM_PORT` | `8080` | Bind port |
| `AEROBIM_DEBUG` | `false` | Debug mode (also enables localhost CORS defaults when origins unset) |
| `AEROBIM_STORAGE_DIR` | `var/reports` | Report persistence directory |
| `AEROBIM_CORS_ORIGINS` | *(auto)* | Comma-separated CORS origins |
| `AEROBIM_CORS_ALLOW_CREDENTIALS` | *(auto)* | `true` in development/test for a finite origin list; `customer_pilot`/`production` require explicit `true` |
| `AEROBIM_ENV` | `development` | Environment name; non-dev requires bearer/OIDC (fail-closed) |
| `AEROBIM_SIGNOFF_PROFILE` | *(auto)* | `customer_pilot` and `production` are closed customer contours: capabilities fail closed and outbound advisory LLM calls are forbidden. `customer_pilot_demo` and `moscow_agr_2026` are **honest-scope** contours (development/test only): clash/MEP/bSI-submit stay out of scope (honest SKIPPED, not faked); unit scale, calculation match, quantities and IDS must still be OK, as on the hard contours (IDS may be skipped only with the declared reason `IDS validation not requested`); FAILED engines still block; LLM egress still forbidden. A report without a capability table is BLOCKED on every profile. `moscow_agr_2026` cites DGP-R-1/26 CIM AGR, not demo convenience. Unset outside development resolves to `production`. Also accepts `development` and `fixture` |
| `AEROBIM_API_BEARER_TOKEN` | *(unset)* | Bearer for `/v1/*`; required unless `AEROBIM_ALLOW_ANONYMOUS_DEV` |
| `AEROBIM_ALLOW_ANONYMOUS_DEV` | `false` | Opt-in anonymous API in development/test only (`from_env`) |
| `AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK` | `false` | Ack anonymous + non-loopback bind (Docker: ports map to `127.0.0.1` only) |
| `AEROBIM_CLASH_AFFECTS_PASS` | `false` | Soft only in development/fixture; forced `true` under pilot/production sign-off |
| `AEROBIM_CLASH_SKIP_TINY` | `true` | Skip degenerate/tiny IFC products before IfcClash; all-skipped still FAILED |
| `AEROBIM_CLASH_MIN_AABB_VOLUME_M3` | `1e-6` | AABB volume threshold used when `AEROBIM_CLASH_SKIP_TINY` is on |
| `AEROBIM_REQUIRE_CLASH` | `false` | Soft only in development/fixture; forced under pilot/production |
| `AEROBIM_REQUIRE_MEP_SYSTEM_CLASH` | `false` | When true, MEP `NOT_VERIFIED` blocks Shared-gate pass |
| `AEROBIM_MEP_FEDERATED_SCOPE_PATH` | *(unset)* | Federated MEP scope JSON (VERIFIED customer or ENG_FIXTURE) |
| `AEROBIM_MEP_AABB_FILTER` | `true` | Optional AABB broadphase for MEP matrix pairs; still `geometry_verified=False` |
| `AEROBIM_PDF_BACKEND` | `pdfium` | Core PDF: `pdfium` / `none`; optional legacy `pymupdf` only with `pdf-agpl` |
| `AEROBIM_MAX_IFC_BYTES` | `268435456` | Max **SPF in-memory** IFC open: 256 MiB. Comparable to the buildingSMART Validation Service cap of 256 MB on an uncompressed `.ifc`, not the same unit. Files above this and up to the model ingest cap open via IfcOpenShell RocksDB |
| `AEROBIM_MAX_OFFICE_BYTES` | `268435456` (dev); `500000000` on `customer_pilot`/`production` unless `AEROBIM_APPLY_PILOT_UPLOAD_CAPS=0` | Office ingest cap (PDF/Office), 500 MB decimal when applied |
| `AEROBIM_MAX_MODEL_BYTES` | `268435456` (dev); `1500000000` on `customer_pilot`/`production` unless `AEROBIM_APPLY_PILOT_UPLOAD_CAPS=0` | Model ingest **and disk-analyze** cap (IFC/ZIP/CAD), 1.5 GB decimal when applied. WASM viewer stays 256 MiB |
| `AEROBIM_APPLY_PILOT_UPLOAD_CAPS` | `true` under `customer_pilot`/`production`; ignored in development | Apply the stated 500 MB / 1.5 GB caps. SPF open stays 256 MiB; 1.5 GB IFC uses RocksDB |
| `AEROBIM_CROSS_DOC_SEVERITY` | `warning` | Severity for cross-document contradictions: `error` (blocking), `warning`, `info` |
| `AEROBIM_REMARK_LOCALE` | `ru` | Remark template language for deterministic generators (`ru` / `en`) |
| `AEROBIM_PRIORITY_PROFILE` | `default` | Порядок разбора (`default` или `customer`). `customer` — вес пилота. Предупреждение не встаёт выше ошибки. Счёт флаг комплекта не меняет |
| `AEROBIM_DB_URL` | *(unset)* | Optional Postgres URL for report summary indexing. Bootstrap issues `CREATE`/`ALTER`, so production should migrate schema out of band and then grant a DML-only role |
| `AEROBIM_REPORT_TTL_DAYS` | *(unset)* | Optional TTL for persisted report payloads; unset means unlimited retention |
| `AEROBIM_S3_BUCKET` | *(unset)* | Optional S3/MinIO bucket for object storage |
| `AEROBIM_S3_ENDPOINT_URL` | *(unset)* | Optional MinIO/custom S3 endpoint |
| `AEROBIM_S3_REGION` | `us-east-1` | Signing region for S3-compatible storage |
| `AEROBIM_S3_ACCESS_KEY_ID` | *(unset)* | Optional access key for S3-compatible storage |
| `AEROBIM_S3_SECRET_ACCESS_KEY` | *(unset)* | Optional secret key for S3-compatible storage |
| `AEROBIM_S3_PREFIX` | `aerobim` | Prefix applied to object keys in S3-compatible storage |
| `AEROBIM_LLM_ADVISORY_ENABLED` | `false` | Development only: opt-in OpenAI-compatible advisory model. Never sets `summary.passed`; reports `ready=false` under `customer_pilot` and `production`. The deprecated alias `AEROBIM_LLM_LOCAL_ENABLED` still works but warns at boot |
| `AEROBIM_LLM_BASE_URL` | *(unset; Studio default when provider=`yandex-ai-studio`)* | Loopback or RF HTTPS OpenAI-compat base (`…/v1`); SSRF-gated at boot |
| `AEROBIM_LLM_API_KEY` | *(unset)* | Optional bearer for Studio; never logged / never in `audit_event` |
| `AEROBIM_LLM_PROVIDER` | `qwen-local` | Provider label (`qwen-local` / `yandex-ai-studio`) |
| `AEROBIM_LLM_MODEL` | `Qwen3.6-27B` | Local bare id, or Yandex `gpt://{folder}/{model}` |
| `AEROBIM_LLM_MODEL_REVISION` | *(required if enabled)* | Exact catalog version (not `latest`/`rc`); composed into URI |
| `AEROBIM_LLM_FOLDER_ID` | *(unset)* | Yandex folder → `x-folder-id` + URI composition |
| `AEROBIM_LLM_AUTH_SCHEME` | `Bearer` | `Bearer` or `Api-Key`, depending on the provider |
| `AEROBIM_LLM_SEND_SEED` | `true` (`false` for Studio) | Omit `seed` when false (Yandex may 400) |
| `AEROBIM_LLM_RESPONSE_FORMAT_MODE` | `json_object` (`json_schema` for Studio) | Yandex prefers `json_schema` + `REMARK_JSON_SCHEMA` |
| `AEROBIM_LLM_DATA_LOGGING_ENABLED` | `false` | When false, send `x-data-logging-enabled: false` (audit-recorded) |
| `AEROBIM_LLM_MODEL_SHA256` | *(unset)* | Optional checkpoint hash in usage/audit |
| `AEROBIM_LLM_MAX_TOKENS_PER_CALL` | `4096` | Fail-closed token cap per call |
| `AEROBIM_LLM_MAX_TOKENS_PER_RUN` | `100000` | Fail-closed per-run cap |
| `AEROBIM_LLM_MAX_TOKENS_PER_DAY` | `300000` | Fail-closed daily cap |
| `AEROBIM_LLM_BUDGET_TZ` | `Europe/Moscow` | IANA timezone for day-roll of the daily cap |
| `AEROBIM_LLM_BUDGET_LEDGER` | *(unset)* | Shared JSON ledger path across workers; **required** for grant ops (without it: process-local ≈ N× day cap) |
| `AEROBIM_LLM_MAX_COMPLETION_TOKENS` | `512` | Completion budget passed to the API |
| `AEROBIM_LLM_MAX_CONCURRENT` | `4` | Semaphore for parallel advisory calls |
| `AEROBIM_LLM_ADVISORY_MAX_ISSUES` | `32` | Max findings to overlay with AI remark drafts per analyze |
| `AEROBIM_LLM_429_RETRIES` | `3` | Linear backoff retries on HTTP 429 before SKIPPED |
| `AEROBIM_LLM_ALLOWED_HOSTS` | *(built-in)* | Extra allowlisted hostnames (comma-separated); `-`/`none` replaces the set with empty. Alibaba/OpenAI always forbidden |
| `AEROBIM_CUSTOMER_PACK_LLM_EGRESS` | `deny` under pilot/production; `allow` in development | Customer-pack LLM/VLM host preset. `deny` empties the allowlist. `allow` under pilot/production requires written consent ref |
| `AEROBIM_CUSTOMER_PACK_LLM_EGRESS_CONSENT_REF` | *(unset)* | Required when egress=`allow` under `customer_pilot`/`production`. Letter/id of written consent; not a GO claim |
| `AEROBIM_HYBRID_PROVIDER_CONFIG` | *(unset)* | Path to hybrid provider JSON (`schema_version` ≥1.1 requires `model_revision`) |
| `AEROBIM_API_TENANT_ID` | *(unset)* | Optional tenant id for multi-tenant API auth |
| `AEROBIM_APP_NAME` | `aerobim` | Application name for logs / OpenAPI title |
| `AEROBIM_BCF_API_BASE_URL` | *(unset)* | Optional BCF API base URL (enterprise sync) |
| `AEROBIM_BCF_API_PROJECT_ID` | *(unset)* | Optional BCF project id |
| `AEROBIM_BCF_API_TOKEN` | *(unset)* | Optional BCF API bearer token |
| `AEROBIM_BCF_API_VERSION` | `2.1` | BCF API version label |
| `AEROBIM_BSI_API_TOKEN` | *(unset)* | Optional buildingSMART Validation Service token |
| `AEROBIM_BSI_VALIDATION_URL` | *(built-in)* | Optional override for bSI Validation Service URL |
| `AEROBIM_GATES_ATTESTED` | *(CI only)* | Comma-separated CI job names attested into the runtime baseline; ignored locally, and must equal the required gate set under GitHub Actions |
| `AEROBIM_HTTP_RATE_LIMIT_PER_MINUTE` | `120` | Pre-auth **per-IP** bucket for mutating `/v1` POSTs and GET `/v1/auth/login` + `/callback` + `/session`; after successful auth a second **per-principal** (`tenant_id:subject`) bucket applies to those POSTs. `0` disables in development; **must be >0** under pilot/production |
| `AEROBIM_TRUSTED_PROXY_IPS` | *(unset)* | Comma-separated peer IPs allowed to supply `X-Forwarded-For` for rate-limit keys; empty = never trust XFF |
| `AEROBIM_IFC_PARSE_CACHE_DIR` | *(unset)* | Optional on-disk IFC parse cache directory |
| `AEROBIM_KIMI_API_BASE_URL` | *(unset)* | Deprecated alias of the primary VLM base URL (internal name). Default unset. Under `customer_pilot`/`production` VLM is not ready even if set. See [`docs/security/BUILD_WITHOUT_EXTERNAL_MODELS_2026.md`](docs/security/BUILD_WITHOUT_EXTERNAL_MODELS_2026.md) |
| `AEROBIM_KIMI_API_KEY` | *(unset)* | Optional Kimi API key (never logged) |
| `AEROBIM_KIMI_CACHE_DIR` | *(unset)* | Optional Kimi response cache directory |
| `AEROBIM_KIMI_CACHE_NAMESPACE` | *(unset)* | Optional Kimi cache namespace |
| `AEROBIM_KIMI_CACHE_PROJECT` | *(unset)* | Optional Kimi cache project key |
| `AEROBIM_KIMI_MODEL` | *(unset)* | Optional Kimi model id |
| `AEROBIM_KIMI_REASONING_EFFORT` | *(unset)* | Optional Kimi reasoning effort knob |
| `AEROBIM_LLM_TIMEOUT_SECONDS` | `120` | Advisory LLM HTTP timeout seconds |
| `AEROBIM_MEP_SCOPE_MEMO_REF` | *(unset)* | Optional memo ref for federated MEP scope provenance |
| `AEROBIM_NORM_RULE_PACK` | *(unset)* | Optional norm rule-pack id/path |
| `AEROBIM_OIDC_AUDIENCE` | *(unset)* | OIDC audience claim required under pilot/production |
| `AEROBIM_OIDC_ISSUER` | *(unset)* | OIDC issuer URL |
| `AEROBIM_OIDC_JWKS_EXTRA_HOSTS` | *(unset)* | Extra allowlisted JWKS hostnames |
| `AEROBIM_OIDC_JWKS_URL` | *(unset)* | OIDC JWKS URL |
| `AEROBIM_OIDC_ROLES_CLAIM` | `roles` | OIDC claim name for roles |
| `AEROBIM_OIDC_TENANT_CLAIM` | `tenant_id` | OIDC claim name for tenant (no `tid`/`org_id` fallback) |
| `AEROBIM_OIDC_BFF_CLIENT_ID` | *(unset)* | Lab-only OIDC BFF public client id; `auth_bff` stays **NOT_IMPLEMENTED** unless lab Phase 3 is fully configured |
| `AEROBIM_OIDC_BFF_AUTHORIZE_URL` | *(unset)* | Lab-only IdP authorize URL draft; not a production login |
| `AEROBIM_OIDC_BFF_REDIRECT_URI_ALLOWLIST` | *(unset)* | Comma-separated exact `redirect_uri` allowlist for lab BFF redirects |
| `AEROBIM_OIDC_BFF_TOKEN_URL` | *(unset)* | Lab-only token endpoint; required for Phase 3; SSRF-gated at boot |
| `AEROBIM_OIDC_BFF_CLIENT_SECRET` | *(unset)* | Confidential BFF client secret (lab); never a production SSO claim |
| `AEROBIM_OIDC_BFF_COOKIE_SECRET` | *(unset)* | HMAC secret for the lab session cookie; unset keeps Phase 3 off |
| `AEROBIM_REDIS_URL` | *(unset in dev)* | Вне development/test обязателен: записи заданий, надёжная очередь и общие лимиты запросов. `submit` ставит задание в Redis, его выполняет отдельный `aerobim.worker` с доставкой at-least-once. При локальном запуске не задан: комплекты проверяются в процессе API по одному, перезапуск останавливает текущую проверку |
| `AEROBIM_VLM_ENABLED` | `false` | Opt-in advisory VLM drawing read; never sets `summary.passed` |

</details>

## Документация

| Тема | Документ |
|---|---|
| Презентация | [PowerPoint, 7 слайдов](submission/03-presentation/AeroBIM.pptx) · [PDF](submission/03-presentation/AeroBIM.pdf) · [текст слайдов](submission/03-presentation/demo_day_slides.md) |
| Полная версия | [PowerPoint, 43 слайда](submission/03-presentation/AeroBIM-full.pptx) · [PDF](submission/03-presentation/AeroBIM-full.pdf) · [текст](submission/03-presentation/AeroBIM-full.md) |
| Цифры на слайдах | [как сняты цифры](submission/05-additional/README.md) |
| Решения | [ADR-001 вердикт](docs/architecture/ADR-001-verdict-ownership-2026.md) · [ADR-005 данные заказчика](docs/architecture/ADR-005-customer-data-handling-2026.md) · [ADR-006 оценка](docs/architecture/ADR-006-evaluation-harness-benchmark.md) · [ADR-007 нормативная модель](docs/architecture/ADR-007-regulatory-information-model.md) · [все](docs/architecture/) |
| Числа в комплекте | [граница расчётных доказательств](docs/calculation-evidence-boundary-2026.md) |
| Текстовый слой PDF | [как читаются строка, скрытый знак и подпись штампа](docs/extraction-integrity-2026.md) |
| Математический аппарат | [дорожная карта и формулы](docs/quality/ACADEMIC_ROADMAP_2026_09.md) |
| Аудит Red Team, декабрь 2026 | [находки, исправления и горизонт 3, 5 и 10 лет](audit/reports/RTA_AUDIT_2026_12.md) |
| Воспроизводимость | [опорный коммит и проверка FAIR](docs/REPRODUCIBILITY-2026.md) |
| Граница заявлений | [что измерено и на каких данных](docs/pilot-claim-boundary-2026.md) |
| Совместимость IFC | [матрица](docs/ifc-compatibility-matrix.md) |
| Закрытый контур | [офлайн-развёртывание](docs/offline-deployment-2026.md) |
| Оболочка ревью | [фронтенд](frontend/README.md) |
| Лицензии | [политика лицензий](docs/license-policy-2026.md) |

## Цитирование

[`CITATION.cff`](CITATION.cff) или [`docs/CITATION.bib`](docs/CITATION.bib). Цитируйте SHA коммита. Коммит с аттестацией CI лежит в [`docs/evidence/runtime-baseline-latest.json`](docs/evidence/runtime-baseline-latest.json).

<!-- AEROBIM_DOCUMENTED_ENV:BEGIN -->
<!-- machine-checked parity list (export_runtime_baseline --check-readme)
AEROBIM_ALLOW_ANONYMOUS_DEV
AEROBIM_ANONYMOUS_EXTERNAL_LOOPBACK
AEROBIM_API_BEARER_TOKEN
AEROBIM_API_TENANT_ID
AEROBIM_APP_NAME
AEROBIM_APPLY_PILOT_UPLOAD_CAPS
AEROBIM_BCF_API_BASE_URL
AEROBIM_BCF_API_PROJECT_ID
AEROBIM_BCF_API_TOKEN
AEROBIM_BCF_API_VERSION
AEROBIM_BSI_API_TOKEN
AEROBIM_BSI_VALIDATION_URL
AEROBIM_CLASH_AFFECTS_PASS
AEROBIM_CLASH_MIN_AABB_VOLUME_M3
AEROBIM_CLASH_SKIP_TINY
AEROBIM_CORS_ALLOW_CREDENTIALS
AEROBIM_CORS_ORIGINS
AEROBIM_CROSS_DOC_SEVERITY
AEROBIM_CUSTOMER_PACK_LLM_EGRESS
AEROBIM_CUSTOMER_PACK_LLM_EGRESS_CONSENT_REF
AEROBIM_DB_URL
AEROBIM_DEBUG
AEROBIM_ENV
AEROBIM_GATES_ATTESTED
AEROBIM_HOST
AEROBIM_HTTP_RATE_LIMIT_PER_MINUTE
AEROBIM_HYBRID_PROVIDER_CONFIG
AEROBIM_IFC_PARSE_CACHE_DIR
AEROBIM_KIMI_API_BASE_URL
AEROBIM_KIMI_API_KEY
AEROBIM_KIMI_CACHE_DIR
AEROBIM_KIMI_CACHE_NAMESPACE
AEROBIM_KIMI_CACHE_PROJECT
AEROBIM_KIMI_MODEL
AEROBIM_KIMI_REASONING_EFFORT
AEROBIM_LLM_429_RETRIES
AEROBIM_LLM_ADVISORY_ENABLED
AEROBIM_LLM_ADVISORY_MAX_ISSUES
AEROBIM_LLM_ALLOWED_HOSTS
AEROBIM_LLM_API_KEY
AEROBIM_LLM_AUTH_SCHEME
AEROBIM_LLM_BASE_URL
AEROBIM_LLM_BUDGET_LEDGER
AEROBIM_LLM_BUDGET_TZ
AEROBIM_LLM_DATA_LOGGING_ENABLED
AEROBIM_LLM_FOLDER_ID
AEROBIM_LLM_LOCAL_ENABLED
AEROBIM_LLM_MAX_COMPLETION_TOKENS
AEROBIM_LLM_MAX_CONCURRENT
AEROBIM_LLM_MAX_TOKENS_PER_CALL
AEROBIM_LLM_MAX_TOKENS_PER_DAY
AEROBIM_LLM_MAX_TOKENS_PER_RUN
AEROBIM_LLM_MODEL
AEROBIM_LLM_MODEL_REVISION
AEROBIM_LLM_MODEL_SHA256
AEROBIM_LLM_PROVIDER
AEROBIM_LLM_RESPONSE_FORMAT_MODE
AEROBIM_LLM_SEND_SEED
AEROBIM_LLM_TIMEOUT_SECONDS
AEROBIM_MAX_IFC_BYTES
AEROBIM_MAX_MODEL_BYTES
AEROBIM_MAX_OFFICE_BYTES
AEROBIM_MEP_AABB_FILTER
AEROBIM_MEP_FEDERATED_SCOPE_PATH
AEROBIM_MEP_SCOPE_MEMO_REF
AEROBIM_NORM_RULE_PACK
AEROBIM_OIDC_AUDIENCE
AEROBIM_OIDC_BFF_AUTHORIZE_URL
AEROBIM_OIDC_BFF_CLIENT_ID
AEROBIM_OIDC_BFF_CLIENT_SECRET
AEROBIM_OIDC_BFF_COOKIE_SECRET
AEROBIM_OIDC_BFF_REDIRECT_URI_ALLOWLIST
AEROBIM_OIDC_BFF_TOKEN_URL
AEROBIM_OIDC_ISSUER
AEROBIM_OIDC_JWKS_EXTRA_HOSTS
AEROBIM_OIDC_JWKS_URL
AEROBIM_OIDC_ROLES_CLAIM
AEROBIM_OIDC_TENANT_CLAIM
AEROBIM_PDF_BACKEND
AEROBIM_PORT
AEROBIM_PRIORITY_PROFILE
AEROBIM_REDIS_URL
AEROBIM_REMARK_LOCALE
AEROBIM_REPORT_TTL_DAYS
AEROBIM_REQUIRE_CLASH
AEROBIM_REQUIRE_MEP_SYSTEM_CLASH
AEROBIM_S3_ACCESS_KEY_ID
AEROBIM_S3_BUCKET
AEROBIM_S3_ENDPOINT_URL
AEROBIM_S3_PREFIX
AEROBIM_S3_REGION
AEROBIM_S3_SECRET_ACCESS_KEY
AEROBIM_SIGNOFF_PROFILE
AEROBIM_STORAGE_DIR
AEROBIM_TRUSTED_PROXY_IPS
AEROBIM_VLM_ENABLED
-->
<!-- AEROBIM_DOCUMENTED_ENV:END -->

## Структура репозитория

```text
backend/      FastAPI: core → domain → application → infrastructure → presentation
frontend/     Оболочка ревью (Vite + React; просмотр IFC 3D)
samples/      Учебные комплекты IFC, IDS, чертежей и спецификаций
docs/         Документация и доказательства
audit/        Реестр блокеров
submission/   Презентации: 7 слайдов и полная версия на 43
```

Счётчики CI:

<!-- AEROBIM_RUNTIME_BASELINE:BEGIN -->
<!-- regenerated by: python -m aerobim.tools.export_runtime_baseline -->
tests_passed: backend=4144, frontend=430; commit 8315a7f1e639; see docs/evidence/runtime-baseline-latest.json · src ~116141 LOC; tests ~77452 LOC; extraction macro_f1=0.8600000000000001 (fixture corpus; not product accuracy)
<!-- AEROBIM_RUNTIME_BASELINE:END -->

## Стек

Python 3.12+, FastAPI, Uvicorn. IFC — IfcOpenShell 0.9, IfcTester 0.9; IfcClash 0.9 опционален. Оболочка ревью — Vite 8, React 19, web-ifc, Three.js, Vitest 5. PDF — pypdfium2, pdfminer.six, reportlab; PyMuPDF, RapidOCR и Docling опциональны. DXF — ezdxf, опционально.

## Участие и безопасность

Начните с [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md). [`AGENTS.md`](AGENTS.md) держит те же правила для автоматических исполнителей и список проверок перед PR. Уязвимость уходит в закрытый канал из [`.github/SECURITY.md`](.github/SECURITY.md). Вопросы — [`.github/SUPPORT.md`](.github/SUPPORT.md). Правила общения — [`.github/CODE_OF_CONDUCT.md`](.github/CODE_OF_CONDUCT.md). Выпуски — [`governance/RELEASE_POLICY.md`](governance/RELEASE_POLICY.md).

## Лицензия

MIT для кода этого репозитория. Сторонние компоненты сохраняют свои лицензии: pypdfium2, pdfminer.six, Pillow и reportlab — разрешительные; IfcOpenShell и IfcTester — LGPL-3.0+; web-ifc — MPL-2.0; PyMuPDF — AGPL-3.0 / Artifex, поэтому остаётся опциональным набором и отсутствует в runtime lock и в образе Docker.

Реестр: [`audit/dependency_license_inventory.json`](audit/dependency_license_inventory.json) · политика: [`docs/license-policy-2026.md`](docs/license-policy-2026.md). Рядом с MIT называйте лицензии сторонних компонентов.
