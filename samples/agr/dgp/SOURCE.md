# Файлы XML для АГР Москвы

Примеры и схема, которые город публикует вместе с правилами для модели АГР.

- Страница: https://stroimprosto.mos.ru/knowledge/article/cim-agr/
- Получено: 14.08.2026
- Права: у издателя. Файлы лежат без изменений.

| Файл | Что это | SHA-256 | Байт |
|---|---|---|---:|
| `AGR_TEO.xml` | Пример технико-экономических показателей, корень `ArchitecturalUrbanPlanningSolution` | `b769c1cfaa0118d84081f9b0643d44a90d4490ac7ee55a8806f720e9aeb0e575` | 1449 |
| `Vedomost_AGR.xml` | Пример ведомости модели | `a914f483e1c9e4216046f4b202692e3d0be73350bb2f250ddd3e31da96553146` | 1551 |
| `Vedomost_AGR_VED_NEW.xsd` | Схема ведомости | `23d1d5cb7218d4f8f216483f629e2a373f477fbacf546e26cfa7f360b3612e7b` | 2117 |
| `IFC_RusSets_AGR_PROPERTY.txt` | Пример соответствия свойств для Revit, программой не исполняется | `3da9777327cfd67498370019a44fd827edb2d62399bc0a42646f1a13d56b35ce` | 41563 |

Адреса:

- `Vedomost.zip` (схема и пример): https://stroimprosto.mos.ru/storage/app/uploads/public/6a0/b00/cfd/6a0b00cfda44e070163890.zip, SHA-256 `aa7f46e26982716c99dad8503397913585293b2bceb856ca91a2d6f608603d00`, 1882 байта
- `AGR_TEO.xml`: https://stroimprosto.mos.ru/storage/app/uploads/public/69c/d2f/65d/69cd2f65d46fb061145965.xml
- Соответствие свойств: https://stroimprosto.mos.ru/storage/app/uploads/public/6a6/c82/cde/6a6c82cde4c68642350086.txt

## Что важно помнить

- `AGR_TEO.xml` и ведомость это разные документы. Проверять показатели по схеме ведомости нельзя.
- Для показателей схема на 14.08.2026 не опубликована, поэтому программа сверяет только корень файла и обязательные поля.
- Проверка формы файла не означает, что город его примет.
