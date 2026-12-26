/** Workplace capability → shell function → observed status. Not a delivery claim. */

import type { WorkspaceView } from "../components/WorkspaceNav";

export type WorkplaceCapabilityRow = {
  id: string;
  scope: string;
  fn: string;
  evidence: string;
  status: "partial" | "missing";
};

export const WORKPLACE_CAPABILITY_ROWS: WorkplaceCapabilityRow[] = [
  {
    id: "CAP-UPLOAD",
    scope: "Загрузка документов и моделей IFC",
    fn: "Зона сброса файлов",
    evidence: "Закрытые RVT, NWD и DWG отклоняются до отправки",
    status: "partial",
  },
  {
    id: "CAP-RUN",
    scope: "Автоматический анализ комплекта",
    fn: "Запуск проверки и ожидание результата",
    evidence: "Таймер наблюдения без заявленного SLA",
    status: "partial",
  },
  {
    id: "CAP-OVERLAY",
    scope: "Разбор чертежей с наложением ошибок",
    fn: "Наложение зоны на лист",
    evidence: "Превью листа по координатам из отчёта, не разбор CAD",
    status: "partial",
  },
  {
    id: "CAP-REMARK",
    scope: "Карточка замечания: суть, пункт нормы, локация",
    fn: "Редактор замечания и история решений",
    evidence: "Пустой пункт остаётся обязательным; этаж и ось или «нет в индексе»",
    status: "partial",
  },
  {
    id: "CAP-ROLES",
    scope: "Разделение режимов «Эксперт» и «Пользователь»",
    fn: "Режим просмотра и серверный отказ без прав эксперта",
    evidence: "Переключатель шапки не выдаёт права; внешний вход ещё не подключён",
    status: "partial",
  },
  {
    id: "CAP-EXPORT",
    scope: "Экспорт отчёта и замечаний",
    fn: "HTML, JSON, BCF; PDF — черновик покрытия",
    evidence: "Таблица Excel в этом выпуске не выгружается",
    status: "partial",
  },
  {
    id: "CAP-DIFF",
    scope: "Сравнение версий документации",
    fn: "Сравнение двух сохранённых отчётов",
    evidence: "новые / не воспроизведено / остались; «не воспроизведено» ≠ исправлено",
    status: "partial",
  },
  {
    id: "CAP-BLOCKERS",
    scope: "Честная рамка приёмки",
    fn: "Снимок открытых условий проверки",
    evidence: "Ограничения выборки и объёма проверок видны явно; оболочка их не скрывает",
    status: "partial",
  },
];

export function workplaceCapabilityView(id: string): WorkspaceView | null {
  switch (id) {
    case "CAP-UPLOAD":
      return "upload";
    case "CAP-RUN":
      return "run";
    case "CAP-OVERLAY":
      return "review";
    case "CAP-REMARK":
      return "remark";
    case "CAP-ROLES":
      return "user";
    case "CAP-EXPORT":
      return "export";
    case "CAP-DIFF":
      return "diff";
    case "CAP-BLOCKERS":
      return "user";
    default:
      return null;
  }
}
